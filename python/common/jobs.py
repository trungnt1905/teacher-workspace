"""Job commands run by the CLI: list-weeks, analyze, generate (DETAIL_DESIGN §8.3, §8.4, §8.10).

Job directory layout (§11.1): source.xlsx, target.xlsx, request.json -> weeks.json / analysis.json /
generate.json / result_week_<n>.xlsx (one file per week). The uploaded files are never modified.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from openpyxl.workbook.workbook import Workbook

from .config import Config, load_config
from .day_off_detector import detect_off_sessions
from .errors import EngineError, issue
from .normalization import SubjectNormalizer, clean_text, week_number
from .timetable_matcher import DEFAULT_LESSON_MAX_CHARS, match_week
from .layout import resolve_layout
from .timetable_parser import WeekSheet, parse_week_sheet
from .validators import source_date_issues, target_status
from .workbook_reader import open_workbook, week_sheets
from .workbook_writer import verify_week_file, write_week_file

SOURCE, TARGET, REQUEST = "source.xlsx", "target.xlsx", "request.json"
ANALYSIS = "analysis.json"


def result_name(week_no: int) -> str:
    return f"result_week_{week_no}.xlsx"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


@dataclass
class Inputs:
    cfg: Config
    normalizer: SubjectNormalizer
    source: Workbook
    target: Workbook
    source_weeks: dict[int, list[str]]
    target_weeks: dict[int, list[str]]
    # Target sheet holding the class timetable, used for every week without its own "TUẦN n" sheet: the only
    # sheet of the target (whatever its name) or, in a multi-sheet target, MẪU (§4.1).
    template_sheet: str | None = None


def _load_inputs(job_dir: Path) -> Inputs:
    cfg = load_config()
    profile = cfg.profile
    source = open_workbook(job_dir / SOURCE, "File nguồn")
    target = open_workbook(job_dir / TARGET, "File đích")
    source_weeks = week_sheets(source, profile)
    if not source_weeks:
        raise EngineError("NO_WEEK_SHEETS", "File nguồn không có sheet tuần nào (tên sheet hoặc ô tiêu đề dạng “TUẦN 10”).")
    names = [ws.title for ws in target.worksheets]
    if len(names) == 1:
        # The target only provides the timetable: its sheet name and title do not matter.
        template_sheet, target_weeks = names[0], {}
    else:
        wanted = clean_text(profile["template_sheet"]).casefold()
        template_sheet = next((n for n in names if clean_text(n).casefold() == wanted), None)
        target_weeks = week_sheets(target, profile)
        if not target_weeks and template_sheet is None:
            raise EngineError("NO_TARGET_WEEK_SHEETS",
                              "File đích có nhiều sheet nhưng không có sheet “MẪU” hay “TUẦN n”. Hãy dùng file chỉ có "
                              "một sheet thời khóa biểu, hoặc đặt tên sheet thời khóa biểu là “MẪU”.")
    return Inputs(cfg, SubjectNormalizer(cfg.subjects), source, target, source_weeks, target_weeks, template_sheet)


@dataclass
class WeekInspection:
    week_number: int
    source_sheet: str | None
    target_sheet: str | None
    target_status: str
    errors: list[dict]
    source: WeekSheet | None = None
    target: WeekSheet | None = None

    @property
    def selectable(self) -> bool:
        return not self.errors and self.target_status == "ready"

    def summary(self) -> dict:
        return {
            "week_number": self.week_number,
            "source_sheet": self.source_sheet,
            "target_sheet": self.target_sheet,
            "target_status": self.target_status,
            "selectable": self.selectable,
            "errors": self.errors,
        }


def _inspect_week(no: int, inp: Inputs) -> WeekInspection:
    profile = inp.cfg.profile
    src_names = inp.source_weeks.get(no, [])
    dst_names = inp.target_weeks.get(no) or ([inp.template_sheet] if inp.template_sheet else [])
    errors: list[dict] = []
    src_name = src_names[0] if src_names else None
    dst_name = dst_names[0] if len(dst_names) == 1 else None

    if len(src_names) > 1:
        errors.append(issue("DUPLICATE_WEEK_SHEET", f"File nguồn có nhiều sheet cùng là tuần {no}: {', '.join(src_names)}.",
                            week=no, sheets=src_names))
    if not src_names:
        errors.append(issue("SOURCE_WEEK_SHEET_MISSING",
                            f"File nguồn không có tuần {no} — hãy chọn file nguồn có tuần này.", week=no))

    if len(dst_names) > 1:
        status = "duplicate"
        errors.append(issue("DUPLICATE_WEEK_SHEET", f"File đích có nhiều sheet cùng là tuần {no}: {', '.join(dst_names)}.",
                            week=no, sheets=dst_names))
    elif not dst_names:
        status = "missing"
        errors.append(issue("TARGET_WEEK_SHEET_MISSING",
                            f"File đích không có sheet “TUẦN {no}” hay sheet “MẪU” để lấy thời khóa biểu cho tuần {no}.", week=no))
    else:
        dst_layout, problems = resolve_layout(inp.target[dst_name], profile, strict_merges=True)
        if problems:
            status = "invalid_structure"
            errors.append(issue("INVALID_SHEET_STRUCTURE",
                                f"Sheet {dst_name} của file đích không đọc được bảng: {'; '.join(problems)}.",
                                week=no, sheet=dst_name, problems=problems))
        else:
            status = "ready"

    inspection = WeekInspection(no, src_name, dst_name, status, errors)

    if src_name and len(src_names) == 1:
        src_layout, problems = resolve_layout(inp.source[src_name], profile, strict_merges=False)
        if problems:
            errors.append(issue("INVALID_SHEET_STRUCTURE",
                                f"Sheet {src_name} của file nguồn không đọc được bảng: {'; '.join(problems)}.",
                                week=no, sheet=src_name, problems=problems))
        else:
            inspection.source = parse_week_sheet(inp.source[src_name], src_layout, inp.normalizer)

    if status == "ready":
        inspection.target = parse_week_sheet(inp.target[dst_name], dst_layout, inp.normalizer)
        if target_status(inspection.target) == "has_data":
            inspection.target_status = "has_data"
            errors.append(issue("TARGET_WEEK_HAS_DATA", f"Sheet {dst_name} của file đích đã có tên bài, bỏ qua — cột Tên bài phải để trống.", week=no, sheet=dst_name))

    return inspection


def _subject_list(inp: Inputs) -> list[str]:
    """Subjects found in the source weeks and the target sheet(s), config order first."""
    profile, found = inp.cfg.profile, set()
    sheets = [inp.source[n] for names in inp.source_weeks.values() for n in names]
    sheets += [inp.target[n] for names in inp.target_weeks.values() for n in names]
    if inp.template_sheet:
        sheets.append(inp.target[inp.template_sheet])
    for ws in sheets:
        layout, _ = resolve_layout(ws, profile, strict_merges=False)
        if layout:
            found.update(s.subject for s in parse_week_sheet(ws, layout, inp.normalizer).slots if s.subject)
    order = dict.fromkeys(inp.normalizer.key(s) for s in inp.cfg.subjects["subjects"])
    known = [s for s in order if s in found]
    return known + sorted(found - set(known))


def list_weeks(job_dir: Path) -> dict:
    inp = _load_inputs(job_dir)
    # The teacher picks weeks from the SOURCE; the target only gives the timetable.
    weeks = [_inspect_week(no, inp).summary() for no in inp.source_weeks]
    subjects = _subject_list(inp)
    excluded = set(inp.cfg.subjects.get("default_excluded_subjects", []))
    return {
        "success": True,
        "weeks": weeks,
        "subjects": subjects,
        "default_selected_subjects": [s for s in subjects if s not in excluded],
        # Day/session labels for the day-off toggles in the UI (no layout hardcoded in the frontend).
        "days": [{"label": d["label"], "sessions": list(d["sessions"])} for d in inp.cfg.profile["days"]],
    }


def _validate_request(request: dict) -> dict:
    weeks = request.get("weeks")
    subjects = request.get("selected_subjects")
    manual = request.get("manual_days_off", [])
    if not isinstance(weeks, list) or not weeks or not all(isinstance(w, int) for w in weeks):
        raise EngineError("INVALID_REQUEST", "Chưa chọn tuần nào để xử lý.")
    if not isinstance(subjects, list) or not subjects or not all(isinstance(s, str) for s in subjects):
        raise EngineError("INVALID_REQUEST", "Chưa chọn môn nào để đồng bộ.")
    if not isinstance(manual, list) or not all(isinstance(m, dict) for m in manual):
        raise EngineError("INVALID_REQUEST", "Danh sách ngày nghỉ chỉnh tay không hợp lệ.")
    return {"weeks": sorted(set(weeks)), "selected_subjects": sorted(set(subjects)), "manual_days_off": manual}


def _header_changes(source: WeekSheet, target: WeekSheet) -> list[dict]:
    """Header cells (week title, day dates, signing date) whose target value differs from the source.

    Compared by meaning ('title', 'day:Hai'…), so a source and a target with different layouts still match;
    the change is written to the target's own cell.
    """
    changes = []
    for key, cell in target.header_cell.items():
        if key not in source.header:
            continue
        new, old = source.header[key], target.header.get(key)
        if new != old:
            if key == "title":
                field, label = "title", "Tiêu đề tuần"
            elif key == "sign_date":
                field, label = "sign_date", "Ngày ký"
            else:
                field, label = "day_date", f"Thứ {key.split(':', 1)[1]}"
            changes.append({"cell": cell, "field": field, "label": label, "from": old, "to": new})
    return changes


def analyze(job_dir: Path) -> dict:
    request = _validate_request(read_json(job_dir / REQUEST))
    inp = _load_inputs(job_dir)
    profile, subj_cfg = inp.cfg.profile, inp.cfg.subjects
    keywords = subj_cfg.get("day_off_keywords", ["nghỉ"])
    selected = set(request["selected_subjects"])
    max_chars = profile.get("lesson_max_chars", DEFAULT_LESSON_MAX_CHARS)

    weeks = []
    for no in request["weeks"]:
        ins = _inspect_week(no, inp)
        week = {**ins.summary(), "status": "blocked", "days_off": [], "subjects": [], "warnings": [],
                "header_changes": [], "sheet_rename": None, "writes": {}}
        weeks.append(week)
        if not ins.selectable or ins.source is None:
            continue

        date_errors = source_date_issues(ins.source, no)
        if date_errors:
            week["errors"].extend(date_errors)
            continue

        manual = [m for m in request["manual_days_off"] if m.get("week_number") == no]
        off = detect_off_sessions(ins.source, keywords, manual)
        match = match_week(ins.source, ins.target, week_no=no, selected_subjects=selected, off_sessions=off,
                           normalizer=inp.normalizer, keywords=keywords, lesson_max_chars=max_chars)

        # Title, day dates and signing date always follow the source for a selected week, even when no
        # subject can be filled; only cells that actually differ are written (and shown in the preview).
        changes = _header_changes(ins.source, ins.target)
        week.update(status="ready", days_off=[o.to_dict() for o in off], subjects=match.subjects,
                    warnings=match.warnings, header_changes=changes)
        week["writes"] = {**{c["cell"]: c["to"] for c in changes}, **match.writes}
        # In the week's file the tab is named "TUẦN n", unless it already names that week (e.g. "TUẦN 08").
        if week_number(ins.target_sheet, profile["week_sheet_pattern"]) != no:
            week["sheet_rename"] = {"from": ins.target_sheet, "to": f"TUẦN {no}"}

    result = {
        "success": True,
        "source_sha256": sha256(job_dir / SOURCE),
        "target_sha256": sha256(job_dir / TARGET),
        "request": request,
        "can_generate": any(w["status"] == "ready" and (w["writes"] or w["sheet_rename"]) for w in weeks),
        "weeks": weeks,
    }
    write_json(job_dir / ANALYSIS, result)
    return result


def generate(job_dir: Path) -> dict:
    request = _validate_request(read_json(job_dir / REQUEST))
    analysis_path = job_dir / ANALYSIS
    if not analysis_path.exists():
        raise EngineError("ANALYSIS_OUTDATED", "Chưa có kết quả phân tích, vui lòng phân tích lại.")
    analysis = read_json(analysis_path)
    if (analysis.get("request") != request
            or analysis.get("source_sha256") != sha256(job_dir / SOURCE)
            or analysis.get("target_sha256") != sha256(job_dir / TARGET)):
        raise EngineError("ANALYSIS_OUTDATED", "Lựa chọn hoặc file đã thay đổi, vui lòng phân tích lại.")
    if not analysis.get("can_generate"):
        raise EngineError("NOTHING_TO_GENERATE", "Không có tuần/môn nào đủ điều kiện để điền.")

    profile = load_config().profile
    ready = [w for w in analysis["weeks"] if w["status"] == "ready" and (w["writes"] or w["sheet_rename"])]

    # One file per week. The whitelist comes from re-reading the target's layout, not from analysis.json.
    target = open_workbook(job_dir / TARGET, "File đích")
    files = []
    for week in ready:
        sheet, edits = week["target_sheet"], week["writes"]
        tab_name = week["sheet_rename"]["to"] if week["sheet_rename"] else sheet
        layout, problems = resolve_layout(target[sheet], profile, strict_merges=True)
        if layout is None:
            raise EngineError("INVALID_SHEET_STRUCTURE", f"Sheet {sheet} của file đích không đọc được bảng: {'; '.join(problems)}.")
        tmp = job_dir / "result.partial.xlsx"  # openpyxl (used by verify) only opens *.xlsx names
        try:
            write_week_file(job_dir / TARGET, tmp, sheet, tab_name, edits, layout.allowed_cells())
            verify_week_file(job_dir / TARGET, tmp, sheet, tab_name, edits)
            os.replace(tmp, job_dir / result_name(week["week_number"]))
        finally:
            tmp.unlink(missing_ok=True)
        files.append({"week_number": week["week_number"], "sheet_name": tab_name, "cells_written": len(edits)})

    manual_todo = [
        {"week_number": w["week_number"], "code": warn["code"], "message": warn["message"]}
        for w in analysis["weeks"] for warn in w["warnings"]
        if warn["code"] != "CONTENT_TOO_LONG"
    ] + [
        {"week_number": w["week_number"], "code": err["code"], "message": err["message"]}
        for w in analysis["weeks"] for err in w["errors"]
    ]
    return {
        "success": True,
        "files": files,
        "manual_todo": manual_todo,
    }
