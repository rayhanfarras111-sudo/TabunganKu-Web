@echo off
setlocal
cd /d "%~dp0"
set PY=
where py >nul 2>nul && set PY=py
if "%PY%"=="" where python >nul 2>nul && set PY=python
if "%PY%"=="" (
  echo Python belum terpasang. Pasang Python 3.11 atau lebih baru dari https://www.python.org/downloads/ ^(centang "Add python.exe to PATH"^), lalu jalankan file ini lagi.
  pause & exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || ( echo Gagal membuat lingkungan Python. & pause & exit /b 1 )
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt || ( echo Gagal memasang paket. Periksa koneksi internet. & pause & exit /b 1 )
if not exist ".env" (
  copy ".env.example" ".env" >nul
  ".venv\Scripts\python.exe" -c "import secrets,re;p='.env';s=open(p,encoding='utf-8').read();open(p,'w',encoding='utf-8',newline='').write(re.sub(r'(?m)^SECRET_KEY=.*$','SECRET_KEY='+secrets.token_hex(32),s))"
  echo File .env dibuat dengan SECRET_KEY acak.
)
echo.
echo === Cek OCR ===
".venv\Scripts\python.exe" bot_tools.py ocr
echo.
echo Jika OCR belum siap: klik kanan pasang_tesseract.ps1 lalu "Run with PowerShell".
echo Setelah itu jalankan jalankan.bat untuk membuka website.
pause
