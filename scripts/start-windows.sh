#!/usr/bin/env bash
# Windows 版的 scripts/start.sh：上游只支持 Mac/Linux 裸跑、Windows 走 Docker（deploy/self-host.md），
# 这台机器没有 Docker，所以按同样的做法在本机装一遍：数据库在 .pg/、Python 在 .venv/、数据在 data/，
# 不装系统服务、不用管理员权限。首次运行前要先备好这两样（脚本会提示）：
#
#   uv sync --frozen
#   .pg/bin/micromamba.exe create -y -p <本目录>/.pg/env -c conda-forge postgresql=16 pgvector=0.8.6
#
# conda-forge 的 win-64 pgvector 只出到 libpq 16，没有 18 的构建（Linux/Mac 上 start.sh 用的 18），
# 代码里没有对 PostgreSQL 版本的检查，用 16 跑通了。
#
# 用法：scripts/start-windows.sh [--no-images]     换端口：IRONM_PORT=18200 IRONM_PG_PORT=55500 ...
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PORT="${IRONM_PORT:-18090}"
PGPORT="${IRONM_PG_PORT:-55432}"
BIN="$ROOT/.pg/env/Library/bin"          # conda 在 Windows 上把可执行文件放在 Library/bin
DATA="$ROOT/.pg/data"
PY="$ROOT/.venv/Scripts/python.exe"
IMAGES=1
for a in "$@"; do
  case "$a" in
    --no-images) IMAGES=0 ;;
    -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "不认识的参数：$a" >&2; exit 2 ;;
  esac
done

say() { printf '\n== %s\n' "$*"; }
[ -x "$BIN/pg_ctl.exe" ] || { echo "缺数据库，先跑文件头注释里的 micromamba create" >&2; exit 1; }
[ -x "$PY" ] || { echo "缺 Python 环境，先跑 uv sync --frozen" >&2; exit 1; }

# ---- .env：数据库密码和两把密钥，第一次随机生成，已有的不动 ----
if [ ! -f .env ]; then
  say "生成 .env"
  {
    echo "# scripts/start-windows.sh 第一次运行时生成的，别发给别人。"
    echo "PG_PASSWORD=$("$PY" -c 'import secrets; print(secrets.token_hex(16))')"
    echo "JWT_KEY=$("$PY" -c 'import secrets; print(secrets.token_hex(32))')"
    echo "CONFIG_ENCRYPTION_KEY=$("$PY" -c 'import secrets; print(secrets.token_hex(16))')"
  } > .env
fi
set -a; . ./.env; set +a
[ -n "${PG_PASSWORD:-}" ] || { echo ".env 里没有 PG_PASSWORD" >&2; exit 1; }

# ---- 数据库 ----
export PGDATABASE=mirobody PGUSER=ironm PGPASSWORD="$PG_PASSWORD" PGHOST=127.0.0.1 PGPORT="$PGPORT"
if [ ! -d "$DATA" ]; then
  say "初始化数据库（端口 ${PGPORT}，只听 127.0.0.1）"
  pw="$(cygpath -w "$ROOT/.pg/pw.txt")"
  printf %s "$PG_PASSWORD" > "$ROOT/.pg/pw.txt"
  "$BIN/initdb.exe" -D "$(cygpath -w "$DATA")" -U ironm --pwfile="$pw" -A scram-sha-256 -E UTF8 --locale=C >/dev/null
  rm -f "$ROOT/.pg/pw.txt"
  printf "listen_addresses = '127.0.0.1'\nport = %s\n" "$PGPORT" >> "$DATA/postgresql.conf"
fi
if ! "$BIN/pg_ctl.exe" -D "$(cygpath -w "$DATA")" status >/dev/null 2>&1; then
  say "启动数据库"
  "$BIN/pg_ctl.exe" -D "$(cygpath -w "$DATA")" -l "$ROOT/.pg/postgres.log" -o "-p $PGPORT" -w start >/dev/null
  STARTED_PG=1
fi
stop_pg() { [ "${STARTED_PG:-0}" = 1 ] && "$BIN/pg_ctl.exe" -D "$(cygpath -w "$DATA")" -w stop >/dev/null || true; }
trap stop_pg EXIT

if ! "$BIN/psql.exe" -d postgres -qtA -c "SELECT 1 FROM pg_database WHERE datname='mirobody'" | grep -q 1; then
  "$BIN/psql.exe" -d postgres -v ON_ERROR_STOP=1 -qtA -c "CREATE DATABASE mirobody OWNER ironm" >/dev/null
fi
"$BIN/psql.exe" -d mirobody -v ON_ERROR_STOP=1 -qtA \
  -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm; CREATE EXTENSION IF NOT EXISTS pgcrypto;" >/dev/null
say "数据库就绪：$( "$BIN/psql.exe" -d mirobody -qtA -c "SELECT extname || ' ' || extversion FROM pg_extension WHERE extname IN ('vector','pg_trgm','pgcrypto') ORDER BY extname" | tr '\n' ' ' )"

# ---- 配图（第一次几分钟；--no-images 跳过，以后跑 scripts/fetch_images.py 补）----
mkdir -p data
if [ "$IMAGES" = 1 ] && [ ! -f data/.images-done ]; then
  say "下载配图"
  "$PY" scripts/fetch_images.py
  "$PY" scripts/make_exercise_gifs.py >/dev/null 2>&1 || echo "动作动图没合成，不影响使用"
  touch data/.images-done
fi

# ---- 启动 ----
export PG_URL="postgres://ironm:${PG_PASSWORD}@127.0.0.1:${PGPORT}/mirobody"
export IRONM_EXTRA_CONFIG="${IRONM_EXTRA_CONFIG:-config/local.yaml}"
export IRONM_LOCAL_MODELS="${IRONM_LOCAL_MODELS:-1}"
export PYTHONUTF8=1                      # 日志里有中文，别按控制台代码页写成乱码
URL="http://127.0.0.1:${PORT}/iron/"
say "启动 IronM（日志在下面，网址好了会再提示一次）"
cd vendor/mirobody            # mirobody 自带的网页按这个目录找
"$PY" "$ROOT/scripts/run-windows.py" --host 127.0.0.1 --port "$PORT" &
SERVER=$!
stop_all() { kill "$SERVER" 2>/dev/null || true; wait "$SERVER" 2>/dev/null || true; stop_pg; }
trap stop_all EXIT
for _ in $(seq 1 180); do
  kill -0 "$SERVER" 2>/dev/null || { echo "服务没起来，看上面的日志" >&2; exit 1; }
  curl -fsS -o /dev/null "$URL" 2>/dev/null && break
  sleep 1
done
cat <<EOF

========================================================================
IronM 起好了：${URL}
  注册用 me@example.com / 验证码 111111（config/local.yaml 里本机固定的，不用配邮箱）
  再到「我 → 模型和 API」填你自己的大模型密钥，才能问 IronM
  停：在这个窗口按 Ctrl+C（服务和数据库一起停）
========================================================================
EOF
wait "$SERVER"
