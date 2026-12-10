"""Logika bisnis TabunganKu (tanpa Flask) - dipakai web dan bot."""
import re, hashlib
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from db import query, one, MYSQL

TZ = ZoneInfo('Asia/Jakarta')
DEFAULT_OUT = ['Makanan','Transportasi','Belanja','Tagihan','Pendidikan','Kesehatan','Hiburan','Lainnya']
DEFAULT_IN = ['Gaji','Bonus','Transfer','Investasi','Hadiah','Lainnya']
EMOJI = {'Makanan':'🍜','Transportasi':'🚌','Belanja':'🛍️','Tagihan':'💡','Pendidikan':'📚','Kesehatan':'💊','Hiburan':'🎮',
         'Gaji':'💼','Bonus':'🎁','Transfer':'🔁','Investasi':'📈','Hadiah':'🎀','Lainnya':'✨'}
PALETTE = ['#2f6bff','#12b886','#ff6b9a','#ffb020','#7c5cff','#ff7a45','#14b8c4','#9aa7ff','#51cf66','#ff6b6b']
WALLET_KINDS = {'cash':('Tunai','💵'),'bank':('Rekening bank','🏦'),'ewallet':('E-wallet','📱'),'savings':('Tabungan','🐷'),'other':('Lainnya','👛')}
MAX = 10**12

def now(): return datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')
def num(v): return int(v or 0)
def emoji(cat): return EMOJI.get(cat, '🏷️')

def parse_money(v):
    d = re.sub(r'\D', '', str(v or ''))
    n = int(d) if d else 0
    if not 0 < n <= MAX: raise ValueError('Nominal harus lebih dari 0 dan maksimal Rp1 triliun.')
    return n

def clean(v, label='Nama', maxlen=100):
    v = (v or '').strip()
    if not v or len(v) > maxlen: raise ValueError(f'{label} wajib diisi (maks {maxlen} karakter).')
    return v

# ---------- dompet ----------
WALLET_SQL = '''SELECT w.id, w.name, w.kind, w.opening, w.is_default,
 w.opening
 + COALESCE((SELECT SUM(CASE WHEN t.tipe='MASUK' THEN t.nominal ELSE -t.nominal END) FROM transaksi t WHERE t.wallet_id=w.id AND t.status='confirmed'),0)
 + COALESCE((SELECT SUM(m.amount) FROM wallet_moves m WHERE m.destination=w.id),0)
 - COALESCE((SELECT SUM(m.amount) FROM wallet_moves m WHERE m.origin=w.id),0) AS balance
 FROM wallets w WHERE w.user_id=? ORDER BY w.is_default DESC, w.id'''

def wallets(uid):
    ws = query(WALLET_SQL, (uid,))
    for w in ws:
        w['balance'] = num(w['balance']); w['opening'] = num(w['opening'])
        w['kind_label'], w['icon'] = WALLET_KINDS.get(w['kind'], WALLET_KINDS['other'])
    return ws

def default_wallet(uid):
    r = one('SELECT id FROM wallets WHERE user_id=? ORDER BY is_default DESC, id LIMIT 1', (uid,))
    if r: return r['id']
    return query('INSERT INTO wallets(user_id,name,kind,opening,is_default) VALUES(?,?,?,?,1)', (uid, 'Dompet Utama', 'cash', 0), True)

def migrate_legacy():
    """Upgrade dari versi lama: pastikan tiap akun punya dompet utama & tak ada transaksi 'tanpa dompet'."""
    for u in query('SELECT id FROM users'):
        w = default_wallet(u['id'])
        if not one('SELECT id FROM wallets WHERE user_id=? AND is_default=1', (u['id'],)):
            query('UPDATE wallets SET is_default=1 WHERE id=?', (w,), True)
        query('UPDATE transaksi SET wallet_id=? WHERE user_id=? AND wallet_id IS NULL', (w, u['id']), True)

def own_wallet(uid, wid):
    if wid in (None, '', 0): return default_wallet(uid)
    r = one('SELECT id FROM wallets WHERE id=? AND user_id=?', (int(wid), uid))
    if not r: raise ValueError('Dompet tidak valid.')
    return r['id']

# ---------- kategori ----------
def categories(uid, tipe):
    base = DEFAULT_IN if tipe == 'MASUK' else DEFAULT_OUT
    custom = [r['name'] for r in query('SELECT name FROM categories WHERE user_id=? AND tipe=? ORDER BY id', (uid, tipe))]
    return base[:-1] + [c for c in custom if c not in base] + base[-1:]

