@echo off
setlocal EnableExtensions

set "PDFQS_PACKAGE_VERSION=%~1"
if not defined PDFQS_PACKAGE_VERSION set "PDFQS_PACKAGE_VERSION=2026.11.30-preview1"
set "PDFQS_PACKAGE_MODE=%~2"
if not defined PDFQS_PACKAGE_MODE set "PDFQS_PACKAGE_MODE=signing-only"
set "PDFQS_PACKAGE_ROOT=%~dp0"

echo PDFQuickSign portable package: %PDFQS_PACKAGE_VERSION% [%PDFQS_PACKAGE_MODE%]
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$root = [IO.Path]::GetFullPath($env:PDFQS_PACKAGE_ROOT);" ^
  "$version = $env:PDFQS_PACKAGE_VERSION;" ^
  "$mode = $env:PDFQS_PACKAGE_MODE.ToLowerInvariant();" ^
  "if ($version -notmatch '^[0-9A-Za-z._-]+$') { throw 'Version may contain only letters, numbers, dot, underscore, and dash.' };" ^
  "if ($mode -notin @('full', 'signing-only', 'core-only')) { throw 'Package mode must be full, signing-only, or core-only.' };" ^
  "$flavor = if ($mode -eq 'signing-only') { 'signing-only' } else { 'full' };" ^
  "& (Join-Path $root 'Build_CxFreeze.ps1') -Clean -Flavor $flavor;" ^
  "$release = Join-Path $root 'Release_cxfreeze\PDFQuickSign';" ^
  "$plugins = Join-Path $release 'plugins';" ^
  "New-Item -ItemType Directory -Path $plugins -Force | Out-Null;" ^
  "$expectedPlugins = [IO.Path]::GetFullPath((Join-Path $root 'Release_cxfreeze\PDFQuickSign\plugins'));" ^
  "$resolvedPlugins = (Resolve-Path -LiteralPath $plugins).Path;" ^
  "if ($resolvedPlugins -ne $expectedPlugins -or -not $resolvedPlugins.EndsWith('Release_cxfreeze\PDFQuickSign\plugins')) { throw ('Refusing to clean unexpected plugin path: ' + $resolvedPlugins) };" ^
  "$removeDirs = @(Get-ChildItem -LiteralPath $resolvedPlugins -Directory -Force -Recurse | Where-Object { $_.Name -in @('__pycache__', 'tests', 'test_host', '.plugin-backups', '.lifecycle-locks') });" ^
  "$example = Join-Path $resolvedPlugins 'example'; if (Test-Path -LiteralPath $example -PathType Container) { $removeDirs += Get-Item -LiteralPath $example };" ^
  "if ($mode -eq 'core-only') { $coreProviders = @('ocr-provider', 'translation-provider', 'chat-provider', 'signature-audit'); $removeDirs += @(Get-ChildItem -LiteralPath $resolvedPlugins -Directory -Force | Where-Object { -not $_.Name.StartsWith('.') -and $_.Name -notin $coreProviders }) };" ^
  "if ($mode -eq 'signing-only') { $removeDirs += @(Get-ChildItem -LiteralPath $resolvedPlugins -Directory -Force | Where-Object { -not $_.Name.StartsWith('.') }) };" ^
  "$removeDirs = @($removeDirs | Sort-Object FullName -Unique | Sort-Object { $_.FullName.Length } -Descending);" ^
  "foreach ($dir in $removeDirs) { $target = [IO.Path]::GetFullPath($dir.FullName); if (-not $target.StartsWith($resolvedPlugins + '\', [StringComparison]::OrdinalIgnoreCase)) { throw ('Refusing to remove unexpected path: ' + $target) }; Remove-Item -LiteralPath $target -Recurse -Force };" ^
  "Get-ChildItem -LiteralPath $resolvedPlugins -File -Recurse -Force | Where-Object { $_.Name -like '*.pyc' -or $_.Name -eq 'HANDOFF.md' -or $_.Name -eq 'README.md' -or $_.Name -like '*PROPOSAL.md' } | Remove-Item -Force;" ^
  "Copy-Item -LiteralPath (Join-Path $root 'PORTABLE_README.txt') -Destination (Join-Path $release '使用說明.txt') -Force;" ^
  "$exe = Join-Path $release 'PDFQuickSign.exe';" ^
  "$packageTests = @('--self-test', '--plugin-self-test'); if ($mode -eq 'full') { $packageTests += '--mermaid-self-test' }; foreach ($testArg in $packageTests) { $process = Start-Process -FilePath $exe -ArgumentList $testArg -Wait -PassThru -WindowStyle Hidden; if ($process.ExitCode -ne 0) { throw ('Packaged test failed: ' + $testArg + ' exit=' + $process.ExitCode) } };" ^
  "$packageDir = Join-Path $root 'Release_packages'; New-Item -ItemType Directory -Path $packageDir -Force | Out-Null;" ^
  "$modeSuffix = if ($mode -eq 'full') { '' } else { '_' + $mode }; $zip = Join-Path $packageDir ('PDFQuickSign_Portable_' + $version + $modeSuffix + '.zip');" ^
  "if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force };" ^
  "Compress-Archive -LiteralPath $release -DestinationPath $zip -CompressionLevel Optimal;" ^
  "$sha = [Security.Cryptography.SHA256]::Create(); $stream = [IO.File]::OpenRead($zip); try { $hash = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') } finally { $stream.Dispose(); $sha.Dispose() };" ^
  "Write-Host ''; Write-Host ('PACKAGE=' + $zip); Write-Host ('SHA256=' + $hash); Write-Host ('SIZE_MB=' + [math]::Round((Get-Item -LiteralPath $zip).Length / 1MB, 1));"

if errorlevel 1 (
  echo.
  echo Packaging failed.
  if not defined PDFQS_NO_PAUSE pause
  exit /b 1
)

echo.
echo Packaging completed successfully.
if not defined PDFQS_NO_PAUSE pause
exit /b 0
