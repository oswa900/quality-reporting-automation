# Quality Reporting Automation System

[![CI](https://github.com/oswa900/quality-reporting-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/oswa900/quality-reporting-automation/actions/workflows/ci.yml)

A data pipeline that turns weekly Excel inspection files into traceable quality
reports. It uses Python, PostgreSQL, Excel, and a data model prepared for Power BI.

> **Academic project.** All data is synthetic and comes from a fictional plant.
> This project is not affiliated with or endorsed by any company, and it does not
> represent any company's products, processes, or quality results.

## Business problem

Each week, five production lines send one Excel workbook each. Someone has to
combine the files, fix formats, look for duplicates, calculate indicators, and
prepare reports by hand. This is slow, and mistakes are hard to trace.

## Solution

```mermaid
flowchart LR
    A[Weekly Excel files] --> C[Python<br/>read and clean]
    B[CSV catalogs] --> C
    C --> D{Validation}
    D -- Accepted --> E[(PostgreSQL)]
    D -- Rejected --> F[Excel report<br/>with reasons]
    E --> G[SQL views]
    G --> H[Excel KPI report]
    G --> I[CSV files for Power BI]
    H --> J[Power Query<br/>and PivotTables]
    G -. planned .-> K[Power BI dashboard]
    I -. planned .-> K
```

- **Every row has one result.** The rows read must equal the rows inserted,
  already loaded, duplicated, quarantined, or failed. Python and PostgreSQL both
  check this. In runs without PostgreSQL, accepted rows are marked `not_loaded`.
- **Rejected rows are explained.** The report shows the file, sheet, row, original
  values, and reason.
- **Running it again is safe.** The same files do not create duplicates, and saved
  inspections are never overwritten.
- **One bad file does not stop the rest.** Each file is loaded in its own
  transaction: either all its accepted rows are saved or none are.

## Results with the sample data

| Check | Result |
|---|---|
| Input | 60 workbooks, 4,335 inspection rows, and 10,856 defect rows |
| Inspection rows | 4,218 accepted, 108 quarantined, and 9 duplicates |
| Known errors | All 123 were detected; no other inspection was flagged |
| Second run | 0 new rows; the exported inspection data did not change |
| pandas and SQL | Same KPIs (largest difference: less than 0.00000001) |
| Excel PivotTables | Same totals as pandas and SQL |
| Overall | 1,015,420 units inspected, 12,288 rejected (1.21%), 12,101 internal PPM |

The generator adds a process change to line L3 on purpose. Its PPM rises from
about 12,000 to 34,000–38,000 in weeks 43–45, mainly because of dimensional
defects. The reports show what changed, but not its root cause.

**Performance:** with 100,035 inspection rows and 251,839 defect rows in 60 files,
the first PostgreSQL load took 83.7 seconds and used up to 1.4 GB of memory.
Processing the same files again took 74.3 seconds. Each case was measured once on
a laptop with an Intel Core Ultra 5 135U and 15.5 GB of RAM. Results will vary.

## Project status

| Component | Status |
|---|---|
| Python pipeline, PostgreSQL 18, and Excel reports | Working and tested |
| Excel template (Power Query and PivotTables) | Built and refreshed in desktop Excel |
| Local automation script | Tested from PowerShell |
| Power BI | CSV files, SQL views, DAX formulas, and build guide are ready. The dashboard has not been built, and the DAX and PostgreSQL connection have not been tested in Power BI |
| Power Automate | Design only; no cloud or desktop flow is configured |

## Technologies

| Technology | Purpose |
|---|---|
| Python, pandas, openpyxl | Read, clean, validate, and report data |
| PostgreSQL, SQL, psycopg | Store history, protect data, and create reporting views |
| Excel, Power Query | Provide input files, reports, and PivotTables |
| Power BI, DAX | Interactive dashboard (planned) |
| PowerShell | Run the pipeline from automation tools |
| pytest | Run automated tests |

## Getting started

You need Windows and Python 3.11. PostgreSQL 18 is optional. Run these commands in
PowerShell:

```powershell
git clone https://github.com/oswa900/quality-reporting-automation.git
cd quality-reporting-automation
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

The sample data is already included.

### Run without PostgreSQL

```powershell
.\.venv\Scripts\python.exe -m quality_reporting.pipeline --no-db
```

The expected exit code is **2** because the sample data contains errors on purpose.
To see it, run `$LASTEXITCODE`.

| Exit code | Meaning |
|---:|---|
| 0 | Completed with no failed files or quarantined rows |
| 1 | Technical error or at least one failed file |
| 2 | Completed, but some rows need review |

Missing weekly files are listed in `run_summary.json`, but they do not change the
exit code.

### Run with PostgreSQL

1. Create the project user and databases. The script first asks for the PostgreSQL
   administrator password and then for a new password for `quality_app`. Run it
   only once:

   ```powershell
   & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -h localhost -f sql\00_create_databases.sql
   ```

2. Copy the settings template. Then write the `quality_app` password in `.env`.
   Git ignores this file:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Run the pipeline. It creates the tables and views automatically:

   ```powershell
   .\.venv\Scripts\python.exe -m quality_reporting.pipeline
   ```

Step 1 asks for passwords, so it was not part of the automated tests. The tables,
views, and pipeline were tested on a temporary PostgreSQL 18 server.

### Output files

| File | Content |
|---|---|
| `data/processed/quality_report.xlsx` | KPIs, accepted rows, and file results |
| `data/rejected/rejected_records.xlsx` | Original rejected rows and reasons |
| `data/processed/powerbi/*.csv` | Tables for Power BI |
| `data/processed/run_summary.json` | Run result for automation tools |

With PostgreSQL, the KPI report includes all saved data. With `--no-db`, it only
includes the current input files.

### Excel template

Open `excel/quality_report_template.xlsx`, update the two paths on the `Config`
sheet, and select **Data > Refresh All** twice. The first refresh updates the
queries, and the second updates the PivotTables. Excel may ask you to enable
external content. To build the template again, run the pipeline and then:

```powershell
powershell.exe -NoProfile -File .\scripts\build_excel_template.ps1 -Force
```

### Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

There are 93 tests. Without PostgreSQL settings, the 10 database tests are
**skipped**, not passed. These tests **delete all data in the test database**. They
only run if its name ends in `_test` and is different from `DB_NAME`.

## KPI definitions

| KPI | Formula |
|---|---|
| Total inspections | Number of inspected lots, not units |
| Approved units | Inspected units - rejected units |
| Rejection rate | Rejected units / inspected units × 100 |
| Approval rate | Approved units / inspected units × 100 |
| Internal PPM | Rejected units / inspected units × 1,000,000 |
| Total defects | Sum of rejected units affected by each defect type |

Rates use total quantities, not an average of percentages. One rejected unit can
have several defect types, so total defects can be higher than rejected units.
Internal PPM is neither customer PPM nor DPMO.

## Project structure

```text
data/               Sample workbooks, catalogs, and generated outputs
quality_reporting/  Python package
scripts/            Data generator, automation, and Excel template builder
sql/                Database setup, tables, views, and analysis queries
excel/              Template and Power Query code
powerbi/            DAX measures, theme, and build guide (in Spanish)
tests/              Automated tests
docs/               Technical documentation and automation design (in Spanish)
```

## Known limitations

- Files must follow the expected names, sheets, and columns.
- A wrong date within the correct week cannot be detected.
- There is no approval process to correct inspections that are already saved.
- All files are loaded into memory together, which limits the amount of data.
- If PostgreSQL saves the data but a report cannot be written, the data remains
  saved. Run the pipeline again to create the reports.
- The local lock does not prevent runs on different computers or Windows sessions.
- The database checks quantities in each inspection, but only Python compares
  inspections with their defects.

## Future improvements

- Build and test the Power BI dashboard.
- Test the automation design with the required services and licenses.
- Add an approved and auditable correction process.
- Add a read-only database user for reports.
- Add database migrations and automated tests on GitHub.
- Process files in smaller groups to use less memory.

## More documentation

- [Technical documentation (Spanish)](docs/DOCUMENTACION_TECNICA.md)
- [Automation design (Spanish)](docs/AUTOMATIZACION.md)
- [Power BI guide (Spanish)](powerbi/GUIA_DASHBOARD.md) and
  [DAX measures](powerbi/dax_measures.md)
- [Interview preparation (Spanish and English)](INTERVIEW_PREPARATION.md)
