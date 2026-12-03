<#
.SYNOPSIS
    Stop everything started by run-all.ps1.

.DESCRIPTION
    Closing a window is not enough: uvicorn --reload and the Flask debugger start child
    processes. "taskkill /T" kills the whole process tree. As a safety net, anything still
    listening on an InsureWise port is stopped as well.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$pidFile = Join-Path $RunDir 'pids.json'
if (Test-Path $pidFile) {
    $saved = Get-Content $pidFile -Raw | ConvertFrom-Json
    foreach ($prop in $saved.PSObject.Properties) {
        if (Get-Process -Id $prop.Value -ErrorAction SilentlyContinue) {
            & taskkill.exe /PID $prop.Value /T /F | Out-Null
            Write-Ok "$($prop.Name) stopped (PID $($prop.Value))"
        }
    }
    Remove-Item $pidFile
}

$ports = @($Services | ForEach-Object { $_.Port }) + $FrontendPort + $AzuritePort
foreach ($port in $ports) {
    $listeners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($conn in $listeners) {
        & taskkill.exe /PID $conn.OwningProcess /T /F | Out-Null
        Write-Ok "stopped leftover process on port $port (PID $($conn.OwningProcess))"
    }
}

Write-Step 'All InsureWise processes stopped.'
