"""Compare the indicators with results calculated by hand."""

import pandas as pd
import pytest

from quality_reporting.analytics import (
    add_week, calculate_by, calculate_defects_by_type, calculate_summary,
)


@pytest.fixture
def facts():
    inspections = pd.DataFrame({
        "inspection_code": ["A", "B"],
        "line_code": ["L1", "L2"],
        "qty_inspected": [100, 900],
        "qty_rejected": [1, 90],
    })
    # Inspection B has two defect types. Joining before adding would count 900 twice.
    defects = pd.DataFrame({
        "line_code": ["L1", "L2", "L2"],
        "defect_code": ["SCR", "DIM", "SCR"],
        "defect_qty": [1, 80, 15],
    })
    return inspections, defects


def test_summary_uses_weighted_rates(facts):
    row = calculate_summary(*facts).iloc[0]
    assert row["total_inspections"] == 2
    assert row["inspected_units"] == 1000
    assert row["approved_units"] == 909
    assert row["rejected_units"] == 91
    assert row["total_defects"] == 96  # defects can be more than rejected units
    assert row["rejection_pct"] == pytest.approx(9.1)  # a simple average gives 5.5
    assert row["approval_pct"] == pytest.approx(90.9)
    assert row["ppm"] == pytest.approx(91_000)


def test_grouping_does_not_inflate_inspected_units(facts):
    result = calculate_by(*facts, ["line_code"]).set_index("line_code")
    assert result["inspected_units"].to_dict() == {"L1": 100, "L2": 900}
    assert result["total_defects"].to_dict() == {"L1": 1, "L2": 95}
    assert result.loc["L2", "ppm"] == pytest.approx(100_000)


def test_rates_are_empty_without_inspected_units(facts):
    inspections, defects = facts
    row = calculate_summary(inspections.iloc[:0], defects.iloc[:0]).iloc[0]
    assert row["inspected_units"] == 0
    assert pd.isna(row["rejection_pct"])
    assert pd.isna(row["ppm"])


def test_group_without_defects_has_zero_defects(facts):
    inspections, defects = facts
    result = calculate_by(inspections, defects[defects["line_code"] == "L2"], ["line_code"])
    assert result["total_defects"].tolist() == [0, 95]


def test_defects_are_sorted_by_quantity(facts):
    result = calculate_defects_by_type(facts[1])
    assert result.values.tolist() == [["DIM", 80], ["SCR", 16]]


def test_week_uses_the_iso_year():
    dates = pd.DataFrame({"inspection_date": pd.to_datetime(["2027-01-01", "2026-09-07"])})
    result = add_week(dates)
    assert result["iso_week"].tolist() == ["2026-W53", "2026-W37"]
    assert result["week_start"].tolist() == [
        pd.Timestamp("2026-12-28"), pd.Timestamp("2026-09-07"),
    ]
