import shutil
import subprocess
import zipfile

import openpyxl
import pytest

from common.errors import EngineError
from common.layout import resolve_layout
from common.workbook_writer import verify_week_file, write_week_file
from conftest import FIXTURES
from helpers import CONFIG

TARGET = FIXTURES / "tuan8_lop_dich.xlsx"
_LAYOUT, _ = resolve_layout(openpyxl.load_workbook(TARGET)["TUẦN 8"], CONFIG.profile, strict_merges=True)
ALLOWED = _LAYOUT.allowed_cells()
W8 = ("TUẦN 8", "TUẦN 8")


def test_writes_values_and_clears_cells(tmp_path):
    out = tmp_path / "out.xlsx"
    edits = {"E4": "Bài mới", "F4": None, "E5": "  giữ dấu cách  \nxuống dòng"}
    write_week_file(TARGET, out, *W8, edits, ALLOWED)
    verify_week_file(TARGET, out, *W8, edits)
    ws = openpyxl.load_workbook(out)["TUẦN 8"]
    assert ws["E4"].value == "Bài mới"
    assert ws["F4"].value is None
    assert ws["E5"].value == "  giữ dấu cách  \nxuống dòng"


def test_refuses_cells_outside_whitelist(tmp_path):
    assert "C3" not in ALLOWED and "A2" not in ALLOWED and "E3" in ALLOWED
    with pytest.raises(ValueError):
        write_week_file(TARGET, tmp_path / "out.xlsx", *W8, {"C3": "9"}, ALLOWED)


def test_missing_sheet(tmp_path):
    with pytest.raises(EngineError) as exc:
        write_week_file(TARGET, tmp_path / "out.xlsx", "TUẦN 99", "TUẦN 99", {"E4": "x"}, {"E4"})
    assert exc.value.code == "TARGET_WEEK_SHEET_MISSING"


def _rewrite_sheet_xml(src, dst, part, transform):
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            zout.writestr(info, transform(data) if info.filename == part else data)


def test_refuses_missing_cell_and_formula_cell(tmp_path):
    no_cell = tmp_path / "no_cell.xlsx"
    _rewrite_sheet_xml(TARGET, no_cell, "xl/worksheets/sheet2.xml",
                       lambda d: d.replace(b'<c r="E4" s=', b'<c r="Z4" s='))
    with pytest.raises(EngineError, match="thiếu ô E4"):
        write_week_file(no_cell, tmp_path / "o1.xlsx", *W8, {"E4": "x"}, ALLOWED)

    formula = tmp_path / "formula.xlsx"
    with zipfile.ZipFile(TARGET) as z:
        xml = z.read("xl/worksheets/sheet2.xml")
    start = xml.index(b'<c r="E4"')
    end = xml.index(b">", start)
    tag = xml[start:end + 1]
    replacement = tag[:-2] + b"><f>1+1</f></c>" if tag.endswith(b"/>") else tag + b"<f>1+1</f>"
    _rewrite_sheet_xml(TARGET, formula, "xl/worksheets/sheet2.xml", lambda d: d.replace(tag, replacement, 1))
    with pytest.raises(EngineError, match="công thức"):
        write_week_file(formula, tmp_path / "o2.xlsx", *W8, {"E4": "x"}, ALLOWED)


def test_verify_detects_tampering(tmp_path):
    out = tmp_path / "out.xlsx"
    edits = {"E4": "A"}
    write_week_file(TARGET, out, *W8, edits, ALLOWED)
    tampered = tmp_path / "tampered.xlsx"
    _rewrite_sheet_xml(out, tampered, "xl/styles.xml", lambda d: d + b" ")
    with pytest.raises(EngineError) as exc:
        verify_week_file(TARGET, tampered, *W8, edits)
    assert exc.value.code == "OUTPUT_VERIFY_FAILED"


