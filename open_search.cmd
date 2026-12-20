@echo off
cd /d "%~dp0"
python -X utf8 -m scripts.open_search
if errorlevel 1 pause
