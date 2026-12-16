from flask import Flask, render_template, request, jsonify, session, redirect, url_for
import sqlite3, os, hashlib, secrets, random
from datetime import datetime, timedelta
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get("BEBE_SECRET", secrets.token_hex(32))
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs('data', exist_ok=True)
DB_PATH = 'data/league.db'
ADMIN_PIN = os.environ.get("BEBE_ADMIN_PIN", "246810")

OPEN_HOUR = 0
CLOSE_HOUR = 24
CURRENT_PHASE = "Phase 1"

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

def update_ratings(winner_id, loser_id, is_draw=False):
    conn = get_db()
    if is_draw:
        conn.execute('UPDATE users SET draws = draws + 1 WHERE id IN (?, ?)', (winner_id, loser_id))
    else:
        conn.execute('UPDATE users SET rating = rating + 25, wins = wins + 1, win_streak = win_streak + 1 WHERE id = ?', (winner_id,))
        conn.execute('UPDATE users SET rating = MAX(800, rating - 15), losses = losses + 1, win_streak = 0 WHERE id = ?', (loser_id,))
    conn.commit()
    conn.close()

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
    return jsonify({
        'username': user['username'], 'rating': user['rating'], 'division': get_division(user['rating']),
        'wins': user['wins'], 'draws': user['draws'], 'losses': user['losses'],
        'win_streak': user['win_streak'], 'social_x': user['social_x'] or '', 'social_discord': user['social_discord'] or '',
        'phase': CURRENT_PHASE
    })

