"""Calculate quality indicators with pandas.

These functions need accepted rows only. Rates always use total quantities
(sum / sum). Averaging the percentage of each row would give a lot of 100 units
the same weight as a lot of 900.
"""

import pandas as pd


def add_rates(totals: pd.DataFrame) -> pd.DataFrame:
    """Add approved units, percentages, and PPM to a table with total quantities."""
    result = totals.copy()
    result["approved_units"] = result["inspected_units"] - result["rejected_units"]
    # With zero inspected units, a rate is unknown (empty), not 0%.
    inspected = result["inspected_units"].astype("Float64")
    inspected = inspected.mask(inspected == 0)
    result["rejection_pct"] = result["rejected_units"] / inspected * 100
    result["approval_pct"] = result["approved_units"] / inspected * 100
    result["ppm"] = result["rejected_units"] / inspected * 1_000_000
    return result


def add_week(df: pd.DataFrame) -> pd.DataFrame:
    """Add the Monday of the week and its ISO label, such as 2026-W53."""
    result = df.copy()
    dates = result["inspection_date"]
    result["week_start"] = dates - pd.to_timedelta(dates.dt.day_of_week, unit="D")
    iso = dates.dt.isocalendar()  # the ISO year can differ from the calendar year
    result["iso_week"] = (
        iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
    )
    return result


def calculate_summary(inspections: pd.DataFrame, defects: pd.DataFrame) -> pd.DataFrame:
    """Return one row with the overall indicators."""
    totals = pd.DataFrame({
        "total_inspections": [len(inspections)],
        "inspected_units": [inspections["qty_inspected"].sum()],
        "rejected_units": [inspections["qty_rejected"].sum()],
        "total_defects": [defects["defect_qty"].sum()],
    })
    return add_rates(totals)


def calculate_by(
    inspections: pd.DataFrame, defects: pd.DataFrame, columns: list[str]
) -> pd.DataFrame:
    """Calculate the indicators for each group, such as each line or week.

    Each table is added up before joining them. Joining first would repeat
    qty_inspected once per defect type and inflate the total.
    """
    inspection_totals = inspections.groupby(columns, as_index=False).agg(
        total_inspections=("inspection_code", "count"),
        inspected_units=("qty_inspected", "sum"),
        rejected_units=("qty_rejected", "sum"),
    )
    defect_totals = defects.groupby(columns, as_index=False).agg(
        total_defects=("defect_qty", "sum")
    )
    result = inspection_totals.merge(
        defect_totals, on=columns, how="left", validate="one_to_one"
    )
    result["total_defects"] = result["total_defects"].fillna(0).astype("int64")
    return add_rates(result)


def calculate_defects_by_type(defects: pd.DataFrame) -> pd.DataFrame:
    """Return the defects of each type, from most to least frequent."""
    return (
        defects.groupby("defect_code", as_index=False)
        .agg(total_defects=("defect_qty", "sum"))
        .sort_values(["total_defects", "defect_code"], ascending=[False, True])
        .reset_index(drop=True)
    )
