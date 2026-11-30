"""Generate fictional weekly quality workbooks with known, documented errors.

Run from the project root:  python scripts/generate_synthetic_data.py

This script does not import the pipeline, and the pipeline never reads the error
list written here. Tests use that list to compare injected and detected errors.
"""

import argparse
import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parent.parent
REFERENCE_DIR = ROOT / "data" / "reference"
YEAR, WEEKS = 2026, range(37, 49)

INSPECTION_COLUMNS = [
    "inspection_code", "inspection_date", "shift", "line_code", "part_number",
    "lot_number", "qty_inspected", "qty_approved", "qty_rejected",
]
DEFECT_COLUMNS = ["inspection_code", "defect_code", "defect_qty"]

BASE_REJECTION_RATE = {"L1": 0.008, "L2": 0.011, "L3": 0.012, "L4": 0.015, "L5": 0.009}
# Planted process change: L3 gets worse for three weeks, mainly due to DIM defects.
PROCESS_SHIFT = {"line": "L3", "weeks": range(43, 46), "multiplier": 3, "defect": "DIM"}

ERROR_RULES = [
    # Errors in the inspection row
    "MISSING_VALUE", "INVALID_FORMAT", "NEGATIVE_QUANTITY", "NON_POSITIVE_INSPECTED",
    "QUANTITY_MISMATCH", "UNKNOWN_PRODUCT", "UNKNOWN_LINE", "INVALID_SHIFT",
    "WEEK_MISMATCH", "LINE_MISMATCH", "DUPLICATE_INSPECTION", "CONFLICTING_INSPECTION",
    # Errors in the defect rows
    "UNKNOWN_DEFECT", "NON_POSITIVE_DEFECT", "DEFECT_EXCEEDS_REJECTED",
    "DEFECTS_LESS_THAN_REJECTED", "DUPLICATE_DEFECT", "CONFLICTING_DEFECT",
    "DEFECTS_WITHOUT_REJECTS", "ORPHAN_DEFECT",
]
# These errors modify an existing defect, so the inspection must have rejects.
NEEDS_REJECTS = {
    "UNKNOWN_DEFECT", "NON_POSITIVE_DEFECT", "DEFECT_EXCEEDS_REJECTED",
    "DEFECTS_LESS_THAN_REJECTED", "DUPLICATE_DEFECT", "CONFLICTING_DEFECT",
}


def read_codes(file_name: str, column: str) -> list[str]:
    """Read one code column from a reference catalog."""
    with open(REFERENCE_DIR / file_name, newline="", encoding="utf-8") as file:
        return [row[column] for row in csv.DictReader(file)]


def make_defects(rng, rejected, defect_codes, weights) -> dict[str, int]:
    """Count rejected units per defect type; each unit has one or two types."""
    counts: dict[str, int] = {}
    for _ in range(rejected):
        first = rng.choices(defect_codes, weights)[0]
        types = [first]
        if rng.random() < 0.15:
            types.append(rng.choice([code for code in defect_codes if code != first]))
        for code in types:
            counts[code] = counts.get(code, 0) + 1
    return counts


