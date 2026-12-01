<#
.SYNOPSIS
    Lint, format-check and test the shared library, every service and the frontend.

.DESCRIPTION
    Runs, for each Python component:
        ruff check .            (lint: bugs, style, security smells)
        ruff format --check .   (formatting: fails if a file would be reformatted)
        pytest -q --cov         (tests with coverage)
    and for the frontend: eslint, prettier --check and vitest.
    Prints a summary table and exits with code 1 if anything failed, so the same script
    can be used later by a CI pipeline (GitHub Actions).

.EXAMPLE
    .\scripts\test-all.ps1
.EXAMPLE
    .\scripts\test-all.ps1 -Only auth-service
#>
[CmdletBinding()]
param(
    [string[]]$Only,
    [switch]$NoFrontend
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$results = New-Object System.Collections.Generic.List[object]

function Invoke-Check {
    param([string]$Component, [string]$Check, [scriptblock]$Command)
    & $Command
    $passed = ($LASTEXITCODE -eq 0)
    $results.Add([pscustomobject]@{ Component = $Component; Check = $Check; Result = $(if ($passed) { 'PASS' } else { 'FAIL' }) })
}

function Test-PythonComponent {
    param([string]$Name, [string]$Path, [string]$Python, [string]$CovTarget)
    Write-Step $Name
    if (-not (Test-Path $Python)) {
        Write-Warn 'no venv - run .\scripts\setup.ps1 first'
        $results.Add([pscustomobject]@{ Component = $Name; Check = 'setup'; Result = 'SKIP' })
        return
    }
    Push-Location $Path
    try {
        Invoke-Check $Name 'ruff check'  { & $Python -m ruff check . }
        Invoke-Check $Name 'ruff format' { & $Python -m ruff format --check . }
        Invoke-Check $Name 'pytest'      { & $Python -m pytest -q "--cov=$CovTarget" --cov-report=term }
    } finally { Pop-Location }
}

if (-not $Only) {
    Test-PythonComponent -Name 'insurewise-common' -Path $CommonLibPath `
        -Python (Join-Path $CommonLibPath '.venv\Scripts\python.exe') -CovTarget 'insurewise_common'
}

foreach ($svc in @(Get-ExistingServices -Only $Only)) {
    Test-PythonComponent -Name $svc.Name -Path $svc.Path -Python $svc.Python -CovTarget 'app'
}

if ((-not $NoFrontend) -and (-not $Only) -and (Test-FrontendExists)) {
    Write-Step 'frontend'
    Push-Location $FrontendPath
    try {
        Invoke-Check 'frontend' 'eslint'   { npm run --silent lint }
        Invoke-Check 'frontend' 'prettier' { npm run --silent format:check }
        Invoke-Check 'frontend' 'vitest'   { npm run --silent test -- --run }
    } finally { Pop-Location }
}

Write-Step 'Summary'
$results | Format-Table -AutoSize | Out-String | Write-Host

$failed = @($results | Where-Object { $_.Result -eq 'FAIL' })
if ($failed.Count -gt 0) {
    Write-Fail "$($failed.Count) check(s) failed."
    exit 1
}
Write-Ok 'All checks passed.'
