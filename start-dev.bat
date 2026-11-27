@echo off
REM VEGA - development mode: API on 8000 (auto-reload) + Vite dev server on 5173.
cd /d "%~dp0"

echo ========================================================
echo VEGA - development environment
echo ========================================================
echo   API      http://127.0.0.1:8000
echo   Console  http://localhost:5173
echo.
echo Demo accounts (password: Gotham@2026)
echo   analyst@gotham-demo.in    - records findings
echo   reviewer@gotham-demo.in   - approves findings
echo   admin@gotham-demo.in      - platform administrator
echo   disaster@gotham-demo.in   - second tenant (isolation demo)
echo ========================================================

start "VEGA API (FastAPI)" cmd /k "cd /d %~dp0backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
start "VEGA Console (Vite)" cmd /k "cd /d %~dp0frontend && npm.cmd run dev"

echo.
echo Both processes started in separate windows. Close them to stop.
pause
