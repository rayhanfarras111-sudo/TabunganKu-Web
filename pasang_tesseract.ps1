# Memasang Tesseract OCR (Windows) + bahasa Indonesia, lalu mengisi TESSERACT_CMD di .env
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Find-Tess {
  $c = @("$env:ProgramFiles\Tesseract-OCR\tesseract.exe", "${env:ProgramFiles(x86)}\Tesseract-OCR\tesseract.exe", "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe")
  foreach ($p in $c) { if (Test-Path $p) { return $p } }
  $g = Get-Command tesseract -ErrorAction SilentlyContinue
  if ($g) { return $g.Source }
  return $null
}
$t = Find-Tess
if (-not $t) {
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    Write-Host 'Memasang Tesseract lewat winget (izinkan jendela UAC jika muncul)...'
    winget install -e --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements
    $t = Find-Tess
  }
  if (-not $t) {
    Write-Host 'Pasang manual dari halaman yang akan terbuka (UB-Mannheim), lalu jalankan skrip ini lagi.'
    Start-Process 'https://github.com/UB-Mannheim/tesseract/wiki'
    Read-Host 'Tekan Enter untuk menutup'; exit 1
  }
}
Write-Host "Tesseract ditemukan: $t"
# Bahasa Indonesia + Inggris disimpan di folder proyek (tanpa hak admin)
$td = Join-Path $PSScriptRoot 'tessdata'
New-Item -ItemType Directory -Force -Path $td | Out-Null
$sys = Join-Path (Split-Path $t) 'tessdata'
foreach ($l in 'ind', 'eng') {
  $dst = Join-Path $td "$l.traineddata"
  if (-not (Test-Path $dst)) {
    $src = Join-Path $sys "$l.traineddata"
    if (Test-Path $src) { Copy-Item $src $dst }
    else {
      try { Invoke-WebRequest "https://github.com/tesseract-ocr/tessdata_fast/raw/main/$l.traineddata" -OutFile $dst }
      catch { Write-Host "Gagal mengunduh $l.traineddata. Unduh manual dari github.com/tesseract-ocr/tessdata_fast dan taruh di folder tessdata." }
    }
  }
}
# Tulis TESSERACT_CMD ke .env (tanpa BOM)
$envf = Join-Path $PSScriptRoot '.env'
if (Test-Path $envf) {
  $txt = [System.IO.File]::ReadAllText($envf)
  $path = $t -replace '\\', '/'
  if ($txt -match '(?m)^TESSERACT_CMD=.*$') { $txt = [regex]::Replace($txt, '(?m)^TESSERACT_CMD=.*$', { param($m) "TESSERACT_CMD=$path" }) }
  else { $txt += "`r`nTESSERACT_CMD=$path`r`n" }
  [System.IO.File]::WriteAllText($envf, $txt, (New-Object System.Text.UTF8Encoding $false))
  Write-Host 'TESSERACT_CMD sudah diisi di .env'
} else { Write-Host 'File .env belum ada. Jalankan setup_windows.bat dulu, lalu ulangi skrip ini.' }
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path $py) { & $py bot_tools.py ocr }
Read-Host 'Selesai. Tekan Enter untuk menutup'
