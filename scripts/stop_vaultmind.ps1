$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$runtimeRoot = Join-Path $repoRoot ".vaultmind-runtime"
$statePath = Join-Path $runtimeRoot "processes.json"

function Stop-RecordedProcess {
    param(
        [string]$Label,
        $Record
    )
    if (-not $Record) {
        Write-Host "$Label was reused and was not started by this launcher."
        return
    }
    $process = Get-Process -Id ([int]$Record.pid) -ErrorAction SilentlyContinue
    if (-not $process) {
        Write-Host "$Label is already stopped."
        return
    }
    $actualStart = $process.StartTime.ToUniversalTime().ToString("o")
    if ($process.ProcessName -ne [string]$Record.name -or $actualStart -ne [string]$Record.started_at_utc) {
        Write-Warning "$Label PID now belongs to a different process; it will not be stopped."
        return
    }
    Stop-Process -Id $process.Id -Force
    Write-Host "$Label stopped." -ForegroundColor Green
}

if (-not (Test-Path -LiteralPath $statePath -PathType Leaf)) {
    Write-Host "No VaultMind launcher state was found. Nothing to stop."
    exit 0
}

$state = Get-Content -LiteralPath $statePath -Encoding UTF8 -Raw | ConvertFrom-Json
Stop-RecordedProcess -Label "Frontend" -Record $state.frontend
Stop-RecordedProcess -Label "Backend" -Record $state.backend
Remove-Item -LiteralPath $statePath -Force
Write-Host "VaultMind launcher processes are stopped."
