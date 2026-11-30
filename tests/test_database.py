"""PostgreSQL tests. They are skipped if the test database is not configured.

These tests delete data, so they stop unless the database name ends in "_test"
and is different from the main database.
"""

import os
from uuid import uuid4

import psycopg
import pytest
from conftest import DEFAULT_FILE, defect, inspection, make_defects, make_inspections

from quality_reporting import database
from quality_reporting.analytics import calculate_by, calculate_summary
from quality_reporting.config import ConfigError, load_database_config
from quality_reporting.validation import validate_batch


@pytest.fixture
def conn(catalogs):
    try:
        config = load_database_config(test=True)
    except ConfigError as error:
        pytest.skip(f"PostgreSQL tests are not configured: {error}")
    if not config.name.endswith("_test") or config.name == os.getenv("DB_NAME"):
        pytest.fail("Unsafe test database: use a separate name that ends in _test")

    # If it is configured but the connection fails, the test fails (it is not skipped).
    with database.connect(config) as connection:
        database.apply_schema(connection)
        connection.execute(
            """TRUNCATE quality.data_quality_issues, quality.inspection_defects,
                   quality.inspections, quality.file_loads, quality.production_lines,
                   quality.products, quality.defect_types"""
        )
        database.sync_catalogs(connection, catalogs)
        yield connection


def load(conn, catalogs, inspections, defects):
    result = validate_batch(make_inspections(*inspections), make_defects(*defects), catalogs)
    return database.load_file(conn, uuid4(), DEFAULT_FILE, "hash", result.inspections,
                              result.defects, result.issues)


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM quality.{table}").fetchone()[0]


def test_loading_twice_does_not_duplicate_data(conn, catalogs):
    rows = [inspection()], [defect(), defect(defect_code="SCR", qty=1)]
    first = load(conn, catalogs, *rows)
    before = database.fetch_view(conn, "kpi_summary")
    second = load(conn, catalogs, *rows)

    assert first[0]["status"].tolist() == ["inserted"]
    assert second[0]["status"].tolist() == ["already_loaded"]
    assert second[1]["status"].tolist() == ["already_loaded", "already_loaded"]
    assert database.fetch_view(conn, "kpi_summary").equals(before)
    assert count(conn, "file_loads") == 2  # the history keeps both loads


@pytest.mark.parametrize("new_row, new_defect", [
    (inspection(lot_number="CHANGED"), defect()),
    (inspection(), defect(defect_code="SCR")),  # only the defects are different
])
def test_saved_inspection_is_never_overwritten(conn, catalogs, new_row, new_defect):
    load(conn, catalogs, [inspection()], [defect()])
    inspections, defects, issues, error = load(conn, catalogs, [new_row], [new_defect])

    assert error is None
    assert inspections["status"].tolist() == ["quarantined"]
    assert defects["status"].tolist() == ["quarantined"]
    assert set(issues["rule_code"]) == {"DATABASE_CONFLICT"}
    assert database.fetch_view(conn, "fact_inspections")["lot_number"].tolist() == ["LOT-1"]
    assert database.fetch_view(conn, "fact_defects")["defect_code"].tolist() == ["DIM"]


def test_error_rolls_back_the_whole_file(conn, catalogs):
    """Removing a defect type makes the load fail after inserting inspections."""
    conn.execute("DELETE FROM quality.defect_types WHERE defect_code = 'SCR'")
    inspections, defects, _, error = load(
        conn, catalogs, [inspection("A"), inspection("B")],
        [defect("A"), defect("B", defect_code="SCR")],
    )

    assert "SCR" in error
    assert set(inspections["status"]) == set(defects["status"]) == {"failed"}
    assert count(conn, "inspections") == count(conn, "inspection_defects") == 0
    status = database.fetch_view(conn, "latest_file_status").iloc[0]
    assert status["status"] == "failed"
    assert status["inspections_failed"] == 2


def test_same_file_works_after_adding_a_missing_product(conn, catalogs):
    rows = [inspection("A"), inspection("B", part_number="QP-NEW")], [defect("A"), defect("B")]
    first = load(conn, catalogs, *rows)
    assert first[0]["status"].tolist() == ["inserted", "quarantined"]

    products = catalogs.products.copy()
    products.loc[len(products)] = ["QP-NEW", "New product"]
    updated = type(catalogs)(catalogs.lines, products, catalogs.defect_types)
    database.sync_catalogs(conn, updated)
    second = load(conn, updated, *rows)

    assert second[0]["status"].tolist() == ["already_loaded", "inserted"]


def test_database_rejects_invalid_quantities_and_counts(conn, catalogs):
    load(conn, catalogs, [inspection()], [defect()])
    for statement in (
        "UPDATE quality.inspections SET qty_rejected = qty_inspected + 1",
        "UPDATE quality.file_loads SET inspections_read = inspections_read + 1",
    ):
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(statement)


def test_unreadable_file_has_unknown_counts(conn):
    database.record_unreadable_file(conn, uuid4(), "bad.xlsx", "damaged")
    row = conn.execute("SELECT status, inspections_read FROM quality.file_loads").fetchone()
    assert row == ("failed", None)


def test_pandas_and_sql_give_the_same_kpis(conn, catalogs):
    load(conn, catalogs,
         [inspection("A"),
          inspection("B", qty_inspected=900, qty_approved=810, qty_rejected=90),
          inspection("C", qty_approved=100, qty_rejected=0)],
         [defect("A"), defect("B", qty=80), defect("B", defect_code="SCR", qty=15)])
    inspections = database.fetch_view(conn, "fact_inspections")
    defects = database.fetch_view(conn, "fact_defects")

    summary = calculate_summary(inspections, defects)
    sql_summary = database.fetch_view(conn, "kpi_summary")
    by_line = calculate_by(inspections, defects, ["line_code"])
    sql_by_line = database.fetch_view(conn, "kpi_by_line")

    assert by_line["line_code"].tolist() == sql_by_line["line_code"].tolist() == ["L1"]
    for pandas_result, sql_result in ((summary, sql_summary), (by_line, sql_by_line)):
        for column in sql_result.columns.drop("line_code", errors="ignore"):
            assert pandas_result[column].astype(float).tolist() == pytest.approx(
                sql_result[column].astype(float).tolist(), abs=1e-6
            ), column


def test_date_view_covers_the_full_year_with_iso_weeks(conn, catalogs):
    load(conn, catalogs, [inspection()], [defect()])
    dates = database.fetch_view(conn, "dim_date")
    assert len(dates) == dates["date"].nunique() == 365
    assert dates.set_index(dates["date"].astype(str)).loc["2026-12-31", "iso_week"] == "2026-W53"


def test_unknown_view_is_rejected(conn):
    with pytest.raises(ValueError):
        database.fetch_view(conn, "dim_line; DROP TABLE quality.inspections")
