#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""让手机访问 AI 对话机器人。

用法：
    python 手机访问.py            # 局域网模式（手机和电脑同一 WiFi）
    python 手机访问.py --tunnel   # 外网模式（手机用流量也能访问，带密码保护）

依赖：flask、requests（项目现有环境已具备）；外网模式用系统自带 OpenSSH，无需额外下载。
"""

import os
import re
import sys
import time
import base64
import secrets
import subprocess
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCAL_URL = "http://127.0.0.1:5000"
PROXY_PORT = 5001
# 使用 Windows 自带的 OpenSSH 连免费隧道服务，无需额外下载工具

TUNNEL_MODE = "--tunnel" in sys.argv
PASSWORD = secrets.token_urlsafe(6)  # 外网模式随机密码，每次启动都不同
USERNAME = "ai"

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def log(msg=""):
    print(msg, flush=True)


def get_lan_ip():
    """取本机局域网 IP（排除回环和 169.254 自动地址）。"""
    ps = (
        "Get-NetIPAddress -AddressFamily IPv4 | "
        "Where-Object {$_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254*'} | "
        "Select-Object -First 1 -ExpandProperty IPAddress"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps],
            text=True, timeout=10,
        ).strip()
        for line in out.splitlines():
            line = line.strip()
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", line):
                return line
    except Exception:
        pass
    return None


def server_alive(url=LOCAL_URL, timeout=1):
    try:
        with _opener.open(url + "/api/status", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_flask():
    """启动后端服务；已在运行则直接复用。"""
    if server_alive():
        log("后端服务已在运行，直接复用。")
        return None

    # 局域网模式要监听所有网卡；外网隧道模式只监听本机，避免有人绕过密码直连
    bind_host = "127.0.0.1" if TUNNEL_MODE else "0.0.0.0"
    code = (
        "import sys; "
        "sys.path.insert(0, %r); "
        "import app as _app; "
        "_app.app.run(host=%r, port=5000, debug=True, use_reloader=False)"
        % (str(ROOT), bind_host)
    )
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    proc = subprocess.Popen(
        [sys.executable, "-u", "-c", code],
        cwd=str(ROOT), env=env, creationflags=flags,
    )
    for _ in range(60):
        if proc.poll() is not None:
            raise RuntimeError("后端启动失败，退出码 %s" % proc.poll())
        if server_alive():
            return proc
        time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("后端启动超时，请检查 5000 端口是否被占用")


class AuthProxy(BaseHTTPRequestHandler):
    """带 Basic Auth 的反向代理：公网访问必须输密码，保护 API Key。"""

    _expected = "Basic " + base64.b64encode(
        ("%s:%s" % (USERNAME, PASSWORD)).encode("utf-8")
    ).decode("ascii")

    def log_message(self, fmt, *args):
        pass  # 静默，避免刷屏

    def do_GET(self):
        self._proxy()

    def do_POST(self):
        self._proxy()

    def do_PUT(self):
        self._proxy()

    def do_DELETE(self):
        self._proxy()

    def _proxy(self):
        if self.headers.get("Authorization") != self._expected:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="AI Assistant"')
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("需要密码".encode("utf-8"))
            return

        import requests
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {
            k: v for k, v in self.headers.items()
            if k.lower() not in ("host", "authorization", "content-length", "connection")
        }
        try:
            upstream = requests.request(
                self.command, LOCAL_URL + self.path,
                data=body, headers=headers, stream=True, timeout=120,
            )
        except Exception as exc:
            self.send_response(502)
            self.end_headers()
            self.wfile.write(str(exc).encode("utf-8"))
            return

        self.send_response(upstream.status_code)
        for k, v in upstream.headers.items():
            if k.lower() not in ("transfer-encoding", "content-length", "connection"):
                self.send_header(k, v)
        self.end_headers()
        try:
            for chunk in upstream.iter_content(chunk_size=1024):
                if chunk:
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        upstream.close()


def start_proxy():
    server = ThreadingHTTPServer(("127.0.0.1", PROXY_PORT), AuthProxy)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server


# 两条免费隧道线路，按顺序尝试。
# localhost.run 放首位：它带密钥连接更稳定；Pinggy 免费层经常被出口 IP 限流。
TUNNEL_PROVIDERS = [
    {
        "name": "localhost.run",
        "cmd": [
            "ssh",
            "-i", str(ROOT / "tools" / "id_ed25519"),
            "-o", "StrictHostKeyChecking=no",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=15",
            "-o", "ServerAliveInterval=30",
            "-R", "80:localhost:%d" % PROXY_PORT,
            "ssh.localhost.run",
        ],
        "url_re": r"https://[a-zA-Z0-9.-]+\.app\.lhr\.life",
    },
    {
        "name": "Pinggy",
        "cmd": [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=15",
            "-o", "ServerAliveInterval=30",
            "-p", "443",
            "-R0:localhost:%d" % PROXY_PORT,
            "a.pinggy.io",
        ],
        "url_re": r"https://[a-zA-Z0-9.-]+\.(?:free\.pinggy\.net|pinggy-free\.link)",
    },
]


def _try_provider(provider, timeout_s=60):
    """尝试单条隧道线路，成功返回 (proc, url)，失败返回 (None, 错误信息)。"""
    log("  正在连接【%s】隧道..." % provider["name"])
    proc = subprocess.Popen(
        provider["cmd"], cwd=str(ROOT),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    result = {"url": None}

    def read_output():
        for line in proc.stdout:
            text = line.rstrip()
            if "denied" in text.lower() or "error" in text.lower():
                log("  [%s] %s" % (provider["name"], text))
            m = re.search(provider["url_re"], text)
            if m and not result["url"]:
                result["url"] = m.group(0)

    threading.Thread(target=read_output, daemon=True).start()
    for _ in range(timeout_s * 2):
        if result["url"]:
            return proc, result["url"]
        if proc.poll() is not None:
            return None, "退出码 %s" % proc.poll()
        time.sleep(0.5)

    if proc.poll() is None:
        proc.terminate()
    return None, "等待超时"


def start_tunnel():
    """依次尝试多条免费隧道线路，任一成功即用。"""
    # 确保 localhost.run 的密钥存在
    key = ROOT / "tools" / "id_ed25519"
    if not key.is_file():
        key.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ssh-keygen", "-t", "ed25519", "-f", str(key), "-N", "", "-q"],
            check=False,
        )

    errors = []
    for provider in TUNNEL_PROVIDERS:
        proc, value = _try_provider(provider)
        if proc:
            log(" ✓ 已连接【%s】线路" % provider["name"])
            return proc, value
        errors.append("%s: %s" % (provider["name"], value))
        log("  ✗ 【%s】连接失败（%s），尝试下一条线路..." % (provider["name"], value))

    raise RuntimeError(
        "所有免费隧道线路都连不上（%s）。免费服务偶尔会集体限流，"
        "稍等几分钟再双击一次通常就好了。" % "；".join(errors)
    )


def main():
    log("=" * 62)
    log("  AI 对话机器人 · 手机访问")
    log("=" * 62)

    if not (ROOT / "app.py").is_file() or not (ROOT / "templates" / "index.html").is_file():
        log(" ✗ 项目文件不完整，请在项目根目录运行。")
        return 1

    flask_proc = None
    tunnel_proc = None
    proxy = None
    try:
        flask_proc = start_flask()
        log(" ✓ 后端已就绪：%s" % LOCAL_URL)

        if TUNNEL_MODE:
            proxy = start_proxy()
            log(" ✓ 访问密码保护已开启")
            tunnel_proc, public_url = start_tunnel()
            log("")
            log(" 🌐 公网地址（手机用流量也能访问）：")
            log("    %s" % public_url)
            log("")
            log("    用户名：%s" % USERNAME)
            log("    密码  ：%s" % PASSWORD)
            log("    （密码每次启动都会变；浏览器首次输入后会记住）")
            log("    （免费隧道约 60 分钟后过期，过期后重新双击一次即可）")
        else:
            ip = get_lan_ip()
            log("")
            if ip:
                log(" 📱 手机访问地址（手机需连同一个 WiFi）：")
                log("    http://%s:5000" % ip)
            else:
                log(" ✗ 没检测到局域网 IP，请确认电脑已连接 WiFi/网线。")
                return 1
            log("")
            log("    提示：如果手机打不开，多半是防火墙没放行，")
            log("          请改用「手机访问-外网.bat」或手动放行 5000 端口。")

        log("")
        log(" 关闭此窗口即可停止服务。")
        log("")
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log("\n正在停止...")
        return 0
    except Exception as exc:
        log(" ✗ %s" % exc)
        return 1
    finally:
        if tunnel_proc and tunnel_proc.poll() is None:
            tunnel_proc.terminate()
        if proxy:
            proxy.shutdown()
        if flask_proc and flask_proc.poll() is None:
            flask_proc.terminate()
            try:
                flask_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                flask_proc.kill()


if __name__ == "__main__":
    sys.exit(main())
