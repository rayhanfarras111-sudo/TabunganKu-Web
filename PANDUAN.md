# TabunganKu v3 — Panduan

## 1. Jalankan di laptop (Windows)
1. Instal Python 3.11+ dan (untuk scan struk) **Tesseract OCR** — https://github.com/UB-Mannheim/tesseract/wiki (centang bahasa *Indonesian*).
2. Buka folder `TabunganKu-Web` di terminal:
   ```
   py -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```
3. Edit `.env`: `SECRET_KEY` (diisi otomatis oleh `setup_windows.bat`). `TESSERACT_CMD` boleh dikosongkan — Tesseract dicari otomatis; isi hanya jika dipasang di lokasi lain.
4. `.venv\Scripts\python app.py` → buka http://127.0.0.1:5000 → Daftar.
   Upgrade dari versi lama: salin `.env` & database lama; tabel/kolom baru dibuat otomatis, transaksi "tanpa dompet" otomatis masuk ke **Dompet Utama**.

## 2. MySQL (alternatif SQLite)
Nyalakan MySQL di XAMPP, lalu di `.env`: `DB_ENGINE=mysql`, `MYSQL_USER`, `MYSQL_PASSWORD`. Database `tabunganku` dan semua tabel dibuat otomatis (atau impor `schema.sql` lewat phpMyAdmin).

## 3. Akses dari HP (web + aplikasi)
* **Cara cepat (PWA):** buka alamat server di Chrome HP → menu ⋮ → *Pasang aplikasi / Add to Home screen*. Muncul ikon seperti aplikasi, layar penuh, dan bisa dipakai di menu **Bagikan** galeri.
* **APK Android:** buka folder `TabunganKu` di Android Studio → Sync → Run. Aplikasi ini membuka versi web (data sama dengan browser). Saat pertama dibuka, isi alamat server.
  * Emulator: `http://10.0.2.2:5000` · HP fisik: `http://IP-LAPTOP:5000` (isi `BIND_HOST=0.0.0.0` di `.env`, satu Wi-Fi).
  * Agar bisa diakses dari mana saja, pasang di hosting/VPS dengan **HTTPS** (jalankan dengan `gunicorn app:app`, jangan `python app.py`).

## 4. Scan struk
Menu **Scan struk** → pilih foto → periksa hasil → simpan. Dua mesin deteksi:
* **OCR Tesseract** (gratis, offline). Jika muncul pesan Tesseract belum terpasang: klik kanan **`pasang_tesseract.ps1` → Run with PowerShell** (memasang Tesseract + bahasa Indonesia & mengisi `.env`). Cek kapan saja dengan `python bot_tools.py ocr`.
* Hasil scan membaca **nominal, tanggal & jam, jenis, kategori, dan nama toko/penerima**. Kolom tanggal bisa kamu koreksi sebelum disimpan.
* Tombol **Ambil foto kamera** membuka kamera HP; **area unggah** membuka galeri. Foto besar otomatis dikecilkan.
* **AI Claude** (opsional, lebih akurat untuk screenshot m-banking/e-wallet): isi `ANTHROPIC_API_KEY` di `.env`. Gambar dikirim ke API Anthropic hanya saat kamu scan.
Tanpa konfirmasi, saldo tidak berubah — kecuali kamu mengaktifkan *Simpan otomatis bila yakin* di menu Integrasi.

## 5. WhatsApp & Telegram
> Panduan lengkap token, webhook, dan pengujian: **PANDUAN_INTEGRASI.md**.
Menu **Integrasi** → *Buat kode tautan* → kirim kode itu ke bot. Setelah tertaut: kirim foto/screenshot → terbaca otomatis; atau ketik `keluar 25rb makan siang`, `masuk 1jt gaji`, `saldo`.
* **Telegram** (mudah, tanpa domain): buat bot di @BotFather, isi `TELEGRAM_TOKEN` & `TELEGRAM_BOT_USERNAME`, jalankan `python telegram_poll.py` di terminal kedua.
* **WhatsApp** (resmi lewat WhatsApp Cloud API Meta): butuh akun Meta Developer + nomor bisnis + URL HTTPS publik. Isi variabel `WA_*`, daftarkan webhook `https://DOMAIN/webhook/whatsapp`.
* Bot hanya membaca pesan yang **kamu kirim ke bot**; WhatsApp/Telegram tidak mengizinkan membaca seluruh chat pribadi.

## 6. Catatan
* Tema (terang/gelap/ikuti HP) dipilih di Profil atau ikon bulan/matahari; tersimpan di akun.
* Ikon mata menyembunyikan semua nominal (jadi `Rp ••••••`).
* Mutasi mencakup semua dompet + transfer antar dompet, dengan saldo berjalan; ekspor CSV/Excel/PDF.
* Mode offline native lama (SQLite di HP) masih ada di kode tetapi tidak lagi dipakai.
