"""Apply the quality rules and give every row exactly one status.

An inspection and its defects are accepted or quarantined together. Loading only
one part would change the indicators without anyone noticing.
"""

from dataclasses import dataclass

import pandas as pd

from quality_reporting.config import (
    DEFECT_COLUMNS, DEFECTS_SHEET, INSPECTION_COLUMNS, INSPECTIONS_SHEET,
)
from quality_reporting.ingestion import Catalogs

VALID = "valid"
DUPLICATE = "duplicate"
QUARANTINED = "quarantined"

VALID_SHIFTS = ["1", "2", "3"]
ISSUE_COLUMNS = [
    "file_name", "sheet", "row_number", "inspection_code", "rule_code", "severity", "detail",
]
# Defects belong to the inspection with the same code in the same file.
KEY = ["file_name", "inspection_code"]


@dataclass
class ValidationResult:
    inspections: pd.DataFrame
    defects: pd.DataFrame
    issues: pd.DataFrame


class IssueLog:
    """Collect one record for each rule that a row breaks."""

    def __init__(self) -> None:
        self._frames: list[pd.DataFrame] = []

    def add(self, rows, sheet, rule_code, detail, severity="error") -> None:
        if rows.empty:
            return
        issues = rows[["file_name", "row_number", "inspection_code"]].copy()
        issues["sheet"] = sheet
        issues["rule_code"] = rule_code
        issues["severity"] = severity
        issues["detail"] = detail
        self._frames.append(issues[ISSUE_COLUMNS])

    def to_frame(self) -> pd.DataFrame:
        if not self._frames:
            return pd.DataFrame(columns=ISSUE_COLUMNS)
        return pd.concat(self._frames, ignore_index=True)


def _apply_rules(df, rules, sheet, log) -> pd.Series:
    """Log every broken rule and return True for rows that break at least one."""
    bad = pd.Series(False, index=df.index)
    for rule_code, mask, detail in rules:
        # Comparing an empty value gives <NA>. Another rule already reports empty
        # values, so here <NA> means "this rule was not broken".
        mask = mask.fillna(False).astype(bool)
        log.add(df[mask], sheet, rule_code, detail)
        bad |= mask
    return bad


def _format_rules(df, columns) -> list[tuple]:
    """Create one missing-value rule and one invalid-format rule per column."""
    rules = []
    for column in columns:
        invalid = pd.Series(
            [column in text.split(", ") for text in df["format_errors"]],
            index=df.index, dtype=bool,
        )
        rules.append(("INVALID_FORMAT", invalid, f"{column} has an invalid format"))
        rules.append(("MISSING_VALUE", df[column].isna() & ~invalid, f"{column} is empty"))
    return rules


def _not_in_catalog(values: pd.Series, codes) -> pd.Series:
    return values.notna() & ~values.isin(codes)


def _check_inspections(df, catalogs, log) -> pd.Series:
    """Check the values inside each inspection row."""
    inspected, approved, rejected = df["qty_inspected"], df["qty_approved"], df["qty_rejected"]
    rules = _format_rules(df, INSPECTION_COLUMNS) + [
        ("NON_POSITIVE_INSPECTED", inspected <= 0, "qty_inspected must be greater than 0"),
        ("NEGATIVE_QUANTITY", (approved < 0) | (rejected < 0),
         "Approved and rejected quantities cannot be negative"),
        ("QUANTITY_MISMATCH", approved + rejected != inspected,
         "approved + rejected must equal inspected"),
        ("UNKNOWN_LINE", _not_in_catalog(df["line_code"], catalogs.lines["line_code"]),
         "line_code is not in the catalog"),
        ("UNKNOWN_PRODUCT",
         _not_in_catalog(df["part_number"], catalogs.products["part_number"]),
         "part_number is not in the catalog"),
        ("INVALID_SHIFT", _not_in_catalog(df["shift"], VALID_SHIFTS), "shift must be 1, 2, or 3"),
    ]
    return _apply_rules(df, rules, INSPECTIONS_SHEET, log)


