#!/usr/bin/env bash
set -euo pipefail

BOT_DIR="$HOME/bot"
API_HOME="$HOME/tgbotapi"
API_DATA="$HOME/tg-api-data"
API_TMP="$HOME/tg-api-tmp"

echo "=== 1/6 Check existing files and binary (no root needed) ==="
[ -f "$BOT_DIR/bot.py" ] || { echo "ERROR: $BOT_DIR/bot.py not found"; exit 1; }
BIN=$(find "$API_HOME" -maxdepth 6 -type f -name 'telegram-bot-api' 2>/dev/null | head -n 1 || true)
if [ -z "$BIN" ]; then
  BIN=$(find "$HOME" -maxdepth 6 -type f -name 'telegram-bot-api' 2>/dev/null | head -n 1 || true)
fi
if [ -z "$BIN" ] || [ ! -f "$BIN" ]; then
  echo "ERROR: telegram-bot-api binary not found. Listing ~/tgbotapi:"
  ls -laR "$API_HOME" 2>/dev/null | head -n 50 || echo "~/tgbotapi missing"
  exit 1
fi
chmod +x "$BIN" 2>/dev/null || true
echo "Binary: $BIN"

LDP=$(find "$API_HOME" -type f -name '*.so*' -exec dirname {} \; 2>/dev/null | sort -u | paste -sd: -)
export LD_LIBRARY_PATH="${LDP}${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
MISSING=$(ldd "$BIN" 2>/dev/null | grep "not found" || true)
if [ -n "$MISSING" ]; then
  echo "ERROR: Missing shared libraries for binary:"
  echo "$MISSING"
  exit 1
fi
echo "Shared libraries OK"

mkdir -p "$API_DATA" "$API_TMP"

echo "=== 2/6 Credentials (Enter keeps saved values) ==="
read -s -p "Bot Token (invisible): " IN_TOK; echo
read -p "API ID [Enter = use config.env]: " IN_AID
read -s -p "API HASH (invisible, Enter = use config.env): " IN_AH; echo

export BOT_DIR IN_TOK IN_AID IN_AH API_HOME
python3 - <<'PY'
import os, re, shlex
from pathlib import Path

bot_dir = Path(os.environ["BOT_DIR"])
api_home = Path(os.environ["API_HOME"])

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

old_run = read_kv(bot_dir / "run.sh")
old_api = read_kv(api_home / "config.env")
prev = read_kv(bot_dir / "local-bot.env")

token = os.environ["IN_TOK"] or prev.get("BOT_TOKEN") or old_run.get("BOT_TOKEN", "")
api_id = os.environ["IN_AID"] or prev.get("API_ID") or old_api.get("API_ID", "")
api_hash = os.environ["IN_AH"] or prev.get("API_HASH") or old_api.get("API_HASH", "")
admin_ids = old_run.get("ADMIN_IDS") or prev.get("ADMIN_IDS", "")

if not token or not api_id or not api_hash:
    raise SystemExit("ERROR: BOT_TOKEN, API_ID and API_HASH are all required.")
if not admin_ids:
    admin_ids = input("Enter ADMIN_IDS (your numeric Telegram ID): ").strip()
if not admin_ids:
    raise SystemExit("ERROR: ADMIN_IDS is required.")

skip = {"PATH", "LD_LIBRARY_PATH", "PYTHONPATH", "VIRTUAL_ENV", "BOT_API_BASE_URL",
        "BOT_TOKEN", "ADMIN_IDS", "MAX_UPLOAD_MB", "TARGET_SIZE_MB", "MONGO_URI", "MONGO_DB"}
env = {}
for k, v in {**old_run, **prev}.items():
    if k not in skip and "$" not in v and "`" not in v and "\n" not in v:
        env[k] = v

env["BOT_TOKEN"] = token
env["ADMIN_IDS"] = admin_ids
env["MONGO_URI"] = old_run.get("MONGO_URI") or prev.get("MONGO_URI") or "mongodb://127.0.0.1:27017"
env["MONGO_DB"] = old_run.get("MONGO_DB") or prev.get("MONGO_DB") or "dlbot"
env["BOT_API_BASE_URL"] = "http://127.0.0.1:8081"
env["MAX_UPLOAD_MB"] = "1950"
env["TARGET_SIZE_MB"] = "1850"

env_file = bot_dir / "local-bot.env"
env_file.write_text("".join(f"{k}={shlex.quote(v)}\n" for k, v in env.items()), encoding="utf-8")
env_file.chmod(0o600)
print("Saved env to", env_file)

(api_home / "config.env").write_text(
    f"API_ID={shlex.quote(api_id)}\nAPI_HASH={shlex.quote(api_hash)}\n",
    encoding="utf-8",
)
(api_home / "config.env").chmod(0o600)
PY

