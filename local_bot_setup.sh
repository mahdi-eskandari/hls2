#!/usr/bin/env bash
set -euo pipefail

BOT_DIR="$HOME/bot"
API_HOME="$HOME/tgbotapi"

echo "=== 1/6 Verify binary loader, musl libs and bot venv ==="
[ -f "$BOT_DIR/bot.py" ] || { echo "ERROR: $BOT_DIR/bot.py not found"; exit 1; }
BIN="$API_HOME/bin/telegram-bot-api"
LOADER="$API_HOME/lib/ld-musl-x86_64.so.1"
[ -f "$BIN" ] || BIN=$(find "$API_HOME" -maxdepth 5 -type f -name 'telegram-bot-api' | head -n 1)
[ -f "$LOADER" ] || LOADER=$(find "$API_HOME" -maxdepth 5 -type f -name 'ld-musl-x86_64.so.1' | head -n 1)
if [ -z "${BIN:-}" ] || [ ! -f "$BIN" ] || [ -z "${LOADER:-}" ] || [ ! -f "$LOADER" ]; then
  echo "ERROR: binary or musl loader missing in $API_HOME"
  ls -laR "$API_HOME" | head -n 40
  exit 1
fi
chmod +x "$BIN" "$LOADER"
echo "Binary: $BIN"
echo "Loader: $LOADER"

VENV_PY="$BOT_DIR/.venv/bin/python"
if [ ! -x "$VENV_PY" ] || ! "$VENV_PY" -c "import ssl, telegram, pymongo" 2>/dev/null; then
  echo "ERROR: $VENV_PY failed import check (ssl/telegram/pymongo)."
  "$VENV_PY" -c "import ssl, telegram, pymongo" 2>&1 || true
  exit 1
fi
echo "Bot venv Python OK (telegram + pymongo + ssl present)"

echo "=== 2/6 Credentials (Enter keeps saved values) ==="
read -s -p "Bot Token (Enter = keep run.sh token): " IN_TOK; echo
read -p "API ID [Enter = use config.env]: " IN_AID
read -s -p "API HASH (invisible, Enter = use config.env): " IN_AH; echo

export BOT_DIR API_HOME IN_TOK IN_AID IN_AH BIN LOADER
python3 - <<'PY'
import os, re, shlex
from pathlib import Path

bot_dir = Path(os.environ["BOT_DIR"])
api_home = Path(os.environ["API_HOME"])
bin_path = os.environ["BIN"]
loader = os.environ["LOADER"]

def read_kv(path):
    d = {}
    p = Path(path)
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
            if m:
                k, v = m.group(1), m.group(2).strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                d[k] = v
    return d

old_api = read_kv(api_home / "config.env")
prev_api = read_kv(api_home / "local_api.env")
api_id = os.environ["IN_AID"] or prev_api.get("API_ID") or old_api.get("API_ID", "")
api_hash = os.environ["IN_AH"] or prev_api.get("API_HASH") or old_api.get("API_HASH", "")
if not api_id or not api_hash:
    raise SystemExit("ERROR: API_ID and API_HASH are required.")

api_env = api_home / "local_api.env"
api_env.write_text(f"API_ID={shlex.quote(api_id)}\nAPI_HASH={shlex.quote(api_hash)}\n", encoding="utf-8")
api_env.chmod(0o600)
(api_home / "config.env").write_text(f'API_ID="{api_id}"\nAPI_HASH="{api_hash}"\n', encoding="utf-8")
(api_home / "config.env").chmod(0o600)

run_lines = (bot_dir / "run.sh").read_text(encoding="utf-8").splitlines()
kept = []
for line in run_lines:
    s = line.strip()
    if s.endswith("bot.py") or ("bot.py" in s and s.startswith(("python", "python3"))):
        continue
    kept.append(line)

if os.environ["IN_TOK"]:
    if "\n" in os.environ["IN_TOK"] or '"' in os.environ["IN_TOK"]:
        raise SystemExit("ERROR: invalid token characters")
    kept.append(f'export BOT_TOKEN="{os.environ["IN_TOK"]}"')
    token_val = os.environ["IN_TOK"]
else:
    token_val = read_kv(bot_dir / "run.sh").get("BOT_TOKEN", "")
    prev_runner = bot_dir / "run_local_bot.sh"
    if not token_val and prev_runner.exists():
        m = re.search(r'export BOT_TOKEN="([^"]+)"', prev_runner.read_text(encoding="utf-8"))
        if m:
            token_val = m.group(1)
            kept.append(f'export BOT_TOKEN="{token_val}"')

if not token_val:
    raise SystemExit("ERROR: BOT_TOKEN not found in run.sh and prompt was empty. Re-run and paste token.")

kept.append('export BOT_API_BASE_URL="http://127.0.0.1:8081"')
kept.append('export MAX_UPLOAD_MB="1950"')
kept.append('export TARGET_SIZE_MB="1850"')
kept.append(f'exec {shlex.quote(str(bot_dir / ".venv/bin/python"))} -u bot.py')

runner = bot_dir / "run_local_bot.sh"
runner.write_text("\n".join(kept) + "\n", encoding="utf-8")
runner.chmod(0o700)

lb = bot_dir / "local-bot.env"
lb.write_text(f'BOT_TOKEN="{token_val}"\n', encoding="utf-8")
lb.chmod(0o600)

