"""Write one week file by patching XML inside the .xlsx package (DETAIL_DESIGN §4.1, §5.3).

Never use openpyxl to save: it rewrites merged-cell styles and row heights in every sheet.
The output is a copy of the target holding only the week's sheet, its tab named "TUẦN n". Inside that
sheet only the value of whitelisted <c> elements changes (style attribute `s` is kept); styles, theme,
shared strings… are copied byte-for-byte. The other sheets are left out of the copy.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from pathlib import Path

import openpyxl
from lxml import etree

from .errors import EngineError

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WORKBOOK_PART, WORKBOOK_RELS = "xl/workbook.xml", "xl/_rels/workbook.xml.rels"
APP_PART, CONTENT_TYPES = "docProps/app.xml", "[Content_Types].xml"
_BAD_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")
NS = {"m": NS_MAIN}
M = f"{{{NS_MAIN}}}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

# Untrusted input: no entity expansion, no network, no huge trees.
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_blank_text=False)

_CELL_REF = re.compile(r"^([A-Z]+)(\d+)$")


def _parse(data: bytes):
    return etree.fromstring(data, _PARSER)


def _serialize(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _resolve(base_part: str, target: str) -> str:
    """Package path of a relationship target (absolute, or relative to the part that owns it)."""
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(base_part), target))


def _rels_path(part: str) -> str:
    folder, name = posixpath.split(part)
    return posixpath.join(folder, "_rels", name + ".rels")


def sheet_parts(z: zipfile.ZipFile) -> dict[str, str]:
    """Sheet name -> part path inside the package (e.g. 'xl/worksheets/sheet2.xml')."""
    workbook = _parse(z.read(WORKBOOK_PART))
    targets = {r.get("Id"): r.get("Target") for r in _parse(z.read(WORKBOOK_RELS))}
    return {sheet.get("name"): _resolve(WORKBOOK_PART, targets[sheet.get(f"{{{NS_REL}}}id")])
            for sheet in workbook.iterfind("m:sheets/m:sheet", NS)}


def _find_cell(root, ref: str):
    row_no = _CELL_REF.match(ref).group(2)
    row = root.find(f"m:sheetData/m:row[@r='{row_no}']", NS)
    return None if row is None else row.find(f"m:c[@r='{ref}']", NS)


def _set_value(cell, value: str | None) -> None:
    for child in list(cell):
        if child.tag in (M + "v", M + "is"):
            cell.remove(child)
    if value is None:
        cell.attrib.pop("t", None)
        return
    cell.set("t", "inlineStr")
    inline = etree.SubElement(cell, M + "is")
    text = etree.SubElement(inline, M + "t")
    text.text = value
    text.set(XML_SPACE, "preserve")


def _patch_sheet(data: bytes, edits: dict[str, str | None], sheet_name: str) -> bytes:
    root = _parse(data)
    for ref, value in edits.items():
        cell = _find_cell(root, ref)
        if cell is None:
            raise EngineError("INVALID_SHEET_STRUCTURE",
                              f"Sheet {sheet_name} trong file đích thiếu ô {ref} (so với file mẫu).",
                              sheet=sheet_name, cell=ref)
        if cell.find(M + "f") is not None:
            raise EngineError("INVALID_SHEET_STRUCTURE",
                              f"Ô {ref} của sheet {sheet_name} đang chứa công thức, hệ thống không ghi đè.",
                              sheet=sheet_name, cell=ref)
        _set_value(cell, value)
    return _serialize(root)


def _quoted(name: str) -> str:
    return "'" + name.replace("'", "''") + "'"


def _bare_ref(name: str) -> str:
    """Regex for an unquoted sheet reference (Sheet1!A1) not preceded by another name character."""
    return r"(?<![\w.'\]])" + re.escape(name) + "!"


def _mentions(text: str, name: str) -> bool:
    return _quoted(name) + "!" in text or re.search(_bare_ref(name), text) is not None


def _renamed_ref(text: str, old: str, new: str) -> str:
    text = text.replace(_quoted(old) + "!", _quoted(new) + "!")
    return re.sub(_bare_ref(old), lambda _: _quoted(new) + "!", text)


def _workbook_with_one_sheet(data: bytes, sheet: str, tab_name: str) -> tuple[bytes, set[str]]:
    """workbook.xml keeping only `sheet`, renamed to tab_name. Also returns the dropped relationship ids."""
    root = _parse(data)
    sheets = root.find("m:sheets", NS)
    names = [el.get("name") for el in sheets]
    kept_index, others = names.index(sheet), [n for n in names if n != sheet]
    dropped = set()
    for el in list(sheets):
        if el.get("name") == sheet:
            el.set("name", tab_name)
            el.attrib.pop("state", None)  # the only sheet must be visible
        else:
            dropped.add(el.get(f"{{{NS_REL}}}id"))
            sheets.remove(el)

    defined = root.find("m:definedNames", NS)
    if defined is not None:
        for dn in list(defined):
            scope, text = dn.get("localSheetId"), dn.text or ""
            if (scope is not None and int(scope) != kept_index) or any(_mentions(text, n) for n in others):
                defined.remove(dn)
                continue
            if scope is not None:
                dn.set("localSheetId", "0")
            dn.text = _renamed_ref(text, sheet, tab_name)
        if len(defined) == 0:
            root.remove(defined)

    for view in root.iterfind("m:bookViews/m:workbookView", NS):
        view.attrib.pop("activeTab", None)
        view.attrib.pop("firstSheet", None)
    custom_views = root.find("m:customWorkbookViews", NS)  # they point at sheets by id
    if custom_views is not None and others:
        root.remove(custom_views)
    return _serialize(root), dropped


def _app_props_without_titles(data: bytes) -> bytes:
    """Drop the optional list of sheet titles from docProps/app.xml (Excel rebuilds it on save)."""
    root = _parse(data)
    for el in list(root):
        if etree.QName(el).localname in ("TitlesOfParts", "HeadingPairs"):
            root.remove(el)
    return _serialize(root)


def _reachable(parts: dict[str, bytes]) -> set[str]:
    """Parts reachable from the package root through relationships."""
    seen, queue = set(), [""]
    while queue:
        part = queue.pop()
        rels = _rels_path(part)
        if rels not in parts:
            continue
        for rel in _parse(parts[rels]):
            if rel.get("TargetMode") == "External":
                continue
            target = _resolve(part, rel.get("Target"))
            if target in parts and target not in seen:
                seen.add(target)
                queue.append(target)
    return seen


def _drop_sheets(parts: dict[str, bytes], dropped_rel_ids: set[str]) -> None:
    """Remove the dropped sheets, everything only they used, and the calculation chain (Excel rebuilds it)."""
    before = _reachable(parts)
    rels = _parse(parts[WORKBOOK_RELS])
    for rel in list(rels):
        if rel.get("Id") in dropped_rel_ids or rel.get("Type", "").endswith("/calcChain"):
            rels.remove(rel)
    parts[WORKBOOK_RELS] = _serialize(rels)

    unused = before - _reachable(parts)
    for part in unused:
        parts.pop(part)
        parts.pop(_rels_path(part), None)
    types = _parse(parts[CONTENT_TYPES])
    for el in list(types):
        if (el.get("PartName") or "").lstrip("/") in unused:
            types.remove(el)
    parts[CONTENT_TYPES] = _serialize(types)


def _check_formulas(data: bytes, sheet: str, other_names: list[str]) -> None:
    """A formula pointing at a sheet that is absent from (or renamed in) the output would break the file."""
    for el in _parse(data).iter(M + "f", M + "formula", M + "formula1", M + "formula2"):
        if any(_mentions(el.text or "", n) for n in other_names):
            raise EngineError("INVALID_SHEET_STRUCTURE",
                              f"Sheet {sheet} của file đích có công thức tham chiếu tên sheet ({el.text}) nên không "
                              "tách thành file riêng được. Hãy thay công thức bằng giá trị.", sheet=sheet)


def write_week_file(src: Path, dst: Path, sheet: str, tab_name: str,
                    edits: dict[str, str | None], allowed: set[str]) -> None:
    """Write to dst a copy of src that holds only `sheet`, named tab_name, with the edits applied.

    src is never modified. allowed: whitelist from the sheet's Layout.allowed_cells() (CLAUDE.md rule 8).
    """
    outside = sorted(set(edits) - allowed)
    if outside:
        raise ValueError(f"Refusing to write non-whitelisted cells on {sheet}: {outside}")
    if not tab_name or len(tab_name) > 31 or _BAD_SHEET_CHARS.search(tab_name):
        raise ValueError(f"Invalid sheet name {tab_name!r}")

    with zipfile.ZipFile(src) as zin:
        sheets = sheet_parts(zin)
        if sheet not in sheets:
            raise EngineError("TARGET_WEEK_SHEET_MISSING", f"File đích không có sheet {sheet}.", sheets=[sheet])
        infos = zin.infolist()
        parts = {info.filename: zin.read(info.filename) for info in infos}

    others = [n for n in sheets if n != sheet]
    part = sheets[sheet]
    if others or sheet != tab_name:
        _check_formulas(parts[part], sheet, others + ([sheet] if sheet != tab_name else []))
        parts[WORKBOOK_PART], dropped = _workbook_with_one_sheet(parts[WORKBOOK_PART], sheet, tab_name)
        if APP_PART in parts:
            parts[APP_PART] = _app_props_without_titles(parts[APP_PART])
        if others:
            _drop_sheets(parts, dropped)
    if edits:
        parts[part] = _patch_sheet(parts[part], edits, sheet)

    with zipfile.ZipFile(dst, "w") as zout:
        for info in infos:
            if info.filename in parts:
                zout.writestr(info, parts[info.filename])


def verify_week_file(src: Path, dst: Path, sheet: str, tab_name: str, edits: dict[str, str | None]) -> None:
    """Post-write self-check (§5.4). Raises EngineError on any deviation."""

    def fail(reason: str):
        raise EngineError("OUTPUT_VERIFY_FAILED", "File kết quả không vượt qua bước tự kiểm tra.", reason=reason)

    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst) as b:
        before_parts, after_parts = sheet_parts(a), sheet_parts(b)
        if list(after_parts) != [tab_name]:
            fail(f"sheet names {list(after_parts)} != {[tab_name]}")
        part = before_parts[sheet]
        if after_parts[tab_name] != part:
            fail("sheet part moved")
        renamed, trimmed = sheet != tab_name, len(before_parts) > 1
        may_change = {part}
        if renamed or trimmed:
            may_change |= {WORKBOOK_PART, APP_PART}
        if trimmed:
            may_change |= {WORKBOOK_RELS, CONTENT_TYPES}
        source_names, names = set(a.namelist()), set(b.namelist())
        if not names <= source_names or (not trimmed and names != source_names):
            fail("package parts differ")
        for name in names - may_change:
            if a.read(name) != b.read(name):
                fail(f"unexpected change in {name}")
        before, after = _parse(a.read(part)), _parse(b.read(part))
        styles_before = {c.get("r"): c.get("s") for c in before.iter(M + "c")}
        styles_after = {c.get("r"): c.get("s") for c in after.iter(M + "c")}
        if styles_before != styles_after:
            fail(f"cell set or styles changed in {part}")

    ws = openpyxl.load_workbook(dst)[tab_name]
    for ref, value in edits.items():
        if ws[ref].value != value:
            fail(f"{tab_name}!{ref} reads back {ws[ref].value!r}")
