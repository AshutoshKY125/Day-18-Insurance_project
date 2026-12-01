<#
.SYNOPSIS
    Export the OpenAPI (Swagger) document of every FastAPI service to docs\api\<service>.json.

.DESCRIPTION
    FastAPI generates the API contract from the code (routes + Pydantic schemas). Committing
    it lets reviewers see API changes in a diff and lets anyone read the API on GitHub without
    running anything. Flask services and the gateway's proxy have no generated contract; see
    docs\api\README.md. Run it again after changing an endpoint.

.EXAMPLE
    .\scripts\export-openapi.ps1
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$outDir = Join-Path $RepoRoot 'docs\api'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$exporter = Join-Path $PSScriptRoot 'export_openapi.py'

Write-Step 'Exporting OpenAPI documents'
# The gateway only proxies (its catch-all route is hidden from the schema), so skip it.
foreach ($svc in @(Get-ExistingServices | Where-Object { $_.Framework -eq 'fastapi' -and $_.Name -ne 'api-gateway' })) {
    if (-not (Test-Path $svc.Python)) {
        Write-Warn "$($svc.Name): no venv - run .\scripts\setup.ps1 first"
        continue
    }
    Push-Location $svc.Path
    try {
        $target = Join-Path $outDir "$($svc.Name).json"
        Invoke-Native { & $svc.Python $exporter $target } "Exporting $($svc.Name)"
    } finally { Pop-Location }
}
Write-Ok "specs written to $outDir"
