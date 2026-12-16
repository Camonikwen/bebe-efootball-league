from flask import Flask, render_template, request, jsonify, session, redirect, url_for, send_from_directory
import sqlite3, os, hashlib, secrets, random, html, json
from datetime import datetime, timedelta, timezone
from functools import wraps
from werkzeug.utils import secure_filename

app = Flask(__name__)
os.makedirs('data', exist_ok=True)
os.makedirs('data/uploads', exist_ok=True)

def load_secret():
    env = os.environ.get('BEBE_SECRET')
    if env:
        return env
    path = 'data/secret.key'
    if os.path.exists(path):
        return open(path).read().strip()
    key = secrets.token_hex(32)
    open(path, 'w').write(key)
    return key

app.secret_key = load_secret()
app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_HTTPONLY'] = True
DB_PATH = 'data/league.db'
UPLOAD_DIR = 'data/uploads'
ADMIN_PIN = os.environ.get('BEBE_ADMIN_PIN', '246810')
OPEN_HOUR = 0
CLOSE_HOUR = 24
WAT = timezone(timedelta(hours=1))
ALLOWED_IMG = {'png', 'jpg', 'jpeg', 'webp', 'gif'}

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA busy_timeout=20000')
    try:
        conn.execute('PRAGMA journal_mode=WAL')
    except sqlite3.OperationalError:
        pass
    return conn

def add_col(conn, table, col, decl):
    try:
        have = [r['name'] for r in conn.execute('PRAGMA table_info(%s)' % table).fetchall()]
    except sqlite3.OperationalError:
        return
    if col not in have:
        try:
            conn.execute('ALTER TABLE %s ADD COLUMN %s %s' % (table, col, decl))
        except sqlite3.OperationalError:
            pass

def init_db():
    conn = get_db()
    conn.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL, rating INTEGER DEFAULT 1200, wins INTEGER DEFAULT 0,
        draws INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, win_streak INTEGER DEFAULT 0,
        social_x TEXT, social_discord TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS matches (
        id INTEGER PRIMARY KEY AUTOINCREMENT, player1_id INTEGER, player2_id INTEGER,
        status TEXT DEFAULT 'pending', score1 INTEGER, score2 INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, match_deadline TIMESTAMP,
        FOREIGN KEY (player1_id) REFERENCES users(id), FOREIGN KEY (player2_id) REFERENCES users(id))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS queue (user_id INTEGER PRIMARY KEY, joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER, user_id INTEGER, message TEXT,
        is_system INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS community_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, message TEXT,
        created_at TEXT)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS badges (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, code TEXT, label TEXT,
        awarded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, UNIQUE(user_id, code))''')
    add_col(conn, 'badges', 'code', 'TEXT')
    add_col(conn, 'badges', 'label', 'TEXT')
    conn.execute('''CREATE TABLE IF NOT EXISTS notices (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT,
        seen INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS phase_standings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, phase TEXT, rank INTEGER, user_id INTEGER,
        username TEXT, rating INTEGER, wins INTEGER, draws INTEGER, losses INTEGER,
        saved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)''')
    for col, decl in (
        ('peak_division', 'INTEGER DEFAULT 3'),
        ('squad_image', 'TEXT'),
        ('clean_sheets', 'INTEGER DEFAULT 0'),
        ('social_tiktok', 'TEXT'),
        ('social_whatsapp', 'TEXT'),
        ('muted', 'INTEGER DEFAULT 0'),
    ):
        add_col(conn, 'users', col, decl)
    for col, decl in (
        ('player1_ready', 'INTEGER DEFAULT 0'),
        ('player2_ready', 'INTEGER DEFAULT 0'),
        ('proceed_deadline', 'TEXT'),
        ('reported_by', 'INTEGER'),
        ('confirm_deadline', 'TEXT'),
        ('screenshot', 'TEXT'),
        ('p1_delta', 'INTEGER DEFAULT 0'),
        ('p2_delta', 'INTEGER DEFAULT 0'),
        ('applied', 'INTEGER DEFAULT 0'),
    ):
        add_col(conn, 'matches', col, decl)
    add_col(conn, 'queue', 'priority', 'INTEGER DEFAULT 0')
    add_col(conn, 'matches', 'player1_seen', 'INTEGER DEFAULT 0')
    add_col(conn, 'matches', 'player2_seen', 'INTEGER DEFAULT 0')
    add_col(conn, 'matches', 'clock_started', 'INTEGER DEFAULT 0')
    add_col(conn, 'chat_messages', 'is_system', 'INTEGER DEFAULT 0')
    conn.execute('''CREATE TABLE IF NOT EXISTS pair_skips (
        user_id INTEGER, skip_id INTEGER, until_at TEXT,
        PRIMARY KEY (user_id, skip_id))''')
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('phase', 'Phase 1')")
    conn.execute('UPDATE users SET rating = 1200 WHERE rating IS NULL')
    conn.commit()
    conn.close()

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('is_admin'):
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated

def now_wat():
    return datetime.now(WAT).replace(tzinfo=None)

def get_setting(conn, key, default=''):
    row = conn.execute('SELECT value FROM settings WHERE key = ?', (key,)).fetchone()
    return row['value'] if row and row['value'] else default

def phase_end_dt(conn):
    raw = get_setting(conn, 'phase_end', '')
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None

def remaining_label(end):
    if end is None:
        return 'No phase end set yet. Matchmaking is open.'
    secs = int((end - now_wat()).total_seconds())
    if secs <= 0:
        return 'Phase ended. Matchmaking is closed.'
    mins = secs // 60
    hours = secs // 3600
    days = secs // 86400
    if days >= 1:
        return '%s min remaining (%s hr, %s days)' % (mins, hours, days)
    return '%s min remaining (%s hr)' % (mins, hours)

def is_league_open(conn):
    end = phase_end_dt(conn)
    if end is None:
        return True
    return now_wat() < end

def snapshot_phase(conn, phase):
    players = conn.execute('SELECT id, username, rating, wins, draws, losses FROM users ORDER BY rating DESC, wins DESC, id ASC').fetchall()
    conn.execute('DELETE FROM phase_standings WHERE phase = ?', (phase,))
    for i, p in enumerate(players, 1):
        conn.execute('''INSERT INTO phase_standings
            (phase, rank, user_id, username, rating, wins, draws, losses)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
            (phase, i, p['id'], p['username'], p['rating'], p['wins'], p['draws'], p['losses']))

def get_division(rating):
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        rating = 1200
    if rating >= 2000: return 1
    if rating >= 1600: return 2
    if rating >= 1200: return 3
    if rating >= 1000: return 4
    if rating >= 800: return 5
    if rating >= 600: return 6
    return 7

def get_phase(conn):
    row = conn.execute("SELECT value FROM settings WHERE key = 'phase'").fetchone()
    return row['value'] if row else 'Phase 1'

def elo_delta(my, opp, score):
    expected = 1.0 / (1.0 + 10 ** ((opp - my) / 400.0))
    k = 24 if my < 1200 else 32
    change = int(round(k * (score - expected)))
    if score >= 1 and change < 1:
        change = 1
    if score <= 0:
        if change > -1:
            change = -1
        if my < 1200 and change < -8:
            change = -8
    return change

def award(conn, uid, code, label):
    try:
        conn.execute('INSERT OR IGNORE INTO badges (user_id, code, label) VALUES (?, ?, ?)', (uid, code, label))
    except sqlite3.OperationalError:
        return

def refresh_badges(conn, uid):
    u = conn.execute('SELECT * FROM users WHERE id = ?', (uid,)).fetchone()
    if not u:
        return
    keys = u.keys()
    for n in (10, 15, 30, 50, 100):
        if (u['wins'] or 0) >= n:
            award(conn, uid, 'wins_%s' % n, '%s wins' % n)
    for n in (3, 5, 10, 15):
        if (u['win_streak'] or 0) >= n:
            award(conn, uid, 'streak_%s' % n, '%s win streak' % n)
    sheets = (u['clean_sheets'] or 0) if 'clean_sheets' in keys else 0
    for n in (3, 5, 10):
        if sheets >= n:
            award(conn, uid, 'sheets_%s' % n, '%s clean sheets' % n)
    div = get_division(u['rating'] if 'rating' in keys else 1200)
    peak = u['peak_division'] if 'peak_division' in keys and u['peak_division'] else div
    if div < peak and 'peak_division' in keys:
        peak = div
        conn.execute('UPDATE users SET peak_division = ? WHERE id = ?', (peak, uid))
    for d in (3, 2, 1):
        if peak <= d:
            award(conn, uid, 'div_%s' % d, 'Division %s' % d)

