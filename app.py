import os, re, io, csv, json, hmac, hashlib, secrets, threading
from datetime import date, datetime
from functools import wraps
from flask import Flask, request, session, redirect, render_template, abort, flash, Response, g, url_for, send_from_directory, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from PIL import Image, ImageOps
import db, core, bots, ocr
from db import query, one, MYSQL

db.init(); core.migrate_legacy()
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY') or secrets.token_hex(32)
if app.secret_key == 'replace-with-random-secret': app.secret_key = secrets.token_hex(32)
app.config.update(MAX_CONTENT_LENGTH=10 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                  SESSION_COOKIE_SECURE=os.getenv('COOKIE_SECURE') == '1', PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 90)

def login_required(f):
    @wraps(f)
    def w(*a, **kw):
        if not g.user: return redirect('/login?next=' + request.path if request.method == 'GET' else '/login')
        return f(*a, **kw)
    return w

@app.before_request
def before():
    if 'csrf' not in session: session['csrf'] = secrets.token_hex(24)
    g.user = None
    if session.get('uid'):
        g.user = one('SELECT id,username,nama,email,phone,birthdate,city,bio,theme,auto_confirm,created,(avatar IS NOT NULL) AS has_avatar,LENGTH(avatar) AS av FROM users WHERE id=?', (session['uid'],))
        if not g.user: session.clear()
    if request.method == 'POST' and not request.path.startswith(('/webhook/', '/share')):
        if not hmac.compare_digest(request.form.get('csrf', '') or request.headers.get('X-CSRF', ''), session['csrf']): abort(403)

@app.after_request
def headers(r):
    r.headers.setdefault('X-Content-Type-Options', 'nosniff'); r.headers.setdefault('Referrer-Policy', 'same-origin')
    if request.path.startswith(('/static/',)): r.headers.setdefault('Cache-Control', 'public, max-age=3600')
    elif r.mimetype == 'text/html': r.headers['Cache-Control'] = 'no-store'
    return r

app.jinja_env.globals['emoji'] = core.emoji

@app.context_processor
def ctx():
    d = dict(csrf=session.get('csrf'), user=g.user, today=core.now()[:10], engine='MySQL' if MYSQL else 'SQLite', page='')
    if g.user:
        d['pending_count'] = one("SELECT COUNT(*) AS n FROM transaksi WHERE user_id=? AND status='pending'", (g.user['id'],))['n']
        d['theme'] = g.user['theme']
    return d

@app.template_filter('rupiah')
def rupiah(n): return core.rupiah(n or 0)
@app.template_filter('plain')
def plain(n): return f'{int(n or 0):,}'.replace(',', '.')
BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
@app.template_filter('tgl')
def tgl(s):
    try: d = datetime.strptime(s[:10], '%Y-%m-%d')
    except Exception: return s
    return f'{d.day} {BULAN[d.month - 1]} {d.year}'
@app.template_filter('hari')
def hari(s):
    t = core.now()[:10]
    if s[:10] == t: return 'Hari ini'
    if s[:10] == (datetime.strptime(t, '%Y-%m-%d').date().fromordinal(datetime.strptime(t, '%Y-%m-%d').date().toordinal() - 1)).isoformat(): return 'Kemarin'
    return tgl(s)
@app.template_filter('jam')
def jam(s): return (s or '')[11:16]
@app.template_filter('initial')
def initial(n): return (n or '?').strip()[:1].upper()

def fail(msg='Data tidak valid.'): flash(msg, 'err')
def ok(msg): flash(msg, 'ok')

# ---------------- auth ----------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if g.user: return redirect('/')
    if request.method == 'POST':
        r = one('SELECT id,password FROM users WHERE username=?', (request.form.get('username', '').strip().lower(),))
        if r and check_password_hash(r['password'], request.form.get('password', '')):
            session.clear(); session['uid'] = r['id']; session.permanent = True
            nxt = request.args.get('next', '/'); return redirect(nxt if nxt.startswith('/') and not nxt.startswith('//') else '/')
        fail('Username atau password salah.')
    return render_template('auth.html', register=False)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if g.user: return redirect('/')
    if request.method == 'POST':
        f = request.form; n = f.get('nama', '').strip(); u = f.get('username', '').strip().lower(); p = f.get('password', '')
        if not n or len(n) > 100 or not re.fullmatch(r'[a-z0-9_.-]{3,40}', u): fail('Nama wajib diisi dan username 3-40 karakter (huruf kecil, angka, titik, garis).')
        elif len(p) < 8: fail('Password minimal 8 karakter.')
        elif p != f.get('password2', p): fail('Konfirmasi password tidak sama.')
        elif one('SELECT id FROM users WHERE username=?', (u,)): fail('Username sudah digunakan.')
        else:
            uid = query('INSERT INTO users(nama,username,password,created) VALUES(?,?,?,?)', (n, u, generate_password_hash(p), core.now()), True)
            core.default_wallet(uid); session.clear(); session['uid'] = uid; session.permanent = True
            ok('Selamat datang di TabunganKu! 🎉'); return redirect('/')
    return render_template('auth.html', register=True)

