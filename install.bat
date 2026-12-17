@echo off
setlocal
set PYTHONUTF8=1
where py >nul 2>&1
if errorlevel 1 (
  python "%~dp0install.py" %*
) else (
  py -3 "%~dp0install.py" %*
)
set RESULT=%ERRORLEVEL%
if "%~1"=="" pause
exit /b %RESULT%
