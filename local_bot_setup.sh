#!/usr/bin/env bash
set -euo pipefail
unset LD_LIBRARY_PATH

BOT_DIR="$HOME/bot"
CLEAN="$HOME/tgbotapi-clean"

echo "=== 1/7 Check bot .venv and old local bot ==="
[ -x "$BOT_DIR/.venv/bin/python" ] || { echo "ERROR: $BOT_DIR/.venv/bin/python not found"; exit 1; }
"$BOT_DIR/.venv/bin/python" -c "import ssl, telegram, pymongo" || { echo "ERROR: bot .venv missing packages"; exit 1; }
[ -f "$BOT_DIR/bot.py" ] || { echo "ERROR: bot.py missing"; exit 1; }
echo "Bot .venv OK"

echo "=== 2/7 Download consistent official Bot API binary + musl libs (no root) ==="
mkdir -p "$CLEAN"
export CLEAN
python3 - <<'PY'
import os, json, tarfile, io, urllib.request
from pathlib import Path

out = Path(os.environ["CLEAN"])
repo = "aiogram/telegram-bot-api"
ua = {"User-Agent": "curl/8.0"}

def req(url, accept=None):
    h = dict(ua)
    if accept:
        h["Accept"] = accept
    return urllib.request.Request(url, headers=h)

tok = json.load(urllib.request.urlopen(req(
    f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
), timeout=30))["token"]

def get(url, accept=None):
    r = req(url, accept)
    r.add_header("Authorization", "Bearer " + tok)
    return urllib.request.urlopen(r, timeout=120).read()

m = json.loads(get(
    f"https://registry-1.docker.io/v2/{repo}/manifests/latest",
    "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.index.v1+json",
))
if "manifests" in m:
    dig = [x["digest"] for x in m["manifests"]
           if x["platform"].get("architecture") == "amd64" and x["platform"].get("os") == "linux"][0]
    m = json.loads(get(
        f"https://registry-1.docker.io/v2/{repo}/manifests/{dig}",
        "application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json",
    ))

def wanted(n):
    base = n.rsplit("/", 1)[-1]
    return (
        n in ("lib/ld-musl-x86_64.so.1", "lib/libc.musl-x86_64.so.1",
              "usr/local/bin/telegram-bot-api")
        or (n.startswith("usr/lib/") and (
            base.startswith("libstdc++.so") or base.startswith("libgcc_s.so")
            or base.startswith("libz.so") or base.startswith("libssl.so")
            or base.startswith("libcrypto.so")
        ))
    )

count = 0
for l in m["layers"]:
    raw = get(f"https://registry-1.docker.io/v2/{repo}/blobs/{l['digest']}")
    t = tarfile.open(fileobj=io.BytesIO(raw), mode="r:*")
    for mem in t.getmembers():
        n = mem.name[2:] if mem.name.startswith("./") else mem.name
        if not wanted(n) or n.endswith("/"):
            continue
        p = out / n
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() or p.is_symlink():
            p.unlink()
        if mem.issym():
            p.symlink_to(mem.linkname)
        elif mem.isfile():
            p.write_bytes(t.extractfile(mem).read())
            p.chmod(0o755)
            count += 1

# copy binary and loader to top-level for short clean paths
import shutil
shutil.copyfile(out / "usr/local/bin/telegram-bot-api", out / "telegram-bot-api")
(out / "telegram-bot-api").chmod(0o755)
shutil.copyfile(out / "lib/ld-musl-x86_64.so.1", out / "ld-musl-x86_64.so.1")
(out / "ld-musl-x86_64.so.1").chmod(0o755)
print("Extracted files:", count)
PY

MUSL="$CLEAN/ld-musl-x86_64.so.1"
LIBP="$CLEAN/lib:$CLEAN/usr/lib"
"$MUSL" --library-path "$LIBP" "$CLEAN/telegram-bot-api" --version
echo "Binary smoke test passed"

echo "=== 3/7 Credentials (Enter keeps saved values) ==="
read -s -p "Bot Token (Enter = keep run.sh token): " IN_TOK; echo
read -p "API ID [Enter = use saved]: " IN_AID
read -s -p "API HASH (invisible, Enter = use saved): " IN_AH; echo

export BOT_DIR CLEAN IN_TOK IN_AID IN_AH
python3 - <<'PY'
import os, re
from pathlib import Path

bot_dir = Path(os.environ["BOT_DIR"])
clean = Path(os.environ["CLEAN"])

def read_kv(path):
    d = {}
    p = Path(path)
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                d[k] = v
    return d

