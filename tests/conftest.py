"""Shared helpers for small, readable test data."""

from datetime import datetime

import pandas as pd
import pytest

from quality_reporting.cleaning import clean_frame
from quality_reporting.config import DEFECT_COLUMNS, INSPECTION_COLUMNS, REFERENCE_DIR
from quality_reporting.ingestion import load_catalogs

DEFAULT_FILE = "L1_2026-W37.xlsx"
FILE_COLUMNS = ["file_name", "row_number", "file_line", "file_week"]


def inspection(code="I-1", file_name=DEFAULT_FILE, **changes) -> dict:
    """Create a valid inspection; use keyword arguments to change its values."""
    return {
        "file_name": file_name, "file_line": "L1", "file_week": pd.Timestamp("2026-09-07"),
        "inspection_code": code, "inspection_date": datetime(2026, 9, 7), "shift": 1,
        "line_code": "L1", "part_number": "QP-1001", "lot_number": "LOT-1",
        "qty_inspected": 100, "qty_approved": 98, "qty_rejected": 2, **changes,
    }


def defect(code="I-1", defect_code="DIM", qty=2, file_name=DEFAULT_FILE) -> dict:
    return {
        "file_name": file_name, "file_line": "L1", "file_week": pd.Timestamp("2026-09-07"),
        "inspection_code": code, "defect_code": defect_code, "defect_qty": qty,
    }


def make_frame(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    """Build a raw frame with Excel row numbers and clean it."""
    rows = [{**row, "row_number": number} for number, row in enumerate(rows, start=2)]
    frame = pd.DataFrame(rows, columns=[*FILE_COLUMNS, *columns], dtype=object)
    frame["file_week"] = frame["file_week"].astype("datetime64[us]")
    return clean_frame(frame)


def make_inspections(*rows: dict) -> pd.DataFrame:
    return make_frame(list(rows), INSPECTION_COLUMNS)


def make_defects(*rows: dict) -> pd.DataFrame:
    return make_frame(list(rows), DEFECT_COLUMNS)


@pytest.fixture(scope="session")
def catalogs():
    return load_catalogs(REFERENCE_DIR)
