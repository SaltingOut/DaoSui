#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""邀请码管理命令行工具（无需启动服务）。

用法：
    python 邀请码管理.py            查看所有邀请码
    python 邀请码管理.py new        生成新邀请码
    python 邀请码管理.py new 5      一次生成 5 个
"""

import os
import sys
import sqlite3
import secrets
import string
from datetime import datetime

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'app_data.db')


def ensure_db():
    if not os.path.exists(DB_FILE):
        print('数据库不存在，请先启动一次应用（双击 启动AI助手.bat）')
        sys.exit(1)


def gen_code():
    return ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(10))


def main():
    ensure_db()
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    args = sys.argv[1:]
    if args and args[0].lower() == 'new':
        try:
            count = int(args[1]) if len(args) > 1 else 1
        except ValueError:
            count = 1
        count = max(1, min(count, 50))
        print('已生成 %d 个邀请码：\n' % count)
        for _ in range(count):
            code = gen_code()
            c.execute("INSERT INTO invite_codes (code, created_at) VALUES (?,?)",
                      (code, datetime.now().isoformat()))
            print('  ' + code)
        conn.commit()
        print('\n把邀请码发给要注册的人即可（每个只能用一次）。')
    else:
        rows = c.execute("SELECT code, used_by, created_at FROM invite_codes ORDER BY created_at DESC").fetchall()
        if not rows:
            print('还没有邀请码。运行：python 邀请码管理.py new 生成。')
        else:
            print('%-14s %-8s %s' % ('邀请码', '状态', '生成时间'))
            print('-' * 48)
            for r in rows:
                status = '已使用' if r['used_by'] else '未使用'
                print('%-14s %-8s %s' % (r['code'], status, r['created_at'][:16]))

    conn.close()


if __name__ == '__main__':
    main()