def user_badges(conn, uid):
    try:
        rows = conn.execute('SELECT label FROM badges WHERE user_id = ? ORDER BY id', (uid,)).fetchall()
        return [r['label'] for r in rows if r['label']]
    except sqlite3.OperationalError:
        return []

def notify(conn, uid, text):
    conn.execute('INSERT INTO notices (user_id, text) VALUES (?, ?)', (uid, text))

def pull_notices(conn, uid):
    rows = conn.execute('SELECT id, text FROM notices WHERE user_id = ? AND seen = 0 ORDER BY id', (uid,)).fetchall()
    if rows:
        conn.execute('UPDATE notices SET seen = 1 WHERE user_id = ? AND seen = 0', (uid,))
    return [r['text'] for r in rows]

def apply_scores(conn, match):
    if match['applied']:
        return
    claimed = conn.execute("UPDATE matches SET applied = 1 WHERE id = ? AND applied = 0", (match['id'],)).rowcount
    if not claimed:
        return
    p1 = conn.execute('SELECT * FROM users WHERE id = ?', (match['player1_id'],)).fetchone()
    p2 = conn.execute('SELECT * FROM users WHERE id = ?', (match['player2_id'],)).fetchone()
    r1 = p1['rating'] or 1200
    r2 = p2['rating'] or 1200
    s1 = match['score1'] or 0
    s2 = match['score2'] or 0
    if s1 > s2:
        d1, d2 = elo_delta(r1, r2, 1), elo_delta(r2, r1, 0)
        outcome = 'win'
    elif s2 > s1:
        d1, d2 = elo_delta(r1, r2, 0), elo_delta(r2, r1, 1)
        outcome = 'loss'
    else:
        d1, d2 = elo_delta(r1, r2, 0.5), elo_delta(r2, r1, 0.5)
        outcome = 'draw'
    new1 = max(1, r1 + d1)
    new2 = max(1, r2 + d2)
    d1 = new1 - r1
    d2 = new2 - r2
    if outcome == 'win':
        conn.execute('UPDATE users SET rating = ?, wins = wins + 1, win_streak = win_streak + 1 WHERE id = ?', (new1, p1['id']))
        conn.execute('UPDATE users SET rating = ?, losses = losses + 1, win_streak = 0 WHERE id = ?', (new2, p2['id']))
        if s2 == 0:
            conn.execute('UPDATE users SET clean_sheets = COALESCE(clean_sheets, 0) + 1 WHERE id = ?', (p1['id'],))
    elif outcome == 'loss':
        conn.execute('UPDATE users SET rating = ?, losses = losses + 1, win_streak = 0 WHERE id = ?', (new1, p1['id']))
        conn.execute('UPDATE users SET rating = ?, wins = wins + 1, win_streak = win_streak + 1 WHERE id = ?', (new2, p2['id']))
        if s1 == 0:
            conn.execute('UPDATE users SET clean_sheets = COALESCE(clean_sheets, 0) + 1 WHERE id = ?', (p2['id'],))
    else:
        conn.execute('UPDATE users SET rating = ?, draws = draws + 1 WHERE id = ?', (new1, p1['id']))
        conn.execute('UPDATE users SET rating = ?, draws = draws + 1 WHERE id = ?', (new2, p2['id']))
    conn.execute('UPDATE matches SET status = ?, p1_delta = ?, p2_delta = ? WHERE id = ?', ('completed', d1, d2, match['id']))
    refresh_badges(conn, p1['id'])
    refresh_badges(conn, p2['id'])
    notify(conn, p1['id'], 'Result confirmed. %s-%s. You %s.' % (s1, s2, ('+' if d1 >= 0 else '') + str(d1)))
    notify(conn, p2['id'], 'Result confirmed. %s-%s. You %s.' % (s1, s2, ('+' if d2 >= 0 else '') + str(d2)))

def sweep(conn):
    now = datetime.now()
    conn.execute("DELETE FROM queue WHERE joined_at < datetime('now', '-5 minutes')")
    now_s = now.isoformat(timespec='seconds')
    pending = conn.execute("SELECT * FROM matches WHERE status = 'pending'").fetchall()
    for m in pending:
        deadline = m['proceed_deadline']
        if not deadline:
            conn.execute("UPDATE matches SET status = 'cancelled' WHERE id = ? AND status = 'pending'", (m['id'],))
            notify(conn, m['player1_id'], 'No proceed. You are back in the lobby. No points lost.')
            notify(conn, m['player2_id'], 'No proceed. You are back in the lobby. No points lost.')
            continue
        try:
            due = datetime.fromisoformat(str(deadline).replace('Z', '').replace(' ', 'T'))
            if due.tzinfo is not None:
                due = due.replace(tzinfo=None)
        except ValueError:
            conn.execute("UPDATE matches SET status = 'cancelled' WHERE id = ? AND status = 'pending'", (m['id'],))
            continue
        ready1 = m['player1_ready'] or 0
        ready2 = m['player2_ready'] or 0
        if ready1 and ready2:
            started = (datetime.now() + timedelta(minutes=20)).isoformat(timespec='seconds')
            changed = conn.execute(
                "UPDATE matches SET status = 'active', match_deadline = ? WHERE id = ? AND status = 'pending'",
                (started, m['id'])).rowcount
            if changed:
                conn.execute('INSERT INTO chat_messages (match_id, user_id, message, is_system) VALUES (?, ?, ?, 1)',
                             (m['id'], m['player1_id'], 'Both players proceeded. You have 20 minutes. The higher-rated player sends the Friend Match code.'))
            continue
        if now < due:
            continue
        conn.execute("UPDATE matches SET status = 'cancelled' WHERE id = ? AND status = 'pending'", (m['id'],))
        notify(conn, m['player1_id'], 'No proceed. You are back in the lobby. No points lost.')
        notify(conn, m['player2_id'], 'No proceed. You are back in the lobby. No points lost.')
    active = conn.execute("SELECT * FROM matches WHERE status = 'active'").fetchall()
    for m in active:
        deadline = m['match_deadline']
        if not deadline:
            continue
        try:
            due = datetime.fromisoformat(deadline)
        except ValueError:
            continue
        if now >= due:
            conn.execute("UPDATE matches SET status = 'void' WHERE id = ? AND status = 'active'", (m['id'],))
            notify(conn, m['player1_id'], 'Match void. 20 minutes ran out with no result.')
            notify(conn, m['player2_id'], 'Match void. 20 minutes ran out with no result.')
    reported = conn.execute("SELECT * FROM matches WHERE status = 'reported'").fetchall()
    for m in reported:
        deadline = m['confirm_deadline']
        if not deadline:
            continue
        try:
            due = datetime.fromisoformat(deadline)
        except ValueError:
            continue
        if now >= due:
            fresh = conn.execute('SELECT * FROM matches WHERE id = ?', (m['id'],)).fetchone()
            if fresh and fresh['status'] == 'reported':
                apply_scores(conn, fresh)

def clean_handle(value):
    value = (value or '').strip().lstrip('@')
    return ''.join(ch for ch in value if ch.isalnum() or ch in '._')

def social_parts(row):
    keys = row.keys() if hasattr(row, 'keys') else []
    x = clean_handle(row['social_x'] if 'social_x' in keys else '')
    tiktok = clean_handle(row['social_tiktok'] if 'social_tiktok' in keys else '')
    whatsapp = (row['social_whatsapp'] or '').strip() if 'social_whatsapp' in keys else ''
    digits = ''.join(ch for ch in whatsapp if ch.isdigit())
    return x, tiktok, whatsapp, digits

def has_social(row):
    x, tiktok, whatsapp, digits = social_parts(row)
    return len(x) >= 2 or len(tiktok) >= 2 or len(digits) >= 8

def save_image(file_storage, prefix):
    if not file_storage or not file_storage.filename:
        return None
    name = secure_filename(file_storage.filename)
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if ext not in ALLOWED_IMG:
        return None
    fname = '%s_%s.%s' % (prefix, secrets.token_hex(8), ext)
    file_storage.save(os.path.join(UPLOAD_DIR, fname))
    return fname

