@echo off
rem One-click local start: backend (port 8000) + frontend (port 5173)
cd /d "%~dp0"

start "backend - http://localhost:8000" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --app-dir backend --reload"
start "frontend - http://localhost:5173" cmd /k "cd frontend && npm run dev"

echo Two windows are starting: backend (8000) and frontend (5173).
echo When both are ready, open  http://localhost:5173
timeout /t 6 >nul
start http://localhost:5173
