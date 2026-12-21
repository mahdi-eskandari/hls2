"""
ytpro.py — ابزارهای کمکی یوتیوب (توابع خالص، بدون وابستگی به تلگرام).
کنار bot.py قرار می‌گیرد و توسط linkpanel.py و ytplan.py استفاده می‌شود.
"""
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

# ------------------------------ لینک‌ها ------------------------------

URL_RE = re.compile(
    r"https?://[^\s<>\"'«»]+"
    r"|(?<![\w/.@-])(?:(?:www|m|music)\.)?(?:youtube\.com|youtu\.be)/[^\s<>\"'«»]+",
    re.I)
TRAILING = ".,;:!?)]}،؛؟…\u200c\u200f\u200e"


def find_urls(text):
    """همه‌ی لینک‌های داخل متن، حتی اگر کنارشان متن فارسی/انگلیسی باشد."""
    out = []
    for u in URL_RE.findall(text or ""):
        u = u.rstrip(TRAILING)
        if not u.lower().startswith("http"):
            u = "https://" + u
        if u not in out:
            out.append(u)
    return out


def is_yt(url):
    h = (urlparse(url).hostname or "").lower()
    return any(h == d or h.endswith("." + d) for d in ("youtube.com", "youtu.be"))


def is_list_url(url):
    """لینک مستقیم پلی‌لیست یا کانال (نه ویدیویی که داخل پلی‌لیست است)."""
    return is_yt(url) and urlparse(url).path.startswith(
        ("/playlist", "/@", "/channel/", "/c/", "/user/"))


def channel_target(url):
    """لینک کانال → تب مناسب (پیش‌فرض: videos)."""
    base = url.split("#")[0].split("?")[0].rstrip("/")
    if re.search(r"/(videos|shorts|streams)$", base):
        return base
    base = re.sub(r"/(playlists|featured|about|community|releases|podcasts)$", "", base)
    return base + "/videos"


# ------------------------------ خطاها ------------------------------

ERRORS = (
    (r"private video", "این ویدیو خصوصی است."),
    (r"members.only|join this channel", "این ویدیو فقط برای اعضای کانال است."),
    (r"confirm your age|age.restricted", "ویدیو محدودیت سنی دارد و بدون ورود به حساب باز نمی‌شود."),
    (r"not a bot|sign in to confirm", "یوتیوب موقتاً دسترسی سرور را محدود کرده. کمی بعد دوباره امتحان کن."),
    (r"not available in your country|geo.?restrict|blocked it in your country",
     "این ویدیو در منطقه‌ی سرور در دسترس نیست."),
    (r"premieres in|live event will begin", "این ویدیو هنوز منتشر / شروع نشده است."),
    (r"video unavailable|has been removed|does not exist|HTTP Error 404",
     "ویدیو حذف شده یا در دسترس نیست."),
    (r"requested format is not available", "این کیفیت / فرمت برای ویدیو موجود نیست. گزینه‌ی دیگری انتخاب کن."),
    (r"HTTP Error 429|too many requests", "تعداد درخواست‌ها زیاد شده. چند دقیقه بعد دوباره امتحان کن."),
    (r"HTTP Error 403|forbidden", "سرور اجازه‌ی دانلود نداد. دوباره امتحان کن."),
    (r"ffmpeg|ffprobe|conversion failed|postprocess", "پردازش فایل ناموفق بود (مشکل ffmpeg)."),
    (r"no space left", "فضای دیسک سرور پر است."),
    (r"timed out|timeout|connection|network|resolve|getaddrinfo|SSL", "ارتباط با سایت برقرار نشد. دوباره امتحان کن."),
    (r"unsupported url", "این لینک پشتیبانی نمی‌شود."),
)


def friendly_error(err):
    text = str(err)
    for pattern, message in ERRORS:
        if re.search(pattern, text, re.I):
            return message
    return "دانلود ناموفق بود. لینک را بررسی کن و دوباره امتحان کن."


# ------------------------------ نام فایل ------------------------------

