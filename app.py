from flask import Flask, render_template, request, jsonify, session, redirect, url_for
import sqlite3, os, hashlib, secrets
from datetime import datetime, timedelta
from functools import wraps
import random

app = Flask(__name__)
app.secret_key = os.environ.get("BEBE_SECRET", secrets.token_hex(32))
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs('data', exist_ok=True)
DB_PATH = 'data/league.db'
ADMIN_PIN = os.environ.get("BEBE_ADMIN_PIN", "246810")

LEAGUE_OPEN = True
OPEN_HOUR = 0
CLOSE_HOUR = 24

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL, rating INTEGER DEFAULT 1200, wins INTEGER DEFAULT 0,
        draws INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, win_streak INTEGER DEFAULT 0,
        social_x TEXT, social_discord TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    c.execute('''CREATE TABLE IF NOT EXISTS matches (
        id INTEGER PRIMARY KEY AUTOINCREMENT, player1_id INTEGER, player2_id INTEGER,
        status TEXT DEFAULT 'pending', score1 INTEGER, score2 INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, match_deadline TIMESTAMP,
        FOREIGN KEY (player1_id) REFERENCES users(id), FOREIGN KEY (player2_id) REFERENCES users(id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS queue (user_id INTEGER PRIMARY KEY, joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    c.execute('''CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER, user_id INTEGER, message TEXT,
        is_system INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    conn.commit()
    conn.close()

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session: return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('is_admin'): return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated

def get_division(rating):
    if rating >= 2000: return 1
    elif rating >= 1600: return 2
    elif rating >= 1200: return 3
    elif rating >= 1000: return 4
    elif rating >= 800: return 5
    elif rating >= 600: return 6
    else: return 7

def is_league_open():
    hour = datetime.now().hour
    if OPEN_HOUR <= CLOSE_HOUR:
        return OPEN_HOUR <= hour < CLOSE_HOUR
    return hour >= OPEN_HOUR or hour < CLOSE_HOUR

@app.route('/')
def index():
    if 'user_id' in session: return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        data = request.json
        username = data.get('username', '').strip()
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        if not username or not email or len(password) < 6:
            return jsonify({'error': 'Invalid input'}), 400
        conn = get_db()
        try:
            conn.execute('INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)',
                         (username, email, hash_password(password)))
            conn.commit()
            user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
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
        data = request.json
        username = data.get('username', '').strip()
        password = data.get('password', '')
        conn = get_db()
        user = conn.execute('SELECT id, username FROM users WHERE username = ? AND password_hash = ?',
                            (username, hash_password(password))).fetchone()
        conn.close()
        if user:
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

@app.route('/api/me')
@login_required
def api_me():
    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    conn.close()
    return jsonify({'username': user['username'], 'rating': user['rating'], 'division': get_division(user['rating']),
                    'wins': user['wins'], 'draws': user['draws'], 'losses': user['losses'],
                    'win_streak': user['win_streak'], 'social_x': user['social_x'] or '', 'social_discord': user['social_discord'] or ''})

@app.route('/api/league/countdown')
def league_countdown():
    now = datetime.now()
    if is_league_open():
        close_time = now.replace(hour=CLOSE_HOUR % 24, minute=0, second=0, microsecond=0)
        if close_time <= now: close_time += timedelta(days=1)
        remaining = int((close_time - now).total_seconds())
        return jsonify({'status': 'open', 'remaining': remaining, 'label': 'Closes in'})
    else:
        open_time = now.replace(hour=OPEN_HOUR, minute=0, second=0, microsecond=0)
        if open_time <= now: open_time += timedelta(days=1)
        remaining = int((open_time - now).total_seconds())
        return jsonify({'status': 'closed', 'remaining': remaining, 'label': 'Opens in'})

@app.route('/api/match/<int:match_id>/dispute', methods=['POST'])
@login_required
def raise_dispute(match_id):
    conn = get_db()
    conn.execute('UPDATE matches SET status = ? WHERE id = ?', ('disputed', match_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/leaderboard')
def leaderboard():
    conn = get_db()
    players = conn.execute('SELECT username, rating, wins, draws, losses FROM users ORDER BY rating DESC LIMIT 100').fetchall()
    conn.close()
    return jsonify([{'rank': i+1, 'username': p['username'], 'rating': p['rating'], 'division': get_division(p['rating'])} for i, p in enumerate(players)])

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        if request.form.get('pin') == ADMIN_PIN:
            session['is_admin'] = True
            return redirect(url_for('admin_dashboard'))
        return "Wrong PIN", 401
    return '''<form method="post" style="max-width:320px;margin:40px auto;color:#e2e8f0;background:#1e293b;padding:24px;border-radius:12px;">
        <h2>Admin</h2><input name="pin" type="password" placeholder="PIN" required style="width:100%;padding:12px;margin:12px 0;background:#0f172a;color:#fff;border:1px solid #334155;">
        <button type="submit" style="width:100%;padding:12px;background:#3b82f6;color:#fff;border:none;">Login</button></form>'''

@app.route('/admin')
@admin_required
def admin_dashboard():
    conn = get_db()
    users = conn.execute('SELECT username, rating, wins, draws, losses FROM users ORDER BY rating DESC').fetchall()
    matches = conn.execute('SELECT id, status, score1, score2, created_at FROM matches ORDER BY created_at DESC LIMIT 20').fetchall()
    conn.close()
    html = """<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width'><style>
    body{background:#0f172a;color:#e2e8f0;font-family:sans-serif;padding:16px} table{width:100%;border-collapse:collapse;margin:12px 0}
    th,td{border:1px solid #334155;padding:8px} th{background:#1e293b} a{color:#3b82f6}
    </style></head><body><h2>Admin</h2><a href='/admin/logout'>Logout</a>
    <h3>League Times</h3>
    <form method='post' action='/admin/settings'>
        Open Hour: <input type='number' name='open_hour' value='%d' min='0' max='23' style='width:60px;'><br>
        Close Hour: <input type='number' name='close_hour' value='%d' min='0' max='24' style='width:60px;'><br>
        <button type='submit'>Save</button>
    </form>
    <h3>Players</h3><table><tr><th>User</th><th>Rating</th><th>W</th><th>D</th><th>L</th></tr>""" % (OPEN_HOUR, CLOSE_HOUR)
    for u in users:
        html += f"<tr><td>{u['username']}</td><td>{u['rating']}</td><td>{u['wins']}</td><td>{u['draws']}</td><td>{u['losses']}</td></tr>"
    html += "</table><h3>Matches</h3><table><tr><th>ID</th><th>Status</th><th>Score</th></tr>"
    for m in matches:
        html += f"<tr><td>{m['id']}</td><td>{m['status']}</td><td>{m['score1'] or '-'} - {m['score2'] or '-'}</td></tr>"
    html += "</table></body></html>"
    return html

@app.route('/admin/settings', methods=['POST'])
@admin_required
def admin_settings():
    global OPEN_HOUR, CLOSE_HOUR
    OPEN_HOUR = int(request.form.get('open_hour', 0))
    CLOSE_HOUR = int(request.form.get('close_hour', 24))
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/logout')
def admin_logout():
    session.pop('is_admin', None)
    return redirect(url_for('index'))

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5050, debug=False)


def check_match_timeouts():
    conn = get_db()
    now = datetime.now().isoformat()
    conn.execute("UPDATE matches SET status = 'null' WHERE status IN ('active','pending') AND match_deadline IS NOT NULL AND match_deadline < ?", (now,))
    conn.commit()
    conn.close()

@app.before_request
def before_any_request():
    if random.random() < 0.2:
        check_match_timeouts()
