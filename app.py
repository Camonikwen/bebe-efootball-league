from flask import Flask, render_template, request, jsonify, session, redirect, url_for, send_from_directory
import sqlite3
import os
import hashlib
import secrets
import time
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

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        rating INTEGER DEFAULT 1200,
        highest_rating INTEGER DEFAULT 1200,
        wins INTEGER DEFAULT 0,
        draws INTEGER DEFAULT 0,
        losses INTEGER DEFAULT 0,
        win_streak INTEGER DEFAULT 0,
        longest_streak INTEGER DEFAULT 0,
        goals_for INTEGER DEFAULT 0,
        goals_against INTEGER DEFAULT 0,
        platform TEXT DEFAULT 'Mobile',
        squad TEXT,
        team_strength INTEGER,
        bio TEXT,
        social_x TEXT,
        social_discord TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS matches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        player1_id INTEGER,
        player2_id INTEGER,
        code_sender_id INTEGER,
        status TEXT DEFAULT 'pending',
        score1 INTEGER,
        score2 INTEGER,
        screenshot_path TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        proceed_deadline TIMESTAMP,
        match_deadline TIMESTAMP,
        confirmed_at TIMESTAMP,
        FOREIGN KEY (player1_id) REFERENCES users(id),
        FOREIGN KEY (player2_id) REFERENCES users(id)
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS queue (
        user_id INTEGER PRIMARY KEY,
        joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        match_id INTEGER,
        user_id INTEGER,
        message TEXT,
        is_system INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (match_id) REFERENCES matches(id),
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS badges (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        badge_type TEXT,
        badge_name TEXT,
        earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS phases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        start_date TIMESTAMP,
        end_date TIMESTAMP,
        is_active INTEGER DEFAULT 0
    )''')
    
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

def calculate_elo(winner_rating, loser_rating, is_draw=False):
    K = 32
    expected_winner = 1 / (1 + 10 ** ((loser_rating - winner_rating) / 400))
    expected_loser = 1 / (1 + 10 ** ((winner_rating - loser_rating) / 400))
    
    if is_draw:
        change = K * (0.5 - expected_winner)
        return round(change), round(-change)
    else:
        winner_change = K * (1 - expected_winner)
        loser_change = K * (0 - expected_loser)
        
        # Reduced losses when low
        if loser_rating < 1200:
            reduction = max(0.3, (loser_rating - 800) / 400)
            loser_change = loser_change * reduction
        
        return round(winner_change), round(loser_change)

def get_division(rating):
    if rating >= 1800:
        return 1
    elif rating >= 1700:
        return 2
    elif rating >= 1600:
        return 3
    elif rating >= 1500:
        return 4
    elif rating >= 1400:
        return 5
    elif rating >= 1300:
        return 6
    elif rating >= 1200:
        return 7
    elif rating >= 1100:
        return 8
    elif rating >= 1000:
        return 9
    else:
        return 10

TIPS = [
    "Enjoy the Commentary",
    "Keeper Buildup Play",
    "GK (Goalkeepers)",
    "Tackle Timing",
    "Set the Controls",
    "Score from Throw-ins",
    "Check the Defence",
    "Co-op Awards",
    "Midfield Possession",
    "Effective Corners",
    "Second Half Stamina",
    "Take Smart Free Kicks",
    "Developing Players",
    "Changing Tempo",
    "eFootball Points",
    "DF (Defenders)"
]

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        data = request.json
        username = data.get('username', '').strip()
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        
        if not username or not email or not password:
            return jsonify({'error': 'All fields required'}), 400
        
        if len(password) < 6:
            return jsonify({'error': 'Password must be at least 6 characters'}), 400
        
        conn = get_db()
        try:
            conn.execute(
                'INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)',
                (username, email, hash_password(password))
            )
            conn.commit()
            user = conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
            session['user_id'] = user['id']
            session['username'] = username
            return jsonify({'success': True})
        except sqlite3.IntegrityError:
            return jsonify({'error': 'Username or email already exists'}), 400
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
        user = conn.execute(
            'SELECT id, username FROM users WHERE username = ? AND password_hash = ?',
            (username, hash_password(password))
        ).fetchone()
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
    
    if not user:
        return jsonify({'error': 'Not found'}), 404
    
    return jsonify({
        'id': user['id'],
        'username': user['username'],
        'rating': user['rating'],
        'division': get_division(user['rating']),
        'highest_rating': user['highest_rating'],
        'wins': user['wins'],
        'draws': user['draws'],
        'losses': user['losses'],
        'win_streak': user['win_streak'],
        'platform': user['platform'],
        'squad': user['squad'],
        'team_strength': user['team_strength'],
        'bio': user['bio'],
        'social_x': user['social_x'],
        'social_discord': user['social_discord']
    })

@app.route('/api/queue', methods=['POST'])
@login_required
def join_queue():
    conn = get_db()
    try:
        conn.execute('INSERT OR REPLACE INTO queue (user_id) VALUES (?)', (session['user_id'],))
        conn.commit()
        return jsonify({'success': True, 'tip': random.choice(TIPS)})
    finally:
        conn.close()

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
    
    # Check for pending match
    match = conn.execute('''
        SELECT m.*, u1.username as p1_name, u2.username as p2_name
        FROM matches m
        JOIN users u1 ON m.player1_id = u1.id
        JOIN users u2 ON m.player2_id = u2.id
        WHERE (m.player1_id = ? OR m.player2_id = ?) AND m.status IN ('pending', 'proceeding', 'active')
        ORDER BY m.created_at DESC LIMIT 1
    ''', (session['user_id'], session['user_id'])).fetchone()
    
    conn.close()
    
    result = {'in_queue': bool(in_queue)}
    if match:
        result['match'] = {
            'id': match['id'],
            'status': match['status'],
            'opponent': match['p2_name'] if match['player1_id'] == session['user_id'] else match['p1_name'],
            'code_sender': match['code_sender_id'] == session['user_id'],
            'deadline': match['match_deadline']
        }
    
    return jsonify(result)

@app.route('/api/match/<int:match_id>/proceed', methods=['POST'])
@login_required
def proceed_match(match_id):
    conn = get_db()
    match = conn.execute('SELECT * FROM matches WHERE id = ?', (match_id,)).fetchone()
    
    if not match:
        conn.close()
        return jsonify({'error': 'Match not found'}), 404
    
    if session['user_id'] not in [match['player1_id'], match['player2_id']]:
        conn.close()
        return jsonify({'error': 'Not your match'}), 403
    
    # Mark as proceeding
    conn.execute('UPDATE matches SET status = ? WHERE id = ?', ('proceeding', match_id))
    conn.commit()
    conn.close()
    
    return jsonify({'success': True})

@app.route('/api/match/<int:match_id>/messages')
@login_required
def get_messages(match_id):
    conn = get_db()
    messages = conn.execute('''
        SELECT cm.*, u.username FROM chat_messages cm
        LEFT JOIN users u ON cm.user_id = u.id
        WHERE cm.match_id = ? ORDER BY cm.created_at ASC
    ''', (match_id,)).fetchall()
    conn.close()
    
    return jsonify([{
        'id': m['id'],
        'username': m['username'] or 'System',
        'message': m['message'],
        'is_system': bool(m['is_system']),
        'created_at': m['created_at']
    } for m in messages])

@app.route('/api/match/<int:match_id>/messages', methods=['POST'])
@login_required
def send_message(match_id):
    data = request.json
    message = data.get('message', '').strip()
    
    if not message:
        return jsonify({'error': 'Empty message'}), 400
    
    conn = get_db()
    conn.execute(
        'INSERT INTO chat_messages (match_id, user_id, message) VALUES (?, ?, ?)',
        (match_id, session['user_id'], message)
    )
    conn.commit()
    conn.close()
    
    return jsonify({'success': True})

@app.route('/api/leaderboard')
def leaderboard():
    conn = get_db()
    players = conn.execute('''
        SELECT username, rating, wins, draws, losses, platform, team_strength
        FROM users ORDER BY rating DESC LIMIT 100
    ''').fetchall()
    conn.close()
    
    return jsonify([{
        'rank': i + 1,
        'username': p['username'],
        'rating': p['rating'],
        'division': get_division(p['rating']),
        'wins': p['wins'],
        'draws': p['draws'],
        'losses': p['losses'],
        'platform': p['platform'],
        'team_strength': p['team_strength']
    } for i, p in enumerate(players)])

@app.route('/api/tips')
def get_tip():
    return jsonify({'tip': random.choice(TIPS)})

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5050, debug=True)
