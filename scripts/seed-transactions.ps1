<#
.SYNOPSIS
    Create demo orders, payments and emails through the RUNNING services.

.DESCRIPTION
    Orders, payments and notifications live in three databases that must agree, so this
    seed goes through the real APIs (see scripts\seed_transactions.py for the reasoning).
    Start the services first with .\scripts\run-all.ps1.

    Safe to run twice: the same Idempotency-Keys return the existing orders.

.EXAMPLE
    .\scripts\seed-transactions.ps1
.EXAMPLE
    .\scripts\seed-transactions.ps1 -Count 20
#>
[CmdletBinding()]
param([int]$Count = 100)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

Write-Step 'Checking the services this seed needs'
$needed = @(8001, 8002, 8006, 8007, 8008)
$down = @($needed | Where-Object { -not (Test-ServiceHealth -Port $_) })
if ($down.Count -gt 0) {
    Write-Fail "Not running on port(s): $($down -join ', '). Start them with .\scripts\run-all.ps1"
    exit 1
}
Write-Ok 'auth, catalogue, order, payment and notification services are up'

$python = Join-Path $RepoRoot 'services\order-service\.venv\Scripts\python.exe'
Write-Step "Creating $Count demo orders"
Invoke-Native { & $python (Join-Path $PSScriptRoot 'seed_transactions.py') --count $Count } 'Transaction seed'
