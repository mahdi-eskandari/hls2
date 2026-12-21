"""insta.py — تجربه‌ی اختصاصی اینستاگرام (پیش‌نمایش، اسلاید، ZIP، کاور، کپشن، صدا، پروفایل).
نیاز: pip install -U gallery-dl"""
import asyncio
import html
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

import linkpanel as LP

B = None
_orig = {}
PANELS = {}
HERE = Path(__file__).resolve().parent
IMG = (".jpg", ".jpeg", ".png", ".webp", ".heic")
VID = (".mp4", ".mov", ".webm")
ZIP_LIMIT = 45 * 1024 * 1024
POST_RE = re.compile(r"^/(?:[\w.]+/)?(?:p|reel|reels|tv|share)/", re.I)
PROFILE_RE = re.compile(r"^/([\w.]{1,30})/?$")
RESERVED = {"explore", "stories", "accounts", "direct", "p", "reel", "reels", "tv", "share"}


class InstaError(Exception):
    pass


def is_ig(url):
    h = (urlparse(url).hostname or "").lower()
    return any(h == d or h.endswith("." + d) for d in ("instagram.com", "instagr.am"))


def profile_name(url):
    m = PROFILE_RE.match(urlparse(url).path)
    return m.group(1) if m and m.group(1).lower() not in RESERVED else None


# ------------------------------ gallery-dl ------------------------------

def gdl(args, cwd=None):
    cookie = HERE / "instagram_cookies.txt"
    auth = ["--cookies", str(cookie)] if cookie.exists() else ["--cookies-from-browser", "firefox"]
    cmd = [sys.executable, "-m", "gallery_dl", *auth,
           "-o", "extractor.instagram.videos=merged", *args]
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900,
                       env={**os.environ, "PYTHONUTF8": "1"})
    if r.returncode:
        print("gallery-dl:", r.stderr[-500:], file=sys.stderr)
        low = r.stderr.lower()
        if "login" in low or "challenge" in low or "401" in low:
            raise InstaError("اینستاگرام ورود می‌خواهد؛ کوکی بات باید تازه شود.")
        if "429" in low:
            raise InstaError("اینستاگرام موقتاً محدود کرده؛ چند دقیقه بعد امتحان کن.")
        raise InstaError("محتوا دریافت نشد (حذف‌شده، خصوصی یا لینک نادرست).")
    return r.stdout


def dump(url):
    """(اطلاعات کلی، [(آدرس، اطلاعات)])"""
    data = json.loads(gdl(["-j", url]) or "[]")
    info = next((x[1] for x in data if x[0] == 2), {})
    return info, [(x[1], x[2]) for x in data if x[0] == 3]


def check_public(username):
    """بات با کوکی مدیر کار می‌کند؛ بدون این بررسی، کاربران پست خصوصیِ دنبال‌شده‌ها را می‌گیرند."""
    info, _ = dump(f"https://www.instagram.com/{username}/info/")
    if info.get("is_private") is not False:
        raise InstaError("این پیج خصوصی است (یا وضعیتش مشخص نشد).")


def canonical(url):
    url = url.split("#")[0]
    name = profile_name(url)
    if name:
        return f"https://www.instagram.com/{name}/avatar/"
    if not POST_RE.match(urlparse(url).path):
        raise InstaError("فقط لینک پست، ریلز یا پیج پشتیبانی می‌شود.")
    return url


# ------------------------------ Worker ------------------------------

def make_zips(files, stem):
    groups, size = [[]], 0
    for f in files:
        n = f.stat().st_size
        if groups[-1] and size + n > ZIP_LIMIT:
            groups.append([])
            size = 0
        groups[-1].append(f)
        size += n
    for i, group in enumerate(groups, 1):
        if len(group) == 1 and group[0].stat().st_size > ZIP_LIMIT:
            continue                                  # فایل بزرگ، جدا ارسال می‌شود
        with zipfile.ZipFile(f"{stem}_{i}.zip", "w", zipfile.ZIP_STORED) as z:
            for f in group:
                z.write(f, f.name)
                f.unlink()


