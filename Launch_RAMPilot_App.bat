@echo off
title Launching RAMPilot Desktop App...
cd /d "%~dp0"

echo ========================================================
echo   RAMPilot - OS Memory Management Lab (Desktop App)
echo ========================================================
echo.
echo Launching standalone desktop application window...
echo.

if exist "dist\RAMPilot\RAMPilot.exe" (
    start "" "dist\RAMPilot\RAMPilot.exe"
    exit /b 0
)

where pythonw >nul 2>&1
if %ERRORLEVEL% equ 0 (
    start "" pythonw run_desktop.py
    exit /b 0
)

where python >nul 2>&1
if %ERRORLEVEL% equ 0 (
    python run_desktop.py
    exit /b 0
)

echo [ERROR] Neither Python nor RAMPilot.exe was found!
echo Please ensure Python is installed and added to PATH.
pause
