"""
ytplan.py — پلن رایگان / VIP برای یوتیوب.
کنار bot.py قرار می‌گیرد. downloader.py و linkpanel.py تغییر نمی‌کنند.
VIP = نقش vip یا admin (از /admin).
"""
import json
import os
import uuid
from urllib.parse import urlparse

import linkpanel as LP

B = None
FREE_DAILY = int(os.environ.get("YT_FREE_DAILY", "3"))
FREE_THUMBS = int(os.environ.get("YT_FREE_THUMBS", "1"))
FREE_HEIGHT = 360

FORMATS = {
    "mp4": "🎬 MP4", "webm": "🌐 WebM", "vonly": "🔇 ویدیو بدون صدا",
    "mp3": "🎵 MP3", "m4a": "🎵 M4A", "opus": "🎵 OPUS",
}
AUDIO = ("mp3", "m4a", "opus")
BITRATES = ("128", "192", "320")
VIP_MSG = "🔒 این قابلیت مخصوص کاربران VIP است. برای ارتقا: /support"

_orig = {}


# ------------------------------ کمکی‌ها ------------------------------

def is_yt(url):
    h = (urlparse(url).hostname or "").lower()
    return any(h == d or h.endswith("." + d) for d in ("youtube.com", "youtu.be"))


def is_list(url):
    return urlparse(url).path.startswith(("/playlist", "/@", "/channel/", "/c/", "/user/"))


def is_vip(uid):
    u = B.get_user(uid)
    return bool(u) and u["role"] in ("vip", "admin")


def used(kind, uid):
    return int(B.kv_get(f"yt_{kind}:{uid}:{B.today()}", 0))


def count(kind, uid):
    B.kv_set(f"yt_{kind}:{uid}:{B.today()}", used(kind, uid) + 1)


# ------------------------------ پنل ------------------------------

def head(p):
    if not is_yt(p["url"]):
        return _orig["head"](p)
    o = p["opt"]
    lines = [f"🎬 {p['title'][:150]}", p.get("info", ""), ""]
    if not is_vip(p["uid"]):
        left = max(0, FREE_DAILY - used("dl", p["uid"]))
        lines += [f"🆓 پلن رایگان: MP4 تا {FREE_HEIGHT}p",
                  f"دانلود باقی‌مانده امروز: {left} از {FREE_DAILY}"]
        return "\n".join(lines)[:900]
    fmt = o.get("fmt", "mp4")
    lines.append("فرمت: " + FORMATS[fmt])
    if fmt == "mp3":
        lines.append(f"بیت‌ریت: {o.get('abr', '192')}kbps")
    if fmt not in AUDIO:
        heights = p.get("heights") or []
        size = dict(heights).get(o.get("h")) if o.get("h") else (heights[0][1] if heights else None)
        lines.append("کیفیت: " + (f"{o['h']}p" if o.get("h") else "بالاترین"))
        if size and size != "?":
            lines.append(f"حجم تقریبی: {size}")
    if o.get("range"):
        lines.append("⏱ " + o["range"])
    if o.get("sub"):
        lines.append(f"💬 زیرنویس: {o['sub']}")
    return "\n".join(lines)[:900]


def main_menu(p):
    if not is_yt(p["url"]):
        return _orig["main_menu"](p)
    b = LP.b
    if is_vip(p["uid"]):
        btns = [b(p, "🎛 کیفیت", "m", "q"), b(p, "🎞 فرمت / صدا", "m", "fmt"),
                b(p, "⏱ برش", "m", "cut"), b(p, "💬 زیرنویس", "m", "sub")]
        if p.get("chapters"):
            btns.append(b(p, "📑 بخش‌ها", "m", "ch"))
        if p.get("can_list"):
            btns.append(b(p, "📂 پلی‌لیست / کانال", "list"))
    else:
        btns = [b(p, "🎛 کیفیت‌ها", "m", "q"), b(p, "🔒 فرمت / صدا", "vip"),
                b(p, "🔒 برش", "vip"), b(p, "🔒 زیرنویس", "vip"),
                b(p, "🔒 پلی‌لیست", "vip")]
    if p.get("thumb"):
        btns.append(b(p, "🖼 دانلود کاور", "thumb"))
    btns.append(b(p, "⚙️ نحوه ارسال", "m", "send"))
    return LP.rows(btns) + [[b(p, "⬇️ شروع دانلود", "go")], [b(p, "✖️ بستن", "close")]]


