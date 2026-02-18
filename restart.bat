@echo off
echo Restarting AI Service...
echo.

REM Stop the service
call stop.bat

REM Wait a moment
timeout /t 2 /nobreak > nul

REM Start the service
call start.bat