def public_user(conn, u, include_private=False):
    data = {
        'username': u['username'],
        'rating': u['rating'] or 1200,
        'division': get_division(u['rating']),
        'social_x': u['social_x'] or '',
        'social_tiktok': (u['social_tiktok'] or '') if 'social_tiktok' in u.keys() else '',
        'social_whatsapp': (u['social_whatsapp'] or '') if 'social_whatsapp' in u.keys() else '',
        'squad': ('/media/' + u['squad_image']) if ('squad_image' in u.keys() and u['squad_image']) else '',
        'badges': user_badges(conn, u['id']),
    }
    if include_private:
        played = (u['wins'] or 0) + (u['draws'] or 0) + (u['losses'] or 0)
        data.update({
            'wins': u['wins'], 'draws': u['draws'], 'losses': u['losses'],
            'win_streak': u['win_streak'],
        'clean_sheets': (u['clean_sheets'] or 0) if 'clean_sheets' in u.keys() else 0,
            'win_rate': round(100.0 * (u['wins'] or 0) / played, 1) if played else 0,
        })
    return data

def open_match_for(conn, uid):
    return conn.execute('''SELECT m.*, u1.username AS p1_name, u2.username AS p2_name,
        u1.rating AS p1_rating, u2.rating AS p2_rating,
        u1.social_x AS p1_x, u2.social_x AS p2_x,
        u1.social_tiktok AS p1_tiktok, u2.social_tiktok AS p2_tiktok,
        u1.social_whatsapp AS p1_whatsapp, u2.social_whatsapp AS p2_whatsapp,
        u1.squad_image AS p1_squad, u2.squad_image AS p2_squad
        FROM matches m
        JOIN users u1 ON m.player1_id = u1.id
        JOIN users u2 ON m.player2_id = u2.id
        WHERE (m.player1_id = ? OR m.player2_id = ?)
          AND m.status IN ('pending', 'active', 'reported', 'disputed')
        ORDER BY m.id DESC LIMIT 1''', (uid, uid)).fetchone()

def seconds_until(stamp):
    if not stamp:
        return 0
    try:
        due = datetime.fromisoformat(str(stamp).replace('Z', '').replace(' ', 'T'))
        if due.tzinfo is not None:
            due = due.replace(tzinfo=None)
        return max(0, int((due - datetime.now()).total_seconds()))
    except Exception:
        return 0

def match_payload(conn, match, uid):
    is_p1 = match['player1_id'] == uid
    you_ready = bool(match['player1_ready']) if is_p1 else bool(match['player2_ready'])
    both_ready = bool(match['player1_ready']) and bool(match['player2_ready'])
    base = {
        'id': match['id'],
        'status': match['status'],
        'you_ready': you_ready,
        'both_ready': both_ready,
        'proceed_left': seconds_until(match['proceed_deadline']) if match['status'] == 'pending' else 0,
        'time_left': seconds_until(match['match_deadline']) if match['status'] in ('active', 'reported', 'disputed') else 0,
        'confirm_left': seconds_until(match['confirm_deadline']) if match['status'] == 'reported' else 0,
        'you_reported': match['reported_by'] == uid,
        'score1': match['score1'],
        'score2': match['score2'],
        'screenshot': ('/media/' + match['screenshot']) if match['screenshot'] else '',
        'clock_started': bool(match['clock_started']) if 'clock_started' in match.keys() else False,
    }
    if match['status'] == 'pending' and not you_ready:
        return base
    if is_p1:
        opp_name, opp_rating = match['p2_name'], match['p2_rating']
        opp_x = match['p2_x']
        opp_tiktok = match['p2_tiktok']
        opp_whatsapp = match['p2_whatsapp']
        opp_squad = match['p2_squad']
        my_rating = match['p1_rating']
        your_score, opp_score = match['score1'], match['score2']
    else:
        opp_name, opp_rating = match['p1_name'], match['p1_rating']
        opp_x = match['p1_x']
        opp_tiktok = match['p1_tiktok']
        opp_whatsapp = match['p1_whatsapp']
        opp_squad = match['p1_squad']
        my_rating = match['p2_rating']
        your_score, opp_score = match['score2'], match['score1']
    opp_id = match['player2_id'] if is_p1 else match['player1_id']
    my_rating = my_rating or 1200
    opp_rating = opp_rating or 1200
    you_send = my_rating > opp_rating or (my_rating == opp_rating and is_p1)
    if my_rating == opp_rating:
        you_send = match['player1_id'] == uid
    elif my_rating > opp_rating:
        you_send = True
    else:
        you_send = False
    base.update({
        'opponent': opp_name,
        'opponent_rating': opp_rating,
        'opponent_division': get_division(opp_rating),
        'opponent_x': opp_x or '',
        'opponent_tiktok': opp_tiktok or '',
        'opponent_whatsapp': opp_whatsapp or '',
        'opponent_squad': ('/media/' + opp_squad) if opp_squad else '',
        'opponent_badges': user_badges(conn, opp_id),
        'your_badges': user_badges(conn, uid),
        'you_send_code': you_send,
        'your_score': your_score,
        'opp_score': opp_score,
    })
    return base

def history_rows(conn, uid, opponent_id=None):
    q = '''SELECT m.*, u1.username AS p1_name, u2.username AS p2_name
           FROM matches m
           JOIN users u1 ON m.player1_id = u1.id
           JOIN users u2 ON m.player2_id = u2.id
           WHERE m.status = 'completed' AND (m.player1_id = ? OR m.player2_id = ?)'''
    args = [uid, uid]
    if opponent_id:
        q += ' AND ((m.player1_id = ? AND m.player2_id = ?) OR (m.player1_id = ? AND m.player2_id = ?))'
        args.extend([uid, opponent_id, opponent_id, uid])
    q += ' ORDER BY m.id DESC LIMIT 30'
    rows = conn.execute(q, args).fetchall()
    out = []
    for m in rows:
        is_p1 = m['player1_id'] == uid
        opp = m['p2_name'] if is_p1 else m['p1_name']
        ys = m['score1'] if is_p1 else m['score2']
        os_ = m['score2'] if is_p1 else m['score1']
        delta = m['p1_delta'] if is_p1 else m['p2_delta']
        if ys is None or os_ is None:
            result = 'played'
        elif ys > os_:
            result = 'W'
        elif ys < os_:
            result = 'L'
        else:
            result = 'D'
        out.append({
            'id': m['id'], 'opponent': opp, 'your_score': ys, 'opp_score': os_,
            'result': result, 'delta': delta or 0, 'when': m['created_at'],
        })
    return out

init_db()

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        data = request.json or {}
        username = data.get('username', '').strip()
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        if not username or not email or len(password) < 6:
            return jsonify({'error': 'Invalid input'}), 400
        conn = get_db()
        try:
            conn.execute('INSERT INTO users (username, email, password_hash, peak_division, rating) VALUES (?, ?, ?, 3, 1200)',
                         (username, email, hash_password(password)))
            conn.commit()
            user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
            session.permanent = True
            session['user_id'] = user['id']
            session['username'] = username
            return jsonify({'success': True})
        except sqlite3.IntegrityError:
            return jsonify({'error': 'Taken'}), 400
        finally:
            conn.close()
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        data = request.json or {}
        username = data.get('username', '').strip()
        password = data.get('password', '')
        conn = get_db()
        user = conn.execute('SELECT id, username FROM users WHERE username = ? AND password_hash = ?',
                            (username, hash_password(password))).fetchone()
        conn.close()
        if user:
            session.permanent = True
            session['user_id'] = user['id']
            session['username'] = user['username']
            return jsonify({'success': True})
        return jsonify({'error': 'Invalid credentials'}), 401
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html')

@app.route('/media/<path:name>')
def media(name):
    return send_from_directory(UPLOAD_DIR, os.path.basename(name))

@app.route('/api/me')
@login_required
def api_me():
    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    refresh_badges(conn, user['id'])
    conn.commit()
    user = conn.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    phase = get_phase(conn)
    data = public_user(conn, user, include_private=True)
    data['phase'] = phase
    conn.close()
    return jsonify(data)

