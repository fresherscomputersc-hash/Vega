@echo off
REM VEGA - single-origin server: FastAPI serves the API and the built console on port 8000.
cd /d "%~dp0"

echo ========================================================
echo VEGA - unified server
echo ========================================================

IF NOT EXIST "frontend\dist\index.html" (
    echo The console has not been built yet. Building it now...
    pushd frontend
    call npm.cmd install
    call npm.cmd run build
    popd
    IF NOT EXIST "frontend\dist\index.html" (
        echo Build failed - frontend\dist\index.html is missing.
        pause
        exit /b 1
    )
)

echo.
echo   Application  http://localhost:8000
echo   API docs     http://localhost:8000/docs
echo.
echo Demo accounts (password: Gotham@2026)
echo   analyst@gotham-demo.in    - records findings
echo   reviewer@gotham-demo.in   - approves findings
echo   admin@gotham-demo.in      - platform administrator
echo   disaster@gotham-demo.in   - second tenant (isolation demo)
echo.
echo Press Ctrl+C to stop.
echo ========================================================

python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --app-dir backend
pause