def sub_menu(p, name):
    if not is_yt(p["url"]):
        return _orig["sub_menu"](p, name)
    b, mark, o = LP.b, LP.mark, p["opt"]
    back = [b(p, "⬅️ برگشت", "m", "main")]
    if name == "q" and not is_vip(p["uid"]):
        rows = [[b(p, f"✅ {FREE_HEIGHT}p (رایگان)", "m", "main")]]
        rows += [[b(p, f"🔒 {h}p  {size}  VIP", "vip")]
                 for h, size in p["heights"][:10] if h > FREE_HEIGHT]
        return "پیش‌نمایش کیفیت‌های VIP:", rows + [back]
    if name == "q":
        rows = [[b(p, mark(not o.get("h"), "⭐ بالاترین کیفیت"), "set", "h", 0)]]
        rows += [[b(p, mark(o.get("h") == h, f"{h}p  {size}"), "set", "h", h)]
                 for h, size in p["heights"][:12]]
        return "کیفیت را انتخاب کن:", rows + [back]
    if name == "fmt":
        fmt = o.get("fmt", "mp4")
        rows = LP.rows([b(p, mark(fmt == k, v), "set", "fmt", k) for k, v in FORMATS.items()], 3)
        rows.append([b(p, mark(fmt == "mp3" and o.get("abr", "192") == x, f"MP3 {x}k"),
                       "set", "abr", x) for x in BITRATES])
        return "فرمت خروجی (بیت‌ریت فقط برای MP3):", rows + [back]
    return _orig["sub_menu"](p, name)


async def on_button(update, context, u):
    q = update.callback_query
    parts = (q.data or "").split(":")
    p = LP.PANELS.get(parts[1]) if len(parts) > 2 and parts[0] == "lp" else None
    if (not p or p["uid"] != u["uid"] or p["chat"] != q.message.chat_id
            or not is_yt(p["url"])):
        return await _orig["on_button"](update, context, u)

    cmd, args = parts[2], parts[3:]
    vip = is_vip(u["uid"])

    if not vip:
        locked = cmd in ("vip", "audio", "set", "ask", "chap", "list",
                         "item", "tick", "page", "multi", "all")
        if cmd == "m" and args[0] in ("cut", "sub", "ch", "fmt"):
            locked = True
        if locked:
            await q.answer(VIP_MSG, show_alert=True)
            return True
        if cmd == "thumb":
            if used("thumb", u["uid"]) >= FREE_THUMBS:
                await q.answer(VIP_MSG, show_alert=True)
                return True
            count("thumb", u["uid"])

    # «فرمت» با بیت‌ریت خودش MP3 را انتخاب می‌کند
    if cmd == "set" and args[0] == "abr":
        p["opt"]["fmt"] = "mp3"
    return await _orig["on_button"](update, context, u)


# ------------------------- کنترل همه‌ی مسیرها -------------------------

async def submit(bot, chat_id, u, urls, reply):
    """همه‌ی دانلودها (پنل، /add، تاریخچه، چند لینک) از این‌جا رد می‌شوند."""
    if is_vip(u["uid"]) or not any(is_yt(x) for x in urls):
        return await _orig["submit"](bot, chat_id, u, urls, reply)

    if len(urls) > 1:
        await reply("🔒 دانلود چند لینک مخصوص VIP است. لینک‌ها را تکی بفرست.")
        return
    url = urls[0]
    if is_list(url):
        await reply("🔒 دانلود پلی‌لیست و کانال مخصوص VIP است. /support")
        return
    if used("dl", u["uid"]) >= FREE_DAILY:
        await reply(f"📊 سهمیه رایگان یوتیوب امروز ({FREE_DAILY} دانلود) تمام شد.\n"
                    "برای دانلود بیشتر و کیفیت HD: /support")
        return
    if chat_id in B.sessions:
        await reply("⏳ در پلن رایگان هر بار یک دانلود انجام می‌شود. کمی صبر کن.")
        return

    clean, _, frag = url.partition("#")
    old = LP.JOBS.get(frag[4:], {}) if frag.startswith("job=") else {}
    key = uuid.uuid4().hex[:8]
    # keep=off: وگرنه از /files می‌شود صوت استخراج کرد
    send = {**old.get("send", {}), "send_as": "video", "compress": "off", "keep": "off"}
    LP.JOBS[key] = {"kind": "site", "url": clean, "title": old.get("title", ""),
                    "send": send, "free": True}
    await _orig["submit"](bot, chat_id, u, [clean + "#job=" + key], reply)


