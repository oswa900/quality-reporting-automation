# Builds excel\quality_report_template.xlsx with Power Query and PivotTables.
# Requires Windows and desktop Excel. Run the Python pipeline first.
# It uses its own hidden Excel instance and does not touch open workbooks.
param([switch]$Force)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$output = Join-Path $root 'excel\quality_report_template.xlsx'
$report = Join-Path $root 'data\processed\quality_report.xlsx'
$raw = Join-Path $root 'data\raw'

if (-not (Test-Path -LiteralPath $report)) { throw "Run the pipeline first: $report" }
if ((Test-Path -LiteralPath $output) -and -not $Force) {
    throw 'The template already exists. Use -Force to replace it.'
}

# Load a query into a new sheet as an Excel table and wait until it finishes.
function Add-QueryTable($book, [string]$queryName, [string]$sheetName) {
    $sheet = $book.Worksheets.Add([Type]::Missing, $book.Worksheets.Item($book.Worksheets.Count))
    $sheet.Name = $sheetName
    $source = 'OLEDB;Provider=Microsoft.Mashup.OleDb.1;Data Source=$Workbook$;' +
        "Location=$queryName;Extended Properties=`"`""
    $list = $sheet.ListObjects.Add(0, $source, $null, 1, $sheet.Range('A1'))
    $list.QueryTable.CommandType = 2
    $list.QueryTable.CommandText = "SELECT * FROM [$queryName]"
    $list.QueryTable.BackgroundQuery = $false
    [void]$list.QueryTable.Refresh($false)
    $list.Name = "pq$queryName"
    return $list
}

function Add-Pivot($cache, $cell, [string]$name, [string]$rowField) {
    $pivot = $cache.CreatePivotTable($cell, $name)
    $pivot.PivotFields($rowField).Orientation = 1
    return $pivot
}

function Add-Sum($pivot, [string]$field, [string]$caption, [string]$format) {
    $data = $pivot.AddDataField($pivot.PivotFields($field), $caption, -4157)
    $data.NumberFormat = $format
}

$excel = New-Object -ComObject Excel.Application
$book = $null
try {
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $book = $excel.Workbooks.Add()
    while ($book.Worksheets.Count -gt 1) { $book.Worksheets.Item(2).Delete() }

    # Settings sheet: the queries read their paths from these two named cells.
    $config = $book.Worksheets.Item(1)
    $config.Name = 'Config'
    $config.Range('A1').Value2 = 'Edit these paths, then use Data > Refresh All (twice)'
    $config.Range('A2').Value2 = 'Raw files folder'
    $config.Range('A3').Value2 = 'Report created by Python'
    $config.Range('B2').Value2 = $raw
    $config.Range('B3').Value2 = $report
    [void]$book.Names.Add('RawFolder', '=Config!$B$2')
    [void]$book.Names.Add('ReportFile', '=Config!$B$3')
    $config.Range('A1').Font.Bold = $true
    $config.Columns.Item(1).ColumnWidth = 28
    $config.Columns.Item(2).ColumnWidth = 80

    # The queries combine a cell value with local files. FastCombine turns off the
    # privacy check between them, which is acceptable here: all sources are local.
    $book.Queries.FastCombine = $true
    foreach ($name in 'RawInspecciones', 'RawDefectos', 'ConteoCrudo',
                      'DatosInspecciones', 'DatosDefectos') {
        $path = Join-Path $root "excel\power_query\$name.m"
        $formula = Get-Content -LiteralPath $path -Raw -Encoding UTF8
        [void]$book.Queries.Add($name, $formula)
    }

    $counts = Add-QueryTable $book 'ConteoCrudo' 'ConteoCrudo'
    $inspections = Add-QueryTable $book 'DatosInspecciones' 'DatosInspecciones'
    $defects = Add-QueryTable $book 'DatosDefectos' 'DatosDefectos'

    # PivotTables. A calculated field divides the SUMS, so PPM is weighted correctly.
    $sheet = $book.Worksheets.Add($book.Worksheets.Item(1))
    $sheet.Name = 'Analisis'
    $sheet.Range('A1').Value2 = 'Quality analysis - synthetic data'
    $sheet.Range('A1').Font.Bold = $true
    $sheet.Range('A1').Font.Size = 14

    $cache = $book.PivotCaches().Create(1, 'pqDatosInspecciones')
    $byLine = Add-Pivot $cache $sheet.Range('A3') 'pvtLinea' 'line_code'
    [void]$byLine.CalculatedFields().Add('PPM', '=qty_rejected/qty_inspected*1000000', $true)
    Add-Sum $byLine 'qty_inspected' 'Inspected' '#,##0'
    Add-Sum $byLine 'qty_rejected' 'Rejected' '#,##0'
    Add-Sum $byLine 'PPM' 'Internal PPM' '#,##0'

    $byWeek = Add-Pivot $cache $sheet.Range('G3') 'pvtSemana' 'iso_week'
    Add-Sum $byWeek 'qty_rejected' 'Rejected ' '#,##0'
    Add-Sum $byWeek 'PPM' 'Internal PPM ' '#,##0'

    $defectCache = $book.PivotCaches().Create(1, 'pqDatosDefectos')
    $byDefect = Add-Pivot $defectCache $sheet.Range('L3') 'pvtDefecto' 'defect_code'
    Add-Sum $byDefect 'defect_qty' 'Defects' '#,##0'
    $byDefect.PivotFields('defect_code').AutoSort(2, 'Defects')

    # Print the results so they can be compared with Python and SQL.
    "Raw rows: inspections=$($counts.DataBodyRange.Cells.Item(1, 2).Value2)" +
        " defects=$($counts.DataBodyRange.Cells.Item(2, 2).Value2)"
    "Accepted rows: inspections=$($inspections.ListRows.Count) defects=$($defects.ListRows.Count)"
    "Pivot totals: inspected=$($byLine.GetPivotData('Inspected').Value2)" +
        " rejected=$($byLine.GetPivotData('Rejected').Value2)" +
        " ppm=$($byLine.GetPivotData('Internal PPM').Value2)" +
        " defects=$($byDefect.GetPivotData('Defects').Value2)"

    # Save example paths so the shared file does not contain personal folders.
    $config.Range('B2').Value2 = 'C:\path\to\quality-reporting-automation\data\raw'
    $config.Range('B3').Value2 =
        'C:\path\to\quality-reporting-automation\data\processed\quality_report.xlsx'
    $book.RemovePersonalInformation = $true
    $sheet.Activate()
    $book.SaveAs($output, 51)
    "Saved: $output"
}
finally {
    if ($null -ne $book) { $book.Close($false) }
    $excel.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
