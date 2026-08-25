@echo off
chcp 65001 >nul
title AC Quotation System
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Please run setup.bat first ^& pause ^& exit /b 1 )
set PYTHONPATH=
".venv\Scripts\python.exe" -m uvicorn main:app --host 0.0.0.0 --port 8001
pause