def remember_category(uid, tipe, name):
    if name in DEFAULT_IN + DEFAULT_OUT or tipe not in ('MASUK', 'KELUAR'): return
    if not one('SELECT id FROM categories WHERE user_id=? AND tipe=? AND name=?', (uid, tipe, name)):
        query('INSERT INTO categories(user_id,name,tipe) VALUES(?,?,?)', (uid, name, tipe), True)

# ---------- transaksi ----------
def save_tx(uid, tipe, nominal, kategori, catatan='', sumber='Web', status='confirmed', event=None, wallet=None, when=None):
    if tipe not in ('MASUK', 'KELUAR', 'UNKNOWN') or not 0 <= nominal <= MAX or (status == 'confirmed' and (tipe == 'UNKNOWN' or nominal <= 0)):
        raise ValueError('Transaksi tidak valid.')
    kategori = clean(kategori or 'Lainnya', 'Kategori')
    wid = own_wallet(uid, wallet)
    if status == 'confirmed': remember_category(uid, tipe, kategori)
    return query('INSERT INTO transaksi(user_id,tipe,nominal,kategori,catatan,waktu,sumber,status,event_id,wallet_id) VALUES(?,?,?,?,?,?,?,?,?,?)',
                 (uid, tipe, nominal, kategori, (catatan or '')[:500], when or now(), sumber, status, event, wid), True)

def parse_when(v):
    if not v: return now()
    try: d = datetime.fromisoformat(v.replace('T', ' '))
    except ValueError: raise ValueError('Tanggal tidak valid.')
    if d.year < 2000 or d > datetime.now() + timedelta(days=1): raise ValueError('Tanggal tidak valid.')
    return d.strftime('%Y-%m-%d %H:%M:%S')

def tx_query(uid, status='confirmed', wallet=None, q=None, tipe=None, start=None, end=None, limit=None, offset=0):
    sql = '''SELECT t.*, w.name AS wallet_name FROM transaksi t LEFT JOIN wallets w ON w.id=t.wallet_id WHERE t.user_id=?'''
    a = [uid]
    if status: sql += ' AND t.status=?'; a.append(status)
    if wallet: sql += ' AND t.wallet_id=?'; a.append(int(wallet))
    if tipe in ('MASUK', 'KELUAR'): sql += ' AND t.tipe=?'; a.append(tipe)
    if q: sql += ' AND (t.kategori LIKE ? OR t.catatan LIKE ?)'; a += [f'%{q}%'] * 2
    if start: sql += ' AND t.waktu>=?'; a.append(start + ' 00:00:00')
    if end: sql += ' AND t.waktu<=?'; a.append(end + ' 23:59:59')
    sql += ' ORDER BY t.waktu DESC, t.id DESC'
    if limit: sql += f' LIMIT {int(limit)} OFFSET {int(offset)}'
    rows = query(sql, tuple(a))
    for r in rows: r['nominal'] = num(r['nominal']); r['emoji'] = emoji(r['kategori'])
    return rows

def ledger(uid, wallet=None):
    """Mutasi lengkap semua dompet (atau satu dompet) dengan saldo berjalan. Urut lama -> baru."""
    ws = {w['id']: w for w in wallets(uid)}
    scope = [int(wallet)] if wallet and int(wallet) in ws else list(ws)
    base = sum(ws[i]['opening'] for i in scope)
    ent = []
    for r in query("SELECT t.* FROM transaksi t WHERE t.user_id=? AND t.status='confirmed'", (uid,)):
        if r['wallet_id'] not in scope: continue
        n = num(r['nominal'])
        ent.append(dict(kind='tx', id=r['id'], waktu=r['waktu'], title=r['catatan'] or r['kategori'], kategori=r['kategori'], wallet=ws[r['wallet_id']]['name'],
                        tipe=r['tipe'], delta=n if r['tipe'] == 'MASUK' else -n, sumber=r['sumber'], emoji=emoji(r['kategori'])))
    for m in query('SELECT * FROM wallet_moves WHERE user_id=?', (uid,)):
        o, d = m['origin'], m['destination']
        if o not in ws or d not in ws: continue
        n = num(m['amount']); delta = (n if d in scope else 0) - (n if o in scope else 0)
        if o not in scope and d not in scope: continue
        ent.append(dict(kind='move', id=m['id'], waktu=m['created'], title=f"Transfer {ws[o]['name']} → {ws[d]['name']}", kategori='Transfer antar dompet',
                        wallet=ws[o]['name'] + ' → ' + ws[d]['name'], tipe='TRANSFER', delta=delta, sumber='Web', emoji='🔁', amount=n))
    ent.sort(key=lambda e: (e['waktu'], e['kind'] == 'move', e['id']))
    bal = base
    for e in ent:
        bal += e['delta']; e['balance'] = bal
    return ent, base, bal

