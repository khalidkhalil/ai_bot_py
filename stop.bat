@echo off
echo Stopping AI Service...
echo.

REM Find and kill Python process running on port 8100
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8100') do (
    taskkill /F /PID %%a 2>nul
    if errorlevel 1 (
        echo No service running on port 8100
    ) else (
        echo Service stopped successfully!
    )
)

echo.
pause
