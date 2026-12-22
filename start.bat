@echo off
REM ============================================================
REM  AI Study Buddy — Start API, worker, Python, and frontend
REM  Run this from the project root: Ai-Study-Buddy\start.bat
REM ============================================================

echo.
echo  Starting AI Study Buddy...
echo  Backend  ^> http://localhost:8000
echo  Python   ^> http://localhost:8001
echo  Frontend ^> http://localhost:5173
echo.

REM Terminal 1: Node.js backend
start "Backend (Node :8000)" cmd /k "cd /d %~dp0backend && npm run dev"

REM Wait a moment so MongoDB connects before Python starts
timeout /t 3 /nobreak >nul

REM Terminal 2: Python FastAPI client
start "Python Client (:8001)" cmd /k "cd /d %~dp0client && call venv\Scripts\activate && uvicorn main:app --reload --port 8001"

REM Terminal 3: background ingestion worker
start "Ingest Worker" cmd /k "cd /d %~dp0backend && npm run worker"

REM Terminal 4: React frontend
start "Frontend (Vite :5173)" cmd /k "cd /d %~dp0frontend && npm run dev"

echo  All four services launched in separate windows.
echo  Open http://localhost:5173 in your browser.
echo.
