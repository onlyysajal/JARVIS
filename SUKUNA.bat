@echo off
setlocal
cd /d "%~dp0"
where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%~dp0sukuna_launcher.pyw" %*
) else (
    start "" python "%~dp0sukuna_launcher.pyw" %*
)
endlocal