def worker():
    spec = json.loads(os.environ["DL_JOB"])
    mode = spec.get("ig", "all")
    try:
        url = canonical(spec["url"])
        print("Video: Instagram", flush=True)
        if not spec.get("allow_private") and not profile_name(spec["url"]):
            info, _ = dump(url)
            check_public(info.get("username") or "")
        tmp = Path("tmp")
        gdl(["-D", str(tmp.resolve()), "-f", "{num:>03}.{extension}", url])
        got = sorted(f for f in tmp.glob("*") if f.suffix.lower() in IMG + VID)
        stem = "instagram_" + uuid.uuid4().hex[:6]
        files = []
        for i, f in enumerate(got, 1):
            ext = f.suffix.lower()
            if (mode == "images" and ext not in IMG) or (mode in ("videos", "audio") and ext not in VID):
                continue
            out = Path(f"{stem}_{i:02}{ext}")
            f.rename(out)
            files.append(out)
        shutil.rmtree(tmp, ignore_errors=True)
        if mode == "audio":
            for f in files:
                r = subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-y", "-nostdin", "-i", str(f),
                                    "-vn", "-c:a", "aac", "-b:a", "192k", str(f.with_suffix(".m4a"))],
                                   capture_output=True)
                if r.returncode:
                    f.with_suffix(".m4a").unlink(missing_ok=True)
                    print("Note: یک ویدیو صدا نداشت.", flush=True)
                f.unlink()
        elif mode == "zip" and files:
            make_zips(files, stem)
    except InstaError as e:
        shutil.rmtree("tmp", ignore_errors=True)
        print(f"Note: {e}", flush=True)


def runner(url, env, default_code):
    key = urlparse(url).fragment
    spec = LP.JOBS.get(key[4:]) if key.startswith("job=") else None
    if not spec or not is_ig(spec["url"]):
        return _orig["runner"](url, env, default_code)
    env["DL_JOB"] = json.dumps(spec)
    return f"import sys; sys.path.insert(0, {str(HERE)!r}); import insta; insta.worker()"


# ------------------------------ صف ------------------------------

def job(u, url, mode):
    return LP.new_job({"kind": "site", "url": url.split("#")[0], "title": "Instagram",
                       "ig": mode, "allow_private": u["role"] == "admin", "send": {}})


async def submit(bot, chat_id, u, urls, reply):
    urls = [job(u, x, "all") if is_ig(x) and "#job=" not in x else x for x in urls]
    return await _orig["submit"](bot, chat_id, u, urls, reply)


# ------------------------------ ارسال عکس ------------------------------

async def process_file(bot, chat_id, s, f, st, **kw):
    ext = f.suffix.lower()
    if kw or ext not in IMG + (".zip",):
        return await _orig["process_file"](bot, chat_id, s, f, st, **kw)
    if await B.resolve_dest(bot, chat_id, s, st) is None or s.cancelled:
        return False
    size = f.stat().st_size
    if ext == ".zip" or ext == ".heic" or size > 9 * 1024 * 1024:
        return await B.send_one(bot, chat_id, s, f, st, kind="file")
    targets = ([chat_id] if s.dest["bot"] else []) + [B.chat_target(c["chat_id"]) for c in s.dest["chs"]]
    ok, file_id = False, None
    for target in targets or [chat_id]:
        try:
            m = await bot.send_photo(target, file_id or f.read_bytes(),
                                     protect_content=st["protect"] == "on",
                                     has_spoiler=st["spoiler"] == "on")
            if not file_id:
                file_id = m.photo[-1].file_id
                B.add_usage(s.uid, nbytes=size)
            ok = True
        except Exception as e:
            print("photo send failed:", e)
    s.delivered = s.delivered or ok
    return ok


# ------------------------------ پیش‌نمایش ------------------------------

def keyboard(pid, p):
    def b(text, act):
        return Btn(text, callback_data=f"ig:{pid}:{act}")

    rows = []
    if p["profile"]:
        rows.append([b("👤 عکس پروفایل HD", "avatar")])
    else:
        rows.append([b("⬇️ دانلود سریع" if p["total"] == 1 else "⬇️ همه، جداگانه", "all")])
        if p["total"] > 1:
            rows.append([b("🗜 همه در ZIP", "zip")])
        if p["images"] and p["videos"]:
            rows.append([b("🖼 فقط عکس‌ها", "images"), b("🎬 فقط ویدیوها", "videos")])
        if p["videos"]:
            rows.append([b("🎵 استخراج صدا", "audio")])
        rows.append([b("🏞 کاور HD", "cover"), b("📝 کپشن و هشتگ", "caption")])
        rows.append([b("👤 پروفایل سازنده", "avatar")])
    rows.append([Btn("✖️ بستن", callback_data="close")])
    return Markup(rows)


