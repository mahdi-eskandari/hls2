"""guard.py — ضد اسپم، کاهش خطر بلاک، سرعت و امنیت.
در bot.py بعد از extras.init صدا زده شود:  import guard; guard.init(sys.modules[__name__])"""
import asyncio
import contextvars
import json
import os
import random
import re
import sys
import time
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
B = None
_orig = {}

# (فاصله بین دو لینک به ثانیه، لینک در ساعت، حداکثر مدت ویدیو به ثانیه)
LIMITS = {"user": (15, 15, 3600), "vip": (5, 50, 4 * 3600)}
PLAYLIST = 20                  # تعداد ویدیو در هر بارگذاری لیست
MAX_BYTES = int(float(os.environ.get("GUARD_MAX_GB", "2")) * 1024 ** 3)
COOLDOWN = 15 * 60             # توقف سایت بعد از 429 / not a bot
BUTTON_LOCK = 10
INFO_TTL = 300

HITS = {}       # uid -> زمان لینک‌ها
LOCKS = {}      # (chat, امضا) -> زمان
COOL = {}       # site -> پایان توقف
ALERTS = []
INFO = {}
PACE = {}
CURRENT = contextvars.ContextVar("session", default=None)

BLOCK_RE = re.compile(r"HTTP Error 429|Too Many Requests|not a bot|429 Too|"
                      r"یوتیوب موقتاً دسترسی|اینستاگرام موقتاً محدود|تعداد درخواست‌ها زیاد", re.I)


def site_of(url):
    h = (urlparse(url).hostname or "").lower()
    if "youtu" in h:
        return "yt"
    if "instagr" in h:
        return "ig"
    return h


def role_of(uid):
    u = B.get_user(uid)
    return u["role"] if u else "user"


# ------------------------------ محدودیت‌ها ------------------------------

