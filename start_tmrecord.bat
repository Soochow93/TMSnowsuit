@echo off
setlocal
cd /d "%~dp0"

set "TMRECORD_URL=http://127.0.0.1:18765/TMrecord.html"
set "TMRECORD_API=http://127.0.0.1:18765/api/excel"

if not exist "tmrecord_server.py" (
  echo Missing tmrecord_server.py
  pause
  exit /b 1
)

if not exist "TMSnowsuitReservationRecord.xlsx" (
  echo Missing TMSnowsuitReservationRecord.xlsx
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -UseBasicParsing -Uri '%TMRECORD_API%' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if not errorlevel 1 (
  start "" "%TMRECORD_URL%"
  exit /b 0
)

set "PYTHON_CMD="
where py >nul 2>&1
if not errorlevel 1 set "PYTHON_CMD=py"
if not defined PYTHON_CMD (
  where python >nul 2>&1
  if not errorlevel 1 set "PYTHON_CMD=python"
)
if not defined PYTHON_CMD (
  echo Python 3 was not found. Install Python 3 and try again.
  pause
  exit /b 1
)

start "TMrecord server" /min %PYTHON_CMD% tmrecord_server.py

for /l %%i in (1,1,15) do (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -UseBasicParsing -Uri '%TMRECORD_API%' -TimeoutSec 1 | Out-Null; exit 0 } catch { exit 1 }"
  if not errorlevel 1 (
    start "" "%TMRECORD_URL%"
    exit /b 0
  )
  timeout /t 1 /nobreak >nul
)

echo TMrecord server did not start. Check the Python window for details.
pause
exit /b 1
