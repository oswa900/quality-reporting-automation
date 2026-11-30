# Runs the pipeline for Task Scheduler or Power Automate Desktop.
# It saves a log and returns the pipeline's exit code:
#   0 = success, 1 = failure, 2 = some rows are in quarantine
# If another run is active, it returns 1 and does not start a second run.
param([switch]$NoDb)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$logFolder = Join-Path $root 'data\processed\logs'
$exitCode = 1
$hasLock = $false

# File triggers can fire more than once. A mutex is a lock shared by all
# PowerShell processes in the same Windows session.
$mutex = New-Object System.Threading.Mutex($false, 'Local\QualityReportingPipeline')
try {
    try { $hasLock = $mutex.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] {
        $hasLock = $true  # the previous process stopped without releasing the lock
    }

    if (-not $hasLock) {
        Write-Output 'Another run is active. This run did not start.'
    }
    elseif (-not (Test-Path -LiteralPath $python)) {
        Write-Output 'The .venv folder is missing. Follow the setup steps in README.md.'
    }
    else {
        [void](New-Item -ItemType Directory -Path $logFolder -Force)
        $name = Get-Date -Format 'yyyyMMdd_HHmmss'
        $log = Join-Path $logFolder "$name.log"
        $arguments = @('-m', 'quality_reporting.pipeline')
        if ($NoDb) { $arguments += '--no-db' }

        # Python writes its log messages to the standard error stream.
        $process = Start-Process -FilePath $python -ArgumentList $arguments `
            -WorkingDirectory $root -NoNewWindow -Wait -PassThru `
            -RedirectStandardError $log
        $exitCode = $process.ExitCode
        Write-Output "Exit code: $exitCode. Log: $log"
    }
}
catch {
    Write-Output "The pipeline could not start: $($_.Exception.Message)"
}
finally {
    if ($hasLock) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
exit $exitCode