@app.route('/api/player')
def api_player():
    name = (request.args.get('name') or '').strip()
    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE username = ?', (name,)).fetchone()
    if not user:
        conn.close()
        return jsonify({'error': 'Not found'}), 404
    data = public_user(conn, user, include_private=False)
    conn.close()
    return jsonify(data)

@app.route('/api/profile', methods=['POST'])
@login_required
def update_profile():
    data = request.json or {}
    x, tiktok, whatsapp, digits = social_parts({
        'social_x': data.get('social_x'),
        'social_tiktok': data.get('social_tiktok'),
        'social_whatsapp': data.get('social_whatsapp'),
    })
    if len(x) < 2 and len(tiktok) < 2 and len(digits) < 8:
        return jsonify({'error': 'X or TikTok needs at least 2 letters. WhatsApp needs at least 8 digits.'}), 400
    conn = get_db()
    conn.execute('UPDATE users SET social_x = ?, social_tiktok = ?, social_whatsapp = ? WHERE id = ?',
                 (x, tiktok, whatsapp, session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'social_x': x, 'social_tiktok': tiktok, 'social_whatsapp': whatsapp})

@app.route('/api/squad', methods=['POST'])
@login_required
def upload_squad():
    fname = save_image(request.files.get('squad'), 'squad%s' % session['user_id'])
    if not fname:
        return jsonify({'error': 'Upload a png or jpg of your squad'}), 400
    conn = get_db()
    conn.execute('UPDATE users SET squad_image = ? WHERE id = ?', (fname, session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'squad': '/media/' + fname})

@app.route('/api/history')
@login_required
def api_history():
    opp_name = (request.args.get('opponent') or '').strip()
    conn = get_db()
    opp_id = None
    if opp_name:
        row = conn.execute('SELECT id FROM users WHERE username = ?', (opp_name,)).fetchone()
        if not row:
            conn.close()
            return jsonify([])
        opp_id = row['id']
    rows = history_rows(conn, session['user_id'], opp_id)
    conn.close()
    return jsonify(rows)

PROCEED_SECONDS = 45

def arm_proceed(conn, match_id, uid):
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or match['status'] != 'pending':
        return
    if 'player1_seen' not in match.keys():
        return
    if uid == match['player1_id']:
        col = 'player1_seen'
    elif uid == match['player2_id']:
        col = 'player2_seen'
    else:
        return
    if not match[col]:
        conn.execute('UPDATE matches SET %s = 1 WHERE id = ?' % col, (match_id,))

def present_match(conn, uid):
    match = open_match_for(conn, uid)
    if match and match['status'] == 'pending':
        arm_proceed(conn, match['id'], uid)
        match = open_match_for(conn, uid)
    if not match:
        return None
    return match_payload(conn, match, uid)

def requeue(conn, uid, priority=0):
    conn.execute('INSERT OR REPLACE INTO queue (user_id, joined_at, priority) VALUES (?, CURRENT_TIMESTAMP, ?)', (uid, priority))

def remember_skip(conn, a, b):
    until = (datetime.now() + timedelta(minutes=2)).isoformat(timespec='seconds')
    conn.execute('INSERT OR REPLACE INTO pair_skips (user_id, skip_id, until_at) VALUES (?, ?, ?)', (a, b, until))
    conn.execute('INSERT OR REPLACE INTO pair_skips (user_id, skip_id, until_at) VALUES (?, ?, ?)', (b, a, until))

def is_skipped(conn, a, b):
    now = datetime.now().isoformat(timespec='seconds')
    row = conn.execute('SELECT 1 FROM pair_skips WHERE user_id = ? AND skip_id = ? AND until_at > ?', (a, b, now)).fetchone()
    return row is not None

def try_pair(conn, uid):
    if open_match_for(conn, uid):
        return None
    me = conn.execute('SELECT rating FROM users WHERE id = ?', (uid,)).fetchone()
    if not me or not conn.execute('SELECT 1 FROM queue WHERE user_id = ?', (uid,)).fetchone():
        return None
    candidates = conn.execute('''SELECT q.user_id, q.priority, u.rating FROM queue q
        JOIN users u ON u.id = q.user_id WHERE q.user_id != ?''', (uid,)).fetchall()
    usable = []
    for row in candidates:
        other = row['user_id']
        if open_match_for(conn, other) or is_skipped(conn, uid, other):
            continue
        usable.append(row)
    if not usable:
        return None
    opp = min(usable, key=lambda r: (-(r['priority'] or 0), abs((r['rating'] or 1200) - (me['rating'] or 1200)), r['user_id']))
    opp_id = opp['user_id']
    if open_match_for(conn, uid) or open_match_for(conn, opp_id):
        return None
    conn.execute('DELETE FROM queue WHERE user_id IN (?, ?)', (uid, opp_id))
    proceed_deadline = (datetime.now() + timedelta(seconds=45)).isoformat(timespec='seconds')
    conn.execute('''INSERT INTO matches
        (player1_id, player2_id, status, proceed_deadline, player1_ready, player2_ready)
        VALUES (?, ?, 'pending', ?, 0, 0)''', (uid, opp_id, proceed_deadline))
    return opp_id

def release_to_search(conn, uid, other, cancelled_by):
    remember_skip(conn, cancelled_by, other)
    requeue(conn, other, 1)
    requeue(conn, cancelled_by, 0)
    try_pair(conn, other)
    if open_match_for(conn, other):
        notify(conn, other, 'Opponent cancelled. A new opponent is ready. Press Proceed.')
    else:
        notify(conn, other, 'Opponent cancelled. Searching for another player.')
    if not open_match_for(conn, cancelled_by):
        try_pair(conn, cancelled_by)

@app.route('/api/queue', methods=['POST', 'DELETE'])
@login_required
def queue():
    last_error = 'Server is busy. Press Find Match again.'
    for _attempt in (1, 2):
        conn = get_db()
        try:
            sweep(conn)
            uid = session['user_id']
            if request.method == 'DELETE':
                conn.execute('DELETE FROM queue WHERE user_id = ?', (uid,))
                conn.commit()
                conn.close()
                return jsonify({'success': True})
            existing = open_match_for(conn, uid)
            if existing:
                payload = present_match(conn, uid)
                conn.commit()
                conn.close()
                return jsonify({'error': 'You already have a match', 'match': payload}), 400
            if not is_league_open(conn):
                conn.close()
                return jsonify({'error': 'Phase ended. Matchmaking is closed.'}), 400
            me = conn.execute('SELECT rating FROM users WHERE id = ?', (uid,)).fetchone()
            if not me:
                conn.close()
                return jsonify({'error': 'Account missing'}), 400
            conn.execute("DELETE FROM queue WHERE joined_at < datetime('now', '-5 minutes')")
            requeue(conn, uid)
            try_pair(conn, uid)
            payload = present_match(conn, uid)
            conn.commit()
            conn.close()
            return jsonify({'success': True, 'match': payload})
        except Exception as exc:
            try:
                conn.close()
            except Exception:
                pass
            if _attempt == 1 and isinstance(exc, sqlite3.OperationalError):
                continue
            return jsonify({'error': 'Could not queue. Wait a few seconds and try again.', 'detail': str(exc)}), 500
    return jsonify({'error': last_error}), 500

@app.route('/api/queue/status')
@login_required
def queue_status():
    conn = get_db()
    try:
        sweep(conn)
        uid = session['user_id']
        notices = pull_notices(conn, uid)
        in_queue = conn.execute('SELECT 1 FROM queue WHERE user_id = ?', (uid,)).fetchone() is not None
        match = open_match_for(conn, uid)
        if match and match['status'] == 'pending':
            arm_proceed(conn, match['id'], uid)
            match = open_match_for(conn, uid)
        conn.commit()
        payload = {'in_queue': in_queue, 'match': None, 'notices': notices}
        if match:
            payload['match'] = match_payload(conn, match, uid)
            payload['in_queue'] = False
        conn.close()
        return jsonify(payload)
    except Exception:
        try:
            conn.close()
        except Exception:
            pass
        return jsonify({'in_queue': False, 'match': None, 'notices': []}), 500

