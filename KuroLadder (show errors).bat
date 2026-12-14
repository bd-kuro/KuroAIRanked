@echo off
cd /d "%~dp0"
echo Starting Kuro's AI Ranked System with errors shown. Close this window to quit the app.
"runtime\python.exe" -m kuroladder.qt
echo.
echo The app stopped.
pause
