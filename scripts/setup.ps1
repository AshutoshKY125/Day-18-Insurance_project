<#
.SYNOPSIS
    One-time (and re-runnable) local setup for InsureWise.

.DESCRIPTION
    1. Checks that Python 3.12+ and (optionally) Node.js are installed.
    2. Creates the root .env with freshly generated secrets (only if it does not exist).
    3. Creates a venv for the shared library and installs it for development.
    4. For every service that exists: creates its own venv, installs its pinned
       dependencies, copies .env.example to .env, runs database migrations and seeds dummy data.
    5. Installs frontend packages (npm install) when the frontend exists.

    Safe to run again: existing venvs and .env files are reused, never overwritten.

.EXAMPLE
    .\scripts\setup.ps1
.EXAMPLE
    .\scripts\setup.ps1 -Only auth-service,api-gateway -SkipSeed
#>
[CmdletBinding()]
param(
    [string[]]$Only,
    [switch]$SkipSeed,
    [switch]$SkipFrontend
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

# ---------------------------------------------------------------- prerequisites
Write-Step 'Checking prerequisites'
$pyVersion = Invoke-BasePython -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
if ($LASTEXITCODE -ne 0 -or -not $pyVersion) {
    throw "Python not found. Install Python 3.12+ from python.org (it includes the 'py' launcher)."
}
if ([version]$pyVersion -lt [version]'3.12') {
    throw "Python $pyVersion found, but 3.12 or newer is required."
}
Write-Ok "Python $pyVersion"

$hasNode = [bool](Get-Command node -ErrorAction SilentlyContinue)
if ($hasNode) { Write-Ok "Node $(node --version)" } else { Write-Warn 'Node.js not found (only needed for the frontend).' }

# ---------------------------------------------------------------- root .env
Write-Step 'Shared secrets (.env at repo root)'
Update-RootEnv   # create .env with random secrets, or add keys that are new (see _common.ps1)

# ---------------------------------------------------------------- shared library
Write-Step 'Shared library: libs\insurewise-common'
$libPython = Join-Path $CommonLibPath '.venv\Scripts\python.exe'
if (-not (Test-Path $libPython)) {
    Invoke-Native { Invoke-BasePython -m venv (Join-Path $CommonLibPath '.venv') } 'Creating library venv'
}
Push-Location $CommonLibPath
try {
    Invoke-Native { & $libPython -m pip install --quiet --disable-pip-version-check -e '.[dev]' } 'Installing insurewise-common'
} finally { Pop-Location }
Write-Ok 'insurewise-common installed (editable)'

# ---------------------------------------------------------------- services
$services = @(Get-ExistingServices -Only $Only)
if ($services.Count -eq 0) {
    Write-Warn 'No services exist yet - nothing else to set up.'
}

foreach ($svc in $services) {
    Write-Step "Service: $($svc.Name) (port $($svc.Port))"
    Push-Location $svc.Path
    try {
        if (-not (Test-Path $svc.Python)) {
            Invoke-Native { Invoke-BasePython -m venv .venv } "Creating venv for $($svc.Name)"
            Write-Ok 'venv created'
        }

        $reqFile = 'requirements.txt'
        if (Test-Path 'requirements-dev.txt') { $reqFile = 'requirements-dev.txt' }
        Invoke-Native { & $svc.Python -m pip install --quiet --disable-pip-version-check -r $reqFile } "pip install for $($svc.Name)"
        Write-Ok "dependencies installed from $reqFile"

        if ((Test-Path '.env.example') -and -not (Test-Path '.env')) {
            Copy-Item '.env.example' '.env'
            Write-Ok '.env created from .env.example'
        }

        if (Test-Path 'alembic.ini') {
            Invoke-Native { & $svc.Python -m alembic upgrade head } "Migrations for $($svc.Name)"
            Write-Ok 'database migrated'
        }

        if ((-not $SkipSeed) -and (Test-Path 'app\seed.py')) {
            Invoke-Native { & $svc.Python -m app.seed } "Seeding $($svc.Name)"
            Write-Ok 'dummy data seeded'
        }
    } finally {
        Pop-Location
    }
}

# ---------------------------------------------------------------- Azurite
if ((-not $SkipFrontend) -and (-not $Only) -and $hasNode) {
    Write-Step 'Azurite (local Azure Blob Storage emulator): npm install'
    Push-Location $AzuritePath
    try {
        Invoke-Native { npm install --no-fund --no-audit } 'npm install (azurite)'
        Write-Ok 'Azurite installed (run-all.ps1 starts it)'
    } finally {
        Pop-Location
    }
}

# ---------------------------------------------------------------- frontend
if ((-not $SkipFrontend) -and (Test-FrontendExists) -and (-not $Only)) {
    Write-Step 'Frontend: npm install'
    if (-not $hasNode) { throw 'Node.js is required for the frontend.' }
    Push-Location $FrontendPath
    try {
        Invoke-Native { npm install --no-fund --no-audit } 'npm install'
        if ((Test-Path '.env.example') -and -not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }
        Write-Ok 'frontend packages installed'
    } finally { Pop-Location }
}

Write-Step 'Setup complete. Start everything with:  .\scripts\run-all.ps1'
