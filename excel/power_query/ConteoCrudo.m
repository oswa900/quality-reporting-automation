// Count the raw rows to compare them with the "read" totals in run_summary.json.
#table(
    type table [tabla = text, filas_leidas = Int64.Type],
    {
        {"Inspecciones", Table.RowCount(RawInspecciones)},
        {"Defectos", Table.RowCount(RawDefectos)}
    }
)
