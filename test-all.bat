@echo off
REM VEGA - run the full verification suite (backend tests + frontend typecheck + build).
cd /d "%~dp0"

echo ========================================================
echo VEGA - backend test suite
echo ========================================================
cd backend
python -m pytest tests -q
IF %ERRORLEVEL% NEQ 0 (
    echo Backend tests FAILED.
    pause
    exit /b 1
)

echo.
echo ========================================================
echo VEGA - frontend typecheck
echo ========================================================
cd ..\frontend
call npm.cmd run typecheck
IF %ERRORLEVEL% NEQ 0 (
    echo Frontend typecheck FAILED.
    pause
    exit /b 1
)

echo.
echo ========================================================
echo VEGA - frontend production build
echo ========================================================
call npm.cmd run build
IF %ERRORLEVEL% NEQ 0 (
    echo Frontend build FAILED.
    pause
    exit /b 1
)

echo.
echo ========================================================
echo All checks passed.
echo.
echo To run the 39-check browser suite as well, start the stack
echo (start-server.bat) and then: cd frontend ^&^& npm run e2e
echo ========================================================
pause
