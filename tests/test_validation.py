"""Tests for the validation rules, including the known errors in the sample files."""

from datetime import datetime

import pandas as pd
import pytest
from conftest import defect, inspection, make_defects, make_inspections

from quality_reporting.cleaning import clean_frame
from quality_reporting.config import RAW_DIR, REFERENCE_DIR
from quality_reporting.ingestion import read_folder
from quality_reporting.validation import validate_batch


def validate(catalogs, inspections, defects):
    return validate_batch(make_inspections(*inspections), make_defects(*defects), catalogs)


def rules(result):
    return set(result.issues["rule_code"])


def test_valid_rows_have_no_issues(catalogs):
    # One rejected unit can have two defect types, so 3 defects for 2 rejects is valid.
    result = validate(catalogs, [inspection()], [defect(), defect(defect_code="SCR", qty=1)])
    assert result.inspections["status"].tolist() == ["valid"]
    assert result.defects["status"].tolist() == ["valid", "valid"]
    assert result.issues.empty


@pytest.mark.parametrize("changes, rule", [
    ({"lot_number": None}, "MISSING_VALUE"),
    ({"inspection_code": None}, "MISSING_VALUE"),
    ({"inspection_date": "10/25/2026"}, "INVALID_FORMAT"),
    ({"qty_inspected": "N/D"}, "INVALID_FORMAT"),
    ({"qty_inspected": 0}, "NON_POSITIVE_INSPECTED"),
    ({"qty_approved": -98}, "NEGATIVE_QUANTITY"),
    ({"qty_approved": 97}, "QUANTITY_MISMATCH"),
    ({"line_code": "L9"}, "UNKNOWN_LINE"),
    ({"part_number": "NOPE"}, "UNKNOWN_PRODUCT"),
    ({"shift": 7}, "INVALID_SHIFT"),
    ({"line_code": "L2"}, "LINE_MISMATCH"),
    ({"inspection_date": datetime(2026, 7, 9)}, "WEEK_MISMATCH"),  # 7 Sep swapped
])
def test_invalid_inspection_quarantines_its_defects(catalogs, changes, rule):
    result = validate(catalogs, [inspection(**changes)], [defect()])
    assert rule in rules(result)
    assert result.inspections["status"].tolist() == ["quarantined"]
    assert result.defects["status"].tolist() == ["quarantined"]


@pytest.mark.parametrize("rejected, defects, rule", [
    (2, [defect(defect_code="ZZZ")], "UNKNOWN_DEFECT"),
    (2, [defect(qty=0)], "NON_POSITIVE_DEFECT"),
    (2, [defect(qty="x")], "INVALID_FORMAT"),
    (2, [defect(qty=3)], "DEFECT_EXCEEDS_REJECTED"),
    (2, [defect(qty=1)], "DEFECTS_LESS_THAN_REJECTED"),
    (2, [], "DEFECTS_LESS_THAN_REJECTED"),
    (0, [defect(qty=1)], "DEFECTS_WITHOUT_REJECTS"),
    (2, [defect(qty=2), defect(qty=1)], "CONFLICTING_DEFECT"),
])
def test_invalid_defect_quarantines_its_inspection(catalogs, rejected, defects, rule):
    row = inspection(qty_approved=100 - rejected, qty_rejected=rejected)
    result = validate(catalogs, [row], defects)
    assert rule in rules(result)
    assert set(result.inspections["status"]) == {"quarantined"}
    assert set(result.defects["status"]) <= {"quarantined"}


def test_orphan_defect_does_not_affect_other_rows(catalogs):
    result = validate(catalogs, [inspection()], [defect(), defect(code="LOST")])
    assert result.inspections["status"].tolist() == ["valid"]
    assert result.defects["status"].tolist() == ["valid", "quarantined"]
    assert rules(result) == {"ORPHAN_DEFECT"}


def test_identical_rows_are_counted_once(catalogs):
    result = validate(catalogs, [inspection(), inspection()], [defect(), defect()])
    assert result.inspections["status"].tolist() == ["valid", "duplicate"]
    assert result.defects["status"].tolist() == ["valid", "duplicate"]
    assert set(result.issues["severity"]) == {"info"}


def test_all_conflicting_versions_are_quarantined(catalogs):
    result = validate(
        catalogs, [inspection(), inspection(lot_number="OTHER")], [defect()]
    )
    assert set(result.inspections["status"]) == {"quarantined"}
    assert set(result.defects["status"]) == {"quarantined"}


def test_copy_in_the_wrong_file_is_a_duplicate(catalogs):
    """The correct file wins, even when the wrong file is read first."""
    wrong = {"file_name": "L1_2026-W36.xlsx", "file_week": pd.Timestamp("2026-08-31")}
    result = validate(
        catalogs,
        [inspection(**wrong), inspection()],
        [defect(file_name=wrong["file_name"]), defect()],
    )
    assert result.inspections["status"].tolist() == ["duplicate", "valid"]
    assert result.defects["status"].tolist() == ["duplicate", "valid"]


def test_different_defects_in_two_files_are_a_conflict(catalogs):
    other = "L1_2026-W38.xlsx"
    result = validate(
        catalogs,
        [inspection(), inspection(file_name=other)],
        [defect(), defect(defect_code="SCR", file_name=other)],
    )
    assert "CONFLICTING_INSPECTION" in rules(result)
    assert set(result.inspections["status"]) == {"quarantined"}


def test_sample_files_match_the_known_errors(catalogs):
    """Every injected error is found, and no other inspection has an issue."""
    workbooks, errors = read_folder(RAW_DIR)
    assert not errors
    result = validate_batch(
        clean_frame(pd.concat([w.inspections for w in workbooks], ignore_index=True)),
        clean_frame(pd.concat([w.defects for w in workbooks], ignore_index=True)),
        catalogs,
    )
    key = ["file_name", "inspection_code", "rule_code"]
    expected = pd.read_csv(REFERENCE_DIR / "injected_errors.csv")
    expected_rules = set(expected[key].itertuples(index=False, name=None))
    found_rules = set(result.issues[key].itertuples(index=False, name=None))

    assert expected_rules - found_rules == set(), "some injected errors were not found"
    assert {row[:2] for row in found_rules} == {row[:2] for row in expected_rules}


def test_every_quarantined_row_has_a_reason(catalogs):
    workbooks, _ = read_folder(RAW_DIR)
    result = validate_batch(
        clean_frame(pd.concat([w.inspections for w in workbooks], ignore_index=True)),
        clean_frame(pd.concat([w.defects for w in workbooks], ignore_index=True)),
        catalogs,
    )
    row = ["file_name", "sheet", "row_number"]
    reasons = result.issues[result.issues["severity"] == "error"]
    explained = set(reasons[row].itertuples(index=False, name=None))
    for sheet, frame in (("Inspecciones", result.inspections), ("Defectos", result.defects)):
        quarantined = frame[frame["status"] == "quarantined"].assign(sheet=sheet)
        rows = set(quarantined[row].itertuples(index=False, name=None))
        assert rows == {item for item in explained if item[1] == sheet}
