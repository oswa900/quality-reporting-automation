"""Run the complete process: read, clean, validate, load, and report.

Usage (from the project root):
    python -m quality_reporting.pipeline           # with PostgreSQL
    python -m quality_reporting.pipeline --no-db   # without PostgreSQL

Exit codes, used by automation tools:
    0 = completed with no problems
    1 = technical error or at least one failed file
    2 = completed, but some rows are in quarantine
"""

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pandas as pd
import psycopg

from quality_reporting import database, reporting
from quality_reporting.cleaning import clean_frame
from quality_reporting.config import (
    PROCESSED_DIR, RAW_DIR, REFERENCE_DIR, REJECTED_DIR, ConfigError, DatabaseConfig,
    load_database_config,
)
from quality_reporting.ingestion import (
    FileReadError, RawWorkbook, load_catalogs, parse_file_name, read_folder,
)
from quality_reporting.validation import (
    QUARANTINED, VALID, ValidationResult, validate_batch,
)

logger = logging.getLogger(__name__)

NOT_LOADED = "not_loaded"  # valid row in a run without PostgreSQL
FINAL_STATUSES = [*database.DATABASE_STATUSES, NOT_LOADED]
SUMMARY_FILE = "run_summary.json"


class PipelineError(Exception):
    """The run cannot continue or its results are not reliable."""


def find_missing_files(file_names, line_codes) -> list[str]:
    """Return expected files that did not arrive, for each week with any file.

    If no file arrived for a week, this function cannot know that it was expected.
    """
    weeks = set()
    for name in file_names:
        try:
            weeks.add(parse_file_name(name)[1])
        except FileReadError:
            continue  # invalid names are already reported as failed files
    expected = {
        f"{line}_{week.isocalendar().year}-W{week.isocalendar().week:02d}.xlsx"
        for week in weeks for line in line_codes
    }
    return sorted(expected - set(file_names))


def load_batch(conn, run_id: UUID, workbooks: list[RawWorkbook], result: ValidationResult):
    """Load each file in its own transaction and join the final results."""
    inspections, defects, issues, errors = [], [], [], {}
    for book in workbooks:
        parts = [
            frame[frame["file_name"] == book.file_name]
            for frame in (result.inspections, result.defects, result.issues)
        ]
        *parts, error = database.load_file(conn, run_id, book.file_name, book.sha256, *parts)
        for target, part in zip((inspections, defects, issues), parts):
            target.append(part)
        if error:
            errors[book.file_name] = error
            logger.error("%s was rolled back: %s", book.file_name, error)
    # sort_index puts the rows back in their original order, like the raw data.
    final = ValidationResult(
        pd.concat(inspections).sort_index(),
        pd.concat(defects).sort_index(),
        pd.concat(issues, ignore_index=True),
    )
    return final, errors


def build_file_summary(workbooks, result, read_errors, load_errors) -> pd.DataFrame:
    """Count the final statuses per file and check that every row is included."""
    records = []
    for book in workbooks:
        record = {"file_name": book.file_name, "status": "success",
                  "error": load_errors.get(book.file_name)}
        for label, raw, frame in (
            ("inspections", book.inspections, result.inspections),
            ("defects", book.defects, result.defects),
        ):
            statuses = frame.loc[frame["file_name"] == book.file_name, "status"]
            counts = {name: int((statuses == name).sum()) for name in FINAL_STATUSES}
            if sum(counts.values()) != len(raw):
                raise PipelineError(
                    f"{book.file_name}: {label} do not reconcile "
                    f"(read {len(raw)}, with a result {sum(counts.values())})"
                )
            record[f"{label}_read"] = len(raw)
            record.update({f"{label}_{name}": count for name, count in counts.items()})
            if counts[QUARANTINED]:
                record["status"] = "quarantine"
        if record["error"]:
            record["status"] = "failed"
        records.append(record)
    # Files that could not be read have empty counts, not zeros.
    records += [
        {"file_name": name, "status": "failed", "error": error}
        for name, error in read_errors.items()
    ]
    summary = pd.DataFrame(records)
    count_columns = summary.columns.drop(["file_name", "status", "error"])
    summary[count_columns] = summary[count_columns].astype("Int64")
    return summary.sort_values("file_name", ignore_index=True)


def get_exit_code(files: pd.DataFrame) -> int:
    """Return 1 for failures, 2 for quarantine, or 0. Failures come first."""
    if (files["status"] == "failed").any():
        return 1
    return 2 if (files["status"] == "quarantine").any() else 0


def _facts_from_batch(result: ValidationResult, catalogs) -> dict[str, pd.DataFrame]:
    """Build the report tables from the valid rows of this run."""
    inspections = result.inspections[result.inspections["status"] == NOT_LOADED]
    defects = result.defects[result.defects["status"] == NOT_LOADED]
    return reporting.build_star_tables(inspections, defects, catalogs)


def _facts_from_database(conn) -> dict[str, pd.DataFrame]:
    """Read the report tables from PostgreSQL. They include previous runs."""
    tables = {view: database.fetch_view(conn, view) for view in database.STAR_VIEWS}
    for name in ("fact_inspections", "fact_defects"):
        tables[name]["inspection_date"] = pd.to_datetime(tables[name]["inspection_date"])
    for name, column in (
        ("fact_inspections", "qty_inspected"), ("fact_inspections", "qty_rejected"),
        ("fact_defects", "defect_qty"),
    ):
        tables[name][column] = tables[name][column].astype("Int64")
    return tables


