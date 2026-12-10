"""Deteksi transaksi dari gambar: AI vision (opsional, jika ANTHROPIC_API_KEY ada) lalu OCR Tesseract."""
import os, io, re, json, base64, shutil
from datetime import datetime, timedelta
import requests
from PIL import Image, ImageOps, ImageFilter

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_tess = {'cmd': None, 'src': None, 'checked': False}

def _clean_path(v):
    return (v or '').strip().strip('"').strip("'").strip()

def _candidates():
    """Daftar lokasi tesseract yang dicoba berurutan: .env -> PATH -> folder instalasi umum."""
    out = []
    env = _clean_path(os.getenv('TESSERACT_CMD'))
    if env:
        out.append((env, 'TESSERACT_CMD di .env'))
        if os.path.isdir(env):
            out.append((os.path.join(env, 'tesseract.exe'), 'TESSERACT_CMD (folder)')); out.append((os.path.join(env, 'tesseract'), 'TESSERACT_CMD (folder)'))
    w = shutil.which('tesseract')
    if w: out.append((w, 'PATH sistem'))
    if os.name == 'nt':
        for var in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA', 'PROGRAMW6432'):
            base = os.getenv(var)
            if not base: continue
            out.append((os.path.join(base, 'Tesseract-OCR', 'tesseract.exe'), 'folder instalasi standar'))
            out.append((os.path.join(base, 'Programs', 'Tesseract-OCR', 'tesseract.exe'), 'folder instalasi standar'))
        out.append(('C:/Tesseract-OCR/tesseract.exe', 'folder instalasi standar'))
        out.append((os.path.join(BASE_DIR, 'Tesseract-OCR', 'tesseract.exe'), 'folder proyek'))
    else:
        for p in ('/usr/bin/tesseract', '/usr/local/bin/tesseract', '/opt/homebrew/bin/tesseract'): out.append((p, 'folder sistem'))
    return out

def find_tesseract(refresh=False):
    """Kembalikan (path, sumber) atau (None, None). Hasil di-cache; refresh=True untuk cek ulang."""
    if _tess['checked'] and not refresh: return _tess['cmd'], _tess['src']
    found = (None, None)
    for path, why in _candidates():
        if path and os.path.isfile(path): found = (path, why); break
    _tess.update(cmd=found[0], src=found[1], checked=True)
    if found[0] and pytesseract is not None: pytesseract.pytesseract.tesseract_cmd = found[0]
    # bahasa tambahan yang ditaruh di folder proyek (tessdata/ind.traineddata) dipakai otomatis
    local = os.path.join(BASE_DIR, 'tessdata')
    if os.path.isdir(local) and any(f.endswith('.traineddata') for f in os.listdir(local)) and not os.getenv('TESSDATA_PREFIX'):
        os.environ['TESSDATA_PREFIX'] = local
    return found

def status():
    """Status OCR yang jujur (hasil pengecekan nyata) untuk halaman Scan & skrip cek."""
    if pytesseract is None:
        return {'ok': False, 'msg': 'Paket Python pytesseract belum terpasang. Jalankan: pip install -r requirements.txt'}
    cmd, why = find_tesseract(refresh=True)
    if not cmd:
        return {'ok': False, 'msg': 'Program Tesseract OCR tidak ditemukan di komputer ini. Jalankan pasang_tesseract.ps1 (Windows) atau lihat PANDUAN.md bagian 4.'}
    try:
        ver = str(pytesseract.get_tesseract_version())
        have = sorted(set(pytesseract.get_languages(config='')))
    except Exception as e:
        return {'ok': False, 'cmd': cmd, 'msg': 'Tesseract ditemukan di %s tetapi gagal dijalankan (%s).' % (cmd, type(e).__name__)}
    want = [l for l in (os.getenv('OCR_LANG', 'ind+eng')).split('+') if l]
    missing = [l for l in want if l not in have]
    return {'ok': True, 'cmd': cmd, 'src': why, 'version': ver, 'langs': have, 'missing': missing,
            'msg': 'Tesseract %s siap.' % ver + (' Bahasa belum ada: %s (hasil tetap bisa dibaca, tapi kurang akurat).' % ', '.join(missing) if missing else '')}

