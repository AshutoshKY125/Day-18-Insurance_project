<#
.SYNOPSIS
    Create the six sample e-KYC applications (drawn ID cards and selfies) through the RUNNING services.

.DESCRIPTION
    Each sample is made by a different demo customer through the gateway: details, ID photo,
    liveness challenge, selfie, submit. The AI verification then runs in kyc-service.
    Images and form answers are also saved in data\sample-kyc\<key>\ for manual tests.
    Needs the demo orders first (.\scripts\seed-transactions.ps1): customers are taken from them.

    Safe to run twice: data\sample-kyc\manifest.json remembers what was created.

.EXAMPLE
    .\scripts\seed-kyc.ps1
.EXAMPLE
    .\scripts\seed-kyc.ps1 -Only K1,K2
#>
[CmdletBinding()]
param(
    [string]$Only = '',
    [switch]$FilesOnly
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

Write-Step 'Checking the services this seed needs'
$needed = @(8000, 8001, 8006, 8011)
$down = @($needed | Where-Object { -not (Test-ServiceHealth -Port $_) })
if ($down.Count -gt 0) {
    Write-Fail "Not running on port(s): $($down -join ', '). Start them with .\scripts\run-all.ps1"
    exit 1
}
Write-Ok 'gateway, auth, order and kyc services are up'

$svc = $Services | Where-Object Name -eq 'kyc-service'
$arguments = @('-m', 'app.samples.submit')
if ($Only) { $arguments += @('--only', $Only) }
if ($FilesOnly) { $arguments += '--files-only' }

Write-Step 'Creating sample KYC applications'
Push-Location $svc.Path
try {
    Invoke-Native { & $svc.Python @arguments } 'KYC seed'
} finally {
    Pop-Location
}
Write-Ok "Done. Files: $(Join-Path $RepoRoot 'data\sample-kyc')"
