<#
.SYNOPSIS
    Fill every service's own database with reproducible dummy data.

.DESCRIPTION
    Each service owns a seed script (python -m app.seed) that writes only to its own
    database. They run in dependency order (SeedOrder in _common.ps1): users before
    orders, products before orders, and so on.

    -Reset wipes the service's own tables first, which gives a clean, identical dataset
    every time (the random generators use a fixed seed of 42).

.EXAMPLE
    .\scripts\seed-all.ps1 -Reset
#>
[CmdletBinding()]
param(
    [string[]]$Only,
    [switch]$Reset
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$targets = @(Get-ExistingServices -Only $Only |
    Where-Object { $_.SeedOrder -gt 0 -and (Test-Path (Join-Path $_.Path 'app\seed.py')) } |
    Sort-Object { $_.SeedOrder })

if ($targets.Count -eq 0) {
    Write-Warn 'No service has a seed script yet.'
    return
}

foreach ($svc in $targets) {
    Write-Step "Seeding $($svc.Name)"
    Push-Location $svc.Path
    try {
        $seedArgs = @('-m', 'app.seed')
        if ($Reset) { $seedArgs += '--reset' }
        Invoke-Native { & $svc.Python @seedArgs } "Seeding $($svc.Name)"
        Write-Ok 'done'
    } finally { Pop-Location }
}

Write-Step 'Dummy data ready. Demo logins use password: Password@123'
