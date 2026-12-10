#!/usr/bin/env python3
"""IronM 启动器（纯 Python，不依赖 Git Bash / Docker / 管理员权限）。

便携版目录：
    启动IronM.bat
    runtime\\        Python 解释器 + 全部依赖
    pg\\             PostgreSQL 16 + pgvector（自带，不装系统服务）
    app\\            IronM 代码
    data\\           首次运行自动创建：数据库文件和日志

第一次运行会自建数据库（约一分钟），之后每次几秒起。
端口可用环境变量改：IRONM_PORT、IRONM_PG_PORT。
"""

import asyncio
import atexit
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)                     # 便携版是 <包>\app，仓库里是 <仓库根>
BUNDLE = os.path.dirname(APP)
DB_USER = "ironm"
DB_NAME = "mirobody"
PORT = int(os.environ.get("IRONM_PORT", "18090"))
PGPORT = int(os.environ.get("IRONM_PG_PORT", "55432"))
# 默认只听本机；要让手机连，设 IRONM_HOST=0.0.0.0（同一 Wi-Fi 下用电脑局域网 IP 访问）
HOST = os.environ.get("IRONM_HOST", "127.0.0.1")

PGBIN = os.path.join(BUNDLE, "pg", "Library", "bin")
PGDATA = os.path.join(BUNDLE, "data", "postgres")
DATADIR = os.path.join(BUNDLE, "data")
ENV_FILE = os.path.join(APP, ".env")

if not os.path.isdir(PGBIN):                    # 在开发仓库里直接跑也行（数据库在 .pg\env）
    alt = os.path.join(APP, ".pg", "env", "Library", "bin")
    if not os.path.isdir(alt):
        sys.exit(f"找不到数据库可执行文件：{PGBIN}\n请确认整个文件夹完整解压，别只解了一部分。")
    PGBIN, PGDATA, DATADIR = alt, os.path.join(APP, ".pg", "data"), os.path.join(APP, ".pg")

URL = f"http://{'127.0.0.1' if HOST in ('0.0.0.0', '::') else HOST}:{PORT}/iron/"
LAN_HINT = ""
if HOST in ("0.0.0.0", "::"):
    LAN_HINT = f"手机要用电脑局域网 IP 访问，如 http://192.168.1.8:{PORT}/iron/"


def say(step, *lines):
    print(f"\n== {step}", flush=True)
    for line in lines:
        print("   " + line, flush=True)


