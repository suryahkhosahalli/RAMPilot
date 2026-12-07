@echo off
title Creating RAMPilot Desktop Shortcut...
cd /d "%~dp0"

echo Creating shortcut on your Windows Desktop...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$desktop = [Environment]::GetFolderPath('Desktop'); " ^
  "$s = $ws.CreateShortcut($desktop + '\RAMPilot Memory Lab.lnk'); " ^
  "if (Test-Path '%~dp0dist\RAMPilot\RAMPilot.exe') { $s.TargetPath = '%~dp0dist\RAMPilot\RAMPilot.exe'; $s.WorkingDirectory = '%~dp0dist\RAMPilot'; } else { $s.TargetPath = '%~dp0Launch_RAMPilot_App.bat'; $s.WorkingDirectory = '%~dp0'; } " ^
  "if (Test-Path '%~dp0app_icon.ico') { $s.IconLocation = '%~dp0app_icon.ico'; } " ^
  "$s.Description = 'RAMPilot - OS Memory Management Lab Desktop App'; " ^
  "$s.Save()"

if %ERRORLEVEL% equ 0 (
    echo.
    echo ========================================================
    echo   SUCCESS! Desktop Shortcut Created!
    echo ========================================================
    echo A shortcut named 'RAMPilot Memory Lab' has been added
    echo directly to your Windows Desktop with the custom icon.
    echo.
    echo You can now launch RAMPilot directly from your Desktop!
    echo ========================================================
) else (
    echo [ERROR] Failed to create desktop shortcut.
)
echo.
pause
