# PDFQuickSign safe cleanup - PowerShell 5.1+
# Default: preview only. -Apply: move known generated artifacts to quarantine outside project.
[CmdletBinding()]
param(
    [string]$Project = 'D:\ViberCoding\PDFQuickSign',
    [switch]$Apply
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Project -PathType Container)) { throw "Project folder not found: $Project" }
$root = (Resolve-Path -LiteralPath $Project).ProviderPath.TrimEnd('\')
$parent = Split-Path -Parent $root
$quarantine = Join-Path $parent ('PDFQuickSign_Quarantine\' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
# Conservative allowlist. Never touch source, signing, add-in, build venv, dist or Release.
$items = New-Object System.Collections.Generic.List[object]
$rules = @(
    @{ Base = '.packaging'; Pattern = 'smoke-*'; Type = 'Directory' },
    @{ Base = 'build'; Pattern = 'av_diagnostic_*'; Type = 'Directory' }
)
foreach ($rule in $rules) {
    $base = Join-Path $root $rule.Base
    if (-not (Test-Path -LiteralPath $base -PathType Container)) { continue }
    Get-ChildItem -LiteralPath $base -Directory -Filter $rule.Pattern -ErrorAction Stop | ForEach-Object {
        $items.Add([pscustomobject]@{ Path = $_.FullName; Kind = 'old test build' })
    }
}
# Only remove Python cache folders in source/test folders; do not traverse .build_venv, dist or Release.
$scan = @($root)
foreach ($folder in @('tests', 'signing', 'outlook_addin')) {
    $p = Join-Path $root $folder
    if (Test-Path -LiteralPath $p -PathType Container) { $scan += $p }
}
foreach ($base in $scan) {
    Get-ChildItem -LiteralPath $base -Directory -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -in @('__pycache__','.pytest_cache','.mypy_cache','.ruff_cache') } | ForEach-Object {
        $items.Add([pscustomobject]@{ Path = $_.FullName; Kind = 'rebuildable cache' })
    }
}
$items = @($items | Sort-Object Path -Unique)
if ($items.Count -eq 0) { Write-Host 'No cleanup candidates found.'; exit 0 }
Write-Host "Project: $root" -ForegroundColor Cyan
Write-Host "Mode: $(if ($Apply) {'MOVE TO QUARANTINE'} else {'PREVIEW ONLY'})" -ForegroundColor Cyan
$items | Format-Table Kind, Path -AutoSize
if (-not $Apply) { Write-Host 'To apply: powershell -ExecutionPolicy Bypass -File .\Clean_PDFQuickSign.ps1 -Apply'; exit 0 }
$confirmation = Read-Host 'Type YES to move listed items to quarantine'
if ($confirmation -cne 'YES') { Write-Host 'Cancelled; no changes made.'; exit 0 }
$results = @()
foreach ($item in $items) {
    try {
        $relative = $item.Path.Substring($root.Length).TrimStart('\')
        $dest = Join-Path $quarantine $relative
        $destParent = Split-Path -Parent $dest
        New-Item -ItemType Directory -Path $destParent -Force | Out-Null
        Move-Item -LiteralPath $item.Path -Destination $dest -ErrorAction Stop
        $results += [pscustomobject]@{ Item=$relative; Status='Moved'; Detail='' }
    } catch {
        $results += [pscustomobject]@{ Item=$item.Path; Status='Failed'; Detail=$_.Exception.Message }
    }
}
$results | Format-Table -AutoSize
Write-Host "Quarantine: $quarantine"
Write-Host 'Source, signing, build environment, dist and Release were not touched.'
if (@($results | Where-Object { $_.Status -eq 'Failed' }).Count -gt 0) { exit 1 }
