"""Scan gambar -> draf transaksi, plus penangan pesan Telegram & WhatsApp (dipakai webhook dan polling)."""
import os, re, json, time, hashlib, hmac, threading
import requests
import core, ocr
from db import query, one

def make_draft(uid, data, source, event=None):
    """Simpan hasil deteksi sebagai draf. Mengembalikan (tx_id, hasil, duplikat?)."""
    fp = 'img:%d:%s' % (uid, hashlib.sha256(data).hexdigest())
    for ev in (event, fp):
        if ev:
            old = one('SELECT id FROM transaksi WHERE event_id=?', (ev,))
            if old: return old['id'], None, True
    res = ocr.analyze(data)
    user = one('SELECT auto_confirm FROM users WHERE id=?', (uid,))
    auto = bool(user and user['auto_confirm'] and res['yakin'] and res['nominal'] > 0 and res['tipe'] != 'UNKNOWN')
    note = res['catatan'] or ('Terdeteksi otomatis (%s)' % res['engine'])
    tid = core.save_tx(uid, res['tipe'], res['nominal'], res['kategori'], note, source, 'confirmed' if auto else 'pending', fp, when=res.get('tanggal'))
    query('INSERT INTO scan_images(tx_id,user_id,ocr_text,engine) VALUES(?,?,?,?)', (tid, uid, (res['text'] or '')[:8000], res['engine']), True)
    res['auto'] = auto
    return tid, res, False

def describe(res):
    t = {'MASUK': 'Pemasukan', 'KELUAR': 'Pengeluaran', 'UNKNOWN': 'Jenis belum jelas'}[res['tipe']]
    n = core.rupiah(res['nominal']) if res['nominal'] else 'nominal belum terbaca'
    extra = ''
    if res.get('tanggal'): extra += ' • ' + res['tanggal'][:16]
    if res.get('catatan'): extra += ' • ' + res['catatan'][:60]
    return f"{t} • {n} • {res['kategori']}{extra}"

QUICK = re.compile(r'^\s*(masuk|keluar|income|expense|\+|-)\s+([\d.,]+\s*(?:rb|ribu|k|jt|juta)?)\s*(.*)$', re.I)
def parse_short(s):
    s = s.strip().lower().replace(' ', ''); m = re.match(r'^([\d.,]+)(rb|ribu|k|jt|juta)?$', s)
    if not m: return 0
    num = m.group(1)
    mult = {'rb': 1000, 'ribu': 1000, 'k': 1000, 'jt': 10**6, 'juta': 10**6}.get(m.group(2) or '', 1)
    if mult > 1 and re.fullmatch(r'\d+[.,]\d{1,2}', num): return int(round(float(num.replace(',', '.')) * mult))
    return int(re.sub(r'\D', '', num) or 0) * mult

HELP = ('Perintah:\n• Kirim foto/screenshot struk atau bukti transfer -> otomatis dibaca\n'
        '• "keluar 25rb makan siang" atau "masuk 1jt gaji" -> catat langsung\n• "saldo" -> lihat saldo\n'
        '• Kirim kode 6 huruf dari halaman Integrasi untuk menautkan akun')

def handle_text(channel, sender, text):
    text = (text or '').strip()
    m = re.fullmatch(r'(?i)(?:/?link\s+|/start\s+)?([A-HJ-NP-Z2-9]{6})', text)
    if m:
        uid = core.redeem_link_code(channel, sender, m.group(1))
        if uid:
            u = one('SELECT nama FROM users WHERE id=?', (uid,))
            return f"✅ Tertaut ke akun {u['nama']}. Sekarang kirim foto struk atau bukti transfer ke sini.\n\n" + HELP
        return 'Kode salah atau kedaluwarsa. Buat kode baru di TabunganKu > Integrasi.'
    uid = core.owner(channel, sender)
    if not uid:
        extra = f'\nID chat kamu: {sender}' if channel == 'telegram' else ''
        return 'Akun belum tertaut. Buka TabunganKu > Integrasi, buat kode tautan, lalu kirim kodenya ke sini.' + extra
    low = text.lower()
    if low in ('saldo', '/saldo'):
        return 'Saldo total: ' + core.rupiah(sum(w['balance'] for w in core.wallets(uid)))
    q = QUICK.match(text)
    if q:
        tipe = 'MASUK' if q.group(1).lower() in ('masuk', 'income', '+') else 'KELUAR'; n = parse_short(q.group(2)); note = q.group(3).strip()
        if n <= 0: return 'Nominal tidak terbaca. Contoh: keluar 25rb makan siang'
        cats = core.categories(uid, tipe); cat = next((c for c in cats if c.lower() in note.lower()), 'Lainnya')
        core.save_tx(uid, tipe, n, cat, note, 'Telegram' if channel == 'telegram' else 'WhatsApp')
        return f"✅ Tersimpan: {'Pemasukan' if tipe == 'MASUK' else 'Pengeluaran'} {core.rupiah(n)} ({cat})"
    return HELP

