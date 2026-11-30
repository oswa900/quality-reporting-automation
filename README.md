# Quality Reporting Automation System

> **Status: in development (Stage 0, project setup).** The data pipeline and
> reports described below are planned and have not been implemented yet.

An academic portfolio project that aims to replace the manual consolidation of
weekly quality inspection workbooks with a traceable, repeatable process.

## Business problem

In this fictional scenario, five production lines each submit one Excel workbook
per week. An employee combines the files, corrects formats, looks for duplicates,
calculates indicators, and prepares reports by hand. This work is slow, and
errors are hard to trace.

## Planned solution

```text
Weekly Excel files + reference catalogs
                  |
                  v
Python: read -> clean -> validate -> reconcile
          |                              |
      valid rows                 quarantined rows
          v                              v
      PostgreSQL                  rejection report
          |
     reporting views
       |         |
       v         v
     Excel    Power BI
```

## Planned technologies

- **Python and pandas:** read, clean, and validate data
- **PostgreSQL and SQL:** store and analyze inspection history
- **Excel and Power Query:** input files and operational reports
- **Power BI and DAX:** interactive quality dashboard

## Data disclaimer

This project will use only synthetic data from a fictional plant. It is not
affiliated with or endorsed by any company, and it does not represent any
company's products, processes, or quality results.
