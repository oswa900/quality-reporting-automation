// Combine tblDefectos from every weekly workbook, without any cleaning.
let
    Folder = Excel.CurrentWorkbook(){[Name = "RawFolder"]}[Content]{0}[Column1],
    Files = Folder.Files(Folder),
    ExcelFiles = Table.SelectRows(
        Files,
        each [Extension] = ".xlsx" and not Text.StartsWith([Name], "~$")
    ),
    ReadTable = Table.AddColumn(
        ExcelFiles,
        "Data",
        each Excel.Workbook([Content], true){[Item = "tblDefectos", Kind = "Table"]}[Data]
    ),
    KeepColumns = Table.SelectColumns(ReadTable, {"Name", "Data"}),
    Result = Table.ExpandTableColumn(
        KeepColumns, "Data", {"inspection_code", "defect_code", "defect_qty"}
    )
in
    Result
