<#
.SYNOPSIS
    Shared definitions for every InsureWise PowerShell script (dot-source it, do not run it).

.DESCRIPTION
    This is the single list of components the scripts know about. Adding a service means
    adding ONE line to $Services below; setup, run, test and seed scripts pick it up.
    A service is only acted on once its folder contains requirements.txt, so the scripts
    already work while most services do not exist yet.

    Usage inside another script:   . "$PSScriptRoot\_common.ps1"

    NOTE: keep this file ASCII-only. Windows PowerShell 5.1 reads BOM-less files as ANSI,
    so characters such as the rupee sign or curly quotes would be corrupted.
#>

$RepoRoot = Split-Path -Parent $PSScriptRoot

# Name, port and framework must match the service registry in CLAUDE.md section 4.
# SeedOrder: lower numbers are seeded first (0 = no seed data).
$Services = @(
    @{ Name = 'api-gateway';              Port = 8000; Framework = 'fastapi'; SeedOrder = 0 }
    @{ Name = 'auth-service';             Port = 8001; Framework = 'fastapi'; SeedOrder = 1 }
    @{ Name = 'catalogue-service';        Port = 8002; Framework = 'fastapi'; SeedOrder = 2 }
    @{ Name = 'policy-analyzer-service';  Port = 8003; Framework = 'fastapi'; SeedOrder = 7 }
    @{ Name = 'vehicle-status-service';   Port = 8004; Framework = 'flask';   SeedOrder = 3 }
    @{ Name = 'coverage-advisor-service'; Port = 8005; Framework = 'fastapi'; SeedOrder = 8 }
    @{ Name = 'order-service';            Port = 8006; Framework = 'fastapi'; SeedOrder = 4 }
    @{ Name = 'payment-service';          Port = 8007; Framework = 'fastapi'; SeedOrder = 5 }
    @{ Name = 'notification-service';     Port = 8008; Framework = 'flask';   SeedOrder = 6 }
    @{ Name = 'policy-search-service';    Port = 8009; Framework = 'fastapi'; SeedOrder = 0 }
    @{ Name = 'claims-service';           Port = 8010; Framework = 'fastapi'; SeedOrder = 0 }
    @{ Name = 'kyc-service';              Port = 8011; Framework = 'fastapi'; SeedOrder = 0 }
)

foreach ($svc in $Services) {
    $svc.Path   = Join-Path $RepoRoot "services\$($svc.Name)"
    $svc.Python = Join-Path $svc.Path '.venv\Scripts\python.exe'
}

$CommonLibPath = Join-Path $RepoRoot 'libs\insurewise-common'
$FrontendPath  = Join-Path $RepoRoot 'frontend'
$FrontendPort  = 5173
$RunDir        = Join-Path $RepoRoot '.run'
# Azurite: local emulator of Azure Blob Storage (installed by setup.ps1, started by run-all.ps1)
$AzuritePath   = Join-Path $RepoRoot 'scripts\azurite'
$AzuriteData   = Join-Path $RepoRoot 'data\azurite'
$AzuritePort   = 10000