def rate_error(uid, n=1):
    role = role_of(uid)
    if role == "admin":
        return None
    gap, per_hour, _ = LIMITS["vip" if role == "vip" else "user"]
    now = time.time()
    hits = [t for t in HITS.get(uid, []) if now - t < 3600]
    HITS[uid] = hits
    if hits and now - hits[-1] < gap:
        return f"🐢 کمی صبر کنید: {int(gap - (now - hits[-1])) + 1} ثانیه دیگر."
    if len(hits) + n > per_hour:
        wait = int((3600 - (now - hits[0])) // 60) + 1 if hits else 60
        return f"⏳ سقف {per_hour} لینک در ساعت پر شده. حدود {wait} دقیقه دیگر."
    hits.extend([now] * n)
    return None


def cool_left(site):
    return max(0, int(COOL.get(site, 0) - time.time()))


def trip(site, text):
    if site in ("yt", "ig") and BLOCK_RE.search(text) and not cool_left(site):
        COOL[site] = time.time() + COOLDOWN
        ALERTS.append(f"⚠️ {'یوتیوب' if site == 'yt' else 'اینستاگرام'} درخواست‌ها را محدود کرده. "
                      f"{COOLDOWN // 60} دقیقه برای کاربران متوقف شد.")


async def alert(bot):
    while ALERTS:
        await B.notify_admins(bot, ALERTS.pop())


def cool_error(uid, url):
    left = cool_left(site_of(url))
    if left and role_of(uid) != "admin":
        return f"🛠 این سرویس موقتاً متوقف است. {left // 60 + 1} دقیقه دیگر امتحان کنید."
    return None


async def pace(site):
    """فاصله‌ی تصادفی بین درخواست‌های پشت‌سرهم به یک سایت (برای کل ربات)."""
    now = time.time()
    at = max(now, PACE.get(site, 0))
    PACE[site] = at + random.uniform(1.5, 3.5)
    if at > now:
        await asyncio.sleep(at - now)


async def open_link(bot, p):
    err = cool_error(p["uid"], p["url"]) or rate_error(p["uid"])
    if err:
        await bot.send_message(p["chat"], err)
        return False
    await pace(site_of(p["url"]))
    try:
        return await _orig["open_link"](bot, p)
    finally:
        await alert(bot)


async def open_list(bot, p):
    err = cool_error(p["uid"], p["url"]) or rate_error(p["uid"])
    if err:
        await bot.send_message(p["chat"], err)
        return
    await pace(site_of(p["url"]))
    try:
        await _orig["open_list"](bot, p)
    finally:
        await alert(bot)


def video_key(url):
    url = url.split("#")[0]
    p = urlparse(url)
    if site_of(url) == "yt":
        vid = (parse_qs(p.query).get("v") or [""])[0]
        if not vid:
            m = re.match(r"^/(?:shorts/|live/|embed/)?([\w-]{11})$", p.path)
            vid = m.group(1) if m else ""
        if vid:
            return "yt:" + vid
    return url


def signature(url):
    spec = B.panel_spec(url) or {}
    keys = ("fmt", "h", "range", "sub", "subauto", "subonly", "audio_only",
            "abr", "aq", "alang", "precise", "name", "ig")
    opts = {k: spec[k] for k in keys if spec.get(k) not in (None, "", False)}
    return video_key(url) + json.dumps(opts, sort_keys=True)


async def submit(bot, chat_id, u, urls, reply):
    now = time.time()
    cur = B.sessions.get(chat_id)
    busy = {signature(x) for _, x in B.queues.get(chat_id, [])}
    if cur and cur.url:
        busy.add(signature(cur.url))
    good = []
    for url in urls:
        sig = signature(url)
        if sig in busy or now - LOCKS.get((chat_id, sig), 0) < BUTTON_LOCK:
            await reply("🔁 این درخواست همین الان ثبت شده است.")
            continue
        err = cool_error(u["uid"], url)
        if err:
            await reply(err)
            continue
        busy.add(sig)
        good.append(url)
    direct = [x for x in good if "#job=" not in x]     # لینک‌هایی که از پنل نیامده‌اند
    if direct:
        err = rate_error(u["uid"], len(direct))
        if err:
            await reply(err)
            good = [x for x in good if x not in direct]
    if good:
        for url in good:
            LOCKS[(chat_id, signature(url))] = now
        await _orig["submit"](bot, chat_id, u, good, reply)


# ------------------------------ کش فایل تلگرام ------------------------------

def cache():
    return B.MDB["file_cache"]


def cache_key(s):
    spec = B.panel_spec(s.url)
    if not spec:
        return None
    st = B.get_settings(s.uid)
    data = {k: v for k, v in spec.items() if k not in ("title", "url")}
    data.update(v=video_key(s.url), as_=st["send_as"], cmp=st["compress"])
    return json.dumps(data, sort_keys=True, default=str)


class Recorder:
    """همه چیز را به bot پاس می‌دهد و فقط file_id فایل ارسالی را برمی‌دارد."""

    def __init__(self, bot, s):
        self._bot, self._s = bot, s

    def __getattr__(self, name):
        real = getattr(self._bot, name)
        if name not in ("send_video", "send_audio", "send_document"):
            return real
        kind = name[5:]

        async def send(*args, **kw):
            m = await real(*args, **kw)
            media = getattr(m, kind, None)
            if media:
                self._s.sent[media.file_id] = kind
            return m
        return send


async def send_one(bot, chat_id, s, f, st, label="", kind=None):
    if not hasattr(s, "sent"):
        s.sent = {}
    size, name, before = f.stat().st_size, f.name, len(s.sent)
    ok = await _orig["send_one"](Recorder(bot, s), chat_id, s, f, st, label=label, kind=kind)
    if ok and len(s.sent) > before:
        s.meta = (name, size)
    return ok


async def send_cached(bot, chat_id, s, row):
    """True یعنی کار با فایل کش‌شده تمام شد."""
    st = B.get_settings(s.uid)
    name, size = row["name"], row["size"]
    spec = B.panel_spec(s.url)
    if spec.get("free"):
        import vip
        if vip.used_bytes(s.uid) + size > vip.FREE_MB * 1048576:
            return False                      # مسیر عادی پیام سهمیه را می‌دهد
    dest = await B.resolve_dest(bot, chat_id, s, st)
    if dest is None or s.cancelled:
        return True
    targets = ([chat_id] if dest["bot"] else []) + [B.chat_target(c["chat_id"]) for c in dest["chs"]]
    send = getattr(bot, "send_" + row["kind"])
    for target in targets or [chat_id]:
        try:
            await send(target, row["file_id"], caption=f"🎬 {name}\n💾 {B.mb(size)}")
            s.delivered = True
        except Exception as e:
            print("cache send:", e)
    if not s.delivered:
        cache().delete_one({"_id": row["_id"]})
        return False
    B.add_usage(s.uid, nbytes=size)
    if spec.get("free"):
        B.kv_set(f"yt_bytes:{s.uid}:{B.today()}", vip.used_bytes(s.uid) + size)
    hid = B.add_history(s.uid, s.url, name, size, True)
    await B.set_stage(bot, chat_id, s, B.final_text(s), done=True,
                      markup=B.again_markup(s.lang, hid, s.url.split("#")[0]))
    return True


# ------------------------------ اجرای دانلود ------------------------------

async def watchdog(s):
    start, asked = time.time(), None
    while True:
        await asyncio.sleep(20)
        asked = (asked or time.time()) if s.ask else None
        if time.time() - start > 3 * 3600 or (asked and time.time() - asked > 600):
            B.do_cancel(s)
            return


async def run_job(bot, chat_id, s, first_input):
    CURRENT.set(s)
    s.sent, s.meta, s.nocache, s.cached = {}, None, False, False
    site = site_of(s.url)
    if cool_left(site) and s.role != "admin":
        await bot.send_message(chat_id, "⏸ سرویس موقتاً محدود است؛ دانلود شما بعداً خودکار شروع می‌شود.",
                               reply_markup=B.CANCEL_KB)
        while cool_left(site) and not s.cancelled:
            await asyncio.sleep(2)

    key = cache_key(s)
    row = cache().find_one({"_id": key}) if key else None
    ttl = 86400 if site == "ig" else 30 * 86400
    if row and time.time() - row["ts"] < ttl and not s.cancelled:
        s.cached = True
        try:
            if await send_cached(bot, chat_id, s, row):
                B.sessions.pop(chat_id, None)
                B.shutil.rmtree(s.dir, ignore_errors=True)
                await B.next_in_queue(bot, chat_id)
                return
        except Exception as e:
            print("cache:", e)
        s.cached = False

    await pace(site)
    dog = asyncio.create_task(watchdog(s))
    try:
        await _orig["run_job"](bot, chat_id, s, first_input)
    finally:
        dog.cancel()
        await alert(bot)
        # فقط نتیجه‌ی تک‌فایلی و کامل ذخیره می‌شود
        if key and s.meta and len(s.sent) == 1 and not s.nocache and not s.cancelled:
            (file_id, kind), = s.sent.items()
            cache().update_one({"_id": key}, {"$set": {
                "file_id": file_id, "kind": kind, "name": s.meta[0],
                "size": s.meta[1], "ts": int(time.time())}}, upsert=True)


class PrioritySem:
    """نوبت دانلود؛ VIP و ادمین جلوتر از رایگان."""

    def __init__(self, n):
        self.free, self.vips = n, 0

    async def acquire(self):
        s = CURRENT.get()
        vip = bool(s) and s.role in ("vip", "admin")
        self.vips += vip
        try:
            while self.free <= 0 or (not vip and self.vips):
                await asyncio.sleep(0.3)
            self.free -= 1
        finally:
            self.vips -= vip
        return True

    def release(self):
        self.free += 1


async def post_init(app):
    await _orig["post_init"](app)
    B.JOB_SEM = PrioritySem(B.MAX_JOBS)


async def without_slot(s, call):
    """وقتی منتظر جواب کاربر هستیم، نوبت دانلود آزاد می‌شود."""
    held = bool(s.url) and not getattr(s, "cached", False)
    if held:
        B.JOB_SEM.release()
    try:
        return await call
    finally:
        if held:
            await B.JOB_SEM.acquire()


async def ask_dest(bot, chat_id, s, chs):
    return await without_slot(s, _orig["ask_dest"](bot, chat_id, s, chs))


async def ask_choice(bot, chat_id, s, text, options):
    s.nocache = True
    return await without_slot(s, _orig["ask_choice"](bot, chat_id, s, text, options))


async def split_file(bot, chat_id, s, f):
    s.nocache = True
    return await _orig["split_file"](bot, chat_id, s, f)


async def process_parts(bot, chat_id, s, parts, idle):
    for part in parts:
        line = part.strip()
        if line.startswith(("ERROR", "Note:", "gallery-dl")):
            trip(site_of(s.url), line)
    await _orig["process_parts"](bot, chat_id, s, parts, idle)


# ------------------------------ امنیت ------------------------------

async def keep_copy(bot, chat_id, s, f):
    name = f.name
    try:
        B.save_to_pc(f, s.uid, s.role)
        await bot.send_message(chat_id, f"💾 «{name}» ذخیره شد. از /files در دسترس است.")
    except ValueError:
        await bot.send_message(chat_id, B.T(s.lang, "keep_quota"))
    except Exception as e:
        print("keep:", e)
        await bot.send_message(chat_id, "⚠️ ذخیره‌ی فایل ناموفق بود.")


def start_file_job(bot, chat_id, u, path, action):
    wants_audio = action == "audio" or (action is None and B.get_settings(u["uid"])["send_as"] == "audio")
    if wants_audio and u["role"] not in ("vip", "admin"):
        B.spawn(bot.send_message(chat_id, "🔒 استخراج صدا مخصوص VIP است: /vip"))
        return
    _orig["start_file_job"](bot, chat_id, u, path, action)


# ------------------------------ پردازه‌ی دانلود ------------------------------

def runner(url, env, default_code):
    code = _orig["runner"](url, env, default_code)
    s = CURRENT.get()
    role = s.role if s else "user"
    env["GUARD_MAX_SEC"] = str(0 if role == "admin" else LIMITS["vip" if role == "vip" else "user"][2])
    return f"import sys; sys.path.insert(0, {HERE!r}); import guard; guard.child(); {code}"


def slow_gallery():
    import insta
    real = insta.gdl
    insta.gdl = lambda args, cwd=None: real(["--sleep-request", "2-4", *args], cwd)


def child():
    """داخل پردازه‌ی دانلود: مکث بین درخواست‌ها و سقف مدت / حجم."""
    import yt_dlp

    limit = int(os.environ.get("GUARD_MAX_SEC", "0"))
    real = yt_dlp.YoutubeDL.__init__
    told = []

    def init_(self, params=None, *args, **kw):
        params = dict(params or {})
        params.setdefault("sleep_interval_requests", 1)
        params.setdefault("sleep_interval", 2)
        params.setdefault("max_sleep_interval", 5)
        params.setdefault("max_filesize", MAX_BYTES)
        if limit and not params.get("download_ranges"):      # برشِ کوتاه آزاد است
            def check(info, *, incomplete=False):
                if (info.get("duration") or 0) > limit:
                    if not told:
                        told.append(1)
                        print(f"Note: ویدیو طولانی‌تر از سقف شما ({limit // 3600} ساعت) است.", flush=True)
                    return "too long"
                return None
            params["match_filter"] = check
        real(self, params, *args, **kw)

    yt_dlp.YoutubeDL.__init__ = init_
    try:
        slow_gallery()
    except Exception as e:
        print("guard:", e)


# ------------------------------ اتصال ------------------------------

def init(bot_module):
    global B
    B = bot_module
    import insta
    LP = B.linkpanel

    real_extract, real_preview = LP.extract, insta.read_preview

    def extract(url, flat=False, start=1):
        key = (url, flat, start)
        hit = INFO.get(key)
        if hit and time.time() - hit[0] < INFO_TTL:
            return hit[1]
        try:
            info = real_extract(url, flat, start)
        except Exception as e:
            trip(site_of(url), str(e))
            raise
        while len(INFO) >= 100:
            INFO.pop(next(iter(INFO)), None)
        INFO[key] = (time.time(), info)
        return info

    def read_preview(url, role):
        try:
            return real_preview(url, role)
        except Exception as e:
            trip("ig", str(e))
            raise

    LP.extract, insta.read_preview = extract, read_preview
    LP.list_size = lambda: PLAYLIST
    B.PLAYLIST_MAX = PLAYLIST
    slow_gallery()
    for name in ("open_link", "open_list", "runner"):
        _orig[name] = getattr(LP, name)
        setattr(LP, name, globals()[name])
    for name in ("submit", "send_one", "run_job", "post_init", "ask_dest", "ask_choice",
                 "split_file", "process_parts", "keep_copy", "start_file_job"):
        _orig[name] = getattr(B, name)
        setattr(B, name, globals()[name])
