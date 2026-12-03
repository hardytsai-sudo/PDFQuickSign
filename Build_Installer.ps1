[CmdletBinding()]
param([string]$Version = '2026.11.25.R42')

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PortableExe = Join-Path $Root 'Release_cxfreeze\PDFQuickSign\PDFQuickSign.exe'
$Script = Join-Path $Root 'installer\PDFQuickSign.iss'

if (-not (Test-Path -LiteralPath $PortableExe -PathType Leaf)) {
    throw "Portable build not found. Run Build_CxFreeze.ps1 -Clean first: $PortableExe"
}

$Candidates = @(
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
) | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) }

$Compiler = $Candidates | Select-Object -First 1
if (-not $Compiler) {
    throw 'Inno Setup 6 not found. Install it from https://jrsoftware.org/isinfo.php'
}

& $Compiler "/DMyAppVersion=$Version" $Script
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup build failed: $LASTEXITCODE"
}

$Installer = Join-Path $Root 'Release_installer\PDFQuickSign_Setup.exe'
if (-not (Test-Path -LiteralPath $Installer -PathType Leaf)) {
    throw "Installer build finished without expected output: $Installer"
}

Write-Host "Installer build passed: $Installer"
Get-FileHash -LiteralPath $Installer -Algorithm SHA256