function Get-ExistingServices {
    <#
    Services whose folder has been created (contains requirements.txt).

    -Only accepts an array OR a comma-separated string. When a script is started with
    "powershell.exe -File script.ps1 -Only a,b", the list arrives as ONE string "a,b"
    (only the in-console call syntax builds an array), so we split it ourselves.
    #>
    param([string[]]$Only)
    $names = @($Only | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $unknown = @($names | Where-Object { $Services.Name -notcontains $_ })
    if ($unknown.Count -gt 0) {
        throw "Unknown service name(s): $($unknown -join ', ')"
    }
    $Services | Where-Object {
        (Test-Path (Join-Path $_.Path 'requirements.txt')) -and
        (($names.Count -eq 0) -or ($names -contains $_.Name))
    }
}

function Test-FrontendExists {
    Test-Path (Join-Path $FrontendPath 'package.json')
}

function Write-Step {
    param([string]$Message)
    Write-Host ''
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Ok   { param([string]$Message) Write-Host "    [ok]   $Message" -ForegroundColor Green }
function Write-Warn { param([string]$Message) Write-Host "    [warn] $Message" -ForegroundColor Yellow }
function Write-Fail { param([string]$Message) Write-Host "    [fail] $Message" -ForegroundColor Red }

function Invoke-Native {
    <#
    .SYNOPSIS
        Run an external program and throw if it fails.
    .DESCRIPTION
        PowerShell does not stop when an .exe (python, pip, npm) returns a non-zero exit
        code, even with $ErrorActionPreference = 'Stop'. We must check $LASTEXITCODE.
    #>
    param(
        [Parameter(Mandatory)][scriptblock]$Command,
        [Parameter(Mandatory)][string]$What
    )
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$What failed with exit code $LASTEXITCODE"
    }
}

function Invoke-BasePython {
    <#
    Run the Python that CREATES virtual environments. Normally the Windows launcher
    "py -3"; set $env:INSUREWISE_PYTHON to an interpreter path to force a specific one
    (CI does this, because a runner has several Pythons installed).
    #>
    if ($env:INSUREWISE_PYTHON) { & $env:INSUREWISE_PYTHON @args } else { & py -3 @args }
}

function Update-RootEnv {
    <#
    Create the root .env from .env.example with RANDOM secrets, or, when .env exists, keep
    every value and append only keys added to .env.example since (configuration drift:
    without this, new keys such as Phase 8's database passwords never arrive).
    #>
    $rootEnv = Join-Path $RepoRoot '.env'
    $exampleLines = Get-Content (Join-Path $RepoRoot '.env.example') | ForEach-Object {
        if ($_ -match '^([A-Z_]+)=change-me') { "$($Matches[1])=$(New-RandomSecret)" } else { $_ }
    }
    if (-not (Test-Path $rootEnv)) {
        Set-Content -Path $rootEnv -Value $exampleLines -Encoding ASCII
        Write-Ok '.env created with random secrets'
        return
    }
    $existing = @(Get-Content $rootEnv | ForEach-Object { if ($_ -match '^([A-Z_]+)=') { $Matches[1] } })
    $missing = @($exampleLines | Where-Object { $_ -match '^([A-Z_]+)=' -and $existing -notcontains $Matches[1] })
    if ($missing.Count -gt 0) {
        Add-Content -Path $rootEnv -Value (@('', '# Added by setup.ps1 (new keys from .env.example)') + $missing) -Encoding ASCII
        Write-Ok ".env kept; added $($missing.Count) new key(s)"
    } else {
        Write-Ok '.env already exists - left unchanged'
    }
}

function New-RandomSecret {
    <# 48 bytes from the OS cryptographic RNG, URL-safe base64 (no + / =). #>
    $bytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    ([Convert]::ToBase64String($bytes)).Replace('+', '-').Replace('/', '_').TrimEnd('=')
}

function Get-RootEnvValue {
    <# The value of KEY in the root .env, or '' when the file or the key is missing. #>
    param([string]$Key)
    $rootEnv = Join-Path $RepoRoot '.env'
    if (-not (Test-Path $rootEnv)) { return '' }
    foreach ($line in Get-Content $rootEnv) {
        if ($line -match "^$Key=(.*)$") { return $Matches[1].Trim() }
    }
    return ''
}

function Test-UsesAzurite {
    <# True when the root .env points blob storage at the local Azurite emulator. #>
    $value = Get-RootEnvValue -Key 'AZURE_STORAGE_CONNECTION_STRING'
    return ($value -match '(?i)UseDevelopmentStorage=true') -or ($value -match '127\.0\.0\.1:10000')
}

function Test-PortOpen {
    <# Returns $true if something accepts TCP connections on 127.0.0.1:<port>. #>
    param([int]$Port, [int]$TimeoutMs = 500)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $attempt = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
        if ($attempt.AsyncWaitHandle.WaitOne($TimeoutMs)) {
            $client.EndConnect($attempt)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Test-ServiceHealth {
    <# Returns $true if http://127.0.0.1:<port>/health answers 200. #>
    param([int]$Port, [int]$TimeoutSec = 2)
    try {
        $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec $TimeoutSec
        return $true
    } catch {
        return $false
    }
}
