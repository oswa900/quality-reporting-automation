-- Reporting views. This script can run more than once.
CREATE SCHEMA IF NOT EXISTS bi;

-- Star schema for Power BI -------------------------------------------------------
-- Relationships use business codes, so the same Power BI model works with these
-- views or with the CSV files exported by Python.
CREATE OR REPLACE VIEW bi.dim_line AS
SELECT line_code, line_name FROM quality.production_lines;

CREATE OR REPLACE VIEW bi.dim_product AS
SELECT part_number, product_name FROM quality.products;

CREATE OR REPLACE VIEW bi.dim_defect_type AS
SELECT defect_code, defect_name, category FROM quality.defect_types;

-- One row per day, with no gaps, for every full year that has inspections.
CREATE OR REPLACE VIEW bi.dim_date AS
WITH limits AS (
    SELECT EXTRACT(YEAR FROM MIN(inspection_date))::INTEGER AS first_year,
           EXTRACT(YEAR FROM MAX(inspection_date))::INTEGER AS last_year
    FROM quality.inspections
),
days AS (
    SELECT generate_series(
        make_date(first_year, 1, 1)::TIMESTAMP,
        make_date(last_year, 12, 31)::TIMESTAMP,
        INTERVAL '1 day'
    )::DATE AS date
    FROM limits
)
SELECT date,
       date_trunc('week', date::TIMESTAMP)::DATE AS week_start,
       to_char(date, 'IYYY-"W"IW')               AS iso_week
FROM days;

-- One row per inspection.
CREATE OR REPLACE VIEW bi.fact_inspections AS
SELECT i.inspection_code, i.inspection_date, i.shift, l.line_code, p.part_number,
       i.lot_number, i.qty_inspected, i.qty_rejected
FROM quality.inspections i
JOIN quality.production_lines l USING (line_id)
JOIN quality.products p USING (product_id);

-- One row per inspection and defect type. It repeats date, line, and product so
-- that the dimensions can filter it without joining the two fact tables.
CREATE OR REPLACE VIEW bi.fact_defects AS
SELECT i.inspection_code, i.inspection_date, l.line_code, p.part_number,
       t.defect_code, d.defect_qty
FROM quality.inspection_defects d
JOIN quality.inspections i USING (inspection_id)
JOIN quality.production_lines l USING (line_id)
JOIN quality.products p USING (product_id)
JOIN quality.defect_types t USING (defect_type_id);

-- KPI views ------------------------------------------------------------------------
-- Each fact table is added up on its own before joining, to avoid repeated totals.
-- NULLIF returns NULL (unknown) instead of dividing by zero.
CREATE OR REPLACE VIEW bi.kpi_summary AS
WITH i AS (
    SELECT COUNT(*) AS total_inspections,
           COALESCE(SUM(qty_inspected), 0) AS inspected_units,
           COALESCE(SUM(qty_rejected), 0)  AS rejected_units
    FROM quality.inspections
),
d AS (
    SELECT COALESCE(SUM(defect_qty), 0) AS total_defects
    FROM quality.inspection_defects
)
SELECT i.total_inspections, i.inspected_units,
       i.inspected_units - i.rejected_units AS approved_units,
       i.rejected_units, d.total_defects,
       100.0 * i.rejected_units / NULLIF(i.inspected_units, 0) AS rejection_pct,
       100.0 * (i.inspected_units - i.rejected_units)
           / NULLIF(i.inspected_units, 0) AS approval_pct,
       1000000.0 * i.rejected_units / NULLIF(i.inspected_units, 0) AS ppm
FROM i CROSS JOIN d;  -- each side has exactly one row

CREATE OR REPLACE VIEW bi.kpi_by_line AS
WITH i AS (
    SELECT line_code, COUNT(*) AS total_inspections,
           SUM(qty_inspected) AS inspected_units, SUM(qty_rejected) AS rejected_units
    FROM bi.fact_inspections
    GROUP BY line_code
),
d AS (
    SELECT line_code, SUM(defect_qty) AS total_defects
    FROM bi.fact_defects
    GROUP BY line_code
)
SELECT line_code, i.total_inspections, i.inspected_units, i.rejected_units,
       COALESCE(d.total_defects, 0) AS total_defects,
       100.0 * i.rejected_units / NULLIF(i.inspected_units, 0) AS rejection_pct,
       1000000.0 * i.rejected_units / NULLIF(i.inspected_units, 0) AS ppm
FROM i LEFT JOIN d USING (line_code);

CREATE OR REPLACE VIEW bi.kpi_by_week AS
WITH i AS (
    SELECT date_trunc('week', inspection_date::TIMESTAMP)::DATE AS week_start,
           COUNT(*) AS total_inspections,
           SUM(qty_inspected) AS inspected_units, SUM(qty_rejected) AS rejected_units
    FROM bi.fact_inspections
    GROUP BY 1
),
d AS (
    SELECT date_trunc('week', inspection_date::TIMESTAMP)::DATE AS week_start,
           SUM(defect_qty) AS total_defects
    FROM bi.fact_defects
    GROUP BY 1
)
SELECT week_start, to_char(week_start, 'IYYY-"W"IW') AS iso_week,
       i.total_inspections, i.inspected_units, i.rejected_units,
       COALESCE(d.total_defects, 0) AS total_defects,
       100.0 * i.rejected_units / NULLIF(i.inspected_units, 0) AS rejection_pct,
       1000000.0 * i.rejected_units / NULLIF(i.inspected_units, 0) AS ppm
FROM i LEFT JOIN d USING (week_start);

-- Most recent result of each file. The tables keep the full history.
CREATE OR REPLACE VIEW bi.latest_file_status AS
SELECT DISTINCT ON (file_name) *
FROM quality.file_loads
ORDER BY file_name, load_id DESC;