@app.route('/api/match/<int:match_id>/proceed', methods=['POST'])
@login_required
def proceed_match(match_id):
    conn = get_db()
    uid = session['user_id']
    try:
        if conn.in_transaction:
            conn.commit()
        match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
        if not match or uid not in (match['player1_id'], match['player2_id']):
            conn.close()
            return jsonify({'error': 'Not your match'}), 403
        if match['status'] == 'pending':
            deadline = (datetime.now() + timedelta(minutes=20)).isoformat(timespec='seconds')
            conn.execute('''UPDATE matches SET
                player1_ready = CASE WHEN player1_id = ? THEN 1 ELSE player1_ready END,
                player2_ready = CASE WHEN player2_id = ? THEN 1 ELSE player2_ready END,
                status = CASE
                    WHEN (player1_id = ? AND player2_ready = 1) OR (player2_id = ? AND player1_ready = 1)
                    THEN 'active' ELSE status END,
                match_deadline = CASE
                    WHEN (player1_id = ? AND player2_ready = 1) OR (player2_id = ? AND player1_ready = 1)
                    THEN ? ELSE match_deadline END
                WHERE id = ? AND status = 'pending' ''',
                (uid, uid, uid, uid, uid, uid, deadline, match_id))
            match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
            if match['status'] != 'active' and seconds_until(match['proceed_deadline']) <= 0:
                extra = (datetime.now() + timedelta(seconds=20)).isoformat(timespec='seconds')
                conn.execute("UPDATE matches SET proceed_deadline = ? WHERE id = ? AND status = 'pending'", (extra, match_id))
            conn.commit()
        if match['status'] == 'active':
            try:
                have = conn.execute(
                    "SELECT 1 FROM chat_messages WHERE match_id = ? AND message LIKE 'Both players proceeded%'",
                    (match_id,)).fetchone()
                if not have:
                    conn.execute('INSERT INTO chat_messages (match_id, user_id, message, is_system) VALUES (?, ?, ?, 1)',
                                 (match_id, match['player1_id'], 'Both players proceeded. You have 20 minutes. The higher-rated player sends the Friend Match code.'))
                    conn.commit()
            except sqlite3.OperationalError:
                try:
                    conn.execute('INSERT INTO chat_messages (match_id, user_id, message) VALUES (?, ?, ?)',
                                 (match_id, match['player1_id'], 'Both players proceeded. You have 20 minutes. The higher-rated player sends the Friend Match code.'))
                    conn.commit()
                except Exception:
                    pass
        fresh = open_match_for(conn, uid)
        try:
            payload = match_payload(conn, fresh, uid) if fresh else None
        except Exception:
            payload = None
        if payload is None and fresh is not None:
            payload = {
                'id': fresh['id'],
                'status': fresh['status'],
                'both_ready': bool(fresh['player1_ready']) and bool(fresh['player2_ready']),
                'you_ready': True,
                'time_left': seconds_until(fresh['match_deadline']) if fresh['status'] == 'active' else 0,
            }
        conn.close()
        if payload:
            return jsonify({'success': True, 'match': payload})
        return jsonify({'error': 'Match is no longer waiting'}), 400
    except Exception as exc:
        try:
            conn.close()
        except Exception:
            pass
        return jsonify({'error': 'Could not lock in. Press Proceed again.', 'detail': '%s: %s' % (type(exc).__name__, exc)}), 500

@app.route('/api/match/<int:match_id>/cancel', methods=['POST'])
@login_required
def cancel_pending(match_id):
    conn = get_db()
    sweep(conn)
    uid = session['user_id']
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or uid not in (match['player1_id'], match['player2_id']):
        conn.close()
        return jsonify({'error': 'Not your match'}), 403
    if match['status'] != 'pending':
        if match['status'] in ('active', 'reported', 'disputed'):
            fresh = open_match_for(conn, uid)
            payload = match_payload(conn, fresh, uid) if fresh else None
            conn.commit()
            conn.close()
            return jsonify({'success': True, 'match': payload})
        if match['status'] == 'cancelled' and not open_match_for(conn, uid):
            requeue(conn, uid)
            try_pair(conn, uid)
            conn.commit()
            conn.close()
            return jsonify({'success': True})
        conn.commit()
        conn.close()
        return jsonify({'error': 'Too late. Both players already proceeded.'}), 400
    other = match['player2_id'] if uid == match['player1_id'] else match['player1_id']
    changed = conn.execute("UPDATE matches SET status = 'cancelled' WHERE id = ? AND status = 'pending'", (match_id,)).rowcount
    if not changed:
        conn.commit()
        conn.close()
        return jsonify({'error': 'Match already moved on'}), 400
    release_to_search(conn, uid, other, uid)
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/result', methods=['POST'])
@login_required
def submit_result(match_id):
    conn = get_db()
    sweep(conn)
    uid = session['user_id']
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or match['status'] != 'active':
        conn.close()
        return jsonify({'error': 'Match is not ready for a result'}), 400
    if uid not in (match['player1_id'], match['player2_id']):
        conn.close()
        return jsonify({'error': 'Not your match'}), 403
    if request.content_type and 'multipart/form-data' in request.content_type:
        score_me = int(request.form.get('score_me') or 0)
        score_opp = int(request.form.get('score_opp') or 0)
        shot = save_image(request.files.get('screenshot'), 'shot%s' % match_id)
    else:
        data = request.json or {}
        score_me = int(data.get('score_me') or data.get('score1') or 0)
        score_opp = int(data.get('score_opp') or data.get('score2') or 0)
        shot = None
    if uid == match['player1_id']:
        s1, s2 = score_me, score_opp
    else:
        s1, s2 = score_opp, score_me
    confirm = (datetime.now() + timedelta(minutes=2)).isoformat(timespec='seconds')
    conn.execute('''UPDATE matches SET score1 = ?, score2 = ?, status = 'reported',
                    reported_by = ?, confirm_deadline = ?, screenshot = COALESCE(?, screenshot)
                    WHERE id = ?''', (s1, s2, uid, confirm, shot, match_id))
    conn.execute('INSERT INTO chat_messages (match_id, user_id, message, is_system) VALUES (?, ?, ?, 1)',
                 (match_id, uid, 'Result posted. Opponent has 2 minutes to agree or dispute. If they do nothing, this score stands.'))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/agree', methods=['POST'])
@login_required
def agree_result(match_id):
    conn = get_db()
    uid = session['user_id']
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or match['status'] != 'reported':
        conn.close()
        return jsonify({'error': 'Nothing to confirm'}), 400
    if uid not in (match['player1_id'], match['player2_id']):
        conn.close()
        return jsonify({'error': 'Not your match'}), 403
    if match['reported_by'] == uid:
        conn.close()
        return jsonify({'error': 'Waiting for your opponent'}), 400
    apply_scores(conn, match)
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/dispute', methods=['POST'])
@login_required
def raise_dispute(match_id):
    conn = get_db()
    uid = session['user_id']
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or match['status'] not in ('reported', 'active', 'completed'):
        conn.close()
        return jsonify({'error': 'Cannot dispute this match'}), 400
    if uid not in (match['player1_id'], match['player2_id']):
        conn.close()
        return jsonify({'error': 'Not your match'}), 403
    if match['status'] == 'completed' and match['applied']:
        conn.close()
        return jsonify({'error': 'Already confirmed. Message admin.'}), 400
    conn.execute("UPDATE matches SET status = 'disputed' WHERE id = ?", (match_id,))
    conn.execute('INSERT INTO chat_messages (match_id, user_id, message, is_system) VALUES (?, ?, ?, 1)',
                 (match_id, uid, 'Disputed. Ratings are on hold until admin sets the score.'))
    notify(conn, match['player1_id'], 'Match #%s was disputed. Waiting for admin.' % match_id)
    notify(conn, match['player2_id'], 'Match #%s was disputed. Waiting for admin.' % match_id)
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/forfeit', methods=['POST'])
@login_required
def forfeit_match(match_id):
    conn = get_db()
    uid = session['user_id']
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or match['status'] != 'active':
        conn.close()
        return jsonify({'error': 'You can only give the win after both players have proceeded'}), 400
    if uid == match['player1_id']:
        s1, s2 = 0, 3
    elif uid == match['player2_id']:
        s1, s2 = 3, 0
    else:
        conn.close()
        return jsonify({'error': 'Not your match'}), 403
    conn.execute('UPDATE matches SET score1 = ?, score2 = ?, status = ? WHERE id = ?', (s1, s2, 'reported', match_id))
    fresh = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    apply_scores(conn, fresh)
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/messages', methods=['GET', 'POST'])
@login_required
def match_messages(match_id):
    conn = get_db()
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or session['user_id'] not in (match['player1_id'], match['player2_id']):
        conn.close()
        return jsonify({'error': 'Not your match'}), 403
    if request.method == 'POST':
        data = request.json or {}
        text = (data.get('message') or '').strip()
        if text:
            conn.execute('INSERT INTO chat_messages (match_id, user_id, message) VALUES (?, ?, ?)',
                         (match_id, session['user_id'], text[:500]))
            conn.commit()
        conn.close()
        return jsonify({'success': True})
    messages = conn.execute('''SELECT cm.*, u.username FROM chat_messages cm
        JOIN users u ON cm.user_id = u.id WHERE cm.match_id = ? ORDER BY cm.id''', (match_id,)).fetchall()
    conn.close()
    return jsonify([{'id': m['id'], 'username': m['username'], 'message': m['message'], 'is_system': bool(m['is_system'])} for m in messages])

