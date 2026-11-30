"""Read Excel workbooks and catalogs without changing the original files."""

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from quality_reporting.config import (
    DEFECT_COLUMNS, DEFECTS_SHEET, INSPECTION_COLUMNS, INSPECTIONS_SHEET,
)

FILE_NAME_PATTERN = re.compile(r"^(?P<line>[A-Z0-9]+)_(?P<year>\d{4})-W(?P<week>\d{2})\.xlsx$")


class FileReadError(Exception):
    """A workbook or catalog cannot be read or has the wrong structure."""


@dataclass
class RawWorkbook:
    file_name: str
    sha256: str
    inspections: pd.DataFrame
    defects: pd.DataFrame


@dataclass(frozen=True)
class Catalogs:
    lines: pd.DataFrame
    products: pd.DataFrame
    defect_types: pd.DataFrame


def parse_file_name(file_name: str) -> tuple[str, date]:
    """Return the line and the Monday of the ISO week, e.g. L1_2026-W37.xlsx."""
    match = FILE_NAME_PATTERN.match(file_name)
    if not match:
        raise FileReadError("File name must look like L1_2026-W37.xlsx")
    try:
        week_start = date.fromisocalendar(int(match["year"]), int(match["week"]), 1)
    except ValueError as error:
        raise FileReadError(f"Invalid ISO week in file name: {error}") from error
    return match["line"], week_start


def _read_sheet(workbook, sheet_name: str, columns: list[str]) -> pd.DataFrame:
    """Read one sheet and keep the Excel row number of each record."""
    if sheet_name not in workbook.sheetnames:
        raise FileReadError(f"Missing sheet: {sheet_name}")
    sheet = workbook[sheet_name]
    sheet.reset_dimensions()  # some tools save an incorrect sheet size
    rows = sheet.iter_rows(values_only=True)
    header = ["" if value is None else str(value).strip() for value in next(rows, ())]

    problems = [f"missing column {column}" for column in columns if column not in header]
    problems += [f"repeated column {column}" for column in columns if header.count(column) > 1]
    if problems:
        raise FileReadError(f"{sheet_name}: {', '.join(problems)}")

    positions = [header.index(column) for column in columns]
    records = []
    for row_number, row in enumerate(rows, start=2):
        # In read-only mode, rows can be shorter than the header.
        values = [row[i] if i < len(row) else None for i in positions]
        if any(value is not None and str(value).strip() for value in values):
            records.append([row_number, *values])
    # dtype=object keeps the original Excel values; cleaning.py converts them.
    return pd.DataFrame(records, columns=["row_number", *columns], dtype=object)


def read_workbook(path: Path) -> RawWorkbook:
    """Read one weekly workbook, or raise FileReadError with a clear reason."""
    line_code, week_start = parse_file_name(path.name)
    workbook = None
    try:
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        # data_only=True reads the saved result of a formula, not its text.
        workbook = load_workbook(path, read_only=True, data_only=True)
        inspections = _read_sheet(workbook, INSPECTIONS_SHEET, INSPECTION_COLUMNS)
        defects = _read_sheet(workbook, DEFECTS_SHEET, DEFECT_COLUMNS)
    except FileReadError:
        raise
    except Exception as error:
        # A damaged .xlsx can raise many error types (ZIP, XML, missing parts...).
        # This is the file boundary: turn them into one error type and keep the cause.
        raise FileReadError(f"Cannot read workbook: {type(error).__name__}: {error}") from error
    finally:
        if workbook is not None:
            workbook.close()  # Windows keeps the file locked until it is closed

    if inspections.empty:
        raise FileReadError(f"{INSPECTIONS_SHEET}: the sheet has no records")
    for frame in (inspections, defects):
        frame.insert(0, "file_name", path.name)
        frame["file_line"] = line_code
        frame["file_week"] = pd.Timestamp(week_start)
    return RawWorkbook(path.name, sha256, inspections, defects)


def read_folder(folder: Path) -> tuple[list[RawWorkbook], dict[str, str]]:
    """Read all workbooks. Return the good ones and the errors by file name."""
    workbooks, errors = [], {}
    for path in sorted(folder.glob("*.xlsx")):
        if path.name.startswith("~$"):  # temporary file created by Excel
            continue
        try:
            workbooks.append(read_workbook(path))
        except FileReadError as error:
            errors[path.name] = str(error)
    return workbooks, errors


def _read_catalog(path: Path, columns: list[str]) -> pd.DataFrame:
    try:
        catalog = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (OSError, ValueError) as error:
        raise FileReadError(f"Cannot read catalog {path.name}: {error}") from error
    if not set(columns) <= set(catalog.columns):
        raise FileReadError(f"{path.name} must contain these columns: {', '.join(columns)}")
    catalog = catalog[columns].apply(lambda column: column.str.strip())
    catalog[columns[0]] = catalog[columns[0]].str.upper()
    if catalog.empty or catalog.eq("").any(axis=None) or catalog[columns[0]].duplicated().any():
        raise FileReadError(f"{path.name} is empty or has blank values or repeated codes")
    return catalog


def load_catalogs(folder: Path) -> Catalogs:
    """Read the three reference catalogs. Their codes are the only valid codes."""
    return Catalogs(
        lines=_read_catalog(folder / "production_lines.csv", ["line_code", "line_name"]),
        products=_read_catalog(folder / "products.csv", ["part_number", "product_name"]),
        defect_types=_read_catalog(
            folder / "defect_types.csv", ["defect_code", "defect_name", "category"]
        ),
    )
