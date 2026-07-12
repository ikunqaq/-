@echo off
cd /d "%~dp0"
start "" /B python server.py
timeout /t 5 /nobreak >nul
start http://127.0.0.1:8080
