from flask import Flask, render_template, request, jsonify, session, redirect, url_for
import sqlite3, os, hashlib, secrets, time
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

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL, rating INTEGER DEFAULT 1200, highest_rating INTEGER DEFAULT 1200,
        wins INTEGER DEFAULT 0, draws INTEGER DEFAULT 0, losses INTEGER DEFAULT 0,
        win_streak INTEGER DEFAULT 0, longest_streak INTEGER DEFAULT 0,
        goals_for INTEGER DEFAULT 0, goals_against INTEGER DEFAULT 0, platform TEXT DEFAULT 'Mobile',
        squad TEXT, team_strength INTEGER, bio TEXT, social_x TEXT, social_discord TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    c.execute('''CREATE TABLE IF NOT EXISTS matches (
        id INTEGER PRIMARY KEY AUTOINCREMENT, player1_id INTEGER, player2_id INTEGER, code_sender_id INTEGER,
        status TEXT DEFAULT 'pending', score1 INTEGER, score2 INTEGER, screenshot_path TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, proceed_deadline TIMESTAMP, match_deadline TIMESTAMP,
        confirmed_at TIMESTAMP, submitted_by INTEGER, FOREIGN KEY (player1_id) REFERENCES users(id),
        FOREIGN KEY (player2_id) REFERENCES users(id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS queue (user_id INTEGER PRIMARY KEY, joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER, user_id INTEGER, message TEXT,
        is_system INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (match_id) REFERENCES matches(id), FOREIGN KEY (user_id) REFERENCES users(id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS badges (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, badge_type TEXT, badge_name TEXT,
        earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (user_id) REFERENCES users(id))''')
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

def calculate_elo(r1, r2, is_draw=False):
    K = 32
    expected1 = 1 / (1 + 10 ** ((r2 - r1) / 400))
    if is_draw:
        change = K * (0.5 - expected1)
        return round(change), round(-change)
    c1 = K * (1 - expected1)
    c2 = -c1
    if min(r1, r2) < 1200:
        c2 *= max(0.3, (min(r1, r2) - 800) / 400)
    return round(c1), round(c2)

def get_division(rating):
    if rating >= 2000: return 1
    elif rating >= 1600: return 2
    elif rating >= 1200: return 3
    elif rating >= 1000: return 4
    elif rating >= 800: return 5
    elif rating >= 600: return 6
    else: return 7

def award_badges(conn, user_id):
    u = conn.execute('SELECT wins, win_streak, rating FROM users WHERE id = ?', (user_id,)).fetchone()
    if not u: return
    checks = [
        (u['wins'] >= 10, 'wins_10', '10 Wins'),
        (u['wins'] >= 15, 'wins_15', '15 Wins'),
        (u['wins'] >= 30, 'wins_30', '30 Wins'),
        (u['win_streak'] >= 3, 'streak_3', '3 Win Streak'),
        (u['win_streak'] >= 5, 'streak_5', '5 Win Streak'),
        (u['rating'] >= 1600, 'div2', 'Reached Division 2'),
        (u['rating'] >= 2000, 'div1', 'Reached Division 1'),
    ]
    for condition, btype, bname in checks:
        if condition:
            exists = conn.execute('SELECT 1 FROM badges WHERE user_id = ? AND badge_type = ?', (user_id, btype)).fetchone()
            if not exists:
                conn.execute('INSERT INTO badges (user_id, badge_type, badge_name) VALUES (?, ?, ?)', (user_id, btype, bname))

TIPS = ["Enjoy the Commentary", "Keeper Buildup Play", "Tackle Timing", "Set the Controls", "Score from Throw-ins", "Check the Defence", "Effective Corners", "Second Half Stamina", "Take Smart Free Kicks", "Changing Tempo"]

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
            conn.execute('INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)', (username, email, hash_password(password)))
            conn.commit()
            user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
            session['user_id'] = user['id']
            session['username'] = username
            return jsonify({'success': True})
        except sqlite3.IntegrityError:
            return jsonify({'error': 'Username or email taken'}), 400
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
        user = conn.execute('SELECT id, username FROM users WHERE username = ? AND password_hash = ?', (username, hash_password(password))).fetchone()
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
    badges = conn.execute('SELECT badge_name FROM badges WHERE user_id = ?', (session['user_id'],)).fetchall()
    conn.close()
    return jsonify({
        'id': user['id'], 'username': user['username'], 'rating': user['rating'],
        'division': get_division(user['rating']), 'wins': user['wins'], 'draws': user['draws'],
        'losses': user['losses'], 'win_streak': user['win_streak'],
        'badges': [b['badge_name'] for b in badges], 'social_x': user['social_x'] or ''
    })

