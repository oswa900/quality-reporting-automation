"""End-to-end tests. They use temporary folders and do not need PostgreSQL."""

import json
import shutil

import pandas as pd
import pytest
from openpyxl import load_workbook

from quality_reporting import pipeline, reporting
from quality_reporting.config import RAW_DIR, REFERENCE_DIR
from scripts.generate_synthetic_data import generate

WEEK_37 = [f"L{number}_2026-W37.xlsx" for number in range(1, 6)]


@pytest.fixture
def folders(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    for name in WEEK_37:
        shutil.copy(RAW_DIR / name, raw / name)
    return tmp_path


def run_main(folders, *options):
    exit_code = pipeline.main([
        "--no-db", "--raw-dir", str(folders / "raw"),
        "--processed-dir", str(folders / "processed"),
        "--rejected-dir", str(folders / "rejected"), *options,
    ])
    summary_path = folders / "processed" / "run_summary.json"
    return exit_code, json.loads(summary_path.read_text(encoding="utf-8"))


def test_quarantine_returns_2_and_all_rows_reconcile(folders):
    exit_code, summary = run_main(folders)

    assert exit_code == summary["exit_code"] == 2
    assert summary["files_missing"] == []
    for label in ("inspections", "defects"):
        counts = dict(summary[label])
        assert counts.pop("read") == sum(counts.values())

    facts = pd.read_csv(folders / "processed" / "powerbi" / "fact_inspections.csv")
    report = pd.read_excel(folders / "processed" / "quality_report.xlsx", "Resumen")
    kpis = report.set_index("indicador")["valor"]
    assert len(facts) == summary["inspections"]["not_loaded"] == kpis["Total de inspecciones"]
    assert kpis["PPM interno"] == pytest.approx(
        facts["qty_rejected"].sum() / facts["qty_inspected"].sum() * 1_000_000
    )


def test_rejected_report_shows_original_values_and_reasons(folders):
    _, summary = run_main(folders)
    sheets = pd.read_excel(folders / "rejected" / "rejected_records.xlsx", sheet_name=None)
    inspections = sheets["Inspecciones"]
    assert len(inspections) == summary["inspections"]["quarantined"]
    assert len(sheets["Defectos"]) == summary["defects"]["quarantined"]
    assert inspections["reasons"].notna().all()
    assert "N/D" in inspections["qty_inspected"].tolist()  # the original bad value


def test_clean_files_return_0(tmp_path):
    generate(tmp_path / "raw", tmp_path / "errors.csv", rows_per_file=20, errors_per_file=0)
    exit_code, summary = run_main(tmp_path)
    assert exit_code == 0
    assert summary["status"] == "success"


def test_failed_file_returns_1_but_the_others_are_reported(folders):
    (folders / "raw" / WEEK_37[0]).write_text("damaged")
    exit_code, summary = run_main(folders)

    assert exit_code == 1  # failures take priority over quarantine
    assert summary["files_failed"] == [WEEK_37[0]]
    assert summary["files_missing"] == []  # it arrived, but it was damaged
    files = pd.read_excel(folders / "processed" / "quality_report.xlsx", "Archivos")
    damaged = files.set_index("file_name").loc[WEEK_37[0]]
    assert pd.isna(damaged["inspections_read"])  # unknown, not zero
    assert files["inspections_read"].sum() > 0


def test_missing_file_is_reported(folders):
    (folders / "raw" / WEEK_37[4]).unlink()
    assert run_main(folders)[1]["files_missing"] == [WEEK_37[4]]


def test_fatal_error_replaces_the_old_summary(folders):
    run_main(folders)
    for path in (folders / "raw").iterdir():
        path.unlink()
    exit_code, summary = run_main(folders)
    assert exit_code == 1
    assert summary["status"] == "failed"
    assert "No Excel files" in summary["error"]


def test_new_catalog_code_accepts_rows_from_the_same_files(folders):
    """L1 in W39 has an unknown product, added on purpose by the generator."""
    expected = pd.read_csv(REFERENCE_DIR / "injected_errors.csv")
    unknown = expected[expected["rule_code"] == "UNKNOWN_PRODUCT"].iloc[0]
    shutil.copy(RAW_DIR / unknown["file_name"], folders / "raw")
    reference = folders / "reference"
    shutil.copytree(REFERENCE_DIR, reference)
    options = ("--reference-dir", str(reference))

    before = run_main(folders, *options)[1]["inspections"]
    with open(reference / "products.csv", "a", encoding="utf-8") as file:
        file.write("QP-9999,New product\n")
    after = run_main(folders, *options)[1]["inspections"]

    added = after["not_loaded"] - before["not_loaded"]
    assert added >= 1
    assert before["quarantined"] - after["quarantined"] == added


def test_input_text_never_becomes_an_excel_formula(tmp_path):
    path = tmp_path / "report.xlsx"
    reporting.write_excel(path, {"Datos": pd.DataFrame({"text": ["=1+1", "normal"]})})
    cell = load_workbook(path)["Datos"]["A2"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")


def test_empty_table_creates_a_valid_workbook(tmp_path):
    path = tmp_path / "report.xlsx"
    reporting.write_excel(path, {"Vacia": pd.DataFrame(columns=["a", "b"])})
    assert load_workbook(path)["Vacia"].tables["tblVacia"].ref == "A1:B2"


def test_failed_write_keeps_the_previous_file(tmp_path):
    path = tmp_path / "summary.json"
    path.write_text("previous")
    with pytest.raises(RuntimeError):
        with reporting._safe_replace(path) as temporary:
            temporary.write_text("incomplete")
            raise RuntimeError
    assert path.read_text() == "previous"
    assert list(tmp_path.iterdir()) == [path]
