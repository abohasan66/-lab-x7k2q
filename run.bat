@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
echo Installing / checking libraries...
python -m pip install -q --disable-pip-version-check "yfinance==1.8.0" pandas numpy
python lab.py
if exist stock_lab_report.html start "" stock_lab_report.html
pause