@app.post('/logout')
def logout(): session.clear(); return redirect('/login')

# ---------------- beranda ----------------
@app.route('/')
@login_required
def home():
    uid = g.user['id']; ws = core.wallets(uid); ti, to = core.totals(uid); mi, mo, cats = core.month_summary(uid)
    bills = [b for b in query('SELECT * FROM bills WHERE user_id=? AND paid=0 ORDER BY due LIMIT 3', (uid,))]
    week = core.week_series(uid); peak = max([1] + [max(d['inc'], d['out']) for d in week])
    alerts = [b for b in core.budgets_with_usage(uid) if b['pct'] >= 80]
    return render_template('home.html', page='home', wallets=ws, balance=sum(w['balance'] for w in ws), ti=ti, to=to, mi=mi, mo=mo,
                           donut=core.donut(cats, mo), week=week, peak=peak, recent=core.tx_query(uid, limit=5), bills=bills, alerts=alerts)

# ---------------- transaksi ----------------
def cat_ctx(uid): return {'OUT': core.categories(uid, 'KELUAR'), 'IN': core.categories(uid, 'MASUK')}

@app.route('/transaksi/baru', methods=['GET', 'POST'])
@login_required
def tx_new():
    uid = g.user['id']
    if request.method == 'POST':
        f = request.form
        try:
            cat = f.get('kategori_custom', '').strip() if f.get('kategori') == '__custom__' else f.get('kategori', '')
            core.save_tx(uid, f.get('tipe', ''), core.parse_money(f.get('nominal')), cat, f.get('catatan', ''), 'Manual', wallet=f.get('wallet'), when=core.parse_when(f.get('waktu')))
            ok('Transaksi tersimpan ✔'); return redirect(request.form.get('next') or '/riwayat')
        except ValueError as e: fail(str(e))
    return render_template('tx_form.html', page='new', tx=None, cats=cat_ctx(uid), wallets=core.wallets(uid), tipe=request.args.get('tipe', 'KELUAR'), now_local=core.now()[:16].replace(' ', 'T'))

@app.route('/transaksi/<int:id>/edit', methods=['GET', 'POST'])
@login_required
def tx_edit(id):
    uid = g.user['id']; tx = one('SELECT * FROM transaksi WHERE id=? AND user_id=? AND status=?', (id, uid, 'confirmed'))
    if not tx: abort(404)
    if request.method == 'POST':
        f = request.form
        try:
            tipe = f.get('tipe', ''); assert tipe in ('MASUK', 'KELUAR')
            cat = f.get('kategori_custom', '').strip() if f.get('kategori') == '__custom__' else f.get('kategori', '')
            cat = core.clean(cat, 'Kategori'); core.remember_category(uid, tipe, cat)
            query('UPDATE transaksi SET tipe=?,nominal=?,kategori=?,catatan=?,wallet_id=?,waktu=? WHERE id=? AND user_id=?',
                  (tipe, core.parse_money(f.get('nominal')), cat, f.get('catatan', '')[:500], core.own_wallet(uid, f.get('wallet')), core.parse_when(f.get('waktu')), id, uid), True)
            ok('Perubahan disimpan ✔'); return redirect('/riwayat')
        except (ValueError, AssertionError) as e: fail(str(e) if isinstance(e, ValueError) else 'Jenis transaksi tidak valid.')
    tx['nominal'] = core.num(tx['nominal'])
    return render_template('tx_form.html', page='history', tx=tx, cats=cat_ctx(uid), wallets=core.wallets(uid), tipe=tx['tipe'], now_local=tx['waktu'][:16].replace(' ', 'T'))

@app.post('/transaksi/<int:id>/hapus')
@login_required
def tx_delete(id):
    query('DELETE FROM scan_images WHERE tx_id=? AND user_id=?', (id, g.user['id']), True)
    query('DELETE FROM transaksi WHERE id=? AND user_id=?', (id, g.user['id']), True); ok('Transaksi dihapus.'); return redirect(request.form.get('next') or '/riwayat')

