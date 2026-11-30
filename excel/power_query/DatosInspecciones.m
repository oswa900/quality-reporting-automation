// Read the accepted inspections from the report created by Python.
let
    Path = Excel.CurrentWorkbook(){[Name = "ReportFile"]}[Content]{0}[Column1],
    Source = Excel.Workbook(File.Contents(Path), true),
    Data = Source{[Item = "tblInspecciones", Kind = "Table"]}[Data],
    Result = Table.TransformColumnTypes(Data, {
        {"inspection_date", type date}, {"week_start", type date},
        {"qty_inspected", Int64.Type}, {"qty_rejected", Int64.Type}
    })
in
    Result