CATEGORIES_OUT = ['Makanan','Transportasi','Belanja','Tagihan','Pendidikan','Kesehatan','Hiburan','Transfer','Lainnya']
CATEGORIES_IN = ['Gaji','Bonus','Transfer','Lainnya']
KEYWORDS = [
 ('Makanan', r'resto|restaurant|kopi|coffee|cafe|kafe|makan|warung|bakso|nasi|ayam|pizza|burger|mie|gofood|grabfood|shopeefood|starbucks|kfc|mcd|bakery|roti'),
 ('Transportasi', r'parkir|bensin|pertamina|shell|grabcar|gocar|goride|grab|gojek|maxim|krl|tol|e-?toll|kai|tiket kereta|transjakarta'),
 ('Belanja', r'indomaret|alfamart|alfamidi|supermarket|hypermart|mart|toko|tokopedia|shopee|lazada|blibli|minimarket'),
 ('Tagihan', r'listrik|pln|token|pdam|internet|indihome|wifi|tagihan|pulsa|paket data|bpjs|cicilan|asuransi'),
 ('Pendidikan', r'sekolah|kuliah|spp|kursus|buku|gramedia|udemy'),
 ('Kesehatan', r'apotek|apotik|klinik|rumah sakit|dokter|kimia farma|guardian|halodoc'),
 ('Hiburan', r'netflix|spotify|bioskop|cgv|xxi|youtube|game|steam|disney'),
 ('Gaji', r'gaji|salary|payroll'),
]
IN_RE = r'uang masuk|dana masuk|transfer masuk|diterima|penerimaan|kredit|pemasukan|top ?up berhasil|cr\b|received|incoming'
OUT_RE = r'uang keluar|transfer keluar|transfer berhasil|pembayaran|bayar|debit|pengeluaran|pembelian|total belanja|struk|invoice|nota|payment|purchase|dk\b'

def _ocr_variants(im):
    im = ImageOps.exif_transpose(im).convert('L')
    w, h = im.size
    if max(w, h) < 1600:
        s = 1600 / max(w, h); im = im.resize((int(w*s), int(h*s)), Image.LANCZOS)
    elif max(w, h) > 3200:
        s = 3200 / max(w, h); im = im.resize((int(w*s), int(h*s)), Image.LANCZOS)
    a = ImageOps.autocontrast(im)
    b = a.filter(ImageFilter.SHARPEN).point(lambda p: 255 if p > 150 else 0)
    return [a, b, ImageOps.invert(a)]

def langs():
    want = os.getenv('OCR_LANG', 'ind+eng')
    try:
        have = set(pytesseract.get_languages(config=''))
        ok = [l for l in want.split('+') if l in have]
        return '+'.join(ok) or ('eng' if 'eng' in have else want)
    except Exception:
        return 'eng'

def _score(t):
    """Nilai kualitas hasil OCR: banyak angka + kata kunci struk/transfer."""
    s = len(re.findall(r'\d', t))
    if re.search(r'(?i)total|jumlah|nominal|rp|tanggal|bayar', t): s += 25
    return s

def tesseract_text(im):
    if pytesseract is None:
        raise RuntimeError('Paket pytesseract belum terpasang. Jalankan: pip install -r requirements.txt')
    cmd, _ = find_tesseract()
    if not cmd:
        raise RuntimeError('Program Tesseract OCR belum terpasang atau TESSERACT_CMD belum benar. Jalankan pasang_tesseract.ps1 atau lihat PANDUAN.md bagian 4.')
    try:
        pytesseract.get_tesseract_version()
    except Exception:
        raise RuntimeError('Tesseract ditemukan (%s) tetapi tidak bisa dijalankan. Pasang ulang Tesseract.' % cmd)
    lg = langs(); best = ''; best_s = -1
    for v in _ocr_variants(im):
        for psm in ('6', '4'):
            try:
                t = pytesseract.image_to_string(v, lang=lg, config='--psm ' + psm, timeout=25)
            except RuntimeError:
                continue
            sc = _score(t)
            if sc > best_s: best, best_s = t, sc
        if best_s >= 60 and re.search(r'(?i)total|jumlah|nominal|rp', best) and len(best) > 40: break
    return best

