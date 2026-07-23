$ErrorActionPreference = "Stop"

# Scan tracked runtime files and public delivery documents. Synthetic tests and
# internal plans/specs are exempt because they deliberately contain fake values
# and forbidden-pattern examples; this scanner is also exempt from its own rules.
$gitStartInfo = [System.Diagnostics.ProcessStartInfo]::new()
$gitStartInfo.FileName = "git"
$gitStartInfo.Arguments = "-c core.quotePath=false ls-files -z"
$gitStartInfo.WorkingDirectory = (Get-Location).Path
$gitStartInfo.UseShellExecute = $false
$gitStartInfo.RedirectStandardOutput = $true
$gitStartInfo.RedirectStandardError = $true
$gitStartInfo.StandardOutputEncoding = [System.Text.Encoding]::UTF8
$gitStartInfo.StandardErrorEncoding = [System.Text.Encoding]::UTF8

$gitProcess = [System.Diagnostics.Process]::Start($gitStartInfo)
$trackedOutput = $gitProcess.StandardOutput.ReadToEnd()
$gitError = $gitProcess.StandardError.ReadToEnd()
$gitProcess.WaitForExit()
if ($gitProcess.ExitCode -ne 0) {
    Write-Output "FAIL git-ls-files"
    exit 1
}
$trackedFiles = @($trackedOutput.Split([char]0) | Where-Object { $_.Length -gt 0 })

$findings = [System.Collections.Generic.List[string]]::new()
$simulationPath = "backend/app/services/simulation.py"
$syntheticPrefixes = @(
    "backend/tests/",
    "docs/superpowers/plans/",
    "docs/superpowers/specs/"
)
$rules = [ordered]@{
    "eth-send-raw-transaction" = "eth_sendRawTransaction"
    "send-raw-transaction" = "send_raw_transaction"
    "send-transaction-call" = "sendTransaction\("
    "ethers-wallet" = "ethers\.Wallet"
    "private-key-constructor" = "from_private_key"
    "private-key-assignment" = "PRIVATE_KEY="
    "seed-phrase-assignment" = "SEED_PHRASE="
    "keeperhub-credential-shape" = "kh_[A-Za-z0-9]"
}

foreach ($file in $trackedFiles) {
    $normalized = $file.Replace("\", "/")

    if ([System.IO.Path]::GetFileName($normalized) -eq ".env") {
        $findings.Add("$normalized [tracked-env]")
        continue
    }

    if ($normalized -eq "scripts/verify_no_direct_broadcast.ps1") {
        continue
    }

    $isSynthetic = $false
    foreach ($prefix in $syntheticPrefixes) {
        if ($normalized.StartsWith($prefix)) {
            $isSynthetic = $true
            break
        }
    }
    if ($isSynthetic) {
        continue
    }

    try {
        $content = [System.IO.File]::ReadAllText(
            (Join-Path (Get-Location) $file),
            [System.Text.Encoding]::UTF8
        )
    }
    catch {
        $findings.Add("$normalized [unreadable-tracked-file]")
        continue
    }

    foreach ($rule in $rules.GetEnumerator()) {
        if ($content -match $rule.Value) {
            $findings.Add("$normalized [$($rule.Key)]")
        }
    }

    if ($content -match "/api/execute/transfer" -and $normalized -ne $simulationPath) {
        $findings.Add("$normalized [rest-transfer-path-outside-simulation]")
    }
}

try {
    $simulationContent = [System.IO.File]::ReadAllText(
        (Join-Path (Get-Location) $simulationPath),
        [System.Text.Encoding]::UTF8
    )
}
catch {
    $findings.Add("$simulationPath [unreadable-simulation-client]")
    $simulationContent = ""
}

if ($simulationContent) {
    if ($simulationContent -notmatch '"simulate"\s*:\s*True') {
        $findings.Add("$simulationPath [missing-strict-simulate-true]")
    }
    if ($simulationContent -match '(?im)\b(?:client|httpx)\.(?:get|put|patch|delete|request)\s*\(') {
        $findings.Add("$simulationPath [rest-status-or-broadcast-helper]")
    }
    if ($simulationContent -match '(?im)^\s*async\s+def\s+(?:(?:get|poll|fetch)_[A-Za-z_]*(?:status|execution)|(?:status|execution)_[A-Za-z_]*(?:poll|request))\s*\(|\bbroadcast\b') {
        $findings.Add("$simulationPath [rest-status-or-broadcast-helper]")
    }
    $postCalls = [regex]::Matches($simulationContent, '(?im)\bclient\.post\s*\([^\r\n]*\)')
    foreach ($postCall in $postCalls) {
        if ($postCall.Value -notmatch 'json\s*=\s*body') {
            $findings.Add("$simulationPath [rest-request-without-verified-simulation-body]")
        }
    }
}

if ($findings.Count -gt 0) {
    $findings | Sort-Object -Unique | ForEach-Object { Write-Output $_ }
    Write-Output "FAIL safety-boundary-scan"
    exit 1
}

Write-Output "PASS safety-boundary-scan (runtime and public docs scanned; synthetic tests/internal plans/specs exempt)"
