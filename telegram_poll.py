"""Bot Telegram mode polling - tanpa webhook/domain publik. Jalankan terpisah: python telegram_poll.py"""
import os, time
from dotenv import load_dotenv
load_dotenv()
import db, bots
db.init()
if not os.getenv('TELEGRAM_TOKEN'): raise SystemExit('Isi TELEGRAM_TOKEN di .env dulu (dari @BotFather).')
if __name__ == '__main__':
    bots.tg_api('deleteWebhook', drop_pending_updates=False); off = 0
    print('Bot Telegram aktif. Tekan Ctrl+C untuk berhenti.', flush=True)
    while True:
        try:
            for u in bots.tg_api('getUpdates', offset=off, timeout=25, allowed_updates=['message']):
                bots.tg_update(u); off = u['update_id'] + 1
        except KeyboardInterrupt: break
        except Exception as e:
            print('Koneksi Telegram gagal, coba lagi:', e, flush=True); time.sleep(5)
