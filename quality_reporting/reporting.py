"""Write the Excel reports and the CSV files for Power BI."""

import os
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from quality_reporting.analytics import (
    add_week, calculate_by, calculate_defects_by_type, calculate_summary,
)
from quality_reporting.config import DEFECT_COLUMNS, INSPECTION_COLUMNS
from quality_reporting.ingestion import Catalogs
from quality_reporting.validation import QUARANTINED

NUMBER_FORMATS = {
    "inspection_date": "yyyy-mm-dd", "week_start": "yyyy-mm-dd",
    "rejection_pct": "0.00", "approval_pct": "0.00", "ppm": "#,##0",
}

# Labels and formulas shown in the report, so readers know what each KPI means.
KPI_DEFINITIONS = [
    ("total_inspections", "Total de inspecciones", "Conteo de lotes inspeccionados"),
    ("inspected_units", "Piezas inspeccionadas", "Suma de piezas inspeccionadas"),
    ("approved_units", "Piezas aprobadas", "Inspeccionadas - rechazadas"),
    ("rejected_units", "Piezas rechazadas", "Suma de piezas rechazadas"),
    ("rejection_pct", "% de rechazo", "Rechazadas / inspeccionadas x 100"),
    ("approval_pct", "% de aprobación", "Aprobadas / inspeccionadas x 100"),
    ("ppm", "PPM interno", "Rechazadas / inspeccionadas x 1,000,000"),
    ("total_defects", "Total de defectos", "Suma de piezas afectadas por cada tipo de defecto"),
]


@contextmanager
def _safe_replace(path: Path):
    """Write to a temporary file and replace the real file only when it is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        yield temporary
        try:
            os.replace(temporary, path)
        except PermissionError as error:
            raise PermissionError(
                f"Cannot replace {path.name}. Close it in Excel and run again."
            ) from error
    finally:
        temporary.unlink(missing_ok=True)


def write_text(path: Path, text: str) -> None:
    with _safe_replace(path) as temporary:
        temporary.write_text(text, encoding="utf-8")


def _excel_value(value):
    """Convert pandas values to types that Excel can store."""
    if value is None or pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if isinstance(value, str):
        return ILLEGAL_CHARACTERS_RE.sub("", value)
    return value.item() if hasattr(value, "item") else value  # NumPy -> Python


def _write_sheet(workbook, title: str, frame: pd.DataFrame) -> None:
    """Write a DataFrame as a structured Excel table named tbl<title>."""
    sheet = workbook.create_sheet(title)
    sheet.append(list(frame.columns))
    for row_number, row in enumerate(frame.itertuples(index=False, name=None), start=2):
        for column_number, value in enumerate(row, start=1):
            cell = sheet.cell(row_number, column_number, _excel_value(value))
            if cell.data_type == "f":
                # Input text like "=1+1" must stay text and never run as a formula.
                cell.data_type = "s"
            number_format = NUMBER_FORMATS.get(frame.columns[column_number - 1])
            if number_format:
                cell.number_format = number_format

    last_column = get_column_letter(len(frame.columns))
    # An Excel table needs at least one row below its header.
    table = Table(displayName=f"tbl{title}", ref=f"A1:{last_column}{max(2, len(frame) + 1)}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    sheet.add_table(table)
    sheet.freeze_panes = "A2"
    for number, column in enumerate(frame.columns, start=1):
        sample = frame[column].head(200).dropna().astype(str).str.len()
        longest = max([len(str(column)) + 4, *sample.tolist()])
        sheet.column_dimensions[get_column_letter(number)].width = min(longest + 2, 60)


def write_excel(path: Path, sheets: dict[str, pd.DataFrame]) -> None:
    """Create a workbook with one structured table per sheet."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, frame in sheets.items():
        _write_sheet(workbook, title, frame)
    with _safe_replace(path) as temporary:
        workbook.save(temporary)