@app.route('/riwayat')
@login_required
def history():
    uid = g.user['id']; a = request.args; per = 25; pg = max(1, int(a.get('p', 1)) if a.get('p', '1').isdigit() else 1)
    kw = dict(wallet=a.get('wallet') or None, q=(a.get('q') or '').strip() or None, tipe=a.get('tipe'), start=a.get('dari') or None, end=a.get('sampai') or None)
    rows = core.tx_query(uid, limit=per + 1, offset=(pg - 1) * per, **kw); more = len(rows) > per; rows = rows[:per]
    groups = []
    for r in rows:
        d = r['waktu'][:10]
        if not groups or groups[-1]['d'] != d: groups.append(dict(d=d, items=[], net=0))
        groups[-1]['items'].append(r); groups[-1]['net'] += r['nominal'] if r['tipe'] == 'MASUK' else -r['nominal']
    return render_template('history.html', page='history', groups=groups, wallets=core.wallets(uid), f=a, pg=pg, more=more, count=len(rows))

# ---------------- mutasi ----------------
def mutasi_rows():
    uid = g.user['id']; a = request.args
    ent, base, end = core.ledger(uid, a.get('wallet') or None)
    q = (a.get('q') or '').strip().lower(); tipe = a.get('tipe'); d1 = a.get('dari'); d2 = a.get('sampai')
    rows = [e for e in ent if (not q or q in (e['title'] + e['kategori']).lower()) and (tipe not in ('MASUK', 'KELUAR', 'TRANSFER') or e['tipe'] == tipe)
            and (not d1 or e['waktu'][:10] >= d1) and (not d2 or e['waktu'][:10] <= d2)]
    return rows, base, end

@app.route('/mutasi')
@login_required
def mutasi():
    rows, base, end = mutasi_rows(); ws = core.wallets(g.user['id'])
    inc = sum(r['delta'] for r in rows if r['delta'] > 0); out = -sum(r['delta'] for r in rows if r['delta'] < 0)
    return render_template('mutasi.html', page='mutasi', rows=rows[::-1][:300], total=len(rows), base=base, end=end, inc=inc, out=out, wallets=ws, f=request.args)

