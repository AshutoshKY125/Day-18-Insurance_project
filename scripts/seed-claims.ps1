<#
.SYNOPSIS
    Create the seven sample claims (fake proof PDFs) through the RUNNING services.

.DESCRIPTION
    Each sample claim is made on a real demo policy, by its owner, through the gateway:
    create the claim, upload its PDFs, submit. The AI assessment then runs in claims-service.
    The PDFs and form answers are also saved in data\sample-claims\<key>\ for manual tests.
    Needs the demo orders first (.\scripts\seed-transactions.ps1).

    Safe to run twice: data\sample-claims\manifest.json remembers what was created.

.EXAMPLE
    .\scripts\seed-claims.ps1
.EXAMPLE
    .\scripts\seed-claims.ps1 -Only H1,M1 -Draft
#>
[CmdletBinding()]
param(
    [string]$Only = '',
    [switch]$Draft,
    [switch]$FilesOnly
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

Write-Step 'Checking the services this seed needs'
$needed = @(8000, 8001, 8006, 8010)
$down = @($needed | Where-Object { -not (Test-ServiceHealth -Port $_) })
if ($down.Count -gt 0) {
    Write-Fail "Not running on port(s): $($down -join ', '). Start them with .\scripts\run-all.ps1"
    exit 1
}
Write-Ok 'gateway, auth, order and claims services are up'

$svc = $Services | Where-Object Name -eq 'claims-service'
$arguments = @('-m', 'app.samples.submit')
if ($Only) { $arguments += @('--only', $Only) }
if ($Draft) { $arguments += '--draft' }
if ($FilesOnly) { $arguments += '--files-only' }

Write-Step 'Creating sample claims'
Push-Location $svc.Path
try {
    Invoke-Native { & $svc.Python @arguments } 'Claim seed'
} finally {
    Pop-Location
}
Write-Ok "Done. Files: $(Join-Path $RepoRoot 'data\sample-claims')"
