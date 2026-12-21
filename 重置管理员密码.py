"""重置管理员 admin 的登录密码（忘记密码时用）。"""
import os
import sqlite3
import secrets
import string
import hashlib
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(ROOT, 'app_data.db')
LEGACY_KEY_FILE = os.path.join(ROOT, 'api_key.txt')


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt.encode('utf-8'), 100000)
    return salt + '$' + digest.hex()


def main():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    new_pw = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
    new_hash = hash_password(new_pw)

    row = c.execute("SELECT id FROM users WHERE username='admin'").fetchone()
    if row:
        c.execute("UPDATE users SET password_hash=? WHERE id=?", (new_hash, row[0]))
    else:
        legacy_key = ''
        if os.path.exists(LEGACY_KEY_FILE):
            with open(LEGACY_KEY_FILE, 'r') as f:
                legacy_key = f.read().strip()
        c.execute(
            "INSERT INTO users (username, password_hash, api_key, is_admin, created_at) VALUES (?,?,?,?,?)",
            ('admin', new_hash, legacy_key, 1, datetime.now().isoformat()),
        )
    conn.commit()
    conn.close()

    print('=' * 60)
    print('管理员密码已重置')
    print('  用户名: admin')
    print('  新密码: %s' % new_pw)
    print('  请回到应用登录，并立即修改密码。')
    print('=' * 60)


if __name__ == '__main__':
    main()