@app.get('/mutasi/export/<fmt>')
@login_required
def mutasi_export(fmt):
    rows, base, end = mutasi_rows()
    data = [['Waktu', 'Jenis', 'Keterangan', 'Kategori', 'Dompet', 'Sumber', 'Masuk', 'Keluar', 'Saldo']]
    for r in rows: data.append([r['waktu'], {'MASUK': 'Pemasukan', 'KELUAR': 'Pengeluaran', 'TRANSFER': 'Transfer'}[r['tipe']], r['title'], r['kategori'], r['wallet'], r['sumber'], r['delta'] if r['delta'] > 0 else '', -r['delta'] if r['delta'] < 0 else '', r['balance']])
    safe = lambda v: ("'" + v) if isinstance(v, str) and v[:1] in ('=', '+', '-', '@', '\t', '\r') else v
    if fmt == 'csv':
        f = io.StringIO(); w = csv.writer(f)
        for row in data: w.writerow([safe(v) for v in row])
        return Response('\ufeff' + f.getvalue(), mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=mutasi.csv'})
    s = io.BytesIO()
    if fmt == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        wb = Workbook(); sh = wb.active; sh.title = 'Mutasi'
        for row in data: sh.append([safe(v) for v in row])
        for c in sh[1]: c.font = Font(bold=True, color='FFFFFF'); c.fill = PatternFill('solid', fgColor='2F6BFF')
        for col, wd in zip('ABCDEFGHI', [20, 12, 34, 20, 22, 12, 14, 14, 16]): sh.column_dimensions[col].width = wd
        sh.freeze_panes = 'A2'; wb.save(s); mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif fmt == 'pdf':
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import landscape, A4
        from xml.sax.saxutils import escape
        st = getSampleStyleSheet(); sm = st['BodyText']; sm.fontSize = 7.5; sm.leading = 9.5
        t = Table([[Paragraph(escape(str(v if v != '' else '')), sm) for v in row] for row in data], colWidths=[85, 55, 150, 80, 85, 45, 60, 60, 70], repeatRows=1)
        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#dbe7ff')), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), .3, colors.lightgrey)]))
        SimpleDocTemplate(s, pagesize=landscape(A4), leftMargin=24, rightMargin=24).build([Paragraph('TabunganKu | Laporan Mutasi', st['Title']), t]); mime = 'application/pdf'
    else: abort(404)
    return Response(s.getvalue(), mimetype=mime, headers={'Content-Disposition': f'attachment; filename=mutasi.{fmt}'})

# ---------------- scan ----------------
@app.route('/scan', methods=['GET', 'POST'])
@login_required
def scan():
    uid = g.user['id']
    if request.method == 'POST':
        f = request.files.get('image')
        if not f or not f.filename: fail('Pilih gambar dulu.')
        else:
            try:
                tid, res, dup = bots.make_draft(uid, f.read(), 'Scan Web')
                if dup: ok('Gambar ini sudah pernah dipindai.')
                return redirect(f'/scan/{tid}')
            except (ValueError, RuntimeError) as e: fail(str(e))
            except Exception as e: fail('Gagal membaca gambar. Coba foto yang lebih jelas.'); app.logger.exception(e)
    pend = core.tx_query(uid, status='pending')
    ai = bool(os.getenv('ANTHROPIC_API_KEY'))
    return render_template('scan.html', page='scan', pending=pend, ai=ai, ocr=None if ai else ocr.status())

@app.route('/share', methods=['GET', 'POST'])
def share_target():  # Web Share Target (PWA): "Bagikan > TabunganKu" dari galeri/WhatsApp/Telegram
    if not g.user: return redirect('/login')
    f = request.files.get('image')
    if request.method == 'POST' and f:
        try:
            tid, res, dup = bots.make_draft(g.user['id'], f.read(), 'Bagikan'); return redirect(f'/scan/{tid}')
        except Exception as e: flash(str(e) if isinstance(e, (ValueError, RuntimeError)) else 'Gagal membaca gambar.', 'err')
    return redirect('/scan')

@app.route('/scan/<int:id>', methods=['GET', 'POST'])
@login_required
def scan_review(id):
    uid = g.user['id']; tx = one("SELECT * FROM transaksi WHERE id=? AND user_id=? AND status='pending'", (id, uid))
    if not tx:
        if one('SELECT id FROM transaksi WHERE id=? AND user_id=?', (id, uid)): ok('Transaksi ini sudah dikonfirmasi.'); return redirect('/riwayat')
        abort(404)
    if request.method == 'POST':
        f = request.form
        if f.get('action') == 'delete':
            query('DELETE FROM scan_images WHERE tx_id=? AND user_id=?', (id, uid), True); query("DELETE FROM transaksi WHERE id=? AND user_id=? AND status='pending'", (id, uid), True)
            ok('Draf dibuang.'); return redirect('/scan')
        try:
            tipe = f.get('tipe', ''); assert tipe in ('MASUK', 'KELUAR')
            cat = f.get('kategori_custom', '').strip() if f.get('kategori') == '__custom__' else f.get('kategori', '')
            cat = core.clean(cat, 'Kategori'); core.remember_category(uid, tipe, cat)
            query("UPDATE transaksi SET tipe=?,nominal=?,kategori=?,catatan=?,wallet_id=?,waktu=?,status='confirmed' WHERE id=? AND user_id=? AND status='pending'",
                  (tipe, core.parse_money(f.get('nominal')), cat, f.get('catatan', '')[:500], core.own_wallet(uid, f.get('wallet')), core.parse_when(f.get('waktu')), id, uid), True)
            ok('Transaksi dikonfirmasi ✔'); return redirect('/riwayat')
        except (ValueError, AssertionError) as e: fail(str(e) if isinstance(e, ValueError) else 'Pilih jenis transaksi (masuk/keluar).')
    info = one('SELECT ocr_text, engine FROM scan_images WHERE tx_id=?', (id,)) or {}
    tx['nominal'] = core.num(tx['nominal'])
    return render_template('scan_review.html', page='scan', tx=tx, info=info, cats=cat_ctx(uid), wallets=core.wallets(uid), now_local=tx['waktu'][:16].replace(' ', 'T'))

# ---------------- dompet ----------------
@app.route('/dompet')
@login_required
def wallets_page():
    uid = g.user['id']; ws = core.wallets(uid)
    moves = query('SELECT m.*, a.name AS an, b.name AS bn FROM wallet_moves m JOIN wallets a ON a.id=m.origin JOIN wallets b ON b.id=m.destination WHERE m.user_id=? ORDER BY m.created DESC, m.id DESC LIMIT 15', (uid,))
    return render_template('wallets.html', page='wallets', wallets=ws, moves=moves, total=sum(w['balance'] for w in ws), kinds=core.WALLET_KINDS)

@app.post('/dompet/<action>')
@login_required
def wallet_action(action):
    uid = g.user['id']; f = request.form
    try:
        if action == 'baru':
            op = int(core.parse_money(f['opening'])) if re.sub(r'\D', '', f.get('opening', '')) not in ('', '0') else 0
            kind = f.get('kind') if f.get('kind') in core.WALLET_KINDS else 'other'
            query('INSERT INTO wallets(user_id,name,kind,opening,is_default) VALUES(?,?,?,?,0)', (uid, core.clean(f.get('name')), kind, op), True); ok('Dompet ditambahkan.')
        elif action == 'transfer':
            a, b = int(f['origin']), int(f['destination']); n = core.parse_money(f['amount']); ws = {w['id']: w for w in core.wallets(uid)}
            if a == b or a not in ws or b not in ws: raise ValueError('Pilih dua dompet yang berbeda.')
            if ws[a]['balance'] < n: raise ValueError('Saldo dompet asal tidak cukup.')
            query('INSERT INTO wallet_moves(user_id,origin,destination,amount,note,created) VALUES(?,?,?,?,?,?)', (uid, a, b, n, f.get('note', '')[:200], core.now()), True); ok('Transfer berhasil.')
        elif action == 'rename':
            query('UPDATE wallets SET name=? WHERE id=? AND user_id=?', (core.clean(f.get('name')), int(f['id']), uid), True); ok('Nama dompet diubah.')
        elif action == 'hapus':
            wid = int(f['id']); w = one('SELECT is_default FROM wallets WHERE id=? AND user_id=?', (wid, uid))
            if not w: abort(404)
            if w['is_default']: raise ValueError('Dompet utama tidak bisa dihapus.')
            if one('SELECT id FROM transaksi WHERE wallet_id=? LIMIT 1', (wid,)) or one('SELECT id FROM wallet_moves WHERE origin=? OR destination=? LIMIT 1', (wid, wid)):
                raise ValueError('Dompet masih punya transaksi. Pindahkan dulu lewat Transfer atau edit transaksinya.')
            query('DELETE FROM wallets WHERE id=? AND user_id=?', (wid, uid), True); ok('Dompet dihapus.')
        else: abort(404)
    except (ValueError, KeyError) as e: fail(str(e) if isinstance(e, ValueError) else 'Data tidak lengkap.')
    return redirect('/dompet')

# ---------------- rencana (anggaran, target, tagihan) ----------------
@app.route('/rencana')
@login_required
def plan():
    uid = g.user['id']
    return render_template('plan.html', page='plan', budgets=core.budgets_with_usage(uid), goals=query('SELECT * FROM goals WHERE user_id=? ORDER BY id', (uid,)),
                           bills=query('SELECT * FROM bills WHERE user_id=? ORDER BY paid, due', (uid,)), cats=core.categories(uid, 'KELUAR'), month=core.now()[:7])

@app.post('/rencana/<action>')
@login_required
def plan_action(action):
    uid = g.user['id']; f = request.form
    try:
        if action == 'anggaran':
            p = core.now()[:7]; cat = core.clean(f.get('kategori_custom') if f.get('kategori') == '__custom__' else f.get('kategori'), 'Kategori'); n = core.parse_money(f.get('amount'))
            old = one('SELECT id FROM budgets WHERE user_id=? AND category=? AND period=?', (uid, cat, p))
            if old: query('UPDATE budgets SET amount=? WHERE id=? AND user_id=?', (n, old['id'], uid), True)
            else: query('INSERT INTO budgets(user_id,category,period,amount) VALUES(?,?,?,?)', (uid, cat, p, n), True)
            ok('Anggaran disimpan.')
        elif action == 'target':
            query('INSERT INTO goals(user_id,name,target,saved) VALUES(?,?,?,0)', (uid, core.clean(f.get('name')), core.parse_money(f.get('target'))), True); ok('Target dibuat.')
        elif action == 'isi':
            gid = int(f['id']); add = core.parse_money(f.get('amount')); gl = one('SELECT target,saved FROM goals WHERE id=? AND user_id=?', (gid, uid))
            if not gl: abort(404)
            query('UPDATE goals SET saved=? WHERE id=? AND user_id=?', (min(core.MAX, core.num(gl['saved']) + add), gid, uid), True); ok('Progres target diperbarui.')
        elif action == 'tagihan':
            due = date.fromisoformat(f.get('due', '')).isoformat(); query('INSERT INTO bills(user_id,name,amount,due,paid) VALUES(?,?,?,?,0)', (uid, core.clean(f.get('name')), core.parse_money(f.get('amount')), due), True); ok('Tagihan ditambahkan.')
        elif action == 'lunas': query('UPDATE bills SET paid=1 WHERE id=? AND user_id=?', (int(f['id']), uid), True); ok('Tagihan ditandai lunas.')
        elif action == 'hapus':
            t = f.get('table'); assert t in ('budgets', 'goals', 'bills'); query(f'DELETE FROM {t} WHERE id=? AND user_id=?', (int(f['id']), uid), True); ok('Dihapus.')
        else: abort(404)
    except (ValueError, KeyError, AssertionError) as e: fail(str(e) if isinstance(e, ValueError) and 'fromisoformat' not in str(e) else 'Periksa kembali data yang dimasukkan.')
    return redirect('/rencana')

# ---------------- profil ----------------
@app.route('/profil')
@login_required
def profile():
    uid = g.user['id']; ti, to = core.totals(uid)
    stats = dict(tx=one("SELECT COUNT(*) AS n FROM transaksi WHERE user_id=? AND status='confirmed'", (uid,))['n'], wallets=len(core.wallets(uid)), saved=ti - to)
    return render_template('profile.html', page='profile', stats=stats)

@app.post('/profil/simpan')
@login_required
def profile_save():
    f = request.form
    try:
        email = f.get('email', '').strip()
        if email and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email): raise ValueError('Format email tidak valid.')
        phone = re.sub(r'[^\d+]', '', f.get('phone', ''))[:20]
        bd = f.get('birthdate', '').strip()
        if bd: date.fromisoformat(bd)
        query('UPDATE users SET nama=?,email=?,phone=?,birthdate=?,city=?,bio=? WHERE id=?',
              (core.clean(f.get('nama')), email[:150], phone, bd, f.get('city', '').strip()[:100], f.get('bio', '').strip()[:300], g.user['id']), True); ok('Profil diperbarui ✔')
    except ValueError as e: fail(str(e) if 'isoformat' not in str(e) else 'Tanggal lahir tidak valid.')
    return redirect('/profil')

