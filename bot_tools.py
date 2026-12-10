"""Alat bantu uji & konfigurasi (dijalankan dari terminal, tidak mengubah data transaksi).

  python bot_tools.py ocr                       -> cek Tesseract + uji baca gambar contoh (jika diberi file)
  python bot_tools.py ocr foto_struk.jpg        -> uji baca satu gambar
  python bot_tools.py telegram                  -> tes token bot Telegram (getMe + getWebhookInfo)
  python bot_tools.py telegram-webhook https://DOMAIN   -> daftarkan webhook Telegram (butuh HTTPS publik)
  python bot_tools.py telegram-polling-mode     -> hapus webhook agar telegram_poll.py bisa dipakai
  python bot_tools.py whatsapp                  -> tes WA_TOKEN + WA_PHONE_ID ke WhatsApp Cloud API
Token dibaca dari .env dan TIDAK pernah dicetak.
"""
import os, sys
from dotenv import load_dotenv
load_dotenv()
import bots, ocr

def main(a):
    cmd = a[0] if a else ''
    if cmd == 'ocr':
        st = ocr.status(); print(('[OK] ' if st['ok'] else '[GAGAL] ') + st['msg'])
        if st.get('cmd'): print('Lokasi :', st['cmd'], '(%s)' % st.get('src', '')); print('Bahasa :', ', '.join(st.get('langs', [])))
        if st['ok'] and len(a) > 1:
            r = ocr.analyze(open(a[1], 'rb').read())
            print('Jenis   :', r['tipe']); print('Nominal :', r['nominal']); print('Tanggal :', r['tanggal'] or '(tidak terbaca)'); print('Info    :', r['catatan'] or '(tidak terbaca)'); print('Kategori:', r['kategori'])
        return 0 if st['ok'] else 1
    if cmd == 'telegram':
        ok, msg = bots.tg_check(); print(('[OK] ' if ok else '[GAGAL] ') + msg); return 0 if ok else 1
    if cmd == 'whatsapp':
        ok, msg = bots.wa_check(); print(('[OK] ' if ok else '[GAGAL] ') + msg); return 0 if ok else 1
    if cmd == 'telegram-webhook' and len(a) > 1:
        sec = os.getenv('TELEGRAM_WEBHOOK_SECRET')
        if not sec: print('[GAGAL] Isi TELEGRAM_WEBHOOK_SECRET di .env (teks acak, huruf/angka/_/-).'); return 1
        if not a[1].startswith('https://'): print('[GAGAL] Telegram hanya menerima webhook HTTPS.'); return 1
        try: bots.tg_api('setWebhook', url=a[1].rstrip('/') + '/webhook/telegram', secret_token=sec, allowed_updates=['message'])
        except RuntimeError as e: print('[GAGAL]', e); return 1
        print('[OK] Webhook didaftarkan. Cek dengan: python bot_tools.py telegram'); return 0
    if cmd == 'telegram-polling-mode':
        try: bots.tg_api('deleteWebhook')
        except RuntimeError as e: print('[GAGAL]', e); return 1
        print('[OK] Webhook dihapus. Jalankan: python telegram_poll.py'); return 0
    print(__doc__); return 2

if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