def export_quality_report(path, inspections, defects, files, run_info: dict) -> None:
    """Write the KPI report using accepted rows only."""
    summary = calculate_summary(inspections, defects).iloc[0]
    kpis = pd.DataFrame(
        [(label, summary[column], formula) for column, label, formula in KPI_DEFINITIONS],
        columns=["indicador", "valor", "definicion"],
    )
    inspections, defects = add_week(inspections), add_week(defects)
    write_excel(path, {
        "Resumen": kpis,
        "PorLinea": calculate_by(inspections, defects, ["line_code"]),
        "PorSemana": calculate_by(inspections, defects, ["week_start", "iso_week"]),
        "LineaSemana": calculate_by(
            inspections, defects, ["line_code", "week_start", "iso_week"]
        ),
        "PorDefecto": calculate_defects_by_type(defects),
        "Inspecciones": inspections,
        "Defectos": defects,
        "Archivos": files,
        "Ejecucion": pd.DataFrame(run_info.items(), columns=["dato", "valor"]),
    })


def _rejected_rows(raw, checked, issues, sheet, columns) -> pd.DataFrame:
    """Return the original values of quarantined rows and why they were rejected."""
    errors = issues[(issues["sheet"] == sheet) & (issues["severity"] == "error")]
    reasons = errors.groupby(["file_name", "row_number"], as_index=False).agg(
        reasons=("rule_code", lambda codes: ", ".join(dict.fromkeys(codes))),
        details=("detail", lambda details: "; ".join(dict.fromkeys(details))),
    )
    rejected = raw.loc[checked["status"] == QUARANTINED, ["file_name", "row_number", *columns]]
    rejected = rejected.astype({"row_number": "int64"})
    reasons = reasons.astype({"row_number": "int64"})
    return rejected.merge(
        reasons, on=["file_name", "row_number"], how="left", validate="one_to_one"
    )


def export_rejected_records(
    path, raw_inspections, raw_defects, inspections, defects, issues, files
) -> None:
    """Write the original rejected rows, so someone can find and fix them in Excel."""
    write_excel(path, {
        "Inspecciones": _rejected_rows(
            raw_inspections, inspections, issues, "Inspecciones", INSPECTION_COLUMNS
        ),
        "Defectos": _rejected_rows(raw_defects, defects, issues, "Defectos", DEFECT_COLUMNS),
        "Incidencias": issues,
        "Archivos": files,
    })


def build_star_tables(inspections, defects, catalogs: Catalogs) -> dict[str, pd.DataFrame]:
    """Create the same tables as the SQL "bi" views, for runs without a database."""
    parents = inspections[["inspection_code", "inspection_date", "line_code", "part_number"]]
    fact_defects = defects[["inspection_code", "defect_code", "defect_qty"]].merge(
        parents, on="inspection_code", validate="many_to_one"
    )
    if inspections.empty:
        dates = pd.Series(dtype="datetime64[us]")
    else:
        years = inspections["inspection_date"].dt.year
        dates = pd.Series(pd.date_range(f"{years.min()}-01-01", f"{years.max()}-12-31"))
    dim_date = add_week(pd.DataFrame({"inspection_date": dates}))
    return {
        "dim_date": dim_date.rename(columns={"inspection_date": "date"}),
        "dim_line": catalogs.lines,
        "dim_product": catalogs.products,
        "dim_defect_type": catalogs.defect_types,
        "fact_inspections": inspections[[
            "inspection_code", "inspection_date", "shift", "line_code", "part_number",
            "lot_number", "qty_inspected", "qty_rejected",
        ]],
        "fact_defects": fact_defects[[
            "inspection_code", "inspection_date", "line_code", "part_number",
            "defect_code", "defect_qty",
        ]],
    }


def export_star_csv(folder: Path, tables: dict[str, pd.DataFrame]) -> None:
    """Write one CSV per Power BI table. Dates use ISO format (yyyy-mm-dd)."""
    for name, table in tables.items():
        with _safe_replace(folder / f"{name}.csv") as temporary:
            # utf-8-sig helps Excel recognize accented characters.
            table.to_csv(temporary, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d")
