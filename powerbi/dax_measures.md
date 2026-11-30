# DAX measures

Create each measure in Power BI Desktop with **Modeling > New measure**. Keep
them together in an empty table named `_Measures`.

> **Status:** the formulas follow the same definitions as the tested SQL and
> pandas KPIs, but **they have not been run in Power BI yet**. After you build the
> report, compare it with the reference values in [GUIA_DASHBOARD.md](GUIA_DASHBOARD.md).

## Base measures

Format these as whole numbers with a thousands separator.

```dax
Total Inspections = COUNTROWS ( FactInspections )
```

```dax
Inspected Units = SUM ( FactInspections[qty_inspected] )
```

```dax
Rejected Units = SUM ( FactInspections[qty_rejected] )
```

```dax
Approved Units = [Inspected Units] - [Rejected Units]
```

```dax
Total Defects = SUM ( FactDefects[defect_qty] )
```

## Rates

Format the two rates as **percentages** with two decimals. Do not multiply them
by 100, because the percentage format already does that. Format PPM as a whole
number.

```dax
Rejection Rate = DIVIDE ( [Rejected Units], [Inspected Units] )
```

```dax
Approval Rate = DIVIDE ( [Approved Units], [Inspected Units] )
```

```dax
Internal PPM = DIVIDE ( [Rejected Units] * 1000000, [Inspected Units] )
```

## Defect share

Shows each defect type as a percentage of the defect types currently selected.
It is a share of **defects**, not of inspected or rejected units. Format it as a
percentage.

```dax
Defect Share =
DIVIDE (
    [Total Defects],
    CALCULATE ( [Total Defects], ALLSELECTED ( DimDefectType ) )
)
```

## Why the measures work this way

- **Measures instead of calculated columns:** a measure is calculated again for
  each filter. It divides total rejected units by total inspected units, so large
  lots count more than small ones. Averaging a percentage column would be wrong.
- **`DIVIDE` instead of `/`:** it returns a blank when there are no inspected
  units. A blank means "no data", which is different from 0%.
- **No rejection rate by defect type:** one rejected unit can have several defect
  types, so rejected units cannot be split between them. `DimDefectType` filters
  only `FactDefects`. If you filter by defect type, rates and PPM do not change.
- **`ALLSELECTED`:** it ignores the defect type of the current bar but keeps the
  user's filters, so the visible bars add up to 100%.
- **Internal PPM:** it measures units rejected during internal inspection. It is
  not customer PPM or DPMO.