old_api = read_kv(Path.home() / "tgbotapi/config.env")
prev_api = read_kv(clean / "api.env")
api_id = os.environ["IN_AID"] or prev_api.get("API_ID") or old_api.get("API_ID", "")
api_hash = os.environ["IN_AH"] or prev_api.get("API_HASH") or old_api.get("API_HASH", "")
if not api_id or not api_hash:
    raise SystemExit("ERROR: API_ID and API_HASH required")

(clean / "api.env").write_text(
    f'API_ID="{api_id}"\nAPI_HASH="{api_hash}"\n', encoding="utf-8"
)
(clean / "api.env").chmod(0o600)

run_lines = (bot_dir / "run.sh").read_text(encoding="utf-8").splitlines()
kept = []
for line in run_lines:
    s = line.strip()
    if s.endswith("bot.py") or ("bot.py" in s and s.startswith(("python", "python3"))):
        continue
    kept.append(line)

token_val = os.environ["IN_TOK"]
if token_val:
    kept.append(f'export BOT_TOKEN="{token_val}"')
else:
    m = re.search(r'^\s*export BOT_TOKEN="?([^"\n]+)"?', (bot_dir / "run.sh").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("ERROR: BOT_TOKEN missing in run.sh; re-run and paste token")
    token_val = m.group(1)

kept.append('export BOT_API_BASE_URL="http://127.0.0.1:8081"')
kept.append('export MAX_UPLOAD_MB="1950"')
kept.append('export TARGET_SIZE_MB="1850"')
kept.append(f'exec "{bot_dir}/.venv/bin/python" -u bot.py')

(bot_dir / "run_local_bot.sh").write_text("\n".join(kept) + "\n", encoding="utf-8")
(bot_dir / "run_local_bot.sh").chmod(0o700)
(clean / "bot_token.env").write_text(f'BOT_TOKEN="{token_val}"\n', encoding="utf-8")
(clean / "bot_token.env").chmod(0o600)

(clean / "run_api.sh").write_text(
    "#!/usr/bin/env bash\n"
    f'cd "{clean}"\n'
    'set -a; source "$HOME/tgbotapi-clean/api.env"; set +a\n'
    f'exec "{clean}/ld-musl-x86_64.so.1" --library-path "{clean}/lib:{clean}/usr/lib" '
    f'"{clean}/telegram-bot-api" --local --api-id="$API_ID" --api-hash="$API_HASH" '
    f'--dir="{clean}/data" --temp-dir="{clean}/tmp" --http-port=8081 --http-ip-address=127.0.0.1 '
    '--verbosity=1\n',
    encoding="utf-8",
)
(clean / "run_api.sh").chmod(0o700)
(clean / "data").mkdir(exist_ok=True)
(clean / "tmp").mkdir(exist_ok=True)
print("Launchers ready")
PY

echo "=== 4/7 Patch bot.py (with backup) ==="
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
        raise SystemExit(f"{name} line not found")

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
        raise SystemExit("builder block not found")
    src = src.replace(old_builder, new_builder, 1)

compile(src, str(p), "exec")
p.write_text(src, encoding="utf-8")
print("bot.py patched + syntax OK")
PY

echo "=== 5/7 Start clean local Bot API server ==="
bash "$HOME/tgbotapi/stop.sh" >/dev/null 2>&1 || true
pkill -u "$(id -u)" -f "ld-musl-x86_64.so.1" || true
pkill -u "$(id -u)" -f "[t]elegram-bot-api" || true
sleep 2
rm -f "$CLEAN/server.out"
nohup bash "$CLEAN/run_api.sh" > "$CLEAN/server.out" 2>&1 < /dev/null &
API_PID=$!
echo "$API_PID" > "$CLEAN/api.pid"
sleep 4
if ! kill -0 "$API_PID" 2>/dev/null; then
  echo "ERROR: Bot API exited immediately. Log:"
  tail -n 50 "$CLEAN/server.out" || true
  exit 1
fi
echo "Bot API alive on port 8081 (PID $API_PID)"

echo "=== 6/7 Stop old bot, logOut cloud, verify local getMe ==="
pkill -u "$(id -u)" -f "[b]ot.py" || true
TOKEN_VAL=$(cut -d'"' -f2 "$CLEAN/bot_token.env")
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
  echo "----- last 60 lines of tgbotapi-clean/server.out -----"
  tail -n 60 "$CLEAN/server.out" 2>/dev/null || true
  exit 1
fi

echo "=== 7/7 Start bot connected to local API ==="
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
