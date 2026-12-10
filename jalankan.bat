@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Jalankan setup_windows.bat dulu. & pause & exit /b 1 )
echo TabunganKu berjalan di http://127.0.0.1:5000  ^(tekan Ctrl+C untuk berhenti^)
start "" http://127.0.0.1:5000
".venv\Scripts\python.exe" app.py
pause
