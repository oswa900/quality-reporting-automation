-- Normalized tables. This script can run more than once.
CREATE SCHEMA IF NOT EXISTS quality;

-- Catalogs -------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS quality.production_lines (
    line_id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    line_code TEXT NOT NULL UNIQUE,
    line_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quality.products (
    product_id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    part_number  TEXT NOT NULL UNIQUE,
    product_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quality.defect_types (
    defect_type_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    defect_code    TEXT NOT NULL UNIQUE,
    defect_name    TEXT NOT NULL,
    category       TEXT NOT NULL
);

-- Load history: one row per file and run ---------------------------------------
-- sha256 is not UNIQUE: the same file can be processed again, for example after
-- adding a missing catalog code.
CREATE TABLE IF NOT EXISTS quality.file_loads (
    load_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id       UUID NOT NULL,
    file_name    TEXT NOT NULL,
    sha256       TEXT,
    status       TEXT NOT NULL CHECK (status IN ('success', 'quarantine', 'failed')),
    error_detail TEXT,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Counts are NULL when the file could not be read ("unknown" is not zero).
    inspections_read           INTEGER,
    inspections_inserted       INTEGER,
    inspections_already_loaded INTEGER,
    inspections_duplicate      INTEGER,
    inspections_quarantined    INTEGER,
    inspections_failed         INTEGER,
    defects_read               INTEGER,
    defects_inserted           INTEGER,
    defects_already_loaded     INTEGER,
    defects_duplicate          INTEGER,
    defects_quarantined        INTEGER,
    defects_failed             INTEGER,
    UNIQUE (run_id, file_name),
    -- Reconciliation: each row that was read must have exactly one result.
    CONSTRAINT inspections_reconcile CHECK (
        inspections_read = inspections_inserted + inspections_already_loaded
            + inspections_duplicate + inspections_quarantined + inspections_failed
    ),
    CONSTRAINT defects_reconcile CHECK (
        defects_read = defects_inserted + defects_already_loaded
            + defects_duplicate + defects_quarantined + defects_failed
    )
);

-- Inspections ------------------------------------------------------------------
-- qty_approved is not stored. It is always qty_inspected - qty_rejected.
CREATE TABLE IF NOT EXISTS quality.inspections (
    inspection_id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    inspection_code TEXT NOT NULL UNIQUE,
    inspection_date DATE NOT NULL,
    shift           TEXT NOT NULL CHECK (shift IN ('1', '2', '3')),
    line_id         INTEGER NOT NULL REFERENCES quality.production_lines,
    product_id      INTEGER NOT NULL REFERENCES quality.products,
    lot_number      TEXT NOT NULL,
    qty_inspected   INTEGER NOT NULL CHECK (qty_inspected > 0),
    qty_rejected    INTEGER NOT NULL,
    load_id         INTEGER NOT NULL REFERENCES quality.file_loads,
    CHECK (qty_rejected BETWEEN 0 AND qty_inspected)
);

-- PostgreSQL does not create indexes for foreign keys automatically.
CREATE INDEX IF NOT EXISTS idx_inspections_date ON quality.inspections (inspection_date);
CREATE INDEX IF NOT EXISTS idx_inspections_line ON quality.inspections (line_id);
CREATE INDEX IF NOT EXISTS idx_inspections_product ON quality.inspections (product_id);

-- defect_qty = rejected units that have this defect type.
CREATE TABLE IF NOT EXISTS quality.inspection_defects (
    inspection_id  INTEGER NOT NULL REFERENCES quality.inspections,
    defect_type_id INTEGER NOT NULL REFERENCES quality.defect_types,
    defect_qty     INTEGER NOT NULL CHECK (defect_qty > 0),
    PRIMARY KEY (inspection_id, defect_type_id)
);

-- Data quality history -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS quality.data_quality_issues (
    issue_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    load_id         INTEGER NOT NULL REFERENCES quality.file_loads,
    sheet           TEXT NOT NULL,
    row_number      INTEGER NOT NULL,
    inspection_code TEXT,
    rule_code       TEXT NOT NULL,
    severity        TEXT NOT NULL CHECK (severity IN ('info', 'error')),
    detail          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_issues_load ON quality.data_quality_issues (load_id);