def read_preview(url, role):
    name = profile_name(url)
    if name:
        info, _ = dump(f"https://www.instagram.com/{name}/info/")
        return {"profile": True, "user": name,
                "text": f"👤 @{name}\n{info.get('full_name') or ''}"}
    info, items = dump(canonical(url))
    if not items:
        raise InstaError("فایلی در این پست پیدا نشد.")
    user = info.get("username") or ""
    if role != "admin":
        check_public(user)
    videos = sum(1 for _, m in items if m.get("video_url"))
    images = len(items) - videos
    kind = "اسلایدی" if len(items) > 1 else "ریلز / ویدیو" if videos else "عکس"
    return {"profile": False, "user": user, "total": len(items), "videos": videos, "images": images,
            "covers": [m.get("display_url") for _, m in items if m.get("display_url")],
            "caption": info.get("description") or "", "tags": info.get("tags") or [],
            "text": f"📸 @{user}\nنوع: {kind}\n🖼 عکس: {images}  •  🎬 ویدیو: {videos}"}


async def open_link(bot, p):
    if not is_ig(p["url"]):
        return await _orig["open_link"](bot, p)
    u = B.get_user(p["uid"])
    wait = await bot.send_message(p["chat"], "🔎 در حال بررسی…")
    try:
        data = await asyncio.to_thread(read_preview, p["url"], u["role"])
    except Exception as e:
        print("instagram preview:", repr(e))
        await wait.edit_text("⚠️ " + (str(e) if isinstance(e, InstaError) else "خواندن لینک ناموفق بود."))
        return False
    pid = uuid.uuid4().hex[:8]
    while len(PANELS) > 200:
        PANELS.pop(next(iter(PANELS)))
    PANELS[pid] = {**data, "url": p["url"], "chat": p["chat"], "uid": p["uid"]}
    await wait.delete()
    markup = keyboard(pid, PANELS[pid])
    if data.get("covers"):
        try:
            await bot.send_photo(p["chat"], data["covers"][0], caption=data["text"], reply_markup=markup)
            return True
        except Exception:
            pass
    await bot.send_message(p["chat"], data["text"], reply_markup=markup)
    return True


def fetch(url):
    host = urlparse(url).hostname or ""
    if not url.startswith("https://") or not host.endswith((".cdninstagram.com", ".fbcdn.net")):
        raise InstaError("bad host")
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
        return r.read(20 * 1024 * 1024)


async def on_button(update, context, u):
    q = update.callback_query
    if not (q.data or "").startswith("ig:"):
        return await _orig["on_button"](update, context, u)
    _, pid, act = q.data.split(":")
    p = PANELS.get(pid)
    chat, bot = q.message.chat_id, context.bot
    if not p or p["uid"] != u["uid"] or p["chat"] != chat:
        await q.answer("این پنل قدیمی است؛ لینک را دوباره بفرست.", show_alert=True)
        return True
    await q.answer()

    async def reply(text):
        await bot.send_message(chat, text)

    if act == "cover":
        for i, url in enumerate(p["covers"], 1):
            try:
                data = await asyncio.to_thread(fetch, url)
                await bot.send_document(chat, data, filename=f"cover_{p['user']}_{i:02}.jpg")
            except Exception as e:
                print("cover:", e)
                await reply(f"⚠️ کاور {i} دریافت نشد.")
    elif act == "caption":
        text = p["caption"]
        if not text:
            await reply("این پست کپشن ندارد.")
            return True
        tags = " ".join(t if t.startswith("#") else "#" + t for t in p["tags"])
        for block in (text, tags):
            for i in range(0, len(block), 3000):
                await bot.send_message(chat, f"<pre>{html.escape(block[i:i + 3000])}</pre>", parse_mode="HTML")
    else:
        url = f"https://www.instagram.com/{p['user']}/" if act == "avatar" else p["url"]
        await B.submit(bot, chat, u, [job(u, url, "all" if act == "avatar" else act)], reply)
    return True


def init(bot_module):
    global B
    B = bot_module
    for mod, name in ((LP, "open_link"), (LP, "runner"), (LP, "on_button"),
                      (B, "submit"), (B, "process_file")):
        _orig[name] = getattr(mod, name)
        setattr(mod, name, globals()[name])
