#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 对话机器人 v1.6 一键启动器核心逻辑。

由「启动AI助手.bat」调用；也可以直接用任意带 flask/requests 的 Python 运行：
    python launcher.py [--no-browser]
"""

import os
import sys
import time
import subprocess
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
URL = "http://127.0.0.1:5000"
STATUS_URL = URL + "/api/status"
# 绕过系统代理，避免本机回环地址被代理拦截
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def log(msg=""):
    print(msg, flush=True)


def server_alive(timeout=1):
    try:
        with OPENER.open(STATUS_URL, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def open_browser():
    if "--no-browser" in sys.argv or os.environ.get("AI_LAUNCHER_NO_BROWSER") == "1":
        log("（本次不自动打开浏览器）")
        return
    try:
        webbrowser.open(URL)
    except Exception as exc:
        log("自动打开浏览器失败：%s" % exc)
        log("请手动在浏览器打开：%s" % URL)


def missing_dependencies():
    missing = []
    for module in ("flask", "requests"):
        try:
            __import__(module)
        except ImportError:
            missing.append(module)
    return missing


def main():
    os.chdir(str(ROOT))

    log("=" * 58)
    log("  AI 对话机器人 · 一键启动器（v1.6）")
    log("=" * 58)
    log("Python : %s" % sys.executable)
    log("项目目录: %s" % ROOT)
    log("")

    if server_alive():
        log("服务已经在运行，直接为你打开浏览器。")
        open_browser()
        return 0

    missing = missing_dependencies()
    if missing:
        log(" ✗ 当前 Python 缺少依赖：%s" % "、".join(missing))
        log("   请在 Anaconda Prompt 中执行：")
        log('   "%s" -m pip install %s' % (sys.executable, " ".join(missing)))
        return 1

    if not (ROOT / "app.py").is_file():
        log(" ✗ 找不到 app.py，请把启动器放在项目根目录。")
        return 1
    if not (ROOT / "templates" / "index.html").is_file():
        log(" ✗ 找不到 templates/index.html，请检查项目文件是否完整。")
        return 1

    # 复用 app.py 里的 Flask 实例，但关闭 debug 重载器：
    # 这样关窗口 / Ctrl+C 时不会有残留的子进程占着 5000 端口。
    run_code = (
        "import sys; "
        "sys.path.insert(0, %r); "
        "import app as _app; "
        "_app.app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)"
        % str(ROOT)
    )

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    log("正在启动服务...")
    proc = subprocess.Popen(
        [sys.executable, "-u", "-c", run_code],
        cwd=str(ROOT),
        env=env,
        creationflags=flags,
    )

    try:
        for _ in range(60):  # 最多等 30 秒
            rc = proc.poll()
            if rc is not None:
                log(" ✗ 服务启动失败，退出码：%s" % rc)
                return 1
            if server_alive():
                break
            time.sleep(0.5)
        else:
            log(" ✗ 等待服务启动超时（30 秒），请检查 5000 端口是否被占用。")
            return 1

        log("")
        log(" ✓ 服务已启动：%s" % URL)
        log("   浏览器会自动打开；没打开的话手动复制上面的地址。")
        log("   关闭此窗口（或按 Ctrl+C）即可停止服务。")
        log("")
        open_browser()

        rc = proc.wait()
        if rc:
            log("服务已停止，退出码：%s" % rc)
            return 1
        return 0
    except KeyboardInterrupt:
        log("\n正在停止服务...")
        return 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