def handle_image(channel, sender, data, event):
    uid = core.owner(channel, sender)
    if not uid: return handle_text(channel, sender, '')
    try:
        tid, res, dup = make_draft(uid, data, 'Telegram' if channel == 'telegram' else 'WhatsApp', event)
    except (ValueError, RuntimeError) as e:
        return '⚠️ ' + str(e)
    except Exception:
        return '⚠️ Gambar belum bisa diproses. Kirim ulang dengan gambar yang lebih jelas.'
    if dup: return 'Gambar ini sudah pernah dikirim.'
    if res['auto']: return '✅ Tersimpan otomatis: ' + describe(res)
    return '📥 Terbaca: ' + describe(res) + '\nBuka TabunganKu > Scan untuk memeriksa lalu konfirmasi.'

# ---------- status integrasi (jujur: hanya mencatat kejadian nyata; TANPA token/rahasia) ----------
_STATUS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'integration_status.json')
_slock = threading.Lock()
def read_status():
    try:
        with open(_STATUS_FILE, encoding='utf-8') as f: return json.load(f)
    except Exception: return {}
def mark(channel, key, value=None):
    with _slock:
        d = read_status(); d.setdefault(channel, {})[key] = value if value is not None else time.strftime('%Y-%m-%d %H:%M:%S')
        try:
            with open(_STATUS_FILE, 'w', encoding='utf-8') as f: json.dump(d, f)
        except Exception: pass

def _safe_err(e):
    """Pesan error TANPA URL (URL Telegram memuat token bot)."""
    resp = getattr(e, 'response', None)
    if resp is not None:
        try: desc = resp.json().get('description') or (resp.json().get('error') or {}).get('message') or ''
        except Exception: desc = ''
        return 'HTTP %s %s' % (resp.status_code, desc[:120])
    return type(e).__name__ + (' (tidak ada koneksi / timeout)' if isinstance(e, (requests.ConnectionError, requests.Timeout)) else '')

# ---------- Telegram ----------
def tg_api(method, **kw):
    tok = os.getenv('TELEGRAM_TOKEN')
    if not tok: raise RuntimeError('TELEGRAM_TOKEN belum diisi di .env')
    try:
        r = requests.post(f'https://api.telegram.org/bot{tok}/{method}', json=kw, timeout=45); r.raise_for_status()
        j = r.json()
    except requests.RequestException as e:
        raise RuntimeError('Telegram %s gagal: %s' % (method, _safe_err(e))) from None
    if not j.get('ok'): raise RuntimeError('Telegram %s gagal: %s' % (method, str(j.get('description'))[:120]))
    return j['result']

def download(url, headers=None):
    try:
        with requests.get(url, headers=headers, timeout=25, stream=True) as r:
            r.raise_for_status(); buf = bytearray()
            for ch in r.iter_content(65536):
                buf.extend(ch)
                if len(buf) > 8 * 1024 * 1024: raise ValueError('Gambar terlalu besar (maks 8 MB).')
            return bytes(buf)
    except requests.RequestException as e:
        raise RuntimeError('Gagal mengunduh gambar: %s' % _safe_err(e)) from None

