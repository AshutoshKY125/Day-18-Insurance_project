<#
.SYNOPSIS
    Start every existing InsureWise service (and the frontend), each in its own window.

.DESCRIPTION
    Each service gets a separate PowerShell window titled "<name> :<port>" so its logs are
    easy to find. Process IDs are saved to .run\pids.json so stop-all.ps1 can close them.
    The script then waits until every service answers GET /health.

    FastAPI services run with:  python -m uvicorn app.main:app --reload
    Flask services run with:    python -m flask --app app.main run --debug
    (--reload / --debug restart the server automatically when you save a file.)

.EXAMPLE
    .\scripts\run-all.ps1
.EXAMPLE
    .\scripts\run-all.ps1 -Only auth-service,api-gateway -NoFrontend
#>
[CmdletBinding()]
param(
    [string[]]$Only,
    [switch]$NoFrontend,
    [int]$WaitSeconds = 40
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$services = @(Get-ExistingServices -Only $Only)
if ($services.Count -eq 0 -and -not (Test-FrontendExists)) {
    Write-Warn 'Nothing to run yet: no services or frontend exist.'
    return
}

New-Item -ItemType Directory -Force -Path $RunDir | Out-Null
$pids = @{}

# Blob storage emulator first: the analyzer and order-service store files in it.
if ((-not $Only) -and (Test-UsesAzurite)) {
    $azuriteExe = Join-Path $AzuritePath 'node_modules\.bin\azurite-blob.cmd'
    if (Test-PortOpen -Port $AzuritePort) {
        Write-Warn "azurite: something already listens on port $AzuritePort - skipped."
    } elseif (-not (Test-Path $azuriteExe)) {
        Write-Warn 'azurite: not installed. Run .\scripts\setup.ps1 (file storage stays off until then).'
    } else {
        New-Item -ItemType Directory -Force -Path $AzuriteData | Out-Null
        $serverCmd = "& '$azuriteExe' --blobHost 127.0.0.1 --blobPort $AzuritePort --location '$AzuriteData' --skipApiVersionCheck"
        $command = "`$Host.UI.RawUI.WindowTitle = 'azurite :$AzuritePort'; $serverCmd"
        $proc = Start-Process -FilePath 'powershell.exe' `
            -ArgumentList @('-NoExit', '-NoProfile', '-Command', $command) `
            -WorkingDirectory $AzuritePath -PassThru
        $pids['azurite'] = $proc.Id
        Write-Ok "azurite :$AzuritePort started (window PID $($proc.Id))"
    }
}

foreach ($svc in $services) {
    if (-not (Test-Path $svc.Python)) {
        Write-Warn "$($svc.Name): no venv. Run .\scripts\setup.ps1 first."
        continue
    }
    if (Test-ServiceHealth -Port $svc.Port) {
        Write-Warn "$($svc.Name): something already answers on port $($svc.Port) - skipped."
        continue
    }

    if ($svc.Framework -eq 'flask') {
        $serverCmd = "& '$($svc.Python)' -m flask --app app.main run --host 127.0.0.1 --port $($svc.Port) --debug"
    } else {
        $serverCmd = "& '$($svc.Python)' -m uvicorn app.main:app --host 127.0.0.1 --port $($svc.Port) --reload"
    }
    $title = "$($svc.Name) :$($svc.Port)"
    $command = "`$Host.UI.RawUI.WindowTitle = '$title'; $serverCmd"

    $proc = Start-Process -FilePath 'powershell.exe' `
        -ArgumentList @('-NoExit', '-NoProfile', '-Command', $command) `
        -WorkingDirectory $svc.Path -PassThru
    $pids[$svc.Name] = $proc.Id
    Write-Ok "$title started (window PID $($proc.Id))"
}

if ((-not $NoFrontend) -and (-not $Only) -and (Test-FrontendExists)) {
    $command = "`$Host.UI.RawUI.WindowTitle = 'frontend :$FrontendPort'; npm run dev"
    $proc = Start-Process -FilePath 'powershell.exe' `
        -ArgumentList @('-NoExit', '-NoProfile', '-Command', $command) `
        -WorkingDirectory $FrontendPath -PassThru
    $pids['frontend'] = $proc.Id
    Write-Ok "frontend :$FrontendPort started (window PID $($proc.Id))"
}

# Merge with PIDs from an earlier run so stop-all.ps1 can still find those windows.
$pidFile = Join-Path $RunDir 'pids.json'
if (Test-Path $pidFile) {
    $old = Get-Content $pidFile -Raw | ConvertFrom-Json
    foreach ($prop in $old.PSObject.Properties) {
        if (-not $pids.ContainsKey($prop.Name)) { $pids[$prop.Name] = $prop.Value }
    }
}
$pids | ConvertTo-Json | Set-Content -Path $pidFile -Encoding ASCII

Write-Step "Waiting up to $WaitSeconds s for health checks"
$deadline = (Get-Date).AddSeconds($WaitSeconds)
$pending = [System.Collections.ArrayList]@($services)
while ($pending.Count -gt 0 -and (Get-Date) -lt $deadline) {
    foreach ($svc in @($pending)) {
        if (Test-ServiceHealth -Port $svc.Port) {
            # Only FastAPI generates interactive docs; Flask services document endpoints in README.
            $hint = "http://127.0.0.1:$($svc.Port)/health"
            if ($svc.Framework -eq 'fastapi') { $hint = "http://127.0.0.1:$($svc.Port)/docs" }
            Write-Ok "$($svc.Name) is healthy -> $hint"
            $pending.Remove($svc)
        }
    }
    if ($pending.Count -gt 0) { Start-Sleep -Milliseconds 700 }
}
foreach ($svc in $pending) {
    Write-Fail "$($svc.Name) did not become healthy. Check its window for errors."
}

Write-Step 'Stop everything with:  .\scripts\stop-all.ps1'
