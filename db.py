"""Lapisan database: satu API untuk SQLite (default) dan MySQL/MariaDB."""
import os, sqlite3
from dotenv import load_dotenv
load_dotenv()

MYSQL = os.getenv('DB_ENGINE', 'sqlite').lower() == 'mysql'
PK = 'BIGINT PRIMARY KEY AUTO_INCREMENT' if MYSQL else 'INTEGER PRIMARY KEY AUTOINCREMENT'
BLOB = 'LONGBLOB' if MYSQL else 'BLOB'

def connect(create_db=False):
    if MYSQL:
        import pymysql
        kw = dict(host=os.getenv('MYSQL_HOST', '127.0.0.1'), port=int(os.getenv('MYSQL_PORT', '3306')),
                  user=os.getenv('MYSQL_USER', 'root'), password=os.getenv('MYSQL_PASSWORD', ''),
                  charset='utf8mb4', cursorclass=pymysql.cursors.DictCursor)
        name = os.getenv('MYSQL_DATABASE', 'tabunganku')
        if create_db:
            c = pymysql.connect(**kw)
            c.cursor().execute(f'CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4')
            c.close()
        return pymysql.connect(database=name, **kw)
    c = sqlite3.connect(os.getenv('SQLITE_PATH', 'tabunganku.db'))
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c

def query(sql, args=(), write=False):
    c = connect()
    try:
        cur = c.cursor()
        cur.execute(sql.replace('?', '%s') if MYSQL else sql, args)
        if write:
            c.commit()
            return cur.lastrowid
        return [dict(r) for r in cur.fetchall()]
    finally:
        c.close()

def one(sql, args=()):
    r = query(sql, args)
    return r[0] if r else None

TABLES = {
 'users': f'''id {PK}, username VARCHAR(100) UNIQUE NOT NULL, nama VARCHAR(150) NOT NULL, password VARCHAR(255) NOT NULL,
    email VARCHAR(150), phone VARCHAR(30), birthdate VARCHAR(10), city VARCHAR(100), bio VARCHAR(300),
    theme VARCHAR(10) NOT NULL DEFAULT 'light', auto_confirm INTEGER NOT NULL DEFAULT 0,
    avatar {BLOB}, created VARCHAR(25)''',
 'wallets': f'id {PK}, user_id BIGINT NOT NULL, name VARCHAR(100) NOT NULL, kind VARCHAR(20) NOT NULL DEFAULT "cash", opening BIGINT NOT NULL DEFAULT 0, is_default INTEGER NOT NULL DEFAULT 0',
 'transaksi': f'''id {PK}, user_id BIGINT NOT NULL, tipe VARCHAR(10) NOT NULL, nominal BIGINT NOT NULL, kategori VARCHAR(100) NOT NULL,
    catatan VARCHAR(500), waktu VARCHAR(25) NOT NULL, sumber VARCHAR(20) NOT NULL, status VARCHAR(20) NOT NULL,
    event_id VARCHAR(200) UNIQUE, wallet_id BIGINT NULL''',
 'wallet_moves': f'id {PK}, user_id BIGINT NOT NULL, origin BIGINT NOT NULL, destination BIGINT NOT NULL, amount BIGINT NOT NULL, note VARCHAR(200), created VARCHAR(25) NOT NULL',
 'categories': f'id {PK}, user_id BIGINT NOT NULL, name VARCHAR(100) NOT NULL, tipe VARCHAR(10) NOT NULL',
 'budgets': f'id {PK}, user_id BIGINT NOT NULL, category VARCHAR(100) NOT NULL, period VARCHAR(7) NOT NULL, amount BIGINT NOT NULL',
 'goals': f'id {PK}, user_id BIGINT NOT NULL, name VARCHAR(100) NOT NULL, target BIGINT NOT NULL, saved BIGINT NOT NULL DEFAULT 0',
 'bills': f'id {PK}, user_id BIGINT NOT NULL, name VARCHAR(100) NOT NULL, amount BIGINT NOT NULL, due VARCHAR(10) NOT NULL, paid INTEGER NOT NULL DEFAULT 0',
 'links': 'channel VARCHAR(20) NOT NULL, sender VARCHAR(100) NOT NULL, user_id BIGINT NOT NULL, PRIMARY KEY(channel,sender)',
 'link_codes': 'code VARCHAR(12) PRIMARY KEY, user_id BIGINT NOT NULL, expires VARCHAR(25) NOT NULL',
 'scan_images': f'id {PK}, tx_id BIGINT NOT NULL, user_id BIGINT NOT NULL, ocr_text TEXT, engine VARCHAR(20)',
}
# kolom yang ditambahkan pada versi lama -> ditambahkan otomatis (migrasi aman)
EXTRA_COLS = {
 'users': [('email','VARCHAR(150)'),('phone','VARCHAR(30)'),('birthdate','VARCHAR(10)'),('city','VARCHAR(100)'),('bio','VARCHAR(300)'),
           ('theme',"VARCHAR(10) NOT NULL DEFAULT 'light'"),('auto_confirm','INTEGER NOT NULL DEFAULT 0'),('avatar',BLOB),('created','VARCHAR(25)')],
 'transaksi': [('wallet_id','BIGINT NULL')],
 'wallets': [('kind',"VARCHAR(20) NOT NULL DEFAULT 'cash'"),('is_default','INTEGER NOT NULL DEFAULT 0')],
 'wallet_moves': [('note','VARCHAR(200)')],
}

def columns(c, table):
    cur = c.cursor()
    if MYSQL:
        cur.execute(f'SHOW COLUMNS FROM {table}'); return [r['Field'] for r in cur.fetchall()]
    cur.execute(f'PRAGMA table_info({table})'); return [r['name'] for r in cur.fetchall()]

def init():
    c = connect(create_db=True)
    try:
        cur = c.cursor()
        for t, s in TABLES.items():
            s = s.replace('"cash"', "'cash'") if MYSQL else s
            cur.execute(f'CREATE TABLE IF NOT EXISTS {t} ({s})' + (' CHARACTER SET utf8mb4' if MYSQL else ''))
        c.commit()
        for t, cols in EXTRA_COLS.items():
            have = columns(c, t)
            for name, typ in cols:
                if name not in have:
                    cur.execute(f'ALTER TABLE {t} ADD COLUMN {name} {typ}')
        c.commit()
    finally:
        c.close()
