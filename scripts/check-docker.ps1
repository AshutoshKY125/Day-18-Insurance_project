<#
.SYNOPSIS
    Quick end-to-end check of the Docker stack (docker compose up must be running).

.DESCRIPTION
    Every container's /ready, then one real request per feature through the gateway, and the
    frontend's security headers. Written to run in Windows PowerShell 5.1 AND PowerShell 7
    (CI runs it on Linux), so it uses only cmdlets that behave the same in both.
    For the full 70-check test use .\scripts\smoke-test.ps1.

.EXAMPLE
    docker compose up --build -d --wait
    .\scripts\check-docker.ps1
#>
[CmdletBinding()]
param(
    # Where the published ports are. 127.0.0.1 normally; another name only for testing
    # this script from inside a container (e.g. host.docker.internal).
    [string]$HostName = '127.0.0.1'
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$failures = 0
function Assert-Check {
    param([string]$Name, [scriptblock]$Test)
    try {
        $detail = & $Test
        Write-Ok "$Name $detail"
    } catch {
        $script:failures++
        Write-Fail "$Name - $($_.Exception.Message)"
    }
}

$gateway = "http://${HostName}:8000"

Write-Step 'Every service is ready (database reachable)'
foreach ($svc in $Services) {
    # A service without a Dockerfile is not in docker-compose.yml yet (policy-search-service).
    if (-not (Test-Path (Join-Path $RepoRoot "services\$($svc.Name)\Dockerfile"))) { continue }
    $path = if ($svc.Name -eq 'api-gateway') { '/health' } else { '/ready' }
    Assert-Check $svc.Name { $null = Invoke-RestMethod "http://${HostName}:$($svc.Port)$path" -TimeoutSec 5 }
}

Write-Step 'One request per feature, through the gateway'
Assert-Check 'catalogue: 4 insurance categories' {
    # Assign first, THEN count: PS 5.1 emits a JSON array as ONE pipeline object, so
    # @(Invoke-RestMethod ...) would be a 1-element array there (PS 7 enumerates it).
    $categories = Invoke-RestMethod "$gateway/api/v1/catalogue/categories" -TimeoutSec 10
    if ($categories.Count -ne 4) { throw "got $($categories.Count)" }
}
Assert-Check 'vehicle check: MH12AB1234 has a status' {
    $status = Invoke-RestMethod "$gateway/api/v1/vehicles/MH12AB1234/insurance-status" -TimeoutSec 10
    if (-not $status.status) { throw 'no status in the response' }
    "($($status.status_label))"
}
$token = $null
Assert-Check 'login: demo user receives a token' {
    $body = @{ email = 'demo@insurewise.in'; password = 'Password@123' } | ConvertTo-Json
    $login = Invoke-RestMethod "$gateway/api/v1/auth/login" -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 10
    $script:token = $login.tokens.access_token
    if (-not $script:token) { throw 'no access token' }
}
Assert-Check 'orders: logged-in list works' {
    $orders = Invoke-RestMethod "$gateway/api/v1/orders" -Headers @{ Authorization = "Bearer $token" } -TimeoutSec 10
    "($($orders.total) orders)"
}
Assert-Check 'advisor: a plan is computed' {
    # Rs 12 lakh a year, Rs 40,000 a month (money is always integer paise).
    $answers = @{ age = 30; annual_income_paise = 120000000; monthly_expenses_paise = 4000000 } | ConvertTo-Json
    $plan = Invoke-RestMethod "$gateway/api/v1/advisor/plans" -Method Post -Body $answers -ContentType 'application/json' -TimeoutSec 15
    if (-not $plan.headline) { throw 'no headline' }
}

Write-Step 'Frontend (nginx)'
Assert-Check 'serves the app with a Content-Security-Policy' {
    $page = Invoke-WebRequest "http://${HostName}:5173/orders/123" -UseBasicParsing -TimeoutSec 10
    if ($page.Content -notmatch '<div id="root">') { throw 'index.html not served for a client-side route' }
    if (-not $page.Headers['Content-Security-Policy']) { throw 'no Content-Security-Policy header' }
}

Write-Step 'Summary'
if ($failures -gt 0) {
    Write-Fail "$failures check(s) failed."
    exit 1
}
Write-Ok 'Docker stack is healthy.'
