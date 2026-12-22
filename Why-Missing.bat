@echo off
cd /d "%~dp0"
if exist keys.bat call keys.bat
set /p H=First team, for example Inter: 
set /p A=Second team, for example Lazio: 
set /p D=Date as YYYY-MM-DD (press Enter for today): 
python why_missing.py "%H%" "%A%" %D%
echo.
pause