api_runner = api_home / "run_local_api.sh"
api_runner.write_text(
    "#!/usr/bin/env bash\n"
    f'cd "{api_home}"\n'
    'set -a; source "$HOME/tgbotapi/local_api.env"; set +a\n'
    f'exec "{loader}" --library-path "{api_home}/usr/lib:{api_home}/lib" '
    f'"{bin_path}" --local --api-id="$API_ID" --api-hash="$API_HASH" '
    '--dir="$PWD/data" --temp-dir="$PWD/tmp" --http-port=8081 --http-ip-address=127.0.0.1 '
    '--log="$PWD/server.log" --verbosity=2\n',
    encoding="utf-8",
)
(api_home / "run_local_api.sh").chmod(0o700)
(api_home / "data").mkdir(exist_ok=True)
(api_home / "tmp").mkdir(exist_ok=True)
print("Launchers written OK")
PY

echo "=== 3/6 Patch bot.py (idempotent, with backup) ==="
python3 - <<'PY'
import os, re, shutil
from pathlib import Path

bot_dir = Path(os.environ["BOT_DIR"])
p = bot_dir / "bot.py"
src = p.read_text(encoding="utf-8")
bak = bot_dir / "bot.py.bak_before_localapi"
if not bak.exists():
    shutil.copy2(p, bak)

for name, repl in [
    ("MAX_UPLOAD", "MAX_UPLOAD = int(os.environ.get('MAX_UPLOAD_MB', '1950')) * 1000 * 1000"),
    ("TARGET_SIZE", "TARGET_SIZE = int(os.environ.get('TARGET_SIZE_MB', '1850')) * 1000 * 1000"),
]:
    src, n = re.subn(rf"^{name}\s*=.*$", repl, src, count=1, flags=re.M)
    if n != 1:
        raise SystemExit(f"{name} line not found in bot.py")

old_builder = '''    builder = (
        Application.builder().token(BOT_TOKEN).post_init(post_init)
        .connect_timeout(30).read_timeout(30)
        .get_updates_connect_timeout(30).get_updates_read_timeout(30)
    )
    proxy = os.environ.get("TG_PROXY", "")
    if proxy:'''
new_builder = '''    api_base = os.environ.get("BOT_API_BASE_URL", "https://api.telegram.org").rstrip("/")
    builder = (
        Application.builder().token(BOT_TOKEN).post_init(post_init)
        .base_url(f"{api_base}/bot")
        .base_file_url(f"{api_base}/file/bot")
        .connect_timeout(30).read_timeout(30).write_timeout(900)
        .get_updates_connect_timeout(30).get_updates_read_timeout(30)
    )
    if api_base != "https://api.telegram.org" and hasattr(builder, "local_mode"):
        builder = builder.local_mode(True)
    proxy = os.environ.get("TG_PROXY", "") if api_base == "https://api.telegram.org" else ""
    if proxy:'''
if "BOT_API_BASE_URL" not in src:
    if old_builder not in src:
        raise SystemExit("builder block pattern not found")
    src = src.replace(old_builder, new_builder, 1)

compile(src, str(p), "exec")
p.write_text(src, encoding="utf-8")
print("bot.py patched + syntax check OK")
PY

echo "=== 4/6 Restart local Telegram Bot API server ==="
bash "$API_HOME/stop.sh" >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "ld-musl-x86_64.so.1" || true
pkill -u "$(id -u)" -f "[t]elegram-bot-api" || true
sleep 2
rm -f "$API_HOME/server.log" "$API_HOME/nohup.log"
nohup bash "$API_HOME/run_local_api.sh" > "$API_HOME/nohup.log" 2>&1 < /dev/null &
API_PID=$!
echo "$API_PID" > "$API_HOME/server.pid"
sleep 4
if ! kill -0 "$API_PID" 2>/dev/null; then
  echo "ERROR: local Bot API process exited immediately."
  echo "--- server.log ---"; tail -n 60 "$API_HOME/server.log" 2>/dev/null || true
  echo "--- nohup.log ---"; tail -n 40 "$API_HOME/nohup.log" 2>/dev/null || true
  exit 1
fi
echo "Local Bot API process alive (PID $API_PID)"

echo "=== 5/6 Stop old bot, logOut from cloud, verify local getMe ==="
pkill -u "$(id -u)" -f "[b]ot.py" || true
TOKEN_VAL=$(cut -d'"' -f2 "$BOT_DIR/local-bot.env")
LOGOUT_RES=$(curl -s -m 30 "https://api.telegram.org/bot${TOKEN_VAL}/logOut" || true)
echo "Cloud logOut: $LOGOUT_RES"

OK=0
R=""
for i in $(seq 1 30); do
  R=$(curl -s -m 5 "http://127.0.0.1:8081/bot${TOKEN_VAL}/getMe" || true)
  if echo "$R" | grep -q '"ok":true'; then
    echo "Local getMe: $R"
    OK=1
    break
  fi
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo "Bot API process died while testing."
    break
  fi
  sleep 2
done

if [ "$OK" != "1" ]; then
  echo "ERROR: local getMe failed. Last response: $R"
  echo "----- last 60 lines of tgbotapi/server.log -----"
  tail -n 60 "$API_HOME/server.log" 2>/dev/null || true
  echo "----- nohup.log -----"
  tail -n 30 "$API_HOME/nohup.log" 2>/dev/null || true
  exit 1
fi

echo "=== 6/6 Start bot on local API (survives SSH disconnect) ==="
cd "$BOT_DIR"
[ -f bot.log ] && cp bot.log bot.log.prev || true
: > "$BOT_DIR/bot.log"
nohup bash "$BOT_DIR/run_local_bot.sh" >> "$BOT_DIR/bot.log" 2>&1 < /dev/null &
BOT_PID=$!
echo "$BOT_PID" > "$BOT_DIR/bot.pid"
sleep 12
tail -n 40 "$BOT_DIR/bot.log"
echo ""
echo "DONE. Now send /start to @ReelTubeSaveBot in Telegram."
echo "Logs:    tail -f ~/bot/bot.log"
