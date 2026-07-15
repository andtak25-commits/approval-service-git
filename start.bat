@echo off
cd /d "%~dp0"
echo Starting Approval Service on http://127.0.0.1:8000
echo UI:  http://127.0.0.1:8000/
echo Docs: http://127.0.0.1:8000/docs
echo.
".venv\Scripts\uvicorn.exe" src.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir src --reload-dir static
pause