def _check_defects(df, catalogs, log) -> pd.Series:
    """Check the values inside each defect row."""
    rules = _format_rules(df, DEFECT_COLUMNS) + [
        ("UNKNOWN_DEFECT",
         _not_in_catalog(df["defect_code"], catalogs.defect_types["defect_code"]),
         "defect_code is not in the catalog"),
        ("NON_POSITIVE_DEFECT", df["defect_qty"] <= 0, "defect_qty must be greater than 0"),
    ]
    return _apply_rules(df, rules, DEFECTS_SHEET, log)


def _matches_key(df: pd.DataFrame, other: pd.DataFrame) -> pd.Series:
    """Return True when a row's file and inspection code also exist in other."""
    other_keys = pd.MultiIndex.from_frame(other.dropna(subset=KEY)[KEY].astype(str))
    matches = pd.MultiIndex.from_frame(df[KEY].astype(str)).isin(other_keys)
    return pd.Series(matches, index=df.index) & df["inspection_code"].notna()


def _summarize_defects(defects: pd.DataFrame) -> pd.DataFrame:
    """Create one row per inspection: total, largest quantity, and a text signature.

    The signature (for example "BUR:1|DIM:3") lets us compare the defects of two
    inspections. Sorting first means that row order does not matter.
    """
    rows = defects.dropna(subset=["inspection_code"]).copy()
    rows["token"] = (
        rows["defect_code"].fillna("?").astype(str) + ":"
        + rows["defect_qty"].astype("string").fillna("?").astype(str)
    )
    return (
        rows.sort_values("token")
        .groupby(KEY, as_index=False)
        .agg(
            defect_total=("defect_qty", "sum"),
            defect_max=("defect_qty", "max"),
            defect_signature=("token", lambda tokens: "|".join(tokens)),
        )
    )


def _check_defect_totals(df, has_bad_defects, log) -> pd.Series:
    """Compare each inspection's rejected units with its defect rows."""
    rejected, total = df["qty_rejected"], df["defect_total"]
    comparable = ~has_bad_defects  # if a defect is invalid, its total is not reliable
    rules = [
        ("DEFECTS_WITHOUT_REJECTS", comparable & (rejected == 0) & (total > 0),
         "There are defects, but qty_rejected is 0"),
        ("DEFECT_EXCEEDS_REJECTED",
         comparable & (rejected > 0) & (df["defect_max"] > rejected),
         "One defect_qty is greater than qty_rejected"),
        ("DEFECTS_LESS_THAN_REJECTED", comparable & (rejected > 0) & (total < rejected),
         "Every rejected unit needs at least one defect"),
    ]
    return _apply_rules(df, rules, INSPECTIONS_SHEET, log)


