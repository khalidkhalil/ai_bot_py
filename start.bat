@echo off
echo Starting AI Service...
echo.

REM Activate virtual environment and start the server
call venv\Scripts\activate.bat
python main.py

pause