def parse_amount(s):
    s = s.strip().replace(' ', '')
    s = re.sub(r'[.,]\d{2}$', '', s) if re.search(r'[.,]\d{2}$', s) and re.search(r'[.,]\d{3}[.,]\d{2}$', s) else s
    d = re.sub(r'\D', '', s)
    return int(d) if d else 0

MONTHS = {'jan':1,'januari':1,'january':1,'feb':2,'februari':2,'february':2,'pebruari':2,'mar':3,'maret':3,'march':3,'apr':4,'april':4,
          'mei':5,'may':5,'jun':6,'juni':6,'june':6,'jul':7,'juli':7,'july':7,'agu':8,'agt':8,'agus':8,'agustus':8,'aug':8,'august':8,
          'sep':9,'sept':9,'september':9,'okt':10,'oktober':10,'oct':10,'october':10,'nov':11,'nop':11,'november':11,'nopember':11,'des':12,'desember':12,'dec':12,'december':12}
_MON_RE = '|'.join(sorted(MONTHS, key=len, reverse=True))
DATE_LABEL = re.compile(r'(?i)tanggal|tgl|date|waktu|time|jam')

def _mk_date(d, m, y):
    try:
        if y < 100: y += 2000
        dt = datetime(y, m, d)
    except ValueError:
        return None
    if dt.year < 2000 or dt > datetime.now() + timedelta(days=1): return None
    return dt

def _norm_digits(s):
    # OCR sering salah baca angka di tanggal: O->0, l/I->1
    return re.sub(r'(?<=\d)[Oo](?=\d|\b)|(?<=\b)[Oo](?=\d)', '0', re.sub(r'(?<=\d)[lI](?=\d)', '1', s))

def extract_datetime(text):
    """Cari tanggal (dan jam) transaksi. Kembalikan 'YYYY-MM-DD HH:MM:SS' atau None."""
    found = []  # (prioritas, tanggal, jam)
    for line in text.splitlines():
        L = _norm_digits(line); prio = 0 if DATE_LABEL.search(L) else 1
        dates = []
        for m in re.finditer(r'(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)', L):
            dt = _mk_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            if dt: dates.append(dt)
        for m in re.finditer(r'(?<![\d.])(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?![\d])', L):
            a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            dt = _mk_date(a, b, y) if b <= 12 else _mk_date(b, a, y)  # Indonesia: dd/mm/yyyy
            if dt: dates.append(dt)
        for m in re.finditer(r'(?i)(?<!\d)(\d{1,2})[\s\-/.]*(' + _MON_RE + r')[a-z]*\.?[\s\-/.,]*(\d{4}|\d{2})(?!\d)', L):
            dt = _mk_date(int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3)))
            if dt: dates.append(dt)
        if not dates: continue
        t = re.search(r'(?<!\d)([01]?\d|2[0-3])[:.]([0-5]\d)(?:[:.]([0-5]\d))?(?!\d)', re.sub(r'\d{1,4}[-/]\d{1,2}[-/]\d{2,4}', ' ', L))
        found.append((prio, dates[0], t))
    if not found: return None
    found.sort(key=lambda x: x[0])
    prio, dt, t = found[0]
    if t: dt = dt.replace(hour=int(t.group(1)), minute=int(t.group(2)), second=int(t.group(3) or 0))
    else:
        n = datetime.now()
        dt = dt.replace(hour=n.hour, minute=n.minute, second=0) if dt.date() == n.date() else dt.replace(hour=12)
    if dt > datetime.now() + timedelta(days=1): return None
    return dt.strftime('%Y-%m-%d %H:%M:%S')

