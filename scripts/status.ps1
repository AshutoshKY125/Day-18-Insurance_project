<#
.SYNOPSIS
    Show which InsureWise services are up, using their /health and /ready endpoints.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$rows = foreach ($svc in $Services) {
    $exists = Test-Path (Join-Path $svc.Path 'requirements.txt')
    $health = 'not built'
    $ready = '-'
    if ($exists) {
        $health = 'DOWN'
        if (Test-ServiceHealth -Port $svc.Port) {
            $health = 'UP'
            try {
                $r = Invoke-RestMethod -Uri "http://127.0.0.1:$($svc.Port)/ready" -TimeoutSec 3
                $ready = $r.status
            } catch {
                $ready = 'not_ready'
            }
        }
    }
    [pscustomobject]@{
        Service = $svc.Name
        Port    = $svc.Port
        Health  = $health
        Ready   = $ready
        Docs    = $(if ($health -eq 'UP' -and $svc.Framework -eq 'fastapi') { "http://127.0.0.1:$($svc.Port)/docs" } else { '' })
    }
}

if (Test-UsesAzurite) {
    $rows = @($rows) + [pscustomobject]@{
        Service = 'azurite (blob storage)'
        Port    = $AzuritePort
        Health  = $(if (Test-PortOpen -Port $AzuritePort) { 'UP' } else { 'DOWN' })
        Ready   = '-'
        Docs    = ''
    }
}

$rows | Format-Table -AutoSize