def tg_check():
    """Tes nyata ke Telegram: token valid? webhook terpasang? Mengembalikan (ok, pesan)."""
    if not os.getenv('TELEGRAM_TOKEN'): return False, 'TELEGRAM_TOKEN belum diisi di .env.'
    try:
        me = tg_api('getMe'); wh = tg_api('getWebhookInfo')
    except RuntimeError as e: mark('telegram', 'test_ok', 'gagal'); return False, str(e)
    mark('telegram', 'test_ok', time.strftime('%Y-%m-%d %H:%M:%S'))
    mode = ('webhook: ' + wh['url'].split('?')[0]) if wh.get('url') else 'polling (jalankan telegram_poll.py)'
    err = ' Error webhook terakhir: %s.' % str(wh.get('last_error_message'))[:100] if wh.get('last_error_message') else ''
    return True, 'Token valid, bot @%s. Mode: %s.%s' % (me.get('username'), mode, err)

def tg_update(u):
    m = u.get('message') or {}; chat = m.get('chat') or {}
    if chat.get('type') != 'private': return
    cid = chat['id']; ev = 'tg:%s' % u.get('update_id')
    try:
        fid = m['photo'][-1]['file_id'] if m.get('photo') else (m['document']['file_id'] if (m.get('document') or {}).get('mime_type', '').startswith('image/') else None)
        if fid:
            f = tg_api('getFile', file_id=fid)
            data = download(f"https://api.telegram.org/file/bot{os.getenv('TELEGRAM_TOKEN')}/{f['file_path']}")
            reply = handle_image('telegram', cid, data, ev)
        else:
            reply = handle_text('telegram', cid, m.get('text', ''))
        tg_api('sendMessage', chat_id=cid, text=reply)
        mark('telegram', 'last_message')
    except Exception as e:
        print('Telegram error:', e, flush=True)

# ---------- WhatsApp Cloud API ----------
def wa_base(): return 'https://graph.facebook.com/' + (os.getenv('WA_GRAPH_VERSION') or 'v21.0')
def wa_headers(): return {'Authorization': 'Bearer ' + os.getenv('WA_TOKEN', '')}
def wa_send(to, text):
    try:
        r = requests.post(f"{wa_base()}/{os.getenv('WA_PHONE_ID')}/messages", headers=wa_headers(), timeout=15,
                          json={'messaging_product': 'whatsapp', 'to': to, 'type': 'text', 'text': {'body': text}})
        r.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError('Gagal mengirim balasan WhatsApp: %s' % _safe_err(e)) from None

def wa_check():
    """Tes nyata ke WhatsApp Cloud API: token & Phone Number ID cocok? Mengembalikan (ok, pesan)."""
    if not (os.getenv('WA_TOKEN') and os.getenv('WA_PHONE_ID')): return False, 'WA_TOKEN dan WA_PHONE_ID belum diisi di .env.'
    try:
        r = requests.get(f"{wa_base()}/{os.getenv('WA_PHONE_ID')}", headers=wa_headers(), timeout=15, params={'fields': 'display_phone_number,verified_name'}); r.raise_for_status()
        j = r.json()
    except requests.RequestException as e: mark('whatsapp', 'test_ok', 'gagal'); return False, 'Token/Phone ID ditolak Meta: ' + _safe_err(e)
    mark('whatsapp', 'test_ok', time.strftime('%Y-%m-%d %H:%M:%S'))
    miss = [k for k in ('WA_VERIFY_TOKEN', 'WA_APP_SECRET') if not os.getenv(k)]
    return True, 'Token valid untuk %s (%s).' % (j.get('display_phone_number', '?'), j.get('verified_name', '?')) + (' Webhook BELUM bisa dipakai: %s belum diisi.' % ', '.join(miss) if miss else '')

def wa_payload(j):
    phone = str(os.getenv('WA_PHONE_ID'))
    for e in j.get('entry', []):
        for c in e.get('changes', []):
            v = c.get('value', {})
            if str(v.get('metadata', {}).get('phone_number_id')) != phone: continue
            for m in v.get('messages', []):
                try:
                    if m.get('type') == 'image':
                        r = requests.get(f"{wa_base()}/{m['image']['id']}", headers=wa_headers(), timeout=15); r.raise_for_status()
                        reply = handle_image('whatsapp', m['from'], download(r.json()['url'], wa_headers()), 'wa:' + m['id'])
                    else:
                        reply = handle_text('whatsapp', m['from'], (m.get('text') or {}).get('body', ''))
                    wa_send(m['from'], reply); mark('whatsapp', 'last_message')
                except Exception as ex:
                    print('WhatsApp error:', ex, flush=True)
