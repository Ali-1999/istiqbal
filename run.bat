@echo off
cd /d "%~dp0"
if not defined DEMO set DEMO=1
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto fail
.venv\Scripts\python -m pip install -q -r requirements.txt || goto fail
start "" http://127.0.0.1:8000
.venv\Scripts\python -m uvicorn app.main:app --port 8000
goto :eof
:fail
echo Setup failed. Check that Python 3.11 or newer is installed from python.org.
pause