def clean_filename(text, max_bytes=180):
    """نام دلخواه کاربر → نام امن (بدون مسیر). خالی یعنی نامعتبر."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", text or "")
    name = " ".join(name.split()).strip(". ")
    name = name.encode("utf-8")[:max_bytes].decode("utf-8", "ignore")
    return name.strip(". ")


# ------------------------------ فرمت‌ها ------------------------------

LANG_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")


def compact_formats(info):
    keys = ("height", "fps", "vcodec", "acodec", "ext", "tbr", "abr", "language")
    out = []
    for f in info.get("formats") or []:
        if f.get("vcodec") == "none" and f.get("acodec") == "none":
            continue                      # storyboard
        item = {k: f.get(k) for k in keys}
        item["size"] = f.get("filesize") or f.get("filesize_approx")
        if not item["size"] and f.get("tbr") and info.get("duration"):
            item["size"] = f["tbr"] * 125 * info["duration"]
        out.append(item)
    return out


def _has_video(f):
    return f.get("vcodec") != "none" and bool(f.get("height"))


def _audio_only(f):
    return f.get("vcodec") == "none" and f.get("acodec") != "none"


def audio_langs(fmts):
    """زبان‌های صدا؛ فقط وقتی ویدیو واقعاً چندزبانه باشد."""
    langs = []
    for f in fmts:
        lang = f.get("language")
        if f.get("acodec") != "none" and lang and LANG_RE.match(lang) and lang not in langs:
            langs.append(lang)
    return langs if len(langs) > 1 else []


def sub_langs(info):
    """(زیرنویس‌های سازنده، زیرنویس‌های خودکار) — زبان‌های مهم اول."""
    main = (info.get("language") or "").split("-")[0]

    def order(code):
        base = code.split("-")[0]
        if code.endswith("-orig"):
            return (0, code)
        return ({"fa": 1, "en": 2}.get(base, 3 if base == main else 4), code)

    manual = sorted((c for c in info.get("subtitles") or {}
                     if c != "live_chat" and LANG_RE.match(c)), key=order)
    auto = sorted((c for c in info.get("automatic_captions") or {} if LANG_RE.match(c)), key=order)
    return manual, auto


def estimate(fmts, duration, opt):
    """حجم تقریبی خروجی به بایت (None اگر قابل محاسبه نباشد)."""
    fmt, h = opt.get("fmt", "mp4"), opt.get("h")
    if fmt == "subs" or opt.get("subonly"):
        return None
    audio = [f for f in fmts if _audio_only(f) and f.get("size")]
    if opt.get("alang"):
        audio = [f for f in audio if f.get("language") == opt["alang"]] or audio
    if fmt == "m4a":
        audio = [f for f in audio if f.get("ext") == "m4a"] or audio
    pick = min if opt.get("aq") == "low" else max
    asize = pick((f["size"] for f in audio), default=0)

    if fmt == "mp3":
        total = int(opt.get("abr", "192")) * 125 * duration if duration else None
    elif fmt in ("m4a", "opus"):
        total = asize or None
    else:
        video = [f for f in fmts if _has_video(f) and f.get("size")
                 and (not h or f["height"] <= h)]
        if fmt == "webm":
            video = [f for f in video if f.get("ext") == "webm"]
        if not video:
            return None
        top = max(f["height"] for f in video)
        best = max((f for f in video if f["height"] == top), key=lambda f: f["size"])
        total = best["size"]
        if fmt != "vonly" and best.get("acodec") == "none":
            total += asize

    if total and opt.get("range") and duration:
        a, z = parse_range(opt["range"])
        total *= max(0, min(z, duration) - a) / duration
    return total or None


def formats_report(fmts, fmt_size):
    """گزارش «تشخیص هوشمند فرمت»."""
    best = {}
    for f in fmts:
        if _has_video(f):
            key = (f["height"], f.get("ext") or "?")
            if key not in best or (f.get("size") or 0) > (best[key].get("size") or 0):
                best[key] = f
    lines = ["🎬 تصویر:"]
    for (h, ext), f in sorted(best.items(), reverse=True)[:16]:
        codec = (f.get("vcodec") or "?").split(".")[0]
        fps = f" {int(f['fps'])}fps" if (f.get("fps") or 0) > 30 else ""
        lines.append(f"• {h}p{fps} {ext}/{codec} {fmt_size(f.get('size'))}")
    audio = sorted((f for f in fmts if _audio_only(f)), key=lambda f: f.get("abr") or 0, reverse=True)
    if audio:
        lines.append("\n🎵 صدا:")
        for f in audio[:8]:
            codec = (f.get("acodec") or "?").split(".")[0]
            lang = f" [{f['language']}]" if f.get("language") else ""
            lines.append(f"• {int(f.get('abr') or 0)}kbps {f.get('ext')}/{codec}{lang} "
                         f"{fmt_size(f.get('size'))}")
    return "\n".join(lines)


def parse_range(text):
    def sec(t):
        total = 0.0
        for x in t.strip().split(":"):
            total = total * 60 + float(x)
        return total
    a, z = text.replace("–", "-").split("-", 1)
    return sec(a), sec(z)


# ------------------------------ زیرنویس ------------------------------

_STAMP = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{3})")


def _stamp(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def trim_srt(path, start, end):
    """زیرنویس را با بازه‌ی برش هماهنگ می‌کند (زمان‌ها از صفر شروع می‌شوند)."""
    path = Path(path)
    out = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig", errors="replace").strip()):
        lines = block.splitlines()
        for i, line in enumerate(lines):
            if "-->" not in line:
                continue
            t = [int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
                 for h, m, s, ms in _STAMP.findall(line)]
            if len(t) == 2 and t[1] > start and t[0] < end:
                times = f"{_stamp(max(t[0], start) - start)} --> {_stamp(min(t[1], end) - start)}"
                out.append("\n".join([str(len(out) + 1), times] + lines[i + 1:]))
            break
    path.write_text("\n\n".join(out) + "\n", encoding="utf-8")


# ------------------------------ متادیتا ------------------------------

META_KEYS = ("id", "title", "description", "webpage_url", "channel", "channel_url", "uploader",
             "upload_date", "duration", "view_count", "like_count", "tags", "categories",
             "language", "thumbnail")


def metadata(info):
    meta = {k: info.get(k) for k in META_KEYS if info.get(k) not in (None, "", [])}
    meta["chapters"] = [{"title": c.get("title"), "start": c.get("start_time"), "end": c.get("end_time")}
                        for c in info.get("chapters") or []]
    return meta


def meta_text(meta, fmt_dur):
    lines = [meta.get("title", ""), meta.get("webpage_url", ""), ""]
    for label, key in (("کانال", "channel"), ("تاریخ انتشار", "upload_date"),
                       ("بازدید", "view_count"), ("لایک", "like_count")):
        if meta.get(key) is not None:
            lines.append(f"{label}: {meta[key]}")
    if meta.get("duration"):
        lines.append("مدت: " + fmt_dur(meta["duration"]))
    if meta.get("tags"):
        lines.append("برچسب‌ها: " + ", ".join(meta["tags"]))
    if meta.get("chapters"):
        lines.append("\nفصل‌ها:\n" + chapters_text(meta, fmt_dur))
    lines.append("\nتوضیحات:\n" + meta.get("description", "-"))
    return "\n".join(lines)


def chapters_text(meta, fmt_dur):
    return "\n".join(f"{fmt_dur(c['start'])} {c['title'] or ''}".rstrip() for c in meta.get("chapters") or [])


def meta_json(meta):
    return json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8")


# ------------------------------ کاور ------------------------------

def thumb_candidates(info):
    """آدرس‌های کاور یوتیوب از بهترین به ضعیف‌ترین (فقط ytimg)."""
    urls = []
    if info.get("id"):
        urls.append(f"https://i.ytimg.com/vi/{info['id']}/maxresdefault.jpg")
    urls += [t.get("url") for t in reversed(info.get("thumbnails") or [])]
    if info.get("thumbnail"):
        urls.append(info["thumbnail"])
    out = []
    for u in urls:
        p = urlparse(u or "")
        if p.scheme == "https" and (p.hostname or "").endswith(".ytimg.com") and u not in out:
            out.append(u)
    return out[:8]


def fetch_thumb(urls):
    """(bytes, پسوند) اولین کاوری که واقعاً وجود دارد؛ وگرنه None."""
    for url in urls:
        try:
            with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                data = r.read(10 * 1024 * 1024)
        except Exception:
            continue
        ext = "webp" if data[8:12] == b"WEBP" else "png" if data[:4] == b"\x89PNG" else "jpg"
        if len(data) > 2000:
            return data, ext
    return None
