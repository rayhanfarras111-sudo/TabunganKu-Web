@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Jalankan setup_windows.bat dulu. & pause & exit /b 1 )
".venv\Scripts\python.exe" telegram_poll.py
pause
