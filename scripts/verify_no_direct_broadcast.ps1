$ErrorActionPreference = "Stop"

$trackedFiles = @(& git ls-files)
if ($LASTEXITCODE -ne 0) {
    Write-Output "FAIL git-ls-files"
    exit 1
}

$findings = [System.Collections.Generic.List[string]]::new()

foreach ($file in $trackedFiles) {
    $normalized = $file.Replace("\", "/")

    if ([System.IO.Path]::GetFileName($normalized) -eq ".env") {
        $findings.Add("$normalized [tracked-env]")
    }

    if ($normalized -eq "scripts/verify_no_direct_broadcast.ps1") {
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

    if ($content -match "kh_[A-Za-z0-9]") {
        $findings.Add("$normalized [keeperhub-credential-shape]")
    }

    $isDocumentation = (
        $normalized.StartsWith("docs/") -or
        $normalized.StartsWith("准备工作/")
    )
    if ($isDocumentation) {
        continue
    }

    $rules = [ordered]@{
        "eth-send-raw-transaction" = "eth_sendRawTransaction"
        "send-raw-transaction" = "send_raw_transaction"
        "send-transaction-call" = "sendTransaction\("
        "ethers-wallet" = "ethers\.Wallet"
        "private-key-constructor" = "from_private_key"
        "private-key-assignment" = "PRIVATE_KEY="
        "seed-phrase-assignment" = "SEED_PHRASE="
    }

    foreach ($rule in $rules.GetEnumerator()) {
        if ($content -match $rule.Value) {
            $findings.Add("$normalized [$($rule.Key)]")
        }
    }
}

if ($findings.Count -gt 0) {
    $findings | Sort-Object -Unique | ForEach-Object { Write-Output $_ }
    Write-Output "FAIL safety-boundary-scan"
    exit 1
}

Write-Output "PASS safety-boundary-scan"
