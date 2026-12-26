@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set SCRIBBLE_HOST=0.0.0.0
set SCRIBBLE_PORT=8050
set "PY_EXE=%~dp0venv\Scripts\python.exe"

if not exist "%PY_EXE%" (
    echo [ERROR] Virtual environment Python not found at:
    echo   "%PY_EXE%"
    pause
    exit /b 1
)

set "LAN_IP="
for /f "usebackq delims=" %%I in (`"%PY_EXE%" -c "from network_utils import detect_lan_ipv4; print(detect_lan_ipv4() or '')"`) do (
    set "LAN_IP=%%I"
)

echo ============================================================
echo   SCRIBBLEPLAY MULTIPLAYER SERVER (LOCAL WI-FI READY)
echo ============================================================
echo   Bind Address  : %SCRIBBLE_HOST%:%SCRIBBLE_PORT%
echo   This PC (Local): http://127.0.0.1:%SCRIBBLE_PORT%
if defined LAN_IP (
    echo   Local Wi-Fi URL: http://!LAN_IP!:%SCRIBBLE_PORT%
) else (
    echo   Local Wi-Fi URL: Not detected ^(connect PC to Wi-Fi/Ethernet^)
)
echo.
echo   Note: Other devices (phones, tablets, laptops) MUST be on
echo         the same local Wi-Fi network as this PC to join.
echo         If another device cannot connect, run once as Admin:
echo           powershell -ExecutionPolicy Bypass -File setup_lan_firewall.ps1
echo ============================================================
echo.

"%PY_EXE%" -m uvicorn server:app --host %SCRIBBLE_HOST% --port %SCRIBBLE_PORT%
set EXIT_CODE=%errorlevel%

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] Scribble server failed to start or exited unexpectedly ^(code %EXIT_CODE%^).
    echo Check if port %SCRIBBLE_PORT% is already in use or verify the virtual environment.
    pause
    exit /b %EXIT_CODE%
)
