// Combine tblInspecciones from every weekly workbook, without any cleaning.
let
    Folder = Excel.CurrentWorkbook(){[Name = "RawFolder"]}[Content]{0}[Column1],
    Files = Folder.Files(Folder),
    // Skip temporary files ("~$...") that Excel creates while a workbook is open.
    ExcelFiles = Table.SelectRows(
        Files,
        each [Extension] = ".xlsx" and not Text.StartsWith([Name], "~$")
    ),
    ReadTable = Table.AddColumn(
        ExcelFiles,
        "Data",
        each Excel.Workbook([Content], true){[Item = "tblInspecciones", Kind = "Table"]}[Data]
    ),
    KeepColumns = Table.SelectColumns(ReadTable, {"Name", "Data"}),
    Result = Table.ExpandTableColumn(
        KeepColumns,
        "Data",
        {"inspection_code", "inspection_date", "shift", "line_code", "part_number",
         "lot_number", "qty_inspected", "qty_approved", "qty_rejected"}
    )
in
    Result