def make_file_rows(rng, line, week, rows_per_file, products, defect_codes):
    """Create valid inspection and defect rows for one line and week."""
    monday = date.fromisocalendar(YEAR, week, 1)
    shifted = line == PROCESS_SHIFT["line"] and week in PROCESS_SHIFT["weeks"]
    rate = BASE_REJECTION_RATE[line] * (PROCESS_SHIFT["multiplier"] if shifted else 1)
    weights = [
        12 if shifted and code == PROCESS_SHIFT["defect"] else 1 for code in defect_codes
    ]
    inspections, defects = [], []
    for number in range(1, rows_per_file + 1):
        code = f"INS-{line}-{YEAR}W{week:02d}-{number:05d}"
        inspected = rng.randrange(80, 401, 20)
        rejected = sum(rng.random() < rate for _ in range(inspected))
        # Spread the rows evenly from Monday to Saturday.
        day = monday + timedelta(days=(number - 1) * 6 // rows_per_file)
        inspections.append({
            "inspection_code": code,
            "inspection_date": datetime(day.year, day.month, day.day),
            "shift": (number - 1) % 3 + 1,
            "line_code": line,
            "part_number": rng.choice(products),
            "lot_number": f"LOT-{line}-{week:02d}{number:05d}",
            "qty_inspected": inspected,
            "qty_approved": inspected - rejected,
            "qty_rejected": rejected,
        })
        for defect, qty in make_defects(rng, rejected, defect_codes, weights).items():
            defects.append({"inspection_code": code, "defect_code": defect, "defect_qty": qty})
    return inspections, defects


def wrong_date(value: datetime) -> datetime:
    """Swap day and month (a typical en-US Excel error) or move the date a week."""
    if value.day <= 12 and value.day != value.month:
        return value.replace(month=value.day, day=value.month)
    return value + timedelta(days=7)


def inject_error(rule, row, inspections, defects) -> str:
    """Apply one error to one inspection and return the affected code."""
    code = row["inspection_code"]
    own = [defect for defect in defects if defect["inspection_code"] == code]

    if rule == "MISSING_VALUE":
        row["lot_number"] = None
    elif rule == "INVALID_FORMAT":
        row["qty_inspected"] = "N/D"
    elif rule == "NEGATIVE_QUANTITY":
        row["qty_approved"] = -row["qty_approved"]
    elif rule == "NON_POSITIVE_INSPECTED":
        row["qty_inspected"] = 0
    elif rule == "QUANTITY_MISMATCH":
        row["qty_approved"] += 1
    elif rule == "UNKNOWN_PRODUCT":
        row["part_number"] = "QP-9999"
    elif rule == "UNKNOWN_LINE":
        row["line_code"] = "L9"
    elif rule == "INVALID_SHIFT":
        row["shift"] = 7
    elif rule == "WEEK_MISMATCH":
        row["inspection_date"] = wrong_date(row["inspection_date"])
    elif rule == "LINE_MISMATCH":
        row["line_code"] = "L2" if row["line_code"] == "L1" else "L1"
    elif rule == "DUPLICATE_INSPECTION":
        inspections.append(dict(row))
    elif rule == "CONFLICTING_INSPECTION":
        inspections.append({**row, "lot_number": row["lot_number"] + "-B"})
    elif rule == "UNKNOWN_DEFECT":
        own[0]["defect_code"] = "ZZZ"
    elif rule == "NON_POSITIVE_DEFECT":
        own[0]["defect_qty"] = 0
    elif rule == "DEFECT_EXCEEDS_REJECTED":
        own[0]["defect_qty"] = row["qty_rejected"] + 1
    elif rule == "DEFECTS_LESS_THAN_REJECTED":
        for defect in own:
            defects.remove(defect)
    elif rule == "DUPLICATE_DEFECT":
        defects.append(dict(own[0]))
    elif rule == "CONFLICTING_DEFECT":
        defects.append({**own[0], "defect_qty": own[0]["defect_qty"] + 1})
    elif rule == "DEFECTS_WITHOUT_REJECTS":
        defects.append({"inspection_code": code, "defect_code": "SCR", "defect_qty": 1})
    elif rule == "ORPHAN_DEFECT":
        code = code.replace("INS-", "LOST-")
        defects.append({"inspection_code": code, "defect_code": "SCR", "defect_qty": 1})
    else:
        raise ValueError(f"Unknown error rule: {rule}")
    return code


def add_harmless_noise(rng, row) -> None:
    """Add messy formats that the pipeline must fix instead of rejecting."""
    roll = rng.random()
    if roll < 0.03:
        row["inspection_date"] = row["inspection_date"].strftime("%Y-%m-%d")
    elif roll < 0.06:
        row["inspection_date"] = row["inspection_date"].strftime("%d/%m/%Y")
    elif roll < 0.09:
        row["part_number"] = f"  {row['part_number'].lower()} "
    elif roll < 0.12:
        row["shift"] = f"Turno {row['shift']}"
    elif roll < 0.15:
        row["qty_approved"] = str(row["qty_approved"])


def write_sheet(sheet, table_name, columns, rows) -> None:
    """Write rows as a structured Excel table."""
    sheet.append(columns)
    for row in rows:
        sheet.append([row[column] for column in columns])
    for index, column in enumerate(columns, start=1):
        letter = sheet.cell(row=1, column=index).column_letter
        sheet.column_dimensions[letter].width = 26 if index == 1 else len(column) + 5
        if column == "inspection_date":
            for row_number in range(2, len(rows) + 2):
                sheet.cell(row=row_number, column=index).number_format = "yyyy-mm-dd"
    # An Excel table needs at least one row below its header.
    last_row = max(2, len(rows) + 1)
    table = Table(displayName=table_name, ref=f"A1:{letter}{last_row}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    sheet.add_table(table)
    sheet.freeze_panes = "A2"


def write_workbook(path: Path, inspections, defects) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Inspecciones"
    write_sheet(sheet, "tblInspecciones", INSPECTION_COLUMNS, inspections)
    write_sheet(workbook.create_sheet("Defectos"), "tblDefectos", DEFECT_COLUMNS, defects)
    workbook.save(path)


def generate(output_dir: Path, manifest_path: Path, seed: int = 2026,
             rows_per_file: int = 72, errors_per_file: int = 2,
             force: bool = False) -> int:
    """Generate 60 workbooks and return the number of documented errors."""
    if rows_per_file < 20 or not 0 <= errors_per_file <= 5:
        raise ValueError("Use at least 20 rows and between 0 and 5 errors per file")
    if not force and (any(output_dir.glob("*.xlsx")) or manifest_path.exists()):
        raise FileExistsError("Generated data already exists. Use --force to replace it.")
    output_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(seed)
    lines = read_codes("production_lines.csv", "line_code")
    products = read_codes("products.csv", "part_number")
    defect_codes = read_codes("defect_types.csv", "defect_code")
    manifest = []
    error_number = 0
    previous = {}  # one valid inspection per line, reused as a later duplicate

    for week in WEEKS:
        for line in lines:
            file_name = f"{line}_{YEAR}-W{week:02d}.xlsx"
            inspections, defects = make_file_rows(
                rng, line, week, rows_per_file, products, defect_codes
            )
            # The first inspection never receives an error, so it is safe to copy.
            first = dict(inspections[0])
            first_defects = [
                dict(defect) for defect in defects
                if defect["inspection_code"] == first["inspection_code"]
            ]
            available = inspections[1:]

            for _ in range(errors_per_file):
                rule = ERROR_RULES[error_number % len(ERROR_RULES)]
                error_number += 1
                candidates = available
                if rule in NEEDS_REJECTS:
                    candidates = [row for row in available if row["qty_rejected"] > 0]
                elif rule == "DEFECTS_WITHOUT_REJECTS":
                    candidates = [row for row in available if row["qty_rejected"] == 0]
                if not candidates:
                    raise RuntimeError(f"No suitable row for {rule} in {file_name}")
                row = rng.choice(candidates)
                available.remove(row)  # each inspection receives at most one error
                code = inject_error(rule, row, inspections, defects)
                manifest.append(
                    {"file_name": file_name, "inspection_code": code, "rule_code": rule}
                )

            # Simulate copying one of last week's rows into this week's workbook.
            if errors_per_file and line == "L2" and week % 4 == 0:
                old_row, old_defects = previous[line]
                inspections.append(dict(old_row))
                defects.extend(dict(defect) for defect in old_defects)
                manifest.append({
                    "file_name": file_name,
                    "inspection_code": old_row["inspection_code"],
                    "rule_code": "DUPLICATE_INSPECTION",
                })
            previous[line] = (first, first_defects)

            for row in inspections:
                add_harmless_noise(rng, row)
            write_workbook(output_dir / file_name, inspections, defects)

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ["file_name", "inspection_code", "rule_code"])
        writer.writeheader()
        writer.writerows(manifest)
    return len(manifest)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic quality workbooks.")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument(
        "--manifest", type=Path, default=REFERENCE_DIR / "injected_errors.csv"
    )
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--rows-per-file", type=int, default=72)
    parser.add_argument("--errors-per-file", type=int, default=2)
    parser.add_argument("--force", action="store_true", help="replace generated files")
    args = parser.parse_args()
    try:
        errors = generate(args.output, args.manifest, args.seed, args.rows_per_file,
                          args.errors_per_file, args.force)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Created 60 workbooks in {args.output} with {errors} documented errors.")


if __name__ == "__main__":
    main()
