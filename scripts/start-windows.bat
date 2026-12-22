@echo off
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"
set "PY=%ROOT%\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=E:\ProgramData\Miniconda3\envs\qualiquery\python.exe"
if not exist "%PY%" ( echo Python not found. Run install-windows.bat first.& exit /b 1 )
if not exist "%ROOT%\apps\web\dist\index.html" ( echo Frontend is not built. Run install-windows.bat first.& exit /b 1 )
if not exist "%ROOT%\data" mkdir "%ROOT%\data"
if not exist "%ROOT%\logs" mkdir "%ROOT%\logs"
start "QualiQuery" /min "%PY%" -m qualiquery.main serve --host 127.0.0.1 --port 8000 1>"%ROOT%\logs\qualiquery.out.log" 2>"%ROOT%\logs\qualiquery.err.log"
for /l %%i in (1,1,30) do (
  powershell -NoProfile -Command "try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8000/api/health).StatusCode -eq 200) { exit 0 } } catch {}; exit 1"
  if not errorlevel 1 goto ready
  timeout /t 1 /nobreak >nul
)
echo QualiQuery did not become ready. Check logs\qualiquery.err.log.
exit /b 1
:ready
start "" http://127.0.0.1:8000/
echo QualiQuery is ready at http://127.0.0.1:8000/