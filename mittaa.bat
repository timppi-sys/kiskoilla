@echo off
cd /d "%~dp0"
python mittaa.py %*
if not errorlevel 1 if exist tulokset\profiili.html start "" tulokset\profiili.html
pause
