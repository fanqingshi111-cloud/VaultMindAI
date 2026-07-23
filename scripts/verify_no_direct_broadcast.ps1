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
    if ($simulationContent -match '(?im)^\s*async\s+def\s+(?:(?:get|poll|fetch)_[A-Za-z_]*(?:status|execution)|(?:status|execution)_[A-Za-z_]*(?:poll|request))\s*\(|\bbroadcast\b') {
        $findings.Add("$simulationPath [rest-status-or-broadcast-helper]")
    }
    if ($simulationContent -match '(?i)\b(?:requests|aiohttp|urllib(?:3)?|websockets|socket)\b') {
        $findings.Add("$simulationPath [alternate-network-client]")
    }

    # A multiline-safe syntactic allowlist: the source may contain exactly one
    # .post member reference and one httpx.AsyncClient construction. The sole
    # post call must be the simulation body's exact client.post invocation.
    $methodCalls = [regex]::Matches(
        $simulationContent,
        '(?is)\b(?<receiver>[A-Za-z_][A-Za-z0-9_\.]*)\s*\.\s*(?<method>post|get|put|patch|delete|request|send|stream)\s*\('
    )
    $httpCalls = @(
        $methodCalls | Where-Object {
            $_.Groups["method"].Value -ne "get" -or
            $_.Groups["receiver"].Value -ne "payload"
        }
    )
    $allowedSimulationCalls = [regex]::Matches(
        $simulationContent,
        '(?is)\bclient\s*\.\s*post\s*\(\s*url\s*,\s*json\s*=\s*body\s*,?\s*\)'
    )
    if ($httpCalls.Count -ne 1) {
        $findings.Add("$simulationPath [unexpected-rest-http-call-count]")
    }

    $postMemberReferences = [regex]::Matches(
        $simulationContent,
        '(?is)\.\s*post\b'
    )
    if ($postMemberReferences.Count -ne 1) {
        $findings.Add("$simulationPath [unexpected-post-member-reference-count]")
    }

    $asyncClientConstructions = [regex]::Matches(
        $simulationContent,
        '(?is)\bhttpx\s*\.\s*AsyncClient\s*\('
    )
    if ($asyncClientConstructions.Count -ne 1) {
        $findings.Add("$simulationPath [unexpected-httpx-async-client-count]")
    }

    $allowedHttpxMembers = @(
        "AsyncBaseTransport",
        "AsyncClient",
        "TimeoutException",
        "ConnectError",
        "HTTPError",
        "Response"
    )
    $httpxMemberReferences = [regex]::Matches(
        $simulationContent,
        '(?is)\bhttpx\s*\.\s*(?<member>[A-Za-z_][A-Za-z0-9_]*)\b'
    )
    foreach ($httpxMemberReference in $httpxMemberReferences) {
        $member = $httpxMemberReference.Groups["member"].Value
        if ($allowedHttpxMembers -notcontains $member) {
            $findings.Add("$simulationPath [unapproved-httpx-member-$member]")
        }
    }

    if ($simulationContent -match '(?is)\b(?:getattr|setattr|__getattribute__)\s*\(') {
        $findings.Add("$simulationPath [dynamic-attribute-access]")
    }

    if ($allowedSimulationCalls.Count -ne 1) {
        $findings.Add("$simulationPath [rest-request-not-exact-client-post]")
    }
}

if ($findings.Count -gt 0) {
    $findings | Sort-Object -Unique | ForEach-Object { Write-Output $_ }
    Write-Output "FAIL safety-boundary-scan"
    exit 1
}

Write-Output "PASS safety-boundary-scan (runtime and public docs scanned; synthetic tests/internal plans/specs exempt)"
