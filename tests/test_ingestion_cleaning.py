"""Tests for reading workbooks and cleaning values."""

from datetime import date, datetime

import pandas as pd
import pytest
from openpyxl import Workbook

from quality_reporting.cleaning import (
    clean_code, clean_date, clean_frame, clean_quantity, clean_shift,
)
from quality_reporting.config import (
    DEFECT_COLUMNS, INSPECTION_COLUMNS, RAW_DIR, REFERENCE_DIR,
)
from quality_reporting.ingestion import (
    FileReadError, load_catalogs, parse_file_name, read_folder, read_workbook,
)

VALID_ROW = ["I-1", datetime(2026, 9, 7), 1, "L1", "QP-1001", "LOT-1", 100, 99, 1]


def save_workbook(path, rows=(VALID_ROW,), columns=INSPECTION_COLUMNS, defects_sheet=True):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inspecciones"
    for row in (columns, *rows):
        sheet.append(row)
    if defects_sheet:
        workbook.create_sheet("Defectos").append(DEFECT_COLUMNS)
    workbook.save(path)
    return path


@pytest.mark.parametrize("value, expected", [
    ("2026-10-05", datetime(2026, 10, 5)),  # must never become May 10
    ("05/10/2026", datetime(2026, 10, 5)),
    (" 25/10/2026 ", datetime(2026, 10, 25)),
    (datetime(2026, 10, 5, 14, 30), datetime(2026, 10, 5)),
    (date(2026, 10, 5), datetime(2026, 10, 5)),
    ("10/25/2026", None),  # month/day text is ambiguous, so it is not accepted
    ("2026-02-30", None),
    (46300, None),
    (None, None),
])
def test_clean_date(value, expected):
    assert clean_date(value) == expected


@pytest.mark.parametrize("value, expected", [
    (5, 5), (5.0, 5), (" 5 ", 5), ("-3", -3), (0, 0),
    (5.5, None), ("5.5", None), ("N/D", None), ("", None), (None, None),
    (True, None), (float("nan"), None), (float("inf"), None), (2**31, None),
])
def test_clean_quantity(value, expected):
    result = clean_quantity(value)
    assert result == expected
    assert (result is None) == (expected is None)


def test_clean_codes_and_shifts():
    assert clean_code("  qp-1001 ") == "QP-1001"
    assert clean_code(1.0) == "1"
    assert clean_code("   ") is None
    assert [clean_shift(v) for v in (1, "t2", "Turno 3", "7")] == ["1", "2", "3", "7"]


def test_clean_frame_keeps_raw_data_and_records_format_errors():
    raw = pd.DataFrame(
        {"row_number": [2, 3], "qty_inspected": ["N/D", None]}, dtype=object
    )

    clean = clean_frame(raw)

    assert clean["format_errors"].tolist() == ["qty_inspected", ""]
    assert clean["qty_inspected"].isna().all()  # not zero
    assert raw["qty_inspected"].tolist()[0] == "N/D"


def test_parse_file_name_supports_week_53():
    assert parse_file_name("L1_2026-W53.xlsx") == ("L1", date(2026, 12, 28))
    assert date(2027, 1, 1).isocalendar()[:2] == (2026, 53)


@pytest.mark.parametrize("name", ["report.xlsx", "L1_2026-W54.xlsx", "L1_2025-W53.xlsx"])
def test_parse_file_name_rejects_invalid_names(name):
    with pytest.raises(FileReadError):
        parse_file_name(name)


def test_row_numbers_match_excel_after_a_blank_row(tmp_path):
    blank = [None] * len(INSPECTION_COLUMNS)
    path = save_workbook(tmp_path / "L1_2026-W37.xlsx", [VALID_ROW, blank, VALID_ROW])
    assert read_workbook(path).inspections["row_number"].tolist() == [2, 4]


@pytest.mark.parametrize("options, message", [
    ({"defects_sheet": False}, "Missing sheet: Defectos"),
    ({"columns": ["wrong", *INSPECTION_COLUMNS[1:]]}, "missing column inspection_code"),
    ({"columns": [*INSPECTION_COLUMNS, "shift"]}, "repeated column shift"),
    ({"rows": []}, "no records"),
])
def test_wrong_structure_is_explained(tmp_path, options, message):
    path = save_workbook(tmp_path / "L1_2026-W37.xlsx", **options)
    with pytest.raises(FileReadError, match=message):
        read_workbook(path)


def test_damaged_file_does_not_stop_the_others(tmp_path):
    save_workbook(tmp_path / "L1_2026-W37.xlsx")
    (tmp_path / "L2_2026-W37.xlsx").write_text("this is not an Excel file")
    (tmp_path / "~$L1_2026-W37.xlsx").write_text("Excel lock file")

    workbooks, errors = read_folder(tmp_path)

    assert [workbook.file_name for workbook in workbooks] == ["L1_2026-W37.xlsx"]
    assert list(errors) == ["L2_2026-W37.xlsx"]


def test_catalog_with_repeated_codes_is_rejected(tmp_path):
    for path in REFERENCE_DIR.glob("*.csv"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "products.csv").write_text("part_number,product_name\nA,One\na,Two\n")
    with pytest.raises(FileReadError, match="products.csv"):
        load_catalogs(tmp_path)


def test_project_files_can_be_read():
    workbooks, errors = read_folder(RAW_DIR)
    assert len(workbooks) == 60
    assert errors == {}