@app.route('/api/queue', methods=['POST'])
@login_required
def join_queue():
    conn = get_db()
    conn.execute('INSERT OR REPLACE INTO queue (user_id) VALUES (?)', (session['user_id'],))
    conn.commit()
    pair_players(conn)
    conn.close()
    return jsonify({'success': True, 'tip': random.choice(TIPS)})

def pair_players(conn):
    q = conn.execute('SELECT user_id FROM queue ORDER BY joined_at').fetchall()
    if len(q) < 2: return
    p1, p2 = q[0]['user_id'], q[1]['user_id']
    sender = random.choice([p1, p2])
    deadline = (datetime.now() + timedelta(minutes=20)).isoformat()
    conn.execute('INSERT INTO matches (player1_id, player2_id, code_sender_id, status, match_deadline) VALUES (?, ?, ?, ?, ?)',
                 (p1, p2, sender, 'pending', deadline))
    match_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
    conn.execute('DELETE FROM queue WHERE user_id IN (?, ?)', (p1, p2))
    conn.execute('INSERT INTO chat_messages (match_id, user_id, message, is_system) VALUES (?, NULL, ?, 1)',
                 (match_id, 'Match found. Both must click Proceed.'))
    conn.commit()

@app.route('/api/queue', methods=['DELETE'])
@login_required
def leave_queue():
    conn = get_db()
    conn.execute('DELETE FROM queue WHERE user_id = ?', (session['user_id'],))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/queue/status')
@login_required
def queue_status():
    conn = get_db()
    in_queue = conn.execute('SELECT 1 FROM queue WHERE user_id = ?', (session['user_id'],)).fetchone()
    match = conn.execute('''SELECT m.*, u1.username as p1_name, u2.username as p2_name FROM matches m
        JOIN users u1 ON m.player1_id = u1.id JOIN users u2 ON m.player2_id = u2.id
        WHERE (m.player1_id = ? OR m.player2_id = ?) AND m.status IN ('pending','proceeding','active')
        ORDER BY m.created_at DESC LIMIT 1''', (session['user_id'], session['user_id'])).fetchone()
    conn.close()
    result = {'in_queue': bool(in_queue)}
    if match:
        result['match'] = {'id': match['id'], 'status': match['status'],
            'opponent': match['p2_name'] if match['player1_id'] == session['user_id'] else match['p1_name'],
            'code_sender': match['code_sender_id'] == session['user_id'], 'deadline': match['match_deadline']}
    return jsonify(result)

