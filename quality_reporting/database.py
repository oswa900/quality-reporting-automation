"""PostgreSQL connection, file loads, and report queries.

All values use %s parameters. psycopg sends them separately from the SQL text,
which prevents SQL injection.
"""

from uuid import UUID

import pandas as pd
import psycopg

from quality_reporting.config import (
    DEFECTS_SHEET, INSPECTIONS_SHEET, SQL_DIR, DatabaseConfig,
)
from quality_reporting.ingestion import Catalogs
from quality_reporting.validation import DUPLICATE, QUARANTINED, VALID, IssueLog

INSERTED = "inserted"
ALREADY_LOADED = "already_loaded"
FAILED = "failed"
DATABASE_STATUSES = [INSERTED, ALREADY_LOADED, DUPLICATE, QUARANTINED, FAILED]

# The only views that fetch_view can read (also used for the Power BI files).
STAR_VIEWS = [
    "dim_date", "dim_line", "dim_product", "dim_defect_type",
    "fact_inspections", "fact_defects",
]
KPI_VIEWS = ["kpi_summary", "kpi_by_line", "kpi_by_week", "latest_file_status"]


def connect(config: DatabaseConfig) -> psycopg.Connection:
    """Open a connection. With autocommit, each transaction() block is independent."""
    return psycopg.connect(
        host=config.host, port=config.port, dbname=config.name, user=config.user,
        password=config.password, connect_timeout=5, autocommit=True,
    )


def apply_schema(conn) -> None:
    """Create the tables and views if they do not exist."""
    with conn.transaction():
        for file_name in ("01_schema.sql", "02_views.sql"):
            conn.execute((SQL_DIR / file_name).read_text(encoding="utf-8"))


def sync_catalogs(conn, catalogs: Catalogs) -> None:
    """Add new codes and update names. Codes are never deleted."""
    statements = [
        ("""INSERT INTO quality.production_lines (line_code, line_name) VALUES (%s, %s)
            ON CONFLICT (line_code) DO UPDATE SET line_name = EXCLUDED.line_name""",
         catalogs.lines),
        ("""INSERT INTO quality.products (part_number, product_name) VALUES (%s, %s)
            ON CONFLICT (part_number) DO UPDATE SET product_name = EXCLUDED.product_name""",
         catalogs.products),
        ("""INSERT INTO quality.defect_types (defect_code, defect_name, category)
            VALUES (%s, %s, %s)
            ON CONFLICT (defect_code) DO UPDATE
            SET defect_name = EXCLUDED.defect_name, category = EXCLUDED.category""",
         catalogs.defect_types),
    ]
    with conn.transaction(), conn.cursor() as cursor:
        for statement, catalog in statements:
            cursor.executemany(statement, list(catalog.itertuples(index=False, name=None)))


def _fetch_existing(conn, codes: list[str]) -> dict:
    """Return the saved content of these inspections, ready to compare."""
    existing = {}
    rows = conn.execute(
        """SELECT inspection_code, inspection_date, shift, line_code, part_number,
                  lot_number, qty_inspected, qty_rejected
           FROM bi.fact_inspections WHERE inspection_code = ANY(%s)""",
        [codes],
    )
    for code, *values in rows:
        existing[code] = (tuple(values), {})
    rows = conn.execute(
        """SELECT inspection_code, defect_code, defect_qty
           FROM bi.fact_defects WHERE inspection_code = ANY(%s)""",
        [codes],
    )
    for code, defect_code, quantity in rows:
        existing[code][1][defect_code] = quantity
    return existing


def _file_content(inspections: pd.DataFrame, defects: pd.DataFrame) -> dict:
    """Put valid rows from a file in the same format as _fetch_existing.

    date() and int() convert pandas values to standard Python types.
    """
    content = {}
    for row in inspections.itertuples(index=False):
        content[row.inspection_code] = ((
            row.inspection_date.date(), row.shift, row.line_code, row.part_number,
            row.lot_number, int(row.qty_inspected), int(row.qty_rejected),
        ), {})
    for row in defects.itertuples(index=False):
        content[row.inspection_code][1][row.defect_code] = int(row.defect_qty)
    return content


def _fetch_ids(conn) -> tuple[dict, dict, dict]:
    """Return each catalog as a dictionary: code -> internal ID."""
    return (
        dict(conn.execute("SELECT line_code, line_id FROM quality.production_lines").fetchall()),
        dict(conn.execute("SELECT part_number, product_id FROM quality.products").fetchall()),
        dict(conn.execute(
            "SELECT defect_code, defect_type_id FROM quality.defect_types"
        ).fetchall()),
    )


def _insert_inspections(conn, load_id: int, content: dict) -> None:
    """Insert inspections and their defects. Any error cancels the whole file."""
    if not content:
        return
    lines, products, defect_types = _fetch_ids(conn)
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO quality.inspections (inspection_code, inspection_date, shift,
                   line_id, product_id, lot_number, qty_inspected, qty_rejected, load_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [(code, day, shift, lines[line], products[part], lot, inspected, rejected, load_id)
             for code, ((day, shift, line, part, lot, inspected, rejected), _)
             in content.items()],
        )
        ids = dict(cursor.execute(
            """SELECT inspection_code, inspection_id FROM quality.inspections
               WHERE inspection_code = ANY(%s)""",
            [list(content)],
        ).fetchall())
        cursor.executemany(
            """INSERT INTO quality.inspection_defects
                   (inspection_id, defect_type_id, defect_qty) VALUES (%s, %s, %s)""",
            [(ids[code], defect_types[defect_code], quantity)
             for code, (_, file_defects) in content.items()
             for defect_code, quantity in file_defects.items()],
        )


