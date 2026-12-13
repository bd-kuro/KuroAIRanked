@echo off
rem Builds the KuroLadder installer. Usage: build_installer.bat -BaseDir "C:\path\to\unzipped\KuroLadder" [-AppFromRepo]
rem See the notes at the top of build_installer.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_installer.ps1" %*
set RC=%ERRORLEVEL%
pause
exit /b %RC%
