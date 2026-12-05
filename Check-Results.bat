@echo off
cd /d "%~dp0"
if exist keys.bat call keys.bat
python tracker.py
echo.
pause
