@echo off
setlocal
set "PROJECT=%~dp0"
if not "%~1"=="" set "PROJECT=%~1"
set "ENTRY=%PROJECT%\launcher.py"
if not exist "%ENTRY%" (
  echo launcher.py not found: "%ENTRY%"
  pause
  exit /b 1
)
if exist "%PROJECT%\.build_venv\Scripts\pythonw.exe" (
  start "PDFQuickSign" /D "%PROJECT%" "%PROJECT%\.build_venv\Scripts\pythonw.exe" "%ENTRY%"
  exit /b 0
)
if exist "%PROJECT%\.venv\Scripts\pythonw.exe" (
  start "PDFQuickSign" /D "%PROJECT%" "%PROJECT%\.venv\Scripts\pythonw.exe" "%ENTRY%"
  exit /b 0
)
where py >nul 2>&1
if not errorlevel 1 (
  start "PDFQuickSign" /D "%PROJECT%" pyw -3 "%ENTRY%"
  exit /b 0
)
where python >nul 2>&1
if errorlevel 1 (
  echo Python not found.
  pause
  exit /b 1
)
start "PDFQuickSign" /D "%PROJECT%" pythonw "%ENTRY%"
exit /b 0