@app.route('/api/match/<int:match_id>/proceed', methods=['POST'])
@login_required
def proceed_match(match_id):
    conn = get_db()
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if not match or session['user_id'] not in (match['player1_id'], match['player2_id']):
        conn.close()
        return jsonify({'error': 'Invalid'}), 403
    conn.execute('UPDATE matches SET status = ? WHERE id = ?', ('active', match_id))
    conn.execute('INSERT INTO chat_messages (match_id, user_id, message, is_system) VALUES (?, NULL, ?, 1)',
                 (match_id, 'Both proceeded. Play and submit the result.'))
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
    if not match or session['user_id'] not in (match['player1_id'], match['player2_id']):
        conn.close()
        return jsonify({'error': 'Invalid'}), 403
    p1, p2 = match['player1_id'], match['player2_id']
    if score1 > score2: winner, loser = p1, p2
    elif score2 > score1: winner, loser = p2, p1
    else: winner = loser = None
    u1 = conn.execute('SELECT rating FROM users WHERE id = ?', (p1,)).fetchone()
    u2 = conn.execute('SELECT rating FROM users WHERE id = ?', (p2,)).fetchone()
    if winner:
        c_w, c_l = calculate_elo(u1['rating'] if winner == p1 else u2['rating'], u2['rating'] if winner == p1 else u1['rating'])
        conn.execute('UPDATE users SET rating = rating + ?, wins = wins + 1, win_streak = win_streak + 1, highest_rating = MAX(highest_rating, rating + ?) WHERE id = ?', (c_w, c_w, winner))
        conn.execute('UPDATE users SET rating = MAX(0, rating + ?), losses = losses + 1, win_streak = 0 WHERE id = ?', (c_l, loser))
        award_badges(conn, winner)
        award_badges(conn, loser)
    else:
        c1, c2 = calculate_elo(u1['rating'], u2['rating'], is_draw=True)
        conn.execute('UPDATE users SET rating = rating + ?, draws = draws + 1 WHERE id = ?', (c1, p1))
        conn.execute('UPDATE users SET rating = rating + ?, draws = draws + 1 WHERE id = ?', (c2, p2))
    conn.execute('UPDATE matches SET status = ?, score1 = ?, score2 = ?, confirmed_at = CURRENT_TIMESTAMP, submitted_by = ? WHERE id = ?',
                 ('completed', score1, score2, session['user_id'], match_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/messages')
@login_required
def get_messages(match_id):
    conn = get_db()
    messages = conn.execute('''SELECT cm.*, u.username FROM chat_messages cm LEFT JOIN users u ON cm.user_id = u.id
        WHERE cm.match_id = ? ORDER BY cm.created_at ASC''', (match_id,)).fetchall()
    conn.close()
    return jsonify([{'username': m['username'] or 'System', 'message': m['message'], 'is_system': bool(m['is_system'])} for m in messages])

@app.route('/api/match/<int:match_id>/messages', methods=['POST'])
@login_required
def send_message(match_id):
    data = request.json
    message = data.get('message', '').strip()
    if not message: return jsonify({'error': 'Empty'}), 400
    conn = get_db()
    conn.execute('INSERT INTO chat_messages (match_id, user_id, message) VALUES (?, ?, ?)', (match_id, session['user_id'], message))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/leaderboard')
def leaderboard():
    conn = get_db()
    players = conn.execute('SELECT username, rating, wins, draws, losses FROM users ORDER BY rating DESC LIMIT 100').fetchall()
    conn.close()
    return jsonify([{'rank': i+1, 'username': p['username'], 'rating': p['rating'], 'division': get_division(p['rating']),
                     'wins': p['wins'], 'draws': p['draws'], 'losses': p['losses']} for i, p in enumerate(players)])

@app.route('/api/tips')
def get_tip():
    return jsonify({'tip': random.choice(TIPS)})

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        if request.form.get('pin') == ADMIN_PIN:
            session['is_admin'] = True
            return redirect(url_for('admin_dashboard'))
        return "Wrong PIN", 401
    return '''<form method="post" style="max-width:320px;margin:40px auto;color:#e2e8f0;background:#1e293b;padding:24px;border-radius:12px;font-family:sans-serif;">
        <h2 style="margin-top:0">Admin Login</h2><input name="pin" type="password" placeholder="PIN" required style="width:100%;padding:12px;margin:12px 0;background:#0f172a;color:#fff;border:1px solid #334155;border-radius:6px;">
        <button type="submit" style="width:100%;padding:12px;background:#3b82f6;color:#fff;border:none;border-radius:6px;">Login</button></form>'''

@app.route('/admin')
@admin_required
def admin_dashboard():
    conn = get_db()
    users = conn.execute('SELECT id, username, rating, wins, losses, draws FROM users ORDER BY rating DESC').fetchall()
    matches = conn.execute('SELECT id, status, score1, score2, created_at FROM matches ORDER BY created_at DESC LIMIT 30').fetchall()
    conn.close()
    html = """<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width, initial-scale=1'><style>
    body{background:#0f172a;color:#e2e8f0;font-family:sans-serif;padding:16px;margin:0}
    h2,h3{color:#60a5fa} table{width:100%;border-collapse:collapse;margin:12px 0}
    th,td{border:1px solid #334155;padding:8px;text-align:left} th{background:#1e293b}
    a{color:#3b82f6;text-decoration:none} .btn{background:#3b82f6;color:#fff;padding:6px 12px;border-radius:4px;border:none;cursor:pointer}
    </style></head><body><h2>Admin Dashboard</h2><p><a href='/admin/logout'>Logout</a></p>
    <h3>Players</h3><table><tr><th>User</th><th>Rating</th><th>W</th><th>D</th><th>L</th></tr>"""
    for u in users:
        html += f"<tr><td>{u['username']}</td><td>{u['rating']}</td><td>{u['wins']}</td><td>{u['draws']}</td><td>{u['losses']}</td></tr>"
    html += "</table><h3>Recent Matches</h3><table><tr><th>ID</th><th>Status</th><th>Score</th><th>Time</th></tr>"
    for m in matches:
        html += f"<tr><td>{m['id']}</td><td>{m['status']}</td><td>{m['score1'] or '-'} - {m['score2'] or '-'}</td><td>{str(m['created_at'])[:16]}</td></tr>"
    html += "</table></body></html>"
    return html

@app.route('/admin/logout')
def admin_logout():
    session.pop('is_admin', None)
    return redirect(url_for('index'))

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5050, debug=False)


@app.route('/api/profile', methods=['POST'])
@login_required
def update_profile():
    data = request.json
    conn = get_db()
    conn.execute('UPDATE users SET bio = ?, social_x = ?, social_discord = ?, squad = ? WHERE id = ?',
                 (data.get('bio',''), data.get('social_x',''), data.get('social_discord',''), data.get('squad',''), session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/screenshot', methods=['POST'])
@login_required
def upload_screenshot(match_id):
    if 'file' not in request.files:
        return jsonify({'error': 'No file'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'Empty'}), 400
    filename = f"{match_id}_{secrets.token_hex(8)}.png"
    path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(path)
    conn = get_db()
    conn.execute('UPDATE matches SET screenshot_path = ? WHERE id = ?', (filename, match_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'filename': filename})


def check_timeouts():
    conn = get_db()
    now = datetime.now().isoformat()
    # Null matches that exceeded 20 minutes
    conn.execute("UPDATE matches SET status = 'null' WHERE status = 'active' AND match_deadline < ?", (now,))
    conn.commit()
    conn.close()

@app.before_request
def before_request():
    if random.random() < 0.1:  # occasional check
        check_timeouts()


@app.route('/api/match/<int:match_id>/auto-confirm', methods=['POST'])
@login_required
def auto_confirm(match_id):
    # Placeholder: in a full version this would check if 2 minutes passed with no response
    conn = get_db()
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    if match and match['status'] == 'active':
        conn.execute("UPDATE matches SET status = 'completed', confirmed_at = CURRENT_TIMESTAMP WHERE id = ?", (match_id,))
        conn.commit()
    conn.close()
    return jsonify({'success': True})


LEAGUE_OPEN = os.environ.get("LEAGUE_OPEN", "true").lower() == "true"
OPEN_HOUR = int(os.environ.get("OPEN_HOUR", "0"))
CLOSE_HOUR = int(os.environ.get("CLOSE_HOUR", "24"))

def is_league_open():
    if not LEAGUE_OPEN:
        return False
    hour = datetime.now().hour
    if OPEN_HOUR <= CLOSE_HOUR:
        return OPEN_HOUR <= hour < CLOSE_HOUR
    return hour >= OPEN_HOUR or hour < CLOSE_HOUR

@app.route('/api/league/status')
def league_status():
    return jsonify({'open': is_league_open()})


@app.route('/admin/settings', methods=['POST'])
@admin_required
def admin_settings():
    global LEAGUE_OPEN, OPEN_HOUR, CLOSE_HOUR
    LEAGUE_OPEN = request.form.get('open') == 'on'
    OPEN_HOUR = int(request.form.get('open_hour', 0))
    CLOSE_HOUR = int(request.form.get('close_hour', 24))
    return redirect(url_for('admin_dashboard'))