def run(
    raw_dir: Path = RAW_DIR,
    reference_dir: Path = REFERENCE_DIR,
    processed_dir: Path = PROCESSED_DIR,
    rejected_dir: Path = REJECTED_DIR,
    db_config: DatabaseConfig | None = None,
) -> dict:
    """Run the process and return its summary. Without db_config, skip PostgreSQL."""
    run_id, started_at = uuid4(), datetime.now(timezone.utc)

    # 1. Read. One bad file does not stop the others.
    catalogs = load_catalogs(reference_dir)
    workbooks, read_errors = read_folder(raw_dir)
    for name, error in read_errors.items():
        logger.error("%s could not be read: %s", name, error)
    if not workbooks and not read_errors:
        raise PipelineError(f"No Excel files found in {raw_dir}")
    file_names = [book.file_name for book in workbooks] + list(read_errors)
    missing = find_missing_files(file_names, catalogs.lines["line_code"])
    for name in missing:
        logger.warning("Expected file not found: %s", name)

    conn = None
    try:
        if db_config:
            conn = database.connect(db_config)
            database.apply_schema(conn)
            database.sync_catalogs(conn, catalogs)
            for name, error in read_errors.items():
                database.record_unreadable_file(conn, run_id, name, error)
        if not workbooks:
            raise PipelineError("None of the Excel files could be read")

        # 2. Clean and validate all files together. Raw values are kept for the report.
        raw_inspections = pd.concat([b.inspections for b in workbooks], ignore_index=True)
        raw_defects = pd.concat([b.defects for b in workbooks], ignore_index=True)
        result = validate_batch(
            clean_frame(raw_inspections), clean_frame(raw_defects), catalogs
        )

        # 3. Load the valid rows, or mark them as not loaded.
        load_errors: dict[str, str] = {}
        if conn:
            result, load_errors = load_batch(conn, run_id, workbooks, result)
            tables = _facts_from_database(conn)
        else:
            for frame in (result.inspections, result.defects):
                frame.loc[frame["status"] == VALID, "status"] = NOT_LOADED
            tables = _facts_from_batch(result, catalogs)
    finally:
        if conn:
            conn.close()

    # 4. Check that every row has a result, and then write the reports.
    files = build_file_summary(workbooks, result, read_errors, load_errors)
    source = "PostgreSQL (all saved data)" if db_config else "This run only (no database)"
    run_info = {
        "run_id": str(run_id),
        "started_at": started_at.isoformat(timespec="seconds"),
        "data_source": source,
        "note": "Synthetic data from a fictional plant",
    }
    reporting.export_quality_report(
        processed_dir / "quality_report.xlsx",
        tables["fact_inspections"], tables["fact_defects"], files, run_info,
    )
    reporting.export_rejected_records(
        rejected_dir / "rejected_records.xlsx", raw_inspections, raw_defects,
        result.inspections, result.defects, result.issues, files,
    )
    reporting.export_star_csv(processed_dir / "powerbi", tables)

    # 5. Write the summary last: automation tools read it to decide whom to notify.
    exit_code = get_exit_code(files)
    summary = {
        **run_info,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": {0: "success", 1: "failed", 2: "quarantine"}[exit_code],
        "exit_code": exit_code,
        "files_found": len(files),
        "files_failed": files.loc[files["status"] == "failed", "file_name"].tolist(),
        "files_missing": missing,
        "inspections": _total_counts(files, "inspections"),
        "defects": _total_counts(files, "defects"),
    }
    reporting.write_text(processed_dir / SUMMARY_FILE, json.dumps(summary, indent=2))
    return summary


def _total_counts(files: pd.DataFrame, label: str) -> dict[str, int]:
    return {name: int(files[f"{label}_{name}"].sum()) for name in ["read", *FINAL_STATUSES]}


def _write_failure_summary(processed_dir: Path, message: str) -> None:
    """Replace the last summary, so an old "success" is not mistaken for this run."""
    summary = {
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "failed", "exit_code": 1, "error": message,
    }
    try:
        reporting.write_text(processed_dir / SUMMARY_FILE, json.dumps(summary, indent=2))
    except OSError as error:
        logger.error("The failure summary could not be saved: %s", error)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consolidate weekly quality inspections.")
    parser.add_argument("--no-db", action="store_true", help="run without PostgreSQL")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--reference-dir", type=Path, default=REFERENCE_DIR)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--rejected-dir", type=Path, default=REJECTED_DIR)
    args = parser.parse_args(arguments)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    try:
        db_config = None if args.no_db else load_database_config()
        summary = run(args.raw_dir, args.reference_dir, args.processed_dir,
                      args.rejected_dir, db_config)
    except (ConfigError, FileReadError, PipelineError, psycopg.Error, OSError) as error:
        logger.error("The run failed: %s", error)
        _write_failure_summary(args.processed_dir, str(error))
        return 1
    except Exception as error:
        # Last safety net: save the full error and still report the failure.
        logger.exception("Unexpected error")
        _write_failure_summary(args.processed_dir, f"{type(error).__name__}: {error}")
        return 1

    for label in ("inspections", "defects"):
        counts = {name: count for name, count in summary[label].items() if count}
        logger.info("%s: %s", label.capitalize(), counts)
    logger.info("Status: %s (exit code %s)", summary["status"], summary["exit_code"])
    return summary["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