@app.route('/api/tips')
def tips():
    tips_list = [
        'Form is Excellent for both teams.',
        'No Smart Assist. Screenshot your gameplay.',
        'The match is 6 minutes. You have 20 minutes once you both proceed.',
        'No extra time. No penalties.',
        'If they disconnect, the win goes to whoever eFootball gives it to.',
        'The higher-rated player creates the Friend Match and sends the code.',
    ]
    return jsonify({'tip': random.choice(tips_list)})

@app.route('/api/league/countdown')
def league_countdown():
    conn = get_db()
    phase = get_phase(conn)
    end = phase_end_dt(conn)
    label = remaining_label(end)
    open_now = is_league_open(conn)
    conn.close()
    remaining = 0
    if end is not None:
        remaining = max(0, int((end - now_wat()).total_seconds()))
    return jsonify({
        'status': 'open' if open_now else 'closed',
        'remaining': remaining,
        'label': label,
        'phase': phase,
    })

@app.route('/community')
@login_required
def community_page():
    me = json.dumps(session.get('username') or '')
    page = '''<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width"><title>Community</title>
<style>
body{background:#0b1220;color:#e2e8f0;font-family:system-ui,sans-serif;margin:0;padding:14px 14px 24px}
a{color:#93c5fd;text-decoration:none}
h2{margin:8px 0}
.sub{color:#94a3b8;font-size:13px}
#room{background:#162033;border-radius:16px;height:58vh;overflow-y:auto;padding:12px;margin-top:12px}
.msg{margin:0 0 10px;font-size:15px;word-break:break-word}
.msg b{color:#93c5fd}
.when{color:#64748b;font-size:12px;margin-left:6px}
input{width:100%;padding:12px;border-radius:8px;border:1px solid #334155;background:#0b1220;color:#fff;margin-top:10px}
button{background:#3b82f6;color:#fff;border:none;padding:14px;border-radius:10px;width:100%;margin-top:8px;font-size:16px}
button.secondary{background:#334155}
</style></head><body>
<a href="/dashboard">Back</a>
<h2>Community</h2>
<p class="sub">One room for logged-in players. Text only. Keep it clean. Admin can delete a message.</p>
<div id="room"></div>
<input id="text" maxlength="240" placeholder="Type a message">
<button id="send">Send</button>
<button id="sound" class="secondary">Sound on</button>
<script>
var ME = __ME__;
var last = 0;
var primed = false;
var soundOn = localStorage.getItem('bebe-community-sound') !== 'off';
var room = document.getElementById('room');
var soundBtn = document.getElementById('sound');
function paintSound(){ soundBtn.textContent = soundOn ? 'Sound on' : 'Sound off'; }
paintSound();
soundBtn.onclick = function(){
  soundOn = !soundOn;
  localStorage.setItem('bebe-community-sound', soundOn ? 'on' : 'off');
  paintSound();
};
function beep(){
  if (!soundOn) return;
  try {
    var ctx = new (window.AudioContext || window.webkitAudioContext)();
    var o = ctx.createOscillator();
    var g = ctx.createGain();
    o.frequency.value = 880;
    o.connect(g); g.connect(ctx.destination);
    g.gain.setValueAtTime(0.05, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.12);
    o.start(); o.stop(ctx.currentTime + 0.12);
  } catch (e) {}
}
function add(m){
  var line = document.createElement('div');
  line.className = 'msg';
  var who = document.createElement('b');
  who.textContent = m.username;
  line.appendChild(who);
  line.appendChild(document.createTextNode(' ' + m.message));
  var when = document.createElement('span');
  when.className = 'when';
  when.textContent = m.time || '';
  line.appendChild(when);
  room.appendChild(line);
}
async function pull(){
  try {
  var res = await fetch('/api/community?after=' + last);
  var rows = await res.json();
  if (!Array.isArray(rows)) { location.href = '/login'; return; }
  if (!rows.length) { primed = true; return; }
  var other = false;
  rows.forEach(function(m){
    if (m.id > last) last = m.id;
    add(m);
    if (m.username !== ME) other = true;
  });
  room.scrollTop = room.scrollHeight;
  if (primed && other) beep();
  primed = true;
  } catch (e) {}
}
document.getElementById('send').onclick = async function(){
  var input = document.getElementById('text');
  var message = input.value.trim();
  if (!message) return;
  var res = await fetch('/api/community', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({message: message})});
  var data = await res.json().catch(function(){ return {}; });
  if (!res.ok) { alert(data.error || 'Could not send'); return; }
  input.value = '';
  pull();
};
document.getElementById('text').addEventListener('keydown', function(e){
  if (e.key === 'Enter') document.getElementById('send').click();
});
pull();
setInterval(function(){ if (document.visibilityState === 'visible') pull(); }, 4000);
</script></body></html>'''
    return page.replace('__ME__', me)

@app.route('/api/community', methods=['GET', 'POST'])
@login_required
def community_api():
    conn = get_db()
    uid = session['user_id']
    if request.method == 'POST':
        me = conn.execute('SELECT muted FROM users WHERE id = ?', (uid,)).fetchone()
        if me and (me['muted'] or 0):
            conn.close()
            return jsonify({'error': 'You are muted'}), 403
        text = ' '.join((request.json or {}).get('message', '').replace('\n', ' ').split())
        text = text[:240]
        if not text:
            conn.close()
            return jsonify({'error': 'Type a message'}), 400
        last = conn.execute('SELECT created_at FROM community_messages WHERE user_id = ? ORDER BY id DESC LIMIT 1', (uid,)).fetchone()
        if last and last['created_at']:
            try:
                if (now_wat() - datetime.fromisoformat(last['created_at'])).total_seconds() < 4:
                    conn.close()
                    return jsonify({'error': 'Wait a few seconds'}), 429
            except ValueError:
                pass
        conn.execute('INSERT INTO community_messages (user_id, message, created_at) VALUES (?, ?, ?)',
                     (uid, text, now_wat().isoformat(timespec='seconds')))
        conn.execute('''DELETE FROM community_messages WHERE id NOT IN
                        (SELECT id FROM community_messages ORDER BY id DESC LIMIT 300)''')
        conn.commit()
        conn.close()
        return jsonify({'ok': True})
    try:
        after = int(request.args.get('after') or 0)
    except ValueError:
        after = 0
    if after:
        rows = conn.execute('''SELECT c.id, c.message, c.created_at, u.username
            FROM community_messages c JOIN users u ON c.user_id = u.id
            WHERE c.id > ? ORDER BY c.id LIMIT 50''', (after,)).fetchall()
    else:
        rows = conn.execute('''SELECT c.id, c.message, c.created_at, u.username
            FROM community_messages c JOIN users u ON c.user_id = u.id
            ORDER BY c.id DESC LIMIT 50''').fetchall()
        rows = list(reversed(rows))
    conn.close()
    out = []
    for r in rows:
        stamp = r['created_at'] or ''
        out.append({'id': r['id'], 'username': r['username'], 'message': r['message'], 'time': stamp[11:16]})
    return jsonify(out)

