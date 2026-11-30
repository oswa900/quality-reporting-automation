"""Convert raw Excel values to consistent types.

Cleaning never guesses. A value that cannot be converted becomes empty, and its
column name is saved in "format_errors" so that validation can reject the row.
Empty or invalid quantities are never replaced with zero.
"""

import re
from datetime import date, datetime

import pandas as pd

# Each text format is explicit. Do not use pd.to_datetime(format="mixed",
# dayfirst=True): in pandas 3.1.1 it reads 2026-10-05 as May 10 without an error.
TEXT_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y")
SHIFT_ALIASES = {
    f"{prefix}{number}": str(number) for number in (1, 2, 3) for prefix in ("", "T", "TURNO ")
}
MAX_INTEGER = 2_147_483_647  # largest value of a PostgreSQL INTEGER


def is_blank(value) -> bool:
    return value is None or pd.isna(value) or str(value).strip() == ""


def clean_code(value) -> str | None:
    """Trim spaces, use uppercase, and read whole numbers like 1.0 as "1"."""
    if is_blank(value):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split()).upper()


def clean_shift(value) -> str | None:
    """Convert known names, such as "Turno 1" or "T1", to "1"."""
    code = clean_code(value)
    return SHIFT_ALIASES.get(code, code)


def clean_date(value) -> datetime | None:
    """Accept real Excel dates, ISO text (2026-10-05), or dd/mm/yyyy text."""
    if isinstance(value, datetime):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str):
        for text_format in TEXT_DATE_FORMATS:
            try:
                return datetime.strptime(value.strip(), text_format)
            except ValueError:
                continue
    return None


def clean_quantity(value) -> int | None:
    """Accept whole numbers only. Validation checks whether the sign is valid."""
    if isinstance(value, bool):  # in Python, True is also an integer
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    elif isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]{1,10}", value.strip()):
        value = int(value)
    if isinstance(value, int) and abs(value) <= MAX_INTEGER:
        return value
    return None


# Column -> (cleaning function, pandas type). "Int64" allows empty values.
CLEANERS = {
    "inspection_code": (clean_code, "str"),
    "inspection_date": (clean_date, "datetime64[us]"),
    "shift": (clean_shift, "str"),
    "line_code": (clean_code, "str"),
    "part_number": (clean_code, "str"),
    "lot_number": (clean_code, "str"),
    "defect_code": (clean_code, "str"),
    "qty_inspected": (clean_quantity, "Int64"),
    "qty_approved": (clean_quantity, "Int64"),
    "qty_rejected": (clean_quantity, "Int64"),
    "defect_qty": (clean_quantity, "Int64"),
}


def clean_frame(raw: pd.DataFrame) -> pd.DataFrame:
    """Return a clean copy with the same rows; the raw data does not change."""
    clean = raw.copy()
    format_errors = [[] for _ in range(len(raw))]
    for column, (cleaner, dtype) in CLEANERS.items():
        if column not in raw:
            continue
        values = [cleaner(value) for value in raw[column]]
        for position, (before, after) in enumerate(zip(raw[column], values)):
            if after is None and not is_blank(before):
                format_errors[position].append(column)
        clean[column] = pd.Series(values, index=raw.index, dtype=dtype)
    clean["row_number"] = clean["row_number"].astype("int64")
    clean["format_errors"] = pd.Series(
        [", ".join(columns) for columns in format_errors], index=raw.index, dtype="str"
    )
    return clean
