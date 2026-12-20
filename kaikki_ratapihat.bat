@echo off
cd /d "%~dp0"
echo alkoi > data\kierros.tila
python ratapiha.py --kaikki %*
echo loppui > data\kierros.tila
pause
