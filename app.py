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