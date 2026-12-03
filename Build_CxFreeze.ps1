[CmdletBinding()]
param(
    [switch]$Clean,
    [ValidateSet('full', 'signing-only')]
    [string]$Flavor = 'full'
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Root '.build_venv\Scripts\python.exe'
$Output = Join-Path $Root 'Release_cxfreeze\PDFQuickSign'

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Build Python not found: $Python"
}
# Check before removing or replacing any files. A background document workspace
# may still hold DLLs even when the main window is no longer visible.
$activeProcesses = @(Get-CimInstance Win32_Process -Filter "name='PDFQuickSign.exe'" |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($Output + '\', [StringComparison]::OrdinalIgnoreCase) })
if ($activeProcesses.Count -gt 0) {
    $details = ($activeProcesses | ForEach-Object { "PID $($_.ProcessId): $($_.CommandLine)" }) -join "`n"
    throw "PDFQuickSign or its document workspace is still running. Close or save that workspace before building; no output files were removed.`n$details"
}
if ($Clean -and (Test-Path -LiteralPath $Output)) {
    $resolved = (Resolve-Path -LiteralPath $Output).Path
    $expected = [IO.Path]::GetFullPath($Output)
    if ($resolved -ne $expected -or -not $resolved.EndsWith('Release_cxfreeze\PDFQuickSign')) {
        throw "Refusing to clean unexpected path: $resolved"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}

$env:PDFQS_BUILD_FLAVOR = $Flavor
$roles = @('main', 'signing', 'outlook')
foreach ($Role in $roles) {
    Write-Host "Building cx_Freeze role: $Role"
    $env:PDFQS_BUILD_ROLE = $Role
    & $Python (Join-Path $Root 'setup_cxfreeze.py') build_exe
    if ($LASTEXITCODE -ne 0) { throw "cx_Freeze $Role build failed: $LASTEXITCODE" }
}
Remove-Item Env:PDFQS_BUILD_ROLE -ErrorAction SilentlyContinue
Remove-Item Env:PDFQS_BUILD_FLAVOR -ErrorAction SilentlyContinue

# tkinterdnd2 ships native libraries for Linux, macOS, ARM and 32-bit Windows.
# This distribution is Windows x64, so those binaries are never loadable here.
if ($Flavor -eq 'signing-only') {
    $tkdnd = Join-Path $Output 'lib\tkinterdnd2\tkdnd'
    if (Test-Path -LiteralPath $tkdnd -PathType Container) {
        Get-ChildItem -LiteralPath $tkdnd -Directory | Where-Object {
            $_.Name -notin @('win-x64', 'win-x64-tcl9')
        } | Remove-Item -Recurse -Force
    }
}

$Main = Join-Path $Output 'PDFQuickSign.exe'
if (-not (Test-Path -LiteralPath $Main -PathType Leaf)) {
    throw "Build finished without $Main"
}
$Signer = Join-Path $Output 'components\signing\PDFQuickSign.Signing.exe'
$requiredComponents = @(
    $Signer,
    (Join-Path $Output 'components\outlook\PDFQuickSign.Outlook.exe')
)
foreach ($Required in $requiredComponents) {
    if (-not (Test-Path -LiteralPath $Required -PathType Leaf)) {
        throw "Build finished without $Required"
    }
}

$SelfTest = Start-Process -FilePath $Main -ArgumentList '--self-test' -Wait -PassThru -WindowStyle Hidden
if ($SelfTest.ExitCode -ne 0) { throw "Packaged self-test failed: $($SelfTest.ExitCode)" }
$PluginSelfTest = Start-Process -FilePath $Main -ArgumentList '--plugin-self-test' -Wait -PassThru -WindowStyle Hidden
if ($PluginSelfTest.ExitCode -ne 0) { throw "Packaged plugin self-test failed: $($PluginSelfTest.ExitCode)" }
Write-Host "Build and self-test passed: $Output"
