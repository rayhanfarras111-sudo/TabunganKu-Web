# Panduan Integrasi Telegram & WhatsApp — TabunganKu

Prinsip keamanan (sudah diterapkan di kode):
* Token **hanya** disimpan di file `.env` di server — tidak masuk database, tidak ditampilkan di halaman web, dan **tidak dicetak ke log/pesan error**.
* `.env` sudah ada di `.gitignore`. Jangan kirim/tangkap-layar file ini. Jika token bocor: Telegram → `/revoke` di @BotFather; WhatsApp → buat token baru di Meta.
* Status di menu **Integrasi** adalah hasil tes nyata. Tulisan **Terhubung** hanya muncul setelah tombol **Tes koneksi** berhasil memanggil Telegram/Meta; sebelum itu tertulis *Belum dites*.
* Bot hanya membaca pesan yang **kamu kirim ke bot**. Tidak ada yang membaca seluruh chat pribadimu.

---
## A. Telegram

### 1. Buat bot & isi token
1. Di Telegram buka **@BotFather** → kirim `/newbot` → ikuti petunjuk (nama & username berakhiran `bot`).
2. BotFather memberi **token** (bentuk `123456789:AAH...`). Salin.
3. Edit `.env`:
   ```
   TELEGRAM_TOKEN=123456789:AAH...
   TELEGRAM_BOT_USERNAME=NamaBotmu_bot
   ```
4. Restart website (`jalankan.bat`).

### 2. Pilih satu mode
**Mode Polling (disarankan di laptop, tanpa domain/HTTPS):**
1. Biarkan jendela website tetap jalan, lalu klik dua kali **`jalankan_telegram.bat`** (jendela kedua). Harus muncul `Bot Telegram aktif`.
2. Jendela ini harus tetap terbuka agar bot membalas.

**Mode Webhook (untuk server/hosting HTTPS publik):**
1. Isi `TELEGRAM_WEBHOOK_SECRET` di `.env` dengan teks acak (huruf/angka/`_`/`-`), restart server (pakai `gunicorn app:app` di Linux).
2. Jalankan: `.venv\Scripts\python bot_tools.py telegram-webhook https://DOMAIN-KAMU`
3. Untuk kembali ke polling: `python bot_tools.py telegram-polling-mode`.

### 3. Uji
1. `python bot_tools.py telegram` → harus tampil `[OK] Token valid, bot @...`. (Atau tombol **Tes koneksi** di menu Integrasi.)
2. Di website: **Integrasi → Buat kode tautan**. Kirim kode 6 huruf itu ke bot → bot membalas **✅ Tertaut**.
3. Kirim **foto struk / screenshot transfer** → bot membalas nominal, tanggal, dan info yang terbaca. Buka **Scan struk** untuk memeriksa lalu konfirmasi (kecuali *Simpan otomatis bila yakin* aktif).
4. Kirim teks `keluar 25rb makan siang`, `masuk 1jt gaji`, atau `saldo`.

---
## B. WhatsApp (WhatsApp Cloud API resmi dari Meta)
Butuh: akun Meta (Facebook), dan alamat **HTTPS publik** untuk webhook (VPS/hosting, atau terowongan sementara seperti `ngrok http 5000` / Cloudflare Tunnel untuk uji coba).

### 1. Siapkan di Meta
1. https://developers.facebook.com → **My Apps → Create App** → tipe **Business** → tambahkan produk **WhatsApp**.
2. Di **WhatsApp → API Setup**:
   * **Phone number ID** → isi `WA_PHONE_ID` (bukan nomor telepon, melainkan ID angka panjang).
   * **Temporary access token** (berlaku 24 jam, cukup untuk uji) → `WA_TOKEN`. Untuk pemakaian tetap buat **System User token permanen** di Meta Business Settings (izin `whatsapp_business_messaging` & `whatsapp_business_management`).
   * Tambahkan nomor HP-mu pada daftar **To** (penerima uji) dan verifikasi dengan kode dari WhatsApp.
3. **App settings → Basic → App secret** → `WA_APP_SECRET`.
4. Karang sendiri sebuah kata sandi bebas → `WA_VERIFY_TOKEN`.
5. Isi di `.env` lalu restart server:
   ```
   WA_TOKEN=...
   WA_PHONE_ID=...
   WA_VERIFY_TOKEN=kata-rahasia-karanganmu
   WA_APP_SECRET=...
   WA_DISPLAY_NUMBER=+1 555 ...   (opsional, hanya tampilan)
   ```

### 2. Daftarkan webhook
1. Server harus sudah berjalan dan terbuka di HTTPS, mis. `https://DOMAIN-KAMU`.
2. Meta → **WhatsApp → Configuration → Webhook → Edit**:
   * Callback URL: `https://DOMAIN-KAMU/webhook/whatsapp`
   * Verify token: isi persis sama dengan `WA_VERIFY_TOKEN` → **Verify and save**.
3. Pada **Webhook fields** klik **Subscribe** pada **`messages`**.

### 3. Uji
1. `python bot_tools.py whatsapp` → harus tampil `[OK] Token valid untuk +...`. (Atau **Tes koneksi** di menu Integrasi.) Jika gagal, pesan menjelaskan penyebabnya (token kedaluwarsa / Phone ID salah).
2. **Integrasi → Buat kode tautan**, lalu dari WhatsApp HP-mu kirim kode itu ke **nomor uji Meta**. Bot membalas **✅ Tertaut**.
3. Kirim foto struk atau teks `keluar 25rb makan siang`.
4. Di menu Integrasi akan tampil waktu **Pesan terakhir diterima** — itu bukti webhook benar-benar jalan.

Catatan: selama aplikasi Meta berstatus *Development*, hanya nomor yang terdaftar sebagai penerima uji yang bisa dipakai. Untuk nomor bisnis sendiri dan publik, lengkapi verifikasi bisnis di Meta.

---
## Jika bermasalah
| Gejala | Penyebab / solusi |
|---|---|
| Telegram: `Telegram getMe gagal: HTTP 401` | Token salah / sudah di-revoke. |
| Telegram tidak membalas (mode polling) | `jalankan_telegram.bat` belum jalan, atau masih ada webhook aktif → `python bot_tools.py telegram-polling-mode`. |
| Bot membalas "Akun belum tertaut" | Buat kode baru (berlaku 15 menit) dan kirim ke bot. |
| WhatsApp verify gagal di Meta | `WA_VERIFY_TOKEN` berbeda, server belum HTTPS publik, atau server belum di-restart setelah mengisi `.env`. |
| WhatsApp webhook ditolak 403 | `WA_APP_SECRET` kosong/salah. |
| Foto terbaca `Program Tesseract ... belum terpasang` | Jalankan `pasang_tesseract.ps1`; cek `python bot_tools.py ocr`. |