def add_history(uid, url, name, size, ok):
    # فقط دانلود موفق از سهمیه رایگان کم می‌شود
    if ok and is_yt(url) and not is_vip(uid):
        count("dl", uid)
    _orig["add_history"](uid, url, name, size, ok)


async def process_file(bot, chat_id, s, f, st, **kw):
    if f.suffix.lower() == ".mp3" and not kw and f.stat().st_size <= B.MAX_UPLOAD:
        if await B.resolve_dest(bot, chat_id, s, st) is None or s.cancelled:
            return False
        return await B.send_one(bot, chat_id, s, f, st, kind="audio")
    return await _orig["process_file"](bot, chat_id, s, f, st, **kw)


# ------------------------------- Worker -------------------------------

def runner(url, env, default_code):
    key = urlparse(url).fragment
    spec = LP.JOBS.get(key[4:]) if key.startswith("job=") else None
    if not spec or not is_yt(spec["url"]):
        return _orig["runner"](url, env, default_code)

    fmt = spec.get("fmt", "mp4")
    send = spec.setdefault("send", {})
    if fmt in AUDIO:
        send.update(send_as="file", compress="off", toolarge="split")
    elif fmt in ("webm", "vonly"):
        send.update(compress="off")
        if send.get("send_as") != "file":
            send["send_as"] = "video"
    elif not spec.get("free") and not send.get("send_as"):
        send["send_as"] = "video"

    env["DL_JOB"] = json.dumps(spec)
    here = os.path.dirname(os.path.abspath(__file__))
    return f"import sys; sys.path.insert(0, {here!r}); import ytplan; ytplan.worker()"


def build_opts(spec):
    """تنظیمات yt-dlp برای یک دانلود یوتیوب."""
    free = spec.get("free")
    fmt = "mp4" if free else spec.get("fmt", "mp4")
    h = None if free else spec.get("h")
    lim = f"[height<={h}]" if h else ""
    o = {"quiet": False, "outtmpl": "%(title).80s.%(ext)s",
         "fragment_retries": 10, "concurrent_fragment_downloads": 4}

    if fmt in AUDIO:
        o["format"] = {"m4a": "ba[ext=m4a]/ba/b", "opus": "ba[acodec^=opus]/ba/b",
                       "mp3": "ba/b"}[fmt]
        pp = {"key": "FFmpegExtractAudio", "preferredcodec": fmt}
        if fmt == "mp3":
            pp["preferredquality"] = spec.get("abr", "192")
        o["postprocessors"] = [pp]
    elif fmt == "webm":
        o["format"] = f"bv*[ext=webm]{lim}+ba[ext=webm]/b[ext=webm]{lim}"
        o["merge_output_format"] = "webm"
    elif fmt == "vonly":
        o["format"] = f"bv{lim}"
        o["format_sort"] = ["res", "fps", "vcodec:h264"]
    else:
        o["format"] = f"bv*{lim}+ba/b{lim}"
        o["merge_output_format"] = "mp4"
        # res:360 بعد کوچک‌تر تصویر را می‌سنجد، پس برای Shorts هم درست است
        res = f"res:{FREE_HEIGHT}" if free else "res"
        o["format_sort"] = [res, "fps", "vcodec:h264", "acodec:aac"]

    if not free and spec.get("sub"):
        o.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=[spec["sub"]])
        o.setdefault("postprocessors", []).append(
            {"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"})
    return o


def worker():
    spec = json.loads(os.environ["DL_JOB"])
    try:
        d = LP.engine()
        opts = LP.ydl_base(spec["url"])
        opts.update(build_opts(spec))
        if not spec.get("free") and spec.get("range"):
            a, z = d._parse_time_range(spec["range"])
            opts["download_ranges"] = d.yt_dlp.utils.download_range_func(None, [(a, z)])
        d._locate_ffmpeg(opts)
        if spec.get("title"):
            print(f"Video: {spec['title']}", flush=True)
        with d.yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(spec["url"], download=True)
        if spec.get("fmt") not in AUDIO and info.get("width"):
            print(f"Note: رزولوشن خروجی: {info['width']}x{info['height']}", flush=True)
    except Exception as e:
        print("Note: خطا: " + " ".join(str(e).split())[:110])
        raise


def init(bot_module):
    global B
    B = bot_module
    for name in ("head", "main_menu", "sub_menu", "on_button", "runner"):
        _orig[name] = getattr(LP, name)
        setattr(LP, name, globals()[name])
    for name in ("submit", "add_history", "process_file"):
        _orig[name] = getattr(B, name)
        setattr(B, name, globals()[name])