def _insert_load(conn, run_id, file_name, sha256, inspections, defects, error=None) -> int:
    """Save the file's result and counts. Return the new load_id."""
    statuses = set(inspections["status"]) | set(defects["status"])
    if error:
        status = FAILED
    else:
        status = "quarantine" if QUARANTINED in statuses else "success"
    counts = []
    for frame in (inspections, defects):
        counts.append(len(frame))
        counts += [int((frame["status"] == name).sum()) for name in DATABASE_STATUSES]
    return conn.execute(
        """INSERT INTO quality.file_loads (run_id, file_name, sha256, status, error_detail,
               inspections_read, inspections_inserted, inspections_already_loaded,
               inspections_duplicate, inspections_quarantined, inspections_failed,
               defects_read, defects_inserted, defects_already_loaded,
               defects_duplicate, defects_quarantined, defects_failed)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           RETURNING load_id""",
        [run_id, file_name, sha256, status, error, *counts],
    ).fetchone()[0]


def _insert_issues(conn, load_id: int, issues: pd.DataFrame) -> None:
    rows = [
        (load_id, issue.sheet, int(issue.row_number),
         None if pd.isna(issue.inspection_code) else issue.inspection_code,
         issue.rule_code, issue.severity, issue.detail)
        for issue in issues.itertuples(index=False)
    ]
    if rows:
        with conn.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO quality.data_quality_issues (load_id, sheet, row_number,
                       inspection_code, rule_code, severity, detail)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                rows,
            )


def _set_status(frame: pd.DataFrame, codes: set, status: str) -> pd.Series:
    """Change the status of valid rows with these codes. Return the changed rows."""
    changed = (frame["status"] == VALID) & frame["inspection_code"].isin(codes)
    frame.loc[changed, "status"] = status
    return changed


def load_file(conn, run_id: UUID, file_name: str, sha256: str,
              inspections: pd.DataFrame, defects: pd.DataFrame, issues: pd.DataFrame):
    """Load one validated file in one transaction: all of it or nothing.

    Returns updated copies of the three tables and an error message (or None).
    Saved inspections are never changed. The same content counts as already
    loaded; different content with the same code goes to quarantine.
    """
    new_inspections, new_defects = inspections.copy(), defects.copy()
    try:
        with conn.transaction():
            content = _file_content(
                inspections[inspections["status"] == VALID],
                defects[defects["status"] == VALID],
            )
            existing = _fetch_existing(conn, list(content))
            same = {code for code in existing if existing[code] == content[code]}
            different = set(existing) - same
            new = {code: value for code, value in content.items() if code not in existing}

            log = IssueLog()
            for frame, sheet in ((new_inspections, INSPECTIONS_SHEET),
                                 (new_defects, DEFECTS_SHEET)):
                conflict = _set_status(frame, different, QUARANTINED)
                log.add(frame[conflict], sheet, "DATABASE_CONFLICT",
                        "This code is already saved with different data")
                _set_status(frame, same, ALREADY_LOADED)
                _set_status(frame, set(new), INSERTED)
            new_issues = pd.concat([issues, log.to_frame()], ignore_index=True)

            load_id = _insert_load(
                conn, run_id, file_name, sha256, new_inspections, new_defects
            )
            _insert_inspections(conn, load_id, new)
            _insert_issues(conn, load_id, new_issues)
        return new_inspections, new_defects, new_issues, None
    except (psycopg.Error, KeyError) as error:
        # The transaction was rolled back. Save the failure in a new transaction,
        # starting again from the original statuses.
        message = f"{type(error).__name__}: {error}".strip()
        failed_inspections, failed_defects = inspections.copy(), defects.copy()
        for frame in (failed_inspections, failed_defects):
            frame.loc[frame["status"] == VALID, "status"] = FAILED
        with conn.transaction():
            load_id = _insert_load(conn, run_id, file_name, sha256, failed_inspections,
                                   failed_defects, message)
            _insert_issues(conn, load_id, issues)
        return failed_inspections, failed_defects, issues, message


def record_unreadable_file(conn, run_id: UUID, file_name: str, error: str) -> None:
    """Save a file that could not be read. Its counts stay NULL (unknown)."""
    with conn.transaction():
        conn.execute(
            """INSERT INTO quality.file_loads (run_id, file_name, status, error_detail)
               VALUES (%s, %s, 'failed', %s)""",
            [run_id, file_name, error],
        )


def fetch_view(conn, view: str) -> pd.DataFrame:
    """Read one reporting view. Only known names are allowed.

    A view name cannot be a %s parameter, so we check it against a fixed list.
    """
    if view not in STAR_VIEWS + KPI_VIEWS:
        raise ValueError(f"Unknown view: {view}")
    cursor = conn.execute(f"SELECT * FROM bi.{view}")
    return pd.DataFrame(cursor.fetchall(), columns=[column.name for column in cursor.description])