def month_summary(uid, month=None):
    month = month or now()[:7]
    rows = query("SELECT tipe, kategori, SUM(nominal) AS n FROM transaksi WHERE user_id=? AND status='confirmed' AND waktu LIKE ? GROUP BY tipe, kategori", (uid, month + '%'))
    inc = sum(num(r['n']) for r in rows if r['tipe'] == 'MASUK'); out = sum(num(r['n']) for r in rows if r['tipe'] == 'KELUAR')
    cats = sorted(((r['kategori'], num(r['n'])) for r in rows if r['tipe'] == 'KELUAR'), key=lambda a: -a[1])
    return inc, out, cats

def totals(uid):
    r = one("SELECT COALESCE(SUM(CASE WHEN tipe='MASUK' THEN nominal END),0) AS i, COALESCE(SUM(CASE WHEN tipe='KELUAR' THEN nominal END),0) AS o FROM transaksi WHERE user_id=? AND status='confirmed'", (uid,))
    return num(r['i']), num(r['o'])

def week_series(uid):
    today = datetime.now(TZ).date(); days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    rows = query("SELECT SUBSTR(waktu,1,10) AS d, tipe, SUM(nominal) AS n FROM transaksi WHERE user_id=? AND status='confirmed' AND waktu>=? GROUP BY SUBSTR(waktu,1,10), tipe", (uid, days[0].isoformat()))
    m = {(r['d'], r['tipe']): num(r['n']) for r in rows}
    names = ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min']
    return [dict(label=names[d.weekday()], inc=m.get((d.isoformat(), 'MASUK'), 0), out=m.get((d.isoformat(), 'KELUAR'), 0)) for d in days]

def donut(cats, total):
    out, acc = [], 0
    for i, (name, n) in enumerate(cats[:6]):
        pct = 100 * n / total if total else 0
        out.append(dict(name=name, n=n, pct=round(pct), color=PALETTE[i % len(PALETTE)], start=acc, len=pct, emoji=emoji(name))); acc += pct
    return out

def budgets_with_usage(uid, month=None):
    month = month or now()[:7]
    bs = query('SELECT * FROM budgets WHERE user_id=? AND period=? ORDER BY id', (uid, month))
    used = {r['kategori'].casefold(): num(r['n']) for r in query("SELECT kategori, SUM(nominal) AS n FROM transaksi WHERE user_id=? AND status='confirmed' AND tipe='KELUAR' AND waktu LIKE ? GROUP BY kategori", (uid, month + '%'))}
    for b in bs:
        b['amount'] = num(b['amount']); b['used'] = used.get(b['category'].casefold(), 0); b['pct'] = min(100, round(100 * b['used'] / b['amount'])) if b['amount'] else 0; b['emoji'] = emoji(b['category'])
    return bs

# ---------- tautan bot ----------
def new_link_code(uid):
    import secrets
    query('DELETE FROM link_codes WHERE user_id=? OR expires<?', (uid, now()), True)
    code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
    query('INSERT INTO link_codes(code,user_id,expires) VALUES(?,?,?)', (code, uid, (datetime.now(TZ) + timedelta(minutes=15)).strftime('%Y-%m-%d %H:%M:%S')), True)
    return code

def redeem_link_code(channel, sender, code):
    r = one('SELECT * FROM link_codes WHERE code=?', (code.upper(),))
    if not r or r['expires'] < now(): return None
    query('DELETE FROM links WHERE channel=? AND sender=?', (channel, str(sender)), True)
    query('INSERT INTO links(channel,sender,user_id) VALUES(?,?,?)', (channel, str(sender), r['user_id']), True)
    query('DELETE FROM link_codes WHERE code=?', (r['code'],), True)
    return r['user_id']

def owner(channel, sender):
    r = one('SELECT user_id FROM links WHERE channel=? AND sender=?', (channel, str(sender)))
    return r['user_id'] if r else None

def rupiah(n): return 'Rp ' + f'{int(n):,}'.replace(',', '.')
