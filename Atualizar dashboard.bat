@echo off
cd /d "%~dp0"
python -X utf8 million_dashboard.py --abrir
if errorlevel 1 pause
