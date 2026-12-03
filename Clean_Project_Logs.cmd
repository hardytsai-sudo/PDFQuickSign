@echo off
setlocal EnableExtensions

rem Keep cleanup anchored to the folder containing this script.
pushd "%~dp0" >nul || (
    echo [ERROR] Cannot open the project folder.
    exit /b 1
)

rem Refuse to run if the script was copied outside the PDFQuickSign source root.
if not exist "quick_sign.py" goto :wrong_folder
if not exist "plugin_host.py" goto :wrong_folder

echo PDFQuickSign development cleanup
echo Project: %CD%
echo.
echo Targets:
echo   - build_*.log files in the project root
echo   - project-root and tests Python caches
echo   - project-root pytest cache
echo.
echo The runtime log under %%LOCALAPPDATA%%\PDFQuickSign is NOT removed.

if /I "%~1"=="/LIST" goto :list_only
if /I "%~1"=="/Y" goto :clean

set "ANSWER="
set /P "ANSWER=Continue? [y/N]: "
if /I not "%ANSWER%"=="Y" (
    echo Cancelled. Nothing was removed.
    popd
    exit /b 0
)

:clean
for %%F in ("build_*.log") do if exist "%%~fF" (
    echo Deleting file: %%~nxF
    del /F /Q "%%~fF"
)

for %%D in ("__pycache__" "tests\__pycache__" ".pytest_cache") do if exist "%%~fD" (
    echo Deleting directory: %%~fD
    rd /S /Q "%%~fD"
)

echo.
echo Cleanup completed.
popd
exit /b 0

:list_only
echo Files and directories currently matching:
for %%F in ("build_*.log") do if exist "%%~fF" echo   %%~fF
for %%D in ("__pycache__" "tests\__pycache__" ".pytest_cache") do if exist "%%~fD" echo   %%~fD
popd
exit /b 0

:wrong_folder
echo [ERROR] This script must stay in the PDFQuickSign source root.
popd
exit /b 2