def validate_batch(
    inspections: pd.DataFrame, defects: pd.DataFrame, catalogs: Catalogs
) -> ValidationResult:
    """Validate cleaned rows from all files together.

    Files are checked together because the same inspection can be in two files.
    """
    inspections = inspections.reset_index(drop=True).copy()
    defects = defects.reset_index(drop=True).copy()
    log = IssueLog()

    # 1. Check each row on its own.
    bad_inspection = _check_inspections(inspections, catalogs, log)
    bad_defect = _check_defects(defects, catalogs, log)

    # 2. Check the defect rows: no parent inspection, repeated, or contradictory.
    orphan = defects["inspection_code"].notna() & ~_matches_key(defects, inspections)
    log.add(defects[orphan], DEFECTS_SHEET, "ORPHAN_DEFECT",
            "The inspection does not exist in this file")

    pair = [*KEY, "defect_code"]
    complete = defects["inspection_code"].notna() & defects["defect_code"].notna()
    repeated_defect = complete & defects.duplicated([*pair, "defect_qty"])
    conflicting_defect = (
        complete & (defects.groupby(pair)["defect_qty"].transform("nunique") > 1)
    ).astype(bool)
    log.add(defects[repeated_defect], DEFECTS_SHEET, "DUPLICATE_DEFECT",
            "Same inspection, defect, and quantity; only one row is used", "info")
    log.add(defects[conflicting_defect], DEFECTS_SHEET, "CONFLICTING_DEFECT",
            "Same inspection and defect with different quantities")
    bad_defect |= conflicting_defect

    # 3. Compare each inspection with its defects (counting repeated rows once).
    summary = _summarize_defects(defects[~repeated_defect])
    inspections = inspections.merge(summary, on=KEY, how="left", validate="many_to_one")
    inspections["defect_total"] = inspections["defect_total"].fillna(0)
    inspections["defect_max"] = inspections["defect_max"].fillna(0)
    inspections["defect_signature"] = inspections["defect_signature"].fillna("")

    has_bad_defects = _matches_key(inspections, defects[bad_defect])
    log.add(inspections[has_bad_defects], INSPECTIONS_SHEET, "INVALID_DEFECT_ROWS",
            "One or more defect rows are invalid; see the defect issues")
    bad_inspection |= has_bad_defects
    bad_inspection |= _check_defect_totals(inspections, has_bad_defects, log)

    # 4. Find repeated codes. Equal content is a duplicate; different content is a
    #    conflict, and we do not guess which version is correct.
    has_code = inspections["inspection_code"].notna()
    content = [*INSPECTION_COLUMNS, "defect_signature"]
    content_id = inspections.groupby(content, dropna=False).ngroup()
    versions = content_id.groupby(inspections["inspection_code"]).transform("nunique")
    conflict = has_code & (versions > 1)
    log.add(inspections[conflict], INSPECTIONS_SHEET, "CONFLICTING_INSPECTION",
            "Same inspection_code with different data")
    bad_inspection |= conflict

    # 5. Compare each row with its file name. If a row was copied into the wrong
    #    file, sorting first keeps the copy that is in the correct file.
    week_start = inspections["inspection_date"] - pd.to_timedelta(
        inspections["inspection_date"].dt.day_of_week, unit="D"
    )
    wrong_week = week_start.notna() & (week_start != inspections["file_week"])
    wrong_line = inspections["line_code"].notna() & (
        inspections["line_code"] != inspections["file_line"]
    )
    wrong_file = wrong_week | wrong_line
    candidates = inspections[~bad_inspection].assign(wrong_file=wrong_file)
    candidates = candidates.sort_values("wrong_file", kind="stable")
    repeated = candidates.duplicated("inspection_code")
    duplicate = repeated.reindex(inspections.index, fill_value=False).astype(bool)
    log.add(inspections[duplicate], INSPECTIONS_SHEET, "DUPLICATE_INSPECTION",
            "Identical inspection; only one row is used", "info")
    bad_inspection |= _apply_rules(inspections, [
        ("WEEK_MISMATCH", wrong_week & ~duplicate,
         "inspection_date is not in the week of the file name"),
        ("LINE_MISMATCH", wrong_line & ~duplicate,
         "line_code is different from the file name"),
    ], INSPECTIONS_SHEET, log)

    # 6. Set the final status. Each defect follows its inspection.
    inspections["status"] = VALID
    inspections.loc[duplicate, "status"] = DUPLICATE
    inspections.loc[bad_inspection, "status"] = QUARANTINED

    parent_valid = _matches_key(defects, inspections[inspections["status"] == VALID])
    parent_bad = _matches_key(defects, inspections[inspections["status"] == QUARANTINED])
    quarantined = orphan | bad_defect | parent_bad
    defects["status"] = DUPLICATE  # the parent is a duplicate, or this row is repeated
    defects.loc[parent_valid & ~repeated_defect, "status"] = VALID
    defects.loc[quarantined, "status"] = QUARANTINED
    log.add(defects[parent_bad & ~bad_defect], DEFECTS_SHEET, "PARENT_QUARANTINED",
            "The inspection of this defect was quarantined")

    return ValidationResult(inspections, defects, log.to_frame())
