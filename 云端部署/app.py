from flask import Flask, render_template, request, jsonify, Response, session
import requests
import json
import os
import re
import sqlite3
import hashlib
import secrets
import string
import time
from functools import wraps
from datetime import datetime

app = Flask(__name__)

# secret_key 持久化：重启后登录状态不失效
SECRET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'secret_key.txt')
if os.path.exists(SECRET_FILE):
    with open(SECRET_FILE, 'r') as f:
        app.secret_key = f.read().strip()
else:
    app.secret_key = secrets.token_hex(32)
    with open(SECRET_FILE, 'w') as f:
        f.write(app.secret_key)

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'app_data.db')
DEEPSEEK_API_URL = 'https://api.deepseek.com/v1/chat/completions'

# 兼容：老版本全局 api_key.txt 作为「管理员初始 Key」的迁移来源
LEGACY_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'api_key.txt')


# ---------------- 数据库 ----------------
def db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        api_key TEXT DEFAULT '',
        is_admin INTEGER DEFAULT 0,
        created_at TEXT NOT NULL
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS invite_codes (
        code TEXT PRIMARY KEY,
        created_by INTEGER,
        used_by INTEGER,
        created_at TEXT NOT NULL,
        used_at TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS user_data (
        user_id INTEGER PRIMARY KEY,
        folders TEXT NOT NULL,
        chats TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )''')
    conn.commit()

    # 首次启动：把老 api_key.txt 作为管理员初始 Key，创建一个管理员账号
    admin = c.execute("SELECT id FROM users WHERE is_admin=1 LIMIT 1").fetchone()
    if not admin:
        legacy_key = ''
        if os.path.exists(LEGACY_KEY_FILE):
            with open(LEGACY_KEY_FILE, 'r') as f:
                legacy_key = f.read().strip()
        admin_name = 'admin'
        # 生成随机初始密码，写入文件并打印到控制台让管理员知道
        initial_pw = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
        c.execute(
            "INSERT INTO users (username, password_hash, api_key, is_admin, created_at) VALUES (?,?,?,?,?)",
            (admin_name, hash_password(initial_pw), legacy_key, 1, datetime.now().isoformat()),
        )
        conn.commit()
        print('=' * 60)
        print('首次启动：已创建管理员账号')
        print('  用户名: admin')
        print('  密码  : %s' % initial_pw)
        print('  请登录后立即修改密码，并用邀请码邀请其他人。')
        print('=' * 60)
        # 把初始密码存到文件，避免错过控制台输出后再也找不到
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '管理员初始密码.txt'), 'w') as f:
                f.write('用户名: admin\n密码: %s\n\n登录后请立即修改密码，并删除本文件。\n' % initial_pw)
        except Exception:
            pass

    conn.close()

    # 每次启动都提示账号入口，密码-only-once 的问题用「重置管理员密码.bat」兜底
    print('=' * 60)
    print('账号入口：用户名 admin（密码不重复显示）')
    print('忘记密码：双击「重置管理员密码.bat」即可重置。')
    print('=' * 60)


def hash_password(password):
    """用标准库做加盐哈希，格式: salt$hexdigest"""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 100000)
    return salt + '$' + digest.hex()


def verify_password(password, stored):
    try:
        salt, expected = stored.split('$', 1)
        digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 100000)
        return secrets.compare_digest(digest.hex(), expected)
    except Exception:
        return False


def current_user():
    uid = session.get('user_id')
    if not uid:
        return None
    conn = db()
    row = conn.execute("SELECT id, username, api_key, is_admin FROM users WHERE id=?", (uid,)).fetchone()
    conn.close()
    return row


def login_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not current_user():
            return jsonify({'error': '请先登录', 'need_login': True}), 401
        return f(*args, **kwargs)
    return wrapped


init_db()


# ---------------- 页面 ----------------
@app.route('/')
def index():
    return render_template('index.html')


# ---------------- 账号体系 ----------------
@app.route('/api/me')
def api_me():
    user = current_user()
    if not user:
        return jsonify({'logged_in': False})
    return jsonify({
        'logged_in': True,
        'username': user['username'],
        'is_admin': bool(user['is_admin']),
        'key_configured': bool(user['api_key']),
    })


@app.route('/api/register', methods=['POST'])
def register():
    data = request.get_json() or {}
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    code = (data.get('invite_code') or '').strip().upper()

    if not username or not re.match(r'^[A-Za-z0-9_\u4e00-\u9fa5]{2,20}$', username):
        return jsonify({'error': '用户名需为 2-20 位字母、数字、下划线或中文'}), 400
    if len(password) < 6:
        return jsonify({'error': '密码至少 6 位'}), 400

    conn = db()
    if conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
        conn.close()
        return jsonify({'error': '用户名已存在'}), 400

    invite = conn.execute("SELECT * FROM invite_codes WHERE code=?", (code,)).fetchone()
    if not invite:
        conn.close()
        return jsonify({'error': '邀请码无效'}), 400
    if invite['used_by']:
        conn.close()
        return jsonify({'error': '邀请码已被使用'}), 400

    cur = conn.execute(
        "INSERT INTO users (username, password_hash, api_key, is_admin, created_at) VALUES (?,?,?,?,?)",
        (username, hash_password(password), '', 0, datetime.now().isoformat()),
    )
    uid = cur.lastrowid
    conn.execute("UPDATE invite_codes SET used_by=?, used_at=? WHERE code=?",
                 (uid, datetime.now().isoformat(), code))
    conn.commit()
    conn.close()
    session['user_id'] = uid
    return jsonify({'success': True, 'username': username})


@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    conn = db()
    user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    conn.close()
    if not user or not verify_password(password, user['password_hash']):
        return jsonify({'error': '用户名或密码错误'}), 401
    session['user_id'] = user['id']
    return jsonify({'success': True, 'username': user['username']})


@app.route('/api/logout', methods=['POST'])
def logout():
    session.pop('user_id', None)
    return jsonify({'success': True})


@app.route('/api/change-password', methods=['POST'])
@login_required
def change_password():
    user = current_user()
    data = request.get_json() or {}
    old = data.get('old_password') or ''
    new = data.get('new_password') or ''
    if len(new) < 6:
        return jsonify({'error': '新密码至少 6 位'}), 400
    conn = db()
    row = conn.execute("SELECT password_hash FROM users WHERE id=?", (user['id'],)).fetchone()
    if not verify_password(old, row['password_hash']):
        conn.close()
        return jsonify({'error': '原密码错误'}), 400
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), user['id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/invites', methods=['GET', 'POST'])
@login_required
def invites():
    user = current_user()
    conn = db()
    if request.method == 'GET':
        if not user['is_admin']:
            return jsonify({'error': '仅管理员可查看邀请码'}), 403
        rows = conn.execute(
            "SELECT code, used_by, created_at, used_at FROM invite_codes ORDER BY created_at DESC"
        ).fetchall()
        conn.close()
        return jsonify({'invites': [dict(r) for r in rows]})

    if not user['is_admin']:
        conn.close()
        return jsonify({'error': '仅管理员可生成邀请码'}), 403
    code = ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(10))
    conn.execute("INSERT INTO invite_codes (code, created_by, created_at) VALUES (?,?,?)",
                 (code, user['id'], datetime.now().isoformat()))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'code': code})


# ---------------- 用户数据（对话） ----------------
@app.route('/api/status')
def api_status():
    user = current_user()
    return jsonify({
        'key_configured': bool(user['api_key']) if user else False,
        'logged_in': bool(user),
    })


@app.route('/api/set-key', methods=['POST'])
@login_required
def set_api_key():
    user = current_user()
    data = request.get_json() or {}
    api_key = (data.get('api_key') or '').strip()
    if not api_key:
        return jsonify({'error': 'Invalid API key'}), 400
    conn = db()
    conn.execute("UPDATE users SET api_key=? WHERE id=?", (api_key, user['id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/data', methods=['GET', 'POST'])
@login_required
def user_data():
    user = current_user()
    conn = db()
    if request.method == 'GET':
        row = conn.execute("SELECT folders, chats FROM user_data WHERE user_id=?", (user['id'],)).fetchone()
        conn.close()
        if row:
            return jsonify({'folders': json.loads(row['folders']), 'chats': json.loads(row['chats'])})
        return jsonify({'folders': [], 'chats': []})

    data = request.get_json() or {}
    folders = json.dumps(data.get('folders', []), ensure_ascii=False)
    chats = json.dumps(data.get('chats', []), ensure_ascii=False)
    conn.execute(
        "INSERT INTO user_data (user_id, folders, chats, updated_at) VALUES (?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET folders=excluded.folders, chats=excluded.chats, updated_at=excluded.updated_at",
        (user['id'], folders, chats, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True})


# ---------------- 对话生成 ----------------
@app.route('/api/generate', methods=['POST'])
@login_required
def generate():
    user = current_user()
    api_key = user['api_key']
    if not api_key:
        return jsonify({'error': '请先设置API Key', 'need_key': True}), 401

    data = request.get_json() or {}
    payload = {
        'model': 'deepseek-chat',
        'messages': data.get('messages', []),
        'temperature': data.get('temperature', 0.7),
        'top_p': data.get('top_p', 0.9),
        'max_tokens': data.get('max_tokens', 2048),
        'frequency_penalty': data.get('frequency_penalty', 0),
        'presence_penalty': data.get('presence_penalty', 0),
        'stream': True,
    }
    if data.get('stop'):
        payload['stop'] = data['stop']
    if data.get('top_k'):
        payload['top_k'] = data['top_k']

    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
        'Accept': 'text/event-stream',
    }

    try:
        resp = requests.post(
            DEEPSEEK_API_URL,
            json=payload,
            headers=headers,
            stream=True,
            timeout=120
        )
        if resp.status_code != 200:
            error_msg = '请求失败'
            try:
                err_data = resp.json()
                error_msg = err_data.get('error', {}).get('message', '请求失败')
            except Exception:
                pass
            return jsonify({'error': f'API错误 ({resp.status_code}): {error_msg}'}), resp.status_code

        def generate_stream():
            for line in resp.iter_lines():
                if line:
                    decoded = line.decode('utf-8')
                    yield f'{decoded}\n\n'

        return Response(
            generate_stream(),
            mimetype='text/event-stream',
            headers={
                'Cache-Control': 'no-cache',
                'X-Accel-Buffering': 'no',
            }
        )
    except requests.exceptions.Timeout:
        return jsonify({'error': '请求超时，请重试'}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'error': '无法连接到DeepSeek API'}), 502
    except Exception as e:
        return jsonify({'error': f'服务器错误: {str(e)}'}), 500


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print('🚀 DeepSeek 智能文本生成器启动中...')
    print('📍 监听端口: %d' % port)
    app.run(debug=False, host='0.0.0.0', port=port)
