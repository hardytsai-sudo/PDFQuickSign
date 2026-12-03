[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath((Split-Path -Parent $MyInvocation.MyCommand.Path))
$Archive = Join-Path $Root '_archive\legacy_20261124'
New-Item -ItemType Directory -Path $Archive -Force | Out-Null

$LegacyName = '(^|_)R\d+|^(apply_icons|test_.*|BUILD_EXE_.*|BUILD_LOG|BUILD_RESULT|REFERENCE_ONLY_.*|nuitka-crash-report|tree|adobe_signature\.zip|quick_sign.*\.bak|pdfqs_embedded_icons.*|toolbar_icons|toolbar_r14_preview)(\..*)?$'
$Files = Get-ChildItem -LiteralPath $Root -File | Where-Object {
    $_.BaseName -match $LegacyName -or $_.Name -match $LegacyName
}
foreach ($File in $Files) {
    Move-Item -LiteralPath $File.FullName -Destination (Join-Path $Archive $File.Name)
}
foreach ($Name in @('START.bat', 'README_封裝修復.txt', 'README_請先看.txt',
                     'README_繁體中文.txt', 'RELEASE_ADOBE.txt',
                     'RELEASE_PARALLEL.txt', 'RELEASE_TEST_RESULTS.txt')) {
    $Source = Join-Path $Root $Name
    if (Test-Path -LiteralPath $Source) {
        Move-Item -LiteralPath $Source -Destination (Join-Path $Archive $Name)
    }
}

foreach ($Name in @('R30_Patch', 'R31_Patch', 'references', 'diagnostics')) {
    $Source = Join-Path $Root $Name
    if (Test-Path -LiteralPath $Source) {
        Move-Item -LiteralPath $Source -Destination (Join-Path $Archive $Name)
    }
}

$OldRelease = Join-Path $Root 'Release'
$PreviousRelease = Join-Path $Root '_archive\previous_pyinstaller_release'
if (Test-Path -LiteralPath $OldRelease) {
    if (Test-Path -LiteralPath $PreviousRelease) {
        throw "Archive target already exists: $PreviousRelease"
    }
    Move-Item -LiteralPath $OldRelease -Destination $PreviousRelease
}

# Only generated, reproducible paths are deleted.  Validate every absolute path
# remains below this project before invoking recursive removal.
foreach ($Name in @('build', 'dist', '_internal', '__pycache__',
                     '.pdfqs_version_audit', 'PDFQuickSign.egg-info',
                     '.packaging', 'components')) {
    $Target = Join-Path $Root $Name
    if (Test-Path -LiteralPath $Target) {
        $Full = [IO.Path]::GetFullPath($Target)
        if (-not $Full.StartsWith($Root + [IO.Path]::DirectorySeparatorChar)) {
            throw "Unsafe cleanup target: $Full"
        }
        Remove-Item -LiteralPath $Full -Recurse -Force
    }
}

$OldExe = Join-Path $Root 'PDFQuickSign.exe'
if (Test-Path -LiteralPath $OldExe) {
    Remove-Item -LiteralPath $OldExe -Force
}

[pscustomobject]@{
    ArchivedFiles = $Files.Count
    RootFiles = (Get-ChildItem -LiteralPath $Root -File).Count
    ArchivePath = $Archive
}
