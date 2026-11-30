-- Practice queries. They only read data.

-- 1. Main indicators.
SELECT * FROM bi.kpi_summary;

-- 2. Compare lines by PPM, because each line inspects a different volume.
SELECT line_code, inspected_units, rejected_units, total_defects,
       ROUND(rejection_pct, 2) AS rejection_pct, ROUND(ppm) AS ppm
FROM bi.kpi_by_line
ORDER BY ppm DESC;

-- 3. Defects by type, with each type's share of all defects (Pareto analysis).
SELECT t.defect_name, SUM(d.defect_qty) AS total_defects,
       ROUND(100.0 * SUM(d.defect_qty) / SUM(SUM(d.defect_qty)) OVER (), 1) AS pct_of_defects
FROM quality.inspection_defects d
JOIN quality.defect_types t USING (defect_type_id)
GROUP BY t.defect_name
ORDER BY total_defects DESC;

-- 4. Weekly trend of one line. In the sample data, L3 gets worse in W43-W45.
SELECT to_char(inspection_date, 'IYYY-"W"IW') AS iso_week,
       ROUND(1000000.0 * SUM(qty_rejected) / NULLIF(SUM(qty_inspected), 0)) AS ppm
FROM bi.fact_inspections
WHERE line_code = 'L3'
GROUP BY 1
ORDER BY 1;

-- 5. Which defect explains the change in L3? (answers "what", not "why")
SELECT defect_code, SUM(defect_qty) AS total_defects
FROM bi.fact_defects
WHERE line_code = 'L3'
  AND inspection_date BETWEEN DATE '2026-10-19' AND DATE '2026-11-08'  -- W43 to W45
GROUP BY defect_code
ORDER BY total_defects DESC;

-- 6. AVG is correct for the average lot size...
SELECT line_code, ROUND(AVG(qty_inspected), 1) AS average_lot_size
FROM bi.fact_inspections
GROUP BY line_code
ORDER BY line_code;

-- ...but the average of each lot's rate (wrong) is not the overall rate (correct).
SELECT ROUND(AVG(100.0 * qty_rejected / qty_inspected), 4) AS wrong_simple_average,
       ROUND(100.0 * SUM(qty_rejected) / NULLIF(SUM(qty_inspected), 0), 4) AS correct_rate
FROM quality.inspections;

-- 7. A JOIN can repeat quantities: an inspection with 3 defect types counts 3 times,
--    and one without defects disappears.
SELECT (SELECT SUM(i.qty_inspected)
        FROM quality.inspections i
        JOIN quality.inspection_defects d USING (inspection_id)) AS wrong_units_after_join,
       (SELECT SUM(qty_inspected) FROM quality.inspections) AS correct_units;

-- 8. Most frequent data problems in the latest load of each file.
SELECT q.rule_code, q.severity, COUNT(*) AS issues
FROM quality.data_quality_issues q
JOIN bi.latest_file_status f USING (load_id)
GROUP BY q.rule_code, q.severity
ORDER BY issues DESC, q.rule_code;
