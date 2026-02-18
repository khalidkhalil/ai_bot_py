# Start AI Service
Write-Host "Starting AI Service..." -ForegroundColor Green
Write-Host ""

# Activate virtual environment
& ".\venv\Scripts\Activate.ps1"

# Force unbuffered output for Python
$env:PYTHONUNBUFFERED = "1"

# Start the server with unbuffered output (forces immediate log display)
python -u main.py

Read-Host -Prompt "Press Enter to exit"