def _render_sheet(xlsx, workdir, first_page):
    """The two printed pages of a week sheet, as raw images."""
    workdir.mkdir()
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(workdir), str(xlsx)],
                   check=True, capture_output=True, timeout=180)
    pdf = workdir / (xlsx.stem + ".pdf")
    return [subprocess.run(["pdftoppm", "-r", "50", "-gray", "-f", str(p), "-l", str(p), str(pdf)],
                           check=True, capture_output=True).stdout for p in (first_page, first_page + 1)]


@pytest.mark.skipif(shutil.which("soffice") is None or shutil.which("pdftoppm") is None,
                    reason="LibreOffice/poppler not installed")
def test_extracted_sheet_renders_pixel_identical(tmp_path):
    out = tmp_path / "result.xlsx"
    write_week_file(TARGET, out, "MẪU", "TUẦN 9", {}, ALLOWED)  # MẪU = first two pages of the target
    assert _render_sheet(TARGET, tmp_path / "a", 1) == _render_sheet(out, tmp_path / "b", 1)


def test_other_sheets_are_dropped_and_references_fixed(tmp_path):
    src = tmp_path / "with_names.xlsx"
    # test input: print areas for both sheets, one global name per sheet, second tab active, kept sheet hidden
    _rewrite_sheet_xml(TARGET, src, "xl/workbook.xml", lambda d: d.replace(b"</sheets>", (
        "</sheets><definedNames>"
        "<definedName name=\"_xlnm.Print_Area\" localSheetId=\"0\">'MẪU'!$A$1:$F$36</definedName>"
        "<definedName name=\"_xlnm.Print_Area\" localSheetId=\"1\">'TUẦN 8'!$A$1:$F$36</definedName>"
        "<definedName name=\"cua_mau\">MẪU!$A$1</definedName>"
        "<definedName name=\"cua_tuan\">'TUẦN 8'!$A$1</definedName></definedNames>").encode(), 1)
        .replace('name="TUẦN 8" state="visible"'.encode(), 'name="TUẦN 8" state="hidden"'.encode()))
    out = tmp_path / "out.xlsx"
    edits = {"E4": "Bài mới"}
    write_week_file(src, out, "TUẦN 8", "TUẦN 9", edits, ALLOWED)
    verify_week_file(src, out, "TUẦN 8", "TUẦN 9", edits)

    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["TUẦN 9"] and wb.active["E4"].value == "Bài mới"
    assert wb.active.sheet_state == "visible"
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(out) as b:
        workbook = b.read("xl/workbook.xml").decode()
        assert set(a.namelist()) - set(b.namelist()) == {"xl/worksheets/sheet1.xml"}
        assert b"sheet1.xml" not in b.read("[Content_Types].xml") + b.read("xl/_rels/workbook.xml.rels")
        assert a.read("xl/styles.xml") == b.read("xl/styles.xml")
    assert workbook.count("<definedName ") == 2 and "MẪU" not in workbook and "TUẦN 8" not in workbook
    assert "localSheetId=\"0\">'TUẦN 9'!$A$1:$F$36" in workbook


def test_refuses_formula_pointing_at_a_dropped_sheet(tmp_path):
    src = tmp_path / "formula.xlsx"
    _rewrite_sheet_xml(TARGET, src, "xl/worksheets/sheet2.xml", lambda d: d.replace(
        b"</row>", "<c r=\"Z1\"><f>'MẪU'!A1</f></c></row>".encode(), 1))
    with pytest.raises(EngineError, match="công thức tham chiếu"):
        write_week_file(src, tmp_path / "out.xlsx", *W8, {}, ALLOWED)


@pytest.mark.parametrize("bad", ["A/B", "x" * 32, ""])
def test_refuses_invalid_tab_names(tmp_path, bad):
    with pytest.raises(ValueError):
        write_week_file(TARGET, tmp_path / "out.xlsx", "TUẦN 8", bad, {}, ALLOWED)
