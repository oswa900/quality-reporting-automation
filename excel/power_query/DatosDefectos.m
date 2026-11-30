// Read the accepted defects from the report created by Python.
let
    Path = Excel.CurrentWorkbook(){[Name = "ReportFile"]}[Content]{0}[Column1],
    Source = Excel.Workbook(File.Contents(Path), true),
    Data = Source{[Item = "tblDefectos", Kind = "Table"]}[Data],
    Result = Table.TransformColumnTypes(Data, {
        {"inspection_date", type date}, {"week_start", type date},
        {"defect_qty", Int64.Type}
    })
in
    Result
