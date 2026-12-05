@echo off
cd /d "%~dp0"
where python >nul 2>&1 || (echo Python was not found. Install it from python.org and tick "Add python.exe to PATH". & pause & exit /b)
if exist keys.bat call keys.bat
echo.
echo Building today's slips. The first run can take a few minutes. Please wait...
python main.py today %*
echo.
echo Opening your dashboard. KEEP THIS WINDOW OPEN while you use the page. Close it to stop.
start "" http://localhost:8000
cd docs
python -m http.server 8000
pause