@app.route('/api/profile', methods=['POST'])
@login_required
def update_profile():
    data = request.json
    conn = get_db()
    conn.execute('UPDATE users SET social_x = ?, social_discord = ? WHERE id = ?',
                 (data.get('social_x', ''), data.get('social_discord', ''), session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/queue', methods=['POST', 'DELETE'])
@login_required
def queue():
    conn = get_db()
    uid = session['user_id']
    if request.method == 'POST':
        conn.execute("DELETE FROM queue WHERE joined_at < datetime('now', '-5 minutes')")
        conn.execute('INSERT OR REPLACE INTO queue (user_id) VALUES (?)', (uid,))
        conn.commit()
        opponent = conn.execute('SELECT user_id FROM queue WHERE user_id != ? ORDER BY joined_at LIMIT 1', (uid,)).fetchone()
        if opponent:
            opp_id = opponent['user_id']
            conn.execute('DELETE FROM queue WHERE user_id IN (?, ?)', (uid, opp_id))
            deadline = (datetime.now() + timedelta(minutes=20)).isoformat()
            conn.execute('INSERT INTO matches (player1_id, player2_id, match_deadline, status) VALUES (?, ?, ?, ?)',
                         (uid, opp_id, deadline, 'pending'))
            conn.commit()
        conn.close()
        return jsonify({'success': True})
    else:
        conn.execute('DELETE FROM queue WHERE user_id = ?', (uid,))
        conn.commit()
        conn.close()
        return jsonify({'success': True})

@app.route('/api/queue/status')
@login_required
def queue_status():
    conn = get_db()
    uid = session['user_id']
    in_queue = conn.execute('SELECT 1 FROM queue WHERE user_id = ?', (uid,)).fetchone() is not None
    match = conn.execute('''SELECT m.*, u1.username as p1_name, u2.username as p2_name
        FROM matches m JOIN users u1 ON m.player1_id = u1.id JOIN users u2 ON m.player2_id = u2.id
        WHERE (m.player1_id = ? OR m.player2_id = ?) AND m.status IN ('pending', 'active')
        ORDER BY m.id DESC LIMIT 1''', (uid, uid)).fetchone()
    conn.close()
    if match:
        is_p1 = match['player1_id'] == uid
        return jsonify({
            'match': {
                'id': match['id'],
                'status': match['status'],
                'opponent': match['p2_name'] if is_p1 else match['p1_name'],
                'code_sender': is_p1,
                'deadline': match['match_deadline']
            },
            'in_queue': False
        })
    return jsonify({'in_queue': in_queue, 'match': None})

@app.route('/api/match/<int:match_id>/proceed', methods=['POST'])
@login_required
def proceed_match(match_id):
    conn = get_db()
    conn.execute("UPDATE matches SET status = 'active' WHERE id = ? AND status = 'pending'", (match_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/result', methods=['POST'])
@login_required
def submit_result(match_id):
    data = request.json
    score1 = int(data.get('score1', 0))
    score2 = int(data.get('score2', 0))
    conn = get_db()
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or match['status'] not in ('active', 'pending'):
        conn.close()
        return jsonify({'error': 'Invalid'}), 400
    conn.execute('UPDATE matches SET score1 = ?, score2 = ?, status = ? WHERE id = ?', (score1, score2, 'completed', match_id))
    if score1 > score2:
        update_ratings(match['player1_id'], match['player2_id'])
    elif score2 > score1:
        update_ratings(match['player2_id'], match['player1_id'])
    else:
        update_ratings(match['player1_id'], match['player2_id'], is_draw=True)
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/forfeit', methods=['POST'])
@login_required
def forfeit_match(match_id):
    conn = get_db()
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or match['status'] not in ('pending', 'active'):
        conn.close()
        return jsonify({'error': 'Invalid'}), 400
    if match['player1_id'] == session['user_id']:
        winner_id = match['player2_id']
        loser_id = match['player1_id']
    else:
        winner_id = match['player1_id']
        loser_id = match['player2_id']
    conn.execute("UPDATE matches SET status = 'completed', score1 = 0, score2 = 3 WHERE id = ?", (match_id,))
    update_ratings(winner_id, loser_id)
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'You forfeited. Opponent awarded the win.'})

@app.route('/api/match/<int:match_id>/messages', methods=['GET', 'POST'])
@login_required
def match_messages(match_id):
    conn = get_db()
    if request.method == 'POST':
        data = request.json
        conn.execute('INSERT INTO chat_messages (match_id, user_id, message) VALUES (?, ?, ?)',
                     (match_id, session['user_id'], data.get('message', '')))
        conn.commit()
        conn.close()
        return jsonify({'success': True})
    messages = conn.execute('''SELECT cm.*, u.username FROM chat_messages cm
        JOIN users u ON cm.user_id = u.id WHERE cm.match_id = ? ORDER BY cm.id''', (match_id,)).fetchall()
    conn.close()
    return jsonify([{'username': m['username'], 'message': m['message'], 'is_system': bool(m['is_system'])} for m in messages])

@app.route('/api/tips')
def tips():
    tips_list = [
        "Form is set to Accelerate for both teams.",
        "No Smart Assist. Screenshot your gameplay.",
        "Match is 6 minutes. You have 20 minutes total.",
        "If opponent disconnects, screenshot and submit."
    ]
    return jsonify({'tip': random.choice(tips_list)})

@app.route('/api/league/countdown')
def league_countdown():
    now = datetime.now()
    if is_league_open():
        close_time = now.replace(hour=CLOSE_HOUR % 24, minute=0, second=0, microsecond=0)
        if close_time <= now: close_time += timedelta(days=1)
        remaining = int((close_time - now).total_seconds())
        return jsonify({'status': 'open', 'remaining': remaining, 'label': 'Closes in', 'phase': CURRENT_PHASE})
    else:
        open_time = now.replace(hour=OPEN_HOUR, minute=0, second=0, microsecond=0)
        if open_time <= now: open_time += timedelta(days=1)
        remaining = int((open_time - now).total_seconds())
        return jsonify({'status': 'closed', 'remaining': remaining, 'label': 'Opens in', 'phase': CURRENT_PHASE})

@app.route('/api/leaderboard')
def leaderboard():
    conn = get_db()
    players = conn.execute('SELECT username, rating FROM users ORDER BY rating DESC LIMIT 100').fetchall()
    conn.close()
    return jsonify([{'rank': i+1, 'username': p['username'], 'rating': p['rating'], 'division': get_division(p['rating'])} for i, p in enumerate(players)])

@app.route('/api/match/<int:match_id>/dispute', methods=['POST'])
@login_required
def raise_dispute(match_id):
    conn = get_db()
    conn.execute("UPDATE matches SET status = 'disputed' WHERE id = ?", (match_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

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
    matches = conn.execute('SELECT id, status, score1, score2 FROM matches ORDER BY id DESC LIMIT 20').fetchall()
    conn.close()
    html = "<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width'><style>body{background:#0f172a;color:#e2e8f0;font-family:sans-serif;padding:16px}table{width:100%;border-collapse:collapse;margin:12px 0}th,td{border:1px solid #334155;padding:8px}th{background:#1e293b}a{color:#3b82f6}input,button{padding:8px;margin:4px}</style></head><body>"
    html += f"<h2>Admin — {CURRENT_PHASE}</h2><a href='/admin/logout'>Logout</a>"
    html += "<h3>Reset Phase</h3>"
    html += "<form method='post' action='/admin/reset_phase'><input name='phase_name' placeholder='New Phase Name' required><button>Reset All to 1200</button></form>"
    html += "<h3>Players</h3><table><tr><th>User</th><th>Rating</th><th>W</th><th>D</th><th>L</th></tr>"
    for u in users:
        html += f"<tr><td>{u['username']}</td><td>{u['rating']}</td><td>{u['wins']}</td><td>{u['draws']}</td><td>{u['losses']}</td></tr>"
    html += "</table><h3>Recent Matches</h3><table><tr><th>ID</th><th>Status</th><th>Score</th></tr>"
    for m in matches:
        html += f"<tr><td>{m['id']}</td><td>{m['status']}</td><td>{m['score1'] or '-'} - {m['score2'] or '-'}</td></tr>"
    html += "</table></body></html>"
    return html

@app.route('/admin/reset_phase', methods=['POST'])
@admin_required
def reset_phase():
    global CURRENT_PHASE
    name = request.form.get('phase_name', 'New Phase')
    CURRENT_PHASE = name
    conn = get_db()
    conn.execute('UPDATE users SET rating = 1200, wins = 0, draws = 0, losses = 0, win_streak = 0')
    conn.execute("UPDATE matches SET status = 'archived' WHERE status != 'completed'")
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