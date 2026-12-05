@echo off
setlocal
cd /d "%~dp0..\..\.."
set "PYTHONPATH=%~dp0..\..\.."
set "PYTHONUNBUFFERED=1"
set "LOGDIR=modules\telegram_store\logs"
set "LOGFILE=%LOGDIR%\supervisor.out.log"
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set "PYW=pythonw"
where pythonw >nul 2>&1 || set "PYW=C:\laragon\bin\python\python-3.10\pythonw.exe"
echo [%DATE% %TIME%] start supervisor>> "%LOGFILE%"
"%PYW%" -m modules.telegram_store.supervisor >> "%LOGFILE%" 2>&1
echo [%DATE% %TIME%] supervisor exit %ERRORLEVEL%>> "%LOGFILE%"