@app.route('/rankings')
def rankings_page():
    conn = get_db()
    phases = conn.execute('SELECT phase, MAX(saved_at) AS saved FROM phase_standings GROUP BY phase ORDER BY saved DESC').fetchall()
    want = (request.args.get('phase') or '').strip()
    if not want and phases:
        want = phases[0]['phase']
    rows = []
    if want:
        rows = conn.execute('SELECT rank, username, rating, wins, draws, losses FROM phase_standings WHERE phase = ? ORDER BY rank', (want,)).fetchall()
    conn.close()
    e = html.escape
    page = ["<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width'><title>Last phase</title><style>body{background:#0b1220;color:#e2e8f0;font-family:system-ui,sans-serif;padding:16px}a{color:#93c5fd;text-decoration:none}table{width:100%;border-collapse:collapse;margin-top:12px}th,td{border-bottom:1px solid #243044;padding:10px 6px;text-align:left}th{color:#94a3b8;font-size:13px}.box{background:#162033;border-radius:16px;padding:16px;margin-top:12px}select,button{padding:10px;margin-top:8px;background:#0b1220;color:#fff;border:1px solid #334155;border-radius:8px}</style></head><body>"]
    page.append('<a href="/dashboard">Back</a><h2>Last phase ranking</h2>')
    page.append('<p style="color:#94a3b8">This page keeps the table from a finished phase. A new phase sends everyone back to 1200 on the live leaderboard.</p>')
    if not phases:
        page.append('<div class="box">No finished phase yet. When you start a new phase in Admin, this page keeps the ranking from the one that just ended.</div>')
    else:
        page.append('<form method="get"><select name="phase" onchange="this.form.submit()">')
        for p in phases:
            selected = ' selected' if p['phase'] == want else ''
            page.append('<option value="%s"%s>%s</option>' % (e(p['phase']), selected, e(p['phase'])))
        page.append('</select></form>')
        page.append('<div class="box"><h3>%s</h3><table><tr><th>#</th><th>Player</th><th>Rating</th><th>W</th><th>D</th><th>L</th></tr>' % e(want))
        for r in rows:
            page.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                r['rank'], e(r['username']), r['rating'], r['wins'], r['draws'], r['losses']))
        page.append('</table></div>')
    page.append('</body></html>')
    return ''.join(page)

@app.route('/api/leaderboard')
def leaderboard():
    conn = get_db()
    players = conn.execute('SELECT username, rating, social_x, social_tiktok, social_whatsapp FROM users ORDER BY rating DESC, wins DESC LIMIT 100').fetchall()
    conn.close()
    return jsonify([{
        'rank': i + 1,
        'username': p['username'],
        'rating': p['rating'],
        'division': get_division(p['rating']),
        'social_x': p['social_x'] or '',
        'social_tiktok': p['social_tiktok'] or '',
        'social_whatsapp': p['social_whatsapp'] or '',
    } for i, p in enumerate(players)])

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        if request.form.get('pin') == ADMIN_PIN:
            session['is_admin'] = True
            return redirect(url_for('admin_dashboard'))
        return 'Wrong PIN', 401
    return '''<form method="post" style="max-width:320px;margin:40px auto;color:#e2e8f0;background:#1e293b;padding:24px;border-radius:12px;font-family:sans-serif;">
        <h2>Admin</h2><input name="pin" type="password" placeholder="PIN" required style="width:100%;padding:12px;margin:12px 0;background:#0f172a;color:#fff;border:1px solid #334155;border-radius:8px;">
        <button type="submit" style="width:100%;padding:12px;background:#3b82f6;color:#fff;border:none;border-radius:8px;">Login</button></form>'''

@app.route('/admin')
@admin_required
def admin_dashboard():
    conn = get_db()
    sweep(conn)
    conn.commit()
    phase = get_phase(conn)
    end = phase_end_dt(conn)
    end_label = remaining_label(end)
    end_value = get_setting(conn, 'phase_end', '')
    q = (request.args.get('q') or '').strip()
    users = conn.execute('SELECT id, username, rating, wins, draws, losses, social_x, social_tiktok, social_whatsapp FROM users ORDER BY rating DESC').fetchall()
    if q:
        needle = q.lower()
        users = [u for u in users if needle in u['username'].lower() or needle == str(u['id'])]
    else:
        users = users[:50]
    match_sql = '''SELECT m.id, m.status, m.score1, m.score2, m.screenshot, u1.username AS p1, u2.username AS p2
        FROM matches m JOIN users u1 ON m.player1_id = u1.id JOIN users u2 ON m.player2_id = u2.id'''
    if q.isdigit():
        matches = conn.execute(match_sql + ' WHERE m.id = ? OR u1.username LIKE ? OR u2.username LIKE ? ORDER BY m.id DESC LIMIT 100',
                               (int(q), '%' + q + '%', '%' + q + '%')).fetchall()
    elif q:
        matches = conn.execute(match_sql + ' WHERE u1.username LIKE ? OR u2.username LIKE ? ORDER BY m.id DESC LIMIT 100',
                               ('%' + q + '%', '%' + q + '%')).fetchall()
    else:
        matches = conn.execute(match_sql + ' ORDER BY m.id DESC LIMIT 40').fetchall()
    disputes = [m for m in matches if m['status'] == 'disputed']
    room = conn.execute('''SELECT c.id, c.message, c.created_at, u.username
        FROM community_messages c JOIN users u ON c.user_id = u.id
        ORDER BY c.id DESC LIMIT 30''').fetchall()
    conn.close()
    e = html.escape
    def score_form(m):
        shot = ''
        if m['screenshot']:
            shot = ' · <a href="/media/%s" target="_blank">Open screenshot</a>' % e(m['screenshot'])
        s1 = 0 if m['score1'] is None else m['score1']
        s2 = 0 if m['score2'] is None else m['score2']
        return (
            '<div class="box"><b>#%s</b> %s vs %s · %s · posted %s-%s%s'
            '<form method="post" action="/admin/resolve">'
            '<input type="hidden" name="match_id" value="%s">'
            '%s <input name="score1" type="number" value="%s" style="width:64px"> '
            '%s <input name="score2" type="number" value="%s" style="width:64px"> '
            '<button name="action" value="apply">Save score</button>'
            '<button name="action" value="void">Void</button>'
            '</form></div>'
        ) % (m['id'], e(m['p1']), e(m['p2']), e(m['status'] or ''), s1, s2, shot, m['id'], e(m['p1']), s1, e(m['p2']), s2)
    page = ["<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width'><style>body{background:#0f172a;color:#e2e8f0;font-family:sans-serif;padding:16px}a{color:#93c5fd}input,button,select{padding:8px;margin:4px;background:#0b1220;color:#fff;border:1px solid #334155;border-radius:8px}button{background:#3b82f6;border:none} .box{background:#1e293b;padding:12px;border-radius:12px;margin:12px 0}p{color:#cbd5e1}</style></head><body>"]
    page.append('<h2>Admin — %s</h2><p>%s</p><a href="/admin/logout">Logout</a> · <a href="/rankings">Last phase</a> · <a href="/community">Community</a>' % (e(phase), e(end_label)))
    page.append('<div class="box"><h3>Find a player or match</h3><form method="get"><input name="q" value="%s" placeholder="Name or match number"><button>Search</button></form></div>' % e(q))
    page.append('<div class="box"><h3>Community</h3><p>Delete a message, or mute a username so they cannot post.</p>')
    page.append('<form method="post" action="/admin/community/mute"><input name="username" placeholder="Username"><button name="muted" value="1">Mute</button><button name="muted" value="0">Unmute</button></form>')
    if not room:
        page.append('<p>No community messages yet.</p>')
    for msg in reversed(room):
        when = (msg['created_at'] or '')[11:16]
        page.append('<form method="post" action="/admin/community/delete"><input type="hidden" name="id" value="%s"><b>%s</b> %s <span>%s</span> <button>Delete</button></form>' % (
            msg['id'], e(msg['username']), e(msg['message']), e(when)))
    page.append('</div>')
    page.append('<div class="box"><h3>Phase</h3>')
    page.append('<p>Nigeria time. When this hits zero, Find Match stops. Saved end: %s</p>' % e(end_value or 'not set'))
    page.append('<form method="post" action="/admin/set_end"><input name="phase_end" type="datetime-local" required><button>Save end time</button></form>')
    page.append('<form method="post" action="/admin/rename"><input name="phase_name" placeholder="Rename this phase" required><button>Rename only</button></form>')
    page.append('<p>Starting a new phase saves this table, then everyone goes back to 1200.</p>')
    page.append('<form method="post" action="/admin/reset_phase"><input name="phase_name" placeholder="New phase name" required><input name="phase_end" type="datetime-local" required><button>Save ranking and start new phase</button></form></div>')
    page.append('<h3>Disputes</h3>')
    if not disputes:
        page.append('<p>No disputes in this list. Search the match number if it is older.</p>')
    for m in disputes:
        page.append(score_form(m))
    page.append('<h3>Matches</h3><p>First name is the left score. Change it if the screenshot says something else. Saving updates the ratings.</p>')
    if not matches:
        page.append('<p>No matches yet.</p>')
    for m in matches:
        if m['status'] == 'disputed':
            continue
        page.append(score_form(m))
    page.append('<h3>Player records</h3><p>Socials are public. Use them to reach a winner. This form overwrites rating and W-D-L.</p>')
    for i, u in enumerate(users, 1):
        x, tiktok, whatsapp, digits = social_parts(u)
        links = []
        if len(x) >= 2:
            links.append('<a href="https://x.com/%s" target="_blank">X @%s</a>' % (e(x), e(x)))
        if len(tiktok) >= 2:
            links.append('<a href="https://www.tiktok.com/@%s" target="_blank">TikTok @%s</a>' % (e(tiktok), e(tiktok)))
        if len(digits) >= 8:
            links.append('<a href="https://wa.me/%s" target="_blank">WhatsApp %s</a>' % (digits, e(whatsapp)))
        contact = ' · '.join(links) if links else 'No social yet'
        page.append('<form class="box" method="post" action="/admin/set_player"><input type="hidden" name="username" value="%s"><b>%s. %s</b><br>%s<br>Rating <input name="rating" type="number" value="%s" style="width:80px"> W <input name="wins" type="number" value="%s" style="width:60px"> D <input name="draws" type="number" value="%s" style="width:60px"> L <input name="losses" type="number" value="%s" style="width:60px"><button>Save record</button></form>' % (
            e(u['username']), i, e(u['username']), contact, u['rating'], u['wins'], u['draws'], u['losses']))
    page.append('</body></html>')
    return ''.join(page)