echo "=== 3/6 Patch bot.py and find working Python ==="
export API_BIN="$BIN" API_LDP="$LDP"
python3 - <<'PY'
import os, re, shlex, shutil, subprocess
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

cands = []
run_txt = (bot_dir / "run.sh").read_text(encoding="utf-8", errors="ignore") if (bot_dir / "run.sh").exists() else ""
for m in re.finditer(r"(?:source|\.)\s+([^\s]+/activate)", run_txt):
    cands.append(str(Path(m.group(1).replace("$HOME", str(Path.home()))).parent / "python"))
for c in [bot_dir / "venv/bin/python", bot_dir / ".venv/bin/python", Path.home() / "venv/bin/python", Path(shutil.which("python3") or "/usr/bin/python3")]:
    cands.append(str(c))

py_bin = None
seen = set()
for c in cands:
    c = str(Path(c).resolve()) if Path(c).exists() else c
    if c in seen or not Path(c).exists():
        continue
    seen.add(c)
    r = subprocess.run([c, "-c", "import pymongo, telegram"], capture_output=True)
    if r.returncode == 0:
        py_bin = c
        break

if not py_bin:
    py_bin = shutil.which("python3")
    print("pymongo/telegram missing in detected Python; installing for user (--user --break-system-packages)...")
    subprocess.run([py_bin, "-m", "pip", "install", "--user", "--break-system-packages", "-r", str(bot_dir / "requirements.txt"), "pymongo"], check=True)
print("Python interpreter:", py_bin)

(bot_dir / "run_local_bot.sh").write_text(
    "#!/usr/bin/env bash\n"
    "cd \"$HOME/bot\"\n"
    "set -a; source \"$HOME/bot/local-bot.env\"; set +a\n"
    f"exec {shlex.quote(py_bin)} -u bot.py\n",
    encoding="utf-8",
)
(bot_dir / "run_local_bot.sh").chmod(0o700)

bin_path = os.environ["API_BIN"]
ldp = os.environ["API_LDP"]
(bot_dir.parent / "tgbotapi" / "run_local_api.sh").write_text(
    "#!/usr/bin/env bash\n"
    f"export LD_LIBRARY_PATH={shlex.quote(ldp)}${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}\n"
    "set -a; source \"$HOME/tgbotapi/config.env\"; set +a\n"
    f"exec {shlex.quote(bin_path)} --local --api-id=\"$API_ID\" --api-hash=\"$API_HASH\" "
    "--http-port=8081 --http-ip-address=127.0.0.1 "
    "\"--dir=$HOME/tg-api-data\" \"--temp-dir=$HOME/tg-api-tmp\" "
    "\"--log=$HOME/tgbotapi/server.log\" --verbosity=2\n",
    encoding="utf-8",
)
(bot_dir.parent / "tgbotapi" / "run_local_api.sh").chmod(0o700)
PY

echo "=== 4/6 Restart local Telegram Bot API server ==="
if [ -f "$API_HOME/stop.sh" ]; then bash "$API_HOME/stop.sh" >/dev/null 2>&1 || true; fi
pkill -u "$(id -u)" -f "[t]elegram-bot-api" || true
sleep 2
rm -f "$API_HOME/server.log"
nohup setsid bash "$API_HOME/run_local_api.sh" >/dev/null 2>&1 < /dev/null &
API_PID=$!
echo "$API_PID" > "$API_HOME/server.pid"
sleep 3
if ! kill -0 "$API_PID" 2>/dev/null; then
  echo "ERROR: local Bot API process exited immediately. Log:"
  tail -n 60 "$API_HOME/server.log" 2>/dev/null || true
  exit 1
fi

echo "=== 5/6 Stop old bot, logOut from cloud, verify local getMe ==="
pkill -u "$(id -u)" -f "[b]ot.py" || true
TOKEN_VAL=$(python3 -c "import shlex,os; lines=open(os.path.expanduser('~/bot/local-bot.env')).read().splitlines(); print([shlex.split(l)[0].split('=',1)[1] for l in lines if l.startswith('BOT_TOKEN=')][0])")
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
  exit 1
fi

echo "=== 6/6 Start bot on local API (survives SSH disconnect) ==="
cd "$BOT_DIR"
: > "$BOT_DIR/bot.log"
nohup setsid bash "$BOT_DIR/run_local_bot.sh" >> "$BOT_DIR/bot.log" 2>&1 < /dev/null &
BOT_PID=$!
echo "$BOT_PID" > "$BOT_DIR/bot.pid"
sleep 12
tail -n 40 "$BOT_DIR/bot.log"
echo ""
echo "DONE. Now send /start to @ReelTubeSaveBot in Telegram."
echo "Logs:    tail -f ~/bot/bot.log"
