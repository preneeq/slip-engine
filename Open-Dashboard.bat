@echo off
cd /d "%~dp0\docs"
echo Showing the latest saved slips. KEEP THIS WINDOW OPEN while you use the page. Close it to stop.
start "" http://localhost:8000
python -m http.server 8000
pause