@app.post('/profil/foto')
@login_required
def avatar_upload():
    uid = g.user['id']
    if request.form.get('hapus'): query('UPDATE users SET avatar=NULL WHERE id=?', (uid,), True); ok('Foto profil dihapus.'); return redirect('/profil')
    f = request.files.get('foto')
    try:
        im = Image.open(f.stream); im.verify(); f.stream.seek(0); im = ImageOps.exif_transpose(Image.open(f.stream)).convert('RGB')
        im = ImageOps.fit(im, (320, 320), Image.LANCZOS); b = io.BytesIO(); im.save(b, 'JPEG', quality=86)
        query('UPDATE users SET avatar=? WHERE id=?', (b.getvalue(), uid), True); ok('Foto profil diperbarui ✔')
    except Exception: fail('File harus berupa gambar (JPG/PNG/WebP).')
    return redirect('/profil')

@app.get('/avatar')
@login_required
def avatar():
    r = one('SELECT avatar FROM users WHERE id=?', (g.user['id'],))
    if not r or not r['avatar']: abort(404)
    return Response(bytes(r['avatar']), mimetype='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})

@app.post('/profil/tema')
@login_required
def theme():
    t = request.form.get('theme') or (request.get_json(silent=True) or {}).get('theme')
    if t in ('light', 'dark', 'auto'): query('UPDATE users SET theme=? WHERE id=?', (t, g.user['id']), True)
    return ('', 204) if request.headers.get('X-CSRF') else redirect(request.referrer or '/profil')

@app.post('/profil/password')
@login_required
def password():
    f = request.form; old = one('SELECT password FROM users WHERE id=?', (g.user['id'],))['password']
    if not check_password_hash(old, f.get('old', '')) or not 8 <= len(f.get('new', '')) <= 128: fail('Password lama salah atau password baru kurang dari 8 karakter.'); return redirect('/profil')
    query('UPDATE users SET password=? WHERE id=?', (generate_password_hash(f['new']), g.user['id']), True); session.clear(); flash('Password diganti. Silakan masuk lagi.', 'ok'); return redirect('/login')

@app.post('/profil/auto')
@login_required
def auto_confirm():
    query('UPDATE users SET auto_confirm=? WHERE id=?', (1 if request.form.get('auto') else 0, g.user['id']), True); ok('Pengaturan disimpan.'); return redirect('/integrasi')

# backup / restore
BK_TABLES = ['wallets', 'transaksi', 'wallet_moves', 'budgets', 'goals', 'bills', 'categories']
BK_COLS = {'wallets': ['name', 'kind', 'opening', 'is_default'], 'transaksi': ['tipe', 'nominal', 'kategori', 'catatan', 'waktu', 'sumber', 'status', 'wallet_id'],
           'wallet_moves': ['origin', 'destination', 'amount', 'note', 'created'], 'budgets': ['category', 'period', 'amount'], 'goals': ['name', 'target', 'saved'],
           'bills': ['name', 'amount', 'due', 'paid'], 'categories': ['name', 'tipe']}
@app.get('/backup')
@login_required
def backup():
    u = g.user['id']; data = {t: query(f'SELECT * FROM {t} WHERE user_id=? ORDER BY id', (u,)) for t in BK_TABLES}
    return Response(json.dumps({'version': 2, 'data': data}, default=str), mimetype='application/json', headers={'Content-Disposition': 'attachment; filename=tabunganku-backup.json'})

@app.post('/restore')
@login_required
def restore():
    u = g.user['id']; c = db.connect(); cur = c.cursor()
    def ex(s, a=()): cur.execute(s.replace('?', '%s') if MYSQL else s, a)
    try:
        p = json.load(request.files['backup']); assert p['version'] in (1, 2); data = p['data']; mp = {}
        for t in ['transaksi', 'wallet_moves', 'budgets', 'goals', 'bills']:
            ex(f'SELECT COUNT(*) AS n FROM {t} WHERE user_id=?', (u,)); assert cur.fetchone()['n'] == 0
        ex('DELETE FROM wallets WHERE user_id=?', (u,))
        for t in BK_TABLES:
            rows = data.get(t, []); assert isinstance(rows, list) and len(rows) <= 50000
            for r in rows:
                r = dict(r); cols = BK_COLS[t]
                for k in cols: r.setdefault(k, None if k in ('wallet_id', 'note', 'kind') else r.get(k))
                for k in ('opening', 'nominal', 'amount', 'target', 'saved'):
                    if k in cols: assert type(r[k]) is int and 0 <= r[k] <= core.MAX
                if t == 'wallets': r['kind'] = r['kind'] if r['kind'] in core.WALLET_KINDS else 'other'; r['is_default'] = int(bool(r['is_default']))
                if t == 'transaksi':
                    assert r['tipe'] in ('MASUK', 'KELUAR', 'UNKNOWN') and r['status'] in ('pending', 'confirmed'); assert r['status'] != 'confirmed' or (r['nominal'] > 0 and r['tipe'] != 'UNKNOWN')
                    r['wallet_id'] = mp.get(r['wallet_id']) or next(iter(mp.values()))
                if t == 'wallet_moves': r['origin'] = mp[r['origin']]; r['destination'] = mp[r['destination']]; assert r['origin'] != r['destination'] and r['amount'] > 0
                if t == 'budgets': assert r['amount'] > 0; date.fromisoformat(r['period'] + '-01')
                if t == 'goals': assert r['target'] > 0
                if t == 'bills': date.fromisoformat(r['due']); assert r['paid'] in (0, 1)
                ex(f"INSERT INTO {t}(user_id,{','.join(cols)}) VALUES({','.join(['?'] * (len(cols) + 1))})", [u] + [r[k] for k in cols])
                if t == 'wallets': mp[r['id']] = cur.lastrowid
        ex('SELECT COUNT(*) AS n FROM wallets WHERE user_id=?', (u,))
        if cur.fetchone()['n'] == 0: ex("INSERT INTO wallets(user_id,name,kind,opening,is_default) VALUES(?,?,?,?,1)", (u, 'Dompet Utama', 'cash', 0))
        c.commit(); ok('Backup dipulihkan.')
    except Exception: c.rollback(); fail('Restore gagal. Gunakan file backup TabunganKu pada akun yang masih kosong (belum ada transaksi).')
    finally: c.close()
    return redirect('/profil')

# ---------------- integrasi ----------------
@app.route('/integrasi')
@login_required
def integrations():
    uid = g.user['id']; links = query('SELECT channel,sender FROM links WHERE user_id=?', (uid,))
    code = one('SELECT code,expires FROM link_codes WHERE user_id=? AND expires>?', (uid, core.now()))
    return render_template('integrations.html', page='integrations', links=links, code=code, tg=bool(os.getenv('TELEGRAM_TOKEN')), tg_name=os.getenv('TELEGRAM_BOT_USERNAME', ''),
                           wa=bool(os.getenv('WA_TOKEN') and os.getenv('WA_PHONE_ID')), wa_number=os.getenv('WA_DISPLAY_NUMBER', ''), ai=bool(os.getenv('ANTHROPIC_API_KEY')), host=request.host_url.rstrip('/'), st=bots.read_status(),
                           wa_hooks=bool(os.getenv('WA_VERIFY_TOKEN') and os.getenv('WA_APP_SECRET')), tg_hook=bool(os.getenv('TELEGRAM_WEBHOOK_SECRET')))

@app.post('/integrasi/kode')
@login_required
def link_code(): core.new_link_code(g.user['id']); ok('Kode tautan dibuat. Berlaku 15 menit.'); return redirect('/integrasi')

@app.post('/integrasi/putus')
@login_required
def unlink():
    query('DELETE FROM links WHERE user_id=? AND channel=? AND sender=?', (g.user['id'], request.form.get('channel', ''), request.form.get('sender', '')), True); ok('Tautan diputus.'); return redirect('/integrasi')

@app.post('/integrasi/tes/<channel>')
@login_required
def integration_test(channel):
    if channel not in ('telegram', 'whatsapp'): abort(404)
    okk, msg = bots.tg_check() if channel == 'telegram' else bots.wa_check()
    flash(('✔ ' if okk else '✖ ') + msg, 'ok' if okk else 'err'); return redirect('/integrasi')

@app.post('/webhook/telegram')
def wh_telegram():
    sec = os.getenv('TELEGRAM_WEBHOOK_SECRET')
    if not sec or not os.getenv('TELEGRAM_TOKEN') or not hmac.compare_digest(request.headers.get('X-Telegram-Bot-Api-Secret-Token', ''), sec): abort(403)
    bots.tg_update(request.get_json(silent=True) or {}); return 'OK'

@app.route('/webhook/whatsapp', methods=['GET', 'POST'])
def wh_whatsapp():
    if request.method == 'GET':
        tok = os.getenv('WA_VERIFY_TOKEN')
        if tok and request.args.get('hub.mode') == 'subscribe' and hmac.compare_digest(request.args.get('hub.verify_token', ''), tok): return request.args.get('hub.challenge', '')
        abort(403)
    sec = os.getenv('WA_APP_SECRET')
    if not all([sec, os.getenv('WA_TOKEN'), os.getenv('WA_PHONE_ID')]): abort(403)
    exp = 'sha256=' + hmac.new(sec.encode(), request.get_data(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(request.headers.get('X-Hub-Signature-256', ''), exp): abort(403)
    payload = request.get_json(silent=True) or {}
    threading.Thread(target=bots.wa_payload, args=(payload,), daemon=True).start()  # Meta menunggu balasan cepat; OCR jalan di latar belakang
    return 'OK'

# ---------------- PWA ----------------
@app.get('/manifest.webmanifest')
def manifest():
    return jsonify({'name': 'TabunganKu', 'short_name': 'TabunganKu', 'description': 'Catat uang masuk & keluar, scan struk otomatis.', 'start_url': '/', 'scope': '/',
        'display': 'standalone', 'orientation': 'portrait', 'background_color': '#f4f7ff', 'theme_color': '#2f6bff', 'lang': 'id',
        'icons': [{'src': '/static/icons/icon-192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any'}, {'src': '/static/icons/icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'},
                  {'src': '/static/icons/maskable-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'}],
        'share_target': {'action': '/share', 'method': 'POST', 'enctype': 'multipart/form-data', 'params': {'files': [{'name': 'image', 'accept': ['image/*']}]}},
        'shortcuts': [{'name': 'Tambah transaksi', 'url': '/transaksi/baru'}, {'name': 'Scan struk', 'url': '/scan'}]})

@app.get('/favicon.ico')
def favicon(): return send_from_directory('static/icons', 'favicon.ico', mimetype='image/x-icon', max_age=86400)

@app.get('/sw.js')
def sw(): return send_from_directory('static', 'sw.js', mimetype='application/javascript', max_age=0)

@app.get('/offline')
def offline(): return render_template('error.html', code='Offline', msg='Tidak ada koneksi internet. Sambungkan lalu muat ulang.')

@app.errorhandler(404)
def nf(e): return render_template('error.html', code=404, msg='Halaman tidak ditemukan.'), 404
@app.errorhandler(403)
def forb(e): return render_template('error.html', code=403, msg='Sesi kedaluwarsa. Muat ulang halaman lalu coba lagi.'), 403
@app.errorhandler(413)
def big(e): return render_template('error.html', code=413, msg='File terlalu besar (maks 10 MB).'), 413

if __name__ == '__main__':
    app.run(host=os.getenv('BIND_HOST', '127.0.0.1'), port=int(os.getenv('PORT', '5000')), debug=os.getenv('FLASK_DEBUG') == '1')