@app.route('/admin/resolve', methods=['POST'])
@admin_required
def admin_resolve():
    match_id = int(request.form.get('match_id') or 0)
    action = request.form.get('action') or 'apply'
    conn = get_db()
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match:
        conn.close()
        return 'Match not found', 404
    if match['applied']:
        conn.execute('UPDATE users SET rating = MAX(1, rating - ?) WHERE id = ?', (match['p1_delta'] or 0, match['player1_id']))
        conn.execute('UPDATE users SET rating = MAX(1, rating - ?) WHERE id = ?', (match['p2_delta'] or 0, match['player2_id']))
        s1, s2 = match['score1'] or 0, match['score2'] or 0
        if s1 > s2:
            conn.execute('UPDATE users SET wins = MAX(0, wins - 1) WHERE id = ?', (match['player1_id'],))
            conn.execute('UPDATE users SET losses = MAX(0, losses - 1) WHERE id = ?', (match['player2_id'],))
        elif s2 > s1:
            conn.execute('UPDATE users SET losses = MAX(0, losses - 1) WHERE id = ?', (match['player1_id'],))
            conn.execute('UPDATE users SET wins = MAX(0, wins - 1) WHERE id = ?', (match['player2_id'],))
        else:
            conn.execute('UPDATE users SET draws = MAX(0, draws - 1) WHERE id IN (?, ?)', (match['player1_id'], match['player2_id']))
        conn.execute('UPDATE matches SET applied = 0 WHERE id = ?', (match_id,))
    if action == 'void':
        conn.execute("UPDATE matches SET status = 'void', applied = 0, p1_delta = 0, p2_delta = 0 WHERE id = ?", (match_id,))
        notify(conn, match['player1_id'], 'Admin voided match #%s. No points.' % match_id)
        notify(conn, match['player2_id'], 'Admin voided match #%s. No points.' % match_id)
    else:
        s1 = int(request.form.get('score1') or 0)
        s2 = int(request.form.get('score2') or 0)
        conn.execute('UPDATE matches SET score1 = ?, score2 = ?, status = ?, applied = 0 WHERE id = ?', (s1, s2, 'reported', match_id))
        fresh = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
        apply_scores(conn, fresh)
    conn.commit()
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/set_end', methods=['POST'])
@admin_required
def admin_set_end():
    raw = (request.form.get('phase_end') or '').strip()
    try:
        datetime.fromisoformat(raw)
    except ValueError:
        return 'Pick a valid end time', 400
    conn = get_db()
    conn.execute("INSERT INTO settings (key, value) VALUES ('phase_end', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (raw,))
    conn.commit()
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/rename', methods=['POST'])
@admin_required
def admin_rename():
    name = (request.form.get('phase_name') or '').strip()
    if not name:
        return 'Type a phase name', 400
    conn = get_db()
    conn.execute("INSERT INTO settings (key, value) VALUES ('phase', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (name,))
    conn.commit()
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/set_player', methods=['POST'])
@admin_required
def admin_set_player():
    username = (request.form.get('username') or '').strip()
    conn = get_db()
    user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    if not user:
        conn.close()
        return 'Player not found', 404
    rating = max(1, int(request.form.get('rating') or 1200))
    wins = max(0, int(request.form.get('wins') or 0))
    draws = max(0, int(request.form.get('draws') or 0))
    losses = max(0, int(request.form.get('losses') or 0))
    conn.execute('UPDATE users SET rating = ?, wins = ?, draws = ?, losses = ? WHERE id = ?',
                 (rating, wins, draws, losses, user['id']))
    refresh_badges(conn, user['id'])
    notify(conn, user['id'], 'Admin updated your record.')
    conn.commit()
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/reset_phase', methods=['POST'])
@admin_required
def reset_phase():
    name = (request.form.get('phase_name') or 'New Phase').strip()
    end_raw = (request.form.get('phase_end') or '').strip()
    try:
        datetime.fromisoformat(end_raw)
    except ValueError:
        return 'Pick when the new phase ends', 400
    conn = get_db()
    phase = get_phase(conn)
    snapshot_phase(conn, phase)
    players = conn.execute('SELECT id, rating FROM users ORDER BY rating DESC, wins DESC, id ASC').fetchall()
    for i, p in enumerate(players, 1):
        award(conn, p['id'], 'finish_%s_%s' % (phase, i), '%s finish #%s' % (phase, i))
        if i == 1:
            award(conn, p['id'], 'champ_%s' % phase, '%s champion' % phase)
        elif i == 2:
            award(conn, p['id'], 'second_%s' % phase, '%s runner-up' % phase)
        elif i == 3:
            award(conn, p['id'], 'third_%s' % phase, '%s third' % phase)
        elif i <= 10:
            award(conn, p['id'], 'top10_%s' % phase, '%s top 10' % phase)
        elif i <= 50:
            award(conn, p['id'], 'top50_%s' % phase, '%s top 50' % phase)
        elif i <= 100:
            award(conn, p['id'], 'top100_%s' % phase, '%s top 100' % phase)
    conn.execute('UPDATE users SET rating = 1200, wins = 0, draws = 0, losses = 0, win_streak = 0, clean_sheets = 0, peak_division = 3')
    conn.execute("UPDATE matches SET status = 'archived' WHERE status IN ('pending', 'active', 'reported', 'disputed')")
    conn.execute("INSERT INTO settings (key, value) VALUES ('phase', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (name,))
    conn.execute("INSERT INTO settings (key, value) VALUES ('phase_end', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (end_raw,))
    conn.commit()
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/community/delete', methods=['POST'])
@admin_required
def admin_community_delete():
    try:
        msg_id = int(request.form.get('id') or 0)
    except ValueError:
        msg_id = 0
    conn = get_db()
    conn.execute('DELETE FROM community_messages WHERE id = ?', (msg_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/community/mute', methods=['POST'])
@admin_required
def admin_community_mute():
    username = (request.form.get('username') or '').strip()
    muted = 1 if request.form.get('muted') == '1' else 0
    conn = get_db()
    conn.execute('UPDATE users SET muted = ? WHERE username = ?', (muted, username))
    conn.commit()
    conn.close()
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/logout')
def admin_logout():
    session.pop('is_admin', None)
    return redirect(url_for('index'))

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5050, debug=False)