_SKIP_HEAD = re.compile(r'(?i)struk|nota\b|invoice|kasir|cashier|tanggal|tgl|npwp|telp|telepon|phone|jl\.|jalan|alamat|www\.|http|no\.|resi|terima kasih|selamat datang|welcome|^\W*$')
def extract_merchant(text, tipe='UNKNOWN'):
    """Informasi transaksi: nama toko (struk) atau penerima/pengirim (bukti transfer)."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for i, l in enumerate(lines):
        m = re.match(r'(?i)^(nama\s+penerima|penerima|tujuan|kepada|nama\s+pengirim|pengirim|merchant|toko|ke|dari)(?:\s*[:\-]\s*|\s+|$)(.*)$', l)
        if m and m.group(1).lower() in ('ke', 'dari') and not re.match(r'(?i)^(ke|dari)\s*:', l): m = None
        if m and (m.group(2) or i + 1 < len(lines)):
            val = (m.group(2) or lines[i + 1]).strip(' :-')
            val = re.sub(r'[^\w\s.\'&,-]', '', val).strip()
            if len(val) >= 3 and not re.fullmatch(r'[\d\s.,-]+', val):
                lbl = m.group(1).lower()
                pre = 'Transfer ke ' if lbl in ('nama penerima', 'penerima', 'tujuan', 'kepada', 'ke') else 'Dari ' if lbl in ('nama pengirim', 'pengirim', 'dari') else ''
                return (pre + val.title() if pre else val)[:80]
    for l in lines[:7]:
        c = re.sub(r'[^\w\s&.\'-]', ' ', l); c = re.sub(r'\s+', ' ', c).strip()
        letters = len(re.findall(r'[A-Za-z]', c))
        if letters >= 3 and letters >= 0.5 * len(c.replace(' ', '')) and not _SKIP_HEAD.search(c) and not re.search(r'\d{4,}', c):
            return c[:80].title() if c.isupper() else c[:80]
    return ''

def detect(text):
    """Kembalikan (tipe, nominal, kategori, yakin)."""
    low = text.lower()
    inc = bool(re.search(IN_RE, low)); out = bool(re.search(OUT_RE, low))
    tipe = 'MASUK' if inc and not out else 'KELUAR' if out and not inc else 'UNKNOWN'
    strong, mid, weak, plain = [], [], [], []
    prev = ''
    for line in text.splitlines():
        l = line.lower()
        if not l.strip(): continue  # baris kosong tidak memutus label
        if prev and re.search(r'(?<![a-z])rp\b|^\s*[\d.,]+\s*$', l): l = prev + ' ' + l  # label di baris sebelumnya
        prev = l if (re.search(r'grand total|total bayar|total belanja|total tagihan|total pembayaran|jumlah bayar|nominal|(?<![a-z])total(?![a-z])|jumlah', l) and not re.search(r'\d{3}', l)) else ''
        if re.search(r'saldo|biaya admin|\bfee\b|kembali|kembalian|tunai|cash|ppn|pajak|diskon|hemat|subtotal|sub total|qty|item', l) and not re.search(r'grand total|total bayar|total belanja|total tagihan|total pembayaran|jumlah bayar|nominal', l):
            if not re.search(r'(?<![a-z])total(?![a-z])', l) or re.search(r'subtotal|sub total|tunai|cash|kembali', l): continue
        for m in re.finditer(r'(?i)(?:rp\.?\s*)?([0-9]{1,3}(?:[.,][0-9]{3})+(?:[.,][0-9]{2})?|[0-9]{4,})', line):
            has_rp = 'rp' in m.group(0).lower()
            v = parse_amount(m.group(1))
            if not 100 <= v <= 10**12: continue
            if re.search(r'\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}', line) and not has_rp and not re.search(r'(?i)total|jumlah|nominal', l): continue  # angka bagian tanggal
            if re.search(r'grand total|total bayar|total belanja|total tagihan|total pembayaran|jumlah bayar|nominal', l): strong.append(v)
            elif re.search(r'(?<![a-z])total(?![a-z])', l): mid.append(v)
            elif re.search(r'jumlah', l): weak.append(v)
            elif has_rp: plain.append(v)
    labelled = strong or mid or weak
    if labelled: nominal = labelled[-1] if len(set(labelled)) == 1 else max(labelled)
    elif len(set(plain)) == 1: nominal = plain[0]
    elif plain: nominal = max(plain)
    else: nominal = 0
    cat = 'Lainnya'
    head = '\n'.join(low.splitlines()[:2])
    for scope in (head, low):  # nama toko di baris atas lebih dipercaya
        for c, pat in KEYWORDS:
            if re.search(pat, scope): cat = c; break
        if cat != 'Lainnya': break
    if tipe == 'UNKNOWN' and nominal and re.search(r'total|struk|nota|kasir|cashier|qty', low): tipe = 'KELUAR'
    if tipe == 'KELUAR' and cat == 'Gaji': cat = 'Lainnya'
    sure = bool(labelled) and tipe != 'UNKNOWN'
    return tipe, nominal, cat, sure

def _valid_dt(s):
    try: d = datetime.strptime((s or '')[:19], '%Y-%m-%d %H:%M:%S')
    except ValueError:
        try: d = datetime.strptime((s or '')[:16], '%Y-%m-%d %H:%M')
        except ValueError:
            try: d = datetime.strptime((s or '')[:10], '%Y-%m-%d').replace(hour=12)
            except ValueError: return None
    if d.year < 2000 or d > datetime.now() + timedelta(days=1): return None
    return d.strftime('%Y-%m-%d %H:%M:%S')

def ai_extract(data, mime='image/jpeg'):
    """Pakai Claude (vision) jika ANTHROPIC_API_KEY diisi. Mengembalikan dict atau None."""
    key = os.getenv('ANTHROPIC_API_KEY')
    if not key: return None
    prompt = ('Ini foto struk / bukti transfer / screenshot mutasi bank atau e-wallet Indonesia. '
              'Balas HANYA JSON: {"tipe":"MASUK|KELUAR|UNKNOWN","nominal":<integer rupiah>,"kategori":"<salah satu: '
              + ', '.join(sorted(set(CATEGORIES_OUT+CATEGORIES_IN))) + '>","catatan":"<merchant/penerima/pengirim, maks 80 huruf>",'
              '"tanggal":"<YYYY-MM-DD HH:MM atau null jika tidak tertulis>","yakin":true|false}. '
              'nominal = jumlah yang dibayar/diterima (bukan saldo, bukan biaya admin). Jika ragu isi tipe UNKNOWN dan yakin=false.')
    body = {'model': os.getenv('ANTHROPIC_MODEL', 'claude-sonnet-5-5'), 'max_tokens': 300,
            'messages': [{'role': 'user', 'content': [
                {'type': 'image', 'source': {'type': 'base64', 'media_type': mime, 'data': base64.b64encode(data).decode()}},
                {'type': 'text', 'text': prompt}]}]}
    r = requests.post('https://api.anthropic.com/v1/messages', json=body, timeout=40,
                      headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
    r.raise_for_status()
    txt = ''.join(b.get('text', '') for b in r.json().get('content', []))
    j = json.loads(re.search(r'\{.*\}', txt, re.S).group(0))
    tipe = j.get('tipe') if j.get('tipe') in ('MASUK', 'KELUAR', 'UNKNOWN') else 'UNKNOWN'
    nominal = int(j.get('nominal') or 0)
    return {'tipe': tipe, 'nominal': nominal if 0 < nominal <= 10**12 else 0, 'kategori': str(j.get('kategori') or 'Lainnya')[:100],
            'catatan': str(j.get('catatan') or '')[:200], 'tanggal': _valid_dt(j.get('tanggal')),
            'yakin': bool(j.get('yakin')) and tipe != 'UNKNOWN' and nominal > 0}

def analyze(data):
    """Gambar (bytes) -> dict hasil. Tidak pernah melempar error OCR tanpa pesan yang jelas."""
    if len(data) > 8 * 1024 * 1024: raise ValueError('Gambar terlalu besar (maks 8 MB).')
    try:
        im = Image.open(io.BytesIO(data)); im.verify(); im = Image.open(io.BytesIO(data))
    except Exception:
        raise ValueError('File bukan gambar yang valid (format didukung: JPG, PNG, WebP).')
    if im.width * im.height > 40_000_000: raise ValueError('Resolusi gambar terlalu besar.')
    mime = Image.MIME.get(im.format, 'image/jpeg')
    note = ''
    try:
        a = ai_extract(data, mime if mime in ('image/jpeg', 'image/png', 'image/webp', 'image/gif') else 'image/jpeg')
        if a: return {**a, 'engine': 'AI', 'text': '', 'note': ''}
    except Exception:
        note = 'AI tidak tersedia, memakai OCR.'
    text = tesseract_text(im)
    tipe, nominal, cat, sure = detect(text)
    return {'tipe': tipe, 'nominal': nominal, 'kategori': cat, 'catatan': extract_merchant(text, tipe), 'tanggal': extract_datetime(text),
            'yakin': sure, 'engine': 'OCR', 'text': text, 'note': note}