def die(msg):
    print(f"\n[!] {msg}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def run(exe, *args, env=None, capture=False, devnull=False):
    cmd = [os.path.join(PGBIN, exe) if not os.path.isabs(exe) else exe, *args]
    # devnull：pg_ctl start 会派生常驻的 postgres 进程，它继承了输出管道，
    # 这时用 capture 等 EOF 就再也回不来了，只能丢弃。
    io = subprocess.DEVNULL if devnull else (subprocess.PIPE if capture else None)
    return subprocess.run(cmd, env=env or os.environ, check=False, stdout=io, stderr=io, text=True)


# ---- 密钥：.env 不存在就随机生成三把，存在就原样用 ------------------------------------------------

def ensure_env():
    if not os.path.isfile(ENV_FILE):
        say("生成密钥", ENV_FILE)
        lines = [
            "# IronM 本机密钥，第一次启动时自动生成的。",
            "# 换电脑/删掉重来都行；别发到网上。",
            f"PG_PASSWORD={secrets.token_hex(16)}",
            f"JWT_KEY={secrets.token_hex(32)}",
            f"CONFIG_ENCRYPTION_KEY={secrets.token_hex(16)}",
        ]
        with open(ENV_FILE, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
    env = {}
    with open(ENV_FILE, encoding="utf-8") as f:
        for raw in f:
            raw = raw.strip()
            if raw and not raw.startswith("#") and "=" in raw:
                k, v = raw.split("=", 1)
                env[k.strip()] = v.strip()
    os.environ.update(env)
    for key in ("PG_PASSWORD", "JWT_KEY", "CONFIG_ENCRYPTION_KEY"):
        if not os.environ.get(key):
            die(f"{ENV_FILE} 里缺 {key}，删掉这个文件重新生成即可")
    return env["PG_PASSWORD"]


# ---- 数据库 --------------------------------------------------------------------------------------------------------

def db_env(password):
    e = os.environ.copy()
    e.update(PGHOST="127.0.0.1", PGPORT=str(PGPORT), PGUSER=DB_USER, PGPASSWORD=password)
    return e


def start_pg(password):
    e = db_env(password)
    if not os.path.isfile(os.path.join(PGDATA, "PG_VERSION")):
        say("第一次运行：初始化数据库（几十秒，只做一次）")
        os.makedirs(PGDATA, exist_ok=True)
        fd, pwfile = tempfile.mkstemp(prefix="ironm-pw-")
        try:
            with os.fdopen(fd, "w", encoding="ascii") as f:
                f.write(password)
            r = run("initdb.exe", "-D", PGDATA, "-U", DB_USER, f"--pwfile={pwfile}",
                    "-A", "scram-sha-256", "-E", "UTF8", "--locale=C", env=e)
        finally:
            os.unlink(pwfile)
        if r.returncode != 0:
            die("数据库初始化失败，把上面的提示发我看看")
        with open(os.path.join(PGDATA, "postgresql.conf"), "a", encoding="utf-8") as f:
            f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {PGPORT}\n")

    r = run("pg_ctl.exe", "-D", PGDATA, "status", env=e, capture=True)
    if r.returncode != 0:
        say("启动数据库", f"端口 127.0.0.1:{PGPORT}")
        run("pg_ctl.exe", "-D", PGDATA, "-l", os.path.join(DATADIR, "postgres.log"),
            "-o", f"-p {PGPORT}", "-w", "start", env=e, devnull=True)
        atexit.register(lambda: run("pg_ctl.exe", "-D", PGDATA, "-m", "fast", "-w", "stop",
                                    env=e, devnull=True))
        for _ in range(60):
            if run("psql.exe", "-d", "postgres", "-qtA", "-c", "SELECT 1", env=e, capture=True).returncode == 0:
                break
            time.sleep(1)
        else:
            die("数据库起不来，看看 data\\postgres.log 最后几行")
    else:
        say("数据库已经在跑，直接用它")

    q = run("psql.exe", "-d", "postgres", "-qtA", "-c",
            f"SELECT 1 FROM pg_database WHERE datname='{DB_NAME}'", env=e, capture=True)
    if "1" not in (q.stdout or ""):
        say("建库", DB_NAME)
        r = run("psql.exe", "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-qtA", "-c",
                f"CREATE DATABASE {DB_NAME} OWNER {DB_USER}", env=e, capture=True)
        if r.returncode != 0:
            die("建库失败：" + (r.stderr or r.stdout or ""))
    r = run("psql.exe", "-d", DB_NAME, "-v", "ON_ERROR_STOP=1", "-qtA", "-c",
            "CREATE EXTENSION IF NOT EXISTS vector;"
            "CREATE EXTENSION IF NOT EXISTS pg_trgm;"
            "CREATE EXTENSION IF NOT EXISTS pgcrypto;", env=e, capture=True)
    if r.returncode != 0:
        die("装扩展失败（pgvector 没带上？）：" + (r.stderr or r.stdout or ""))


# ---- 服务 -----------------------------------------------------------------------------------------------------------

def announce():
    def wait_and_shout():
        for _ in range(300):
            try:
                with urllib.request.urlopen(URL, timeout=2) as resp:
                    if resp.status == 200:
                        break
            except (urllib.error.URLError, OSError):
                time.sleep(1)
        else:
            print("\n[!] 等了 5 分钟还没起来，把上面的日志发我看看", flush=True)
            return
        bar = "=" * 66
        print(f"\n{bar}\n  IronM 好了：{URL}", flush=True)
        if LAN_HINT:
            print(f"  {LAN_HINT}", flush=True)
        print("  浏览器没自动打开的话，自己输上面这个地址。", flush=True)
        print("  第一次点「注册」标签，填个邮箱 + 密码（至少 8 位）就能进，不用邮箱验证码。", flush=True)
        print("  要问 IronM 训练建议，还得去「我 → 模型和 API」填你自己的大模型 key。", flush=True)
        print(f"  停止：在这个黑窗口按 Ctrl+C，或者直接关窗口。\n{bar}\n", flush=True)
        if os.environ.get("IRONM_NO_BROWSER") != "1":
            try:
                webbrowser.open(URL)
            except Exception:
                pass
    threading.Thread(target=wait_and_shout, daemon=True).start()


def main():
    try:
        # Windows 控制台和重定向都按 UTF-8 写，否则重定向到文件时中文会按代码页变成乱码
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print(f"IronM 便携版 · 目录 {BUNDLE}", flush=True)
    password = ensure_env()
    os.environ["PATH"] = PGBIN + os.pathsep + os.environ.get("PATH", "")
    start_pg(password)

    os.environ["PG_URL"] = f"postgres://{DB_USER}:{password}@127.0.0.1:{PGPORT}/{DB_NAME}"
    os.environ.setdefault("IRONM_EXTRA_CONFIG", "config/local.yaml")
    os.environ.setdefault("IRONM_LOCAL_MODELS", "1")   # 允许填本机/内网的模型地址
    os.environ["PYTHONUTF8"] = "1"

    say("启动 IronM", URL)
    os.chdir(os.path.join(APP, "vendor", "mirobody"))  # mirobody 自带的页面按这个目录找
    sys.argv = ["ironm_agent.server", "--host", HOST, "--port", str(PORT)]
    announce()
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # psycopg 异步不吃 Proactor
    from ironm_agent.server import main as serve
    try:
        serve()
    except KeyboardInterrupt:
        print("\n收到 Ctrl+C，正在停……", flush=True)


if __name__ == "__main__":
    main()
