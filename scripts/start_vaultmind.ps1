param(
    [switch]$NoBrowser,
    [switch]$EnableLive
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot "backend"
$frontendRoot = Join-Path $repoRoot "frontend"
$runtimeRoot = Join-Path $repoRoot ".vaultmind-runtime"
$logRoot = Join-Path $runtimeRoot "logs"
$statePath = Join-Path $runtimeRoot "processes.json"
$frontendUrl = "http://127.0.0.1:5173/"
$backendHealthUrl = "http://127.0.0.1:8000/health"
$expectedLiveEnabled = [bool]$EnableLive
$liveModeLabel = if ($expectedLiveEnabled) { "ENABLED - Sepolia test ETH can move" } else { "disabled" }

function Get-BackendHealth {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $backendHealthUrl -TimeoutSec 2
        $payload = $response.Content | ConvertFrom-Json
        if ($response.StatusCode -eq 200 -and $payload.status -eq "ok") {
            return $payload
        }
        return $null
    }
    catch {
        return $null
    }
}

function Test-BackendReady {
    $health = Get-BackendHealth
    return $null -ne $health -and $health.live_enabled -eq $expectedLiveEnabled
}

function Test-FrontendReady {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $frontendUrl -TimeoutSec 2
        return $response.StatusCode -eq 200 -and $response.Content.Contains("<title>VaultMind Control Surface</title>")
    }
    catch {
        return $false
    }
}

function Wait-ServiceReady {
    param(
        [scriptblock]$ReadyCheck,
        [int]$TimeoutSeconds = 30
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        if (& $ReadyCheck) {
            return $true
        }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $deadline)
    return $false
}

function Get-ProcessRecord {
    param([System.Diagnostics.Process]$Process)
    return [ordered]@{
        pid = $Process.Id
        name = $Process.ProcessName
        started_at_utc = $Process.StartTime.ToUniversalTime().ToString("o")
    }
}

$python = Get-Command python -ErrorAction SilentlyContinue
$node = Get-Command node -ErrorAction SilentlyContinue
$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $python) { throw "Python was not found in PATH." }
if (-not $node) { throw "Node.js was not found in PATH." }
if (-not $npm) { throw "npm was not found in PATH." }
if (-not (Test-Path -LiteralPath (Join-Path $backendRoot ".env") -PathType Leaf)) {
    throw "backend\.env is missing. Configure KeeperHub before starting VaultMind."
}

$viteEntry = Join-Path $frontendRoot "node_modules\vite\bin\vite.js"
if (-not (Test-Path -LiteralPath $viteEntry -PathType Leaf)) {
    Write-Host "Installing locked frontend dependencies..." -ForegroundColor Cyan
    Push-Location $frontendRoot
    try {
        & $npm.Source ci
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed with exit code $LASTEXITCODE." }
    }
    finally {
        Pop-Location
    }
}

New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
$backendProcess = $null
$frontendProcess = $null

$existingHealth = Get-BackendHealth
if (-not (Test-Path -LiteralPath $statePath -PathType Leaf) -and $existingHealth) {
    if ($expectedLiveEnabled) {
        throw "An unmanaged VaultMind backend already uses port 8000. Stop it before using the live demo launcher."
    }
    if ($existingHealth.live_enabled -eq $true) {
        throw "An unmanaged VaultMind backend already has live execution enabled on port 8000. Stop it before using the safe launcher."
    }
}

if (Test-Path -LiteralPath $statePath -PathType Leaf) {
    if ((Test-BackendReady) -and (Test-FrontendReady)) {
        Write-Host "VaultMind is already running from this launcher." -ForegroundColor Green
        Write-Host "Frontend: $frontendUrl"
        Write-Host "Live execution: $liveModeLabel"
        if (-not $NoBrowser) {
            Start-Process $frontendUrl
        }
        exit 0
    }
    Write-Host "Cleaning stale launcher state before startup." -ForegroundColor DarkYellow
    & (Join-Path $PSScriptRoot "stop_vaultmind.ps1")
}

$remainingHealth = Get-BackendHealth
if ($remainingHealth -and $expectedLiveEnabled) {
    throw "An unmanaged VaultMind backend remains on port 8000. Stop it before using the live demo launcher."
}
if ($remainingHealth -and $remainingHealth.live_enabled -eq $true) {
    throw "A live-enabled unmanaged backend remains on port 8000. Stop it before continuing."
}

try {
    if (Test-BackendReady) {
        Write-Host "Backend is already available on port 8000; reusing it." -ForegroundColor DarkYellow
    }
    else {
        $env:KEEPERHUB_LIVE_ENABLED = if ($expectedLiveEnabled) { "true" } else { "false" }
        $backendProcess = Start-Process `
            -FilePath $python.Source `
            -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000") `
            -WorkingDirectory $backendRoot `
            -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $logRoot "backend.out.log") `
            -RedirectStandardError (Join-Path $logRoot "backend.err.log") `
            -PassThru
        if (-not (Wait-ServiceReady -ReadyCheck { Test-BackendReady })) {
            throw "Backend did not become ready. See .vaultmind-runtime\logs\backend.err.log."
        }
    }

    if (Test-FrontendReady) {
        Write-Host "Frontend is already available on port 5173; reusing it." -ForegroundColor DarkYellow
    }
    else {
        $frontendProcess = Start-Process `
            -FilePath $node.Source `
            -ArgumentList @($viteEntry, "--host", "127.0.0.1", "--port", "5173") `
            -WorkingDirectory $frontendRoot `
            -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $logRoot "frontend.out.log") `
            -RedirectStandardError (Join-Path $logRoot "frontend.err.log") `
            -PassThru
        if (-not (Wait-ServiceReady -ReadyCheck { Test-FrontendReady })) {
            throw "Frontend did not become ready. See .vaultmind-runtime\logs\frontend.err.log."
        }
    }

    $state = [ordered]@{
        created_at_utc = (Get-Date).ToUniversalTime().ToString("o")
        live_enabled = $expectedLiveEnabled
        backend = if ($backendProcess) { Get-ProcessRecord -Process $backendProcess } else { $null }
        frontend = if ($frontendProcess) { Get-ProcessRecord -Process $frontendProcess } else { $null }
    }
    $state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $statePath -Encoding UTF8

    Write-Host "VaultMind is ready." -ForegroundColor Green
    Write-Host "Frontend: $frontendUrl"
    Write-Host "Live execution: $liveModeLabel"
    if (-not $NoBrowser) {
        Start-Process $frontendUrl
    }
}
catch {
    if ($frontendProcess -and -not $frontendProcess.HasExited) {
        Stop-Process -Id $frontendProcess.Id -Force -ErrorAction SilentlyContinue
    }
    if ($backendProcess -and -not $backendProcess.HasExited) {
        Stop-Process -Id $backendProcess.Id -Force -ErrorAction SilentlyContinue
    }
    throw
}
