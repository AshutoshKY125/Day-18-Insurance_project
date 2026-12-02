<#
.SYNOPSIS
    Build docs\InsureWise-Study-Guide.pdf from the study chapters, docs and source code.

.DESCRIPTION
    1. Creates scripts\study_pdf\.venv (first run only) and installs the pinned Python tools.
    2. Installs mermaid (npm ci) so diagrams are drawn, not shown as code.
    3. Runs scripts\build_study_pdf.py, which prints the PDF with headless Edge or Chrome.

    The PDF is a generated file: it is git-ignored (attach it to a GitHub Release instead).

.EXAMPLE
    .\scripts\build-study-pdf.ps1
.EXAMPLE
    .\scripts\build-study-pdf.ps1 -NoSource     # chapters only: a quick preview
.EXAMPLE
    .\scripts\build-study-pdf.ps1 -Document docs\getting-started.md   # one standalone PDF
#>
[CmdletBinding()]
param(
    [switch]$NoSource,
    # Print only this Markdown file (with a cover listing its sections), next to it as .pdf.
    [string]$Document
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\_common.ps1"

$tools = Join-Path $PSScriptRoot 'study_pdf'
$venv = Join-Path $tools '.venv'
$python = Join-Path $venv 'Scripts\python.exe'

Write-Step 'PDF tools'
if (-not (Test-Path $python)) {
    Invoke-Native { Invoke-BasePython -m venv $venv } 'Creating the PDF tools venv'
}
Invoke-Native { & $python -m pip install --quiet --disable-pip-version-check -r (Join-Path $tools 'requirements.txt') } 'Installing PDF tools'
Push-Location $tools
try {
    Invoke-Native { npm ci --no-fund --no-audit --loglevel=error } 'Installing mermaid'
} finally { Pop-Location }
Write-Ok 'tools ready'

Write-Step 'Building the study PDF (two passes; a few minutes)'
$pyArgs = @((Join-Path $PSScriptRoot 'build_study_pdf.py'))
if ($NoSource) { $pyArgs += '--no-source' }
if ($Document) { $pyArgs += @('--document', (Resolve-Path $Document).Path) }
Invoke-Native { & $python @pyArgs } 'Building the PDF'
if ($Document) {
    Write-Ok "open: $([IO.Path]::ChangeExtension((Resolve-Path $Document).Path, '.pdf'))"
} else {
    Write-Ok "open: $(Join-Path $RepoRoot 'docs\InsureWise-Study-Guide.pdf')"
}
