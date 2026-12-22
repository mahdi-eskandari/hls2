"""
linkpanel.py — پنل ابزارهای هر لینک (یوتیوب، اینستاگرام و بخش ویژه).
کنار فایل بات و downloader.py قرار می‌گیرد.

جریان کار: کاربر لینک را می‌فرستد → لینک خوانده می‌شود → پنل تنظیمات نمایش داده می‌شود.
"""
import asyncio
import copy
import inspect
import io
import json
import os
import uuid
from urllib.parse import parse_qs, urlparse

from telegram import (
    InlineKeyboardButton as Btn,
    InlineKeyboardMarkup as Markup,
    InputFile,
    InputMediaPhoto,
)

import ytpro

B = None          # ماژول بات
PANELS = {}       # pid -> panel
WAIT = {}         # chat_id -> (pid, نوع ورودی)
JOBS = {}         # key -> spec
PAGE = 8          # ویدیو در هر صفحه از پلی‌لیست

# رنگ دکمه (style) از نسخه‌ی ۲۲.۷ کتابخانه و کلاینت‌های بعد از فوریه ۲۰۲۶ پشتیبانی می‌شود
try:
    BTN_STYLE = "style" in inspect.signature(Btn.__init__).parameters
except (TypeError, ValueError):
    BTN_STYLE = False

SEND = {
    "send_as": ("ارسال به صورت", {"video": "ویدیو", "file": "فایل"}),
    "compress": ("فشرده‌سازی", {"off": "خاموش", "auto": "تا ۵۰MB", "720": "720p", "480": "480p"}),
    "toolarge": ("اگر بزرگ‌تر از ۵۰MB", {"ask": "بپرس", "compress": "فشرده", "split": "تقسیم"}),
}


def init(bot_module):
    global B
    B = bot_module


def engine():
    import downloader as d
    return d


# ------------------------------- Worker --------------------------------

def runner(url, env, default_code):
    """اگر کار از پنل آمده باشد worker را اجرا می‌کند، وگرنه همان downloader.main()."""
    key = urlparse(url).fragment
    if not key.startswith("job=") or key[4:] not in JOBS:
        return default_code
    env["DL_JOB"] = json.dumps(JOBS[key[4:]])
    here = os.path.dirname(os.path.abspath(__file__))
    return f"import sys; sys.path.insert(0, {here!r}); import linkpanel; linkpanel.worker()"


def overrides(url):
    key = urlparse(url).fragment
    return JOBS.get(key[4:], {}).get("send", {}) if key.startswith("job=") else {}


def worker():
    spec = json.loads(os.environ["DL_JOB"])
    try:
        _work_site(spec)
    except Exception as e:
        print("Note: خطا: " + " ".join(str(e).split())[:110])
        raise


def ydl_base(url):
    """کوکی‌ها مثل خود downloader."""
    d = engine()
    host = (urlparse(url).hostname or "").lower()
    opts = {"noplaylist": True, "retries": 5, "quiet": True, "no_warnings": True}
    if "youtu" in host:
        profiles = d._find_youtube_profile()
        opts.update({"cookiesfrombrowser": ("firefox", profiles[0])} if profiles
                    else d._cookie_file_only("youtube"))
        # یوتیوب بدون یک موتور JavaScript بخشی از فرمت‌ها را نمی‌دهد
        opts["js_runtimes"] = {"deno": {}, "node": {}}
    else:
        for site in ("instagram", "pornhub"):
            if site in host:
                opts.update(d._cookie_opts(site))
    return opts


def extract(url, flat=False, start=1):
    d = engine()
    opts = ydl_base(url)
    if flat:
        size = list_size()
        opts.update(noplaylist=False, extract_flat="in_playlist",
                    playliststart=start, playlistend=start + size - 1)
    try:
        with d.yt_dlp.YoutubeDL(opts) as y:
            return y.extract_info(url, download=False)
    except Exception as e:
        if "cookie" not in str(e).lower():
            raise
        opts.pop("cookiesfrombrowser", None)
        with d.yt_dlp.YoutubeDL(opts) as y:
            return y.extract_info(url, download=False)


def list_size():
    return max(2, int(os.environ.get("PLAYLIST_MAX", "50")))


def _work_site(spec):
    d = engine()
    url, h = spec["url"], spec.get("h")
    opts = ydl_base(url)
    opts.update(quiet=False, outtmpl="%(title).80s.%(ext)s", merge_output_format="mp4",
                fragment_retries=10, concurrent_fragment_downloads=4)
    limit = f"[height<={h}]" if h else ""
    opts["format"] = f"bestvideo{limit}+bestaudio/best{limit}/best"
    if spec.get("audio_only"):
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]
    if spec.get("sub"):
        opts.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=[spec["sub"]])
        opts.setdefault("postprocessors", []).append(
            {"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"})
    if spec.get("range"):
        a, z = d._parse_time_range(spec["range"])
        opts["download_ranges"] = d.yt_dlp.utils.download_range_func(None, [(a, z)])
    d._locate_ffmpeg(opts)
    print(f"Video: {spec.get('title', 'video')}", flush=True)
    with d.yt_dlp.YoutubeDL(opts) as y:
        y.download([url])


# ------------------------------ نمایش پنل ------------------------------

def new_panel(chat_id, uid, url):
    mine = [k for k, p in PANELS.items() if p["chat"] == chat_id]
    for k in mine[:-9]:
        PANELS.pop(k, None)
    pid = uuid.uuid4().hex[:6]
    PANELS[pid] = {"id": pid, "chat": chat_id, "uid": uid, "url": url, "kind": "site",
                   "title": "", "opt": {"send": {}}, "page": 0, "sel": set()}
    return PANELS[pid]


def b(p, label, *cmd, style=None):
    data = ":".join(["lp", p["id"], *map(str, cmd)])
    if style and BTN_STYLE:
        return Btn(label[:60], callback_data=data, style=style)
    return Btn(label[:60], callback_data=data)


def rows(buttons, n=2):
    return [buttons[i:i + n] for i in range(0, len(buttons), n)]


def mark(on, label):
    return ("✅ " if on else "") + label


def head(p):
    o = p["opt"]
    chosen = ["کیفیت: " + (f"{o['h']}p" if o.get("h") else "بهترین")]
    if o.get("audio_only"):
        chosen.append("🎵 فقط صدا")
    if o.get("range"):
        chosen.append("⏱ " + o["range"])
    if o.get("sub"):
        chosen.append(f"💬 زیرنویس: {o['sub']}")
    lines = [f"🎬 {p['title'][:150]}", p.get("info", ""), ""] + chosen
    return "\n".join(x for x in lines if x is not None)[:900]


def main_menu(p):
    o = p["opt"]
    btns = [b(p, "🎛 کیفیت", "m", "q"), b(p, "⏱ برش", "m", "cut"),
            b(p, mark(o.get("audio_only"), "🎵 استخراج صدا"), "audio"),
            b(p, "💬 زیرنویس", "m", "sub")]
    if p.get("chapters"):
        btns.append(b(p, "📑 بخش‌ها", "m", "ch"))
    if p.get("can_list"):
        btns.append(b(p, "📂 پلی‌لیست / کانال", "list"))
    if p.get("thumb"):
        btns.append(b(p, "🖼 دانلود کاور", "thumb"))
    btns.append(b(p, "⚙️ نحوه ارسال", "m", "send"))
    return rows(btns) + [[b(p, "⬇️ شروع دانلود", "go")], [b(p, "✖️ بستن", "close")]]


def sub_menu(p, name):
    """برمی‌گرداند (متن اضافه، ردیف‌ها)."""
    o, back = p["opt"], [b(p, "⬅️ برگشت", "m", "main")]
    r, text = [], ""
    if name == "q":
        r = [[b(p, mark(not o.get("h"), "⭐ بهترین"), "set", "h", 0)]]
        r += [[b(p, mark(o.get("h") == h, f"{h}p  {size}"), "set", "h", h)]
              for h, size in p["heights"][:10]]
    elif name == "cut":
        text = "بازه‌ی برش:"
        r = [[b(p, "✏️ وارد کردن زمان", "ask", "range")],
             [b(p, "🗑 کل ویدیو", "set", "range", 0)]]
    elif name == "sub":
        r = rows([b(p, mark(o.get("sub") == x, x), "set", "sub", x) for x in p["subs"]], 3)
        r.append([b(p, "🚫 بدون زیرنویس", "set", "sub", 0)])
        text = "زبان زیرنویس (فایل SRT):" if p["subs"] else "زیرنویسی پیدا نشد."
    elif name == "ch":
        r = [[b(p, f"{c[0]}", "chap", i)] for i, c in enumerate(p["chapters"][:20])]
        text = "کدام بخش دانلود شود؟"
    elif name == "send":
        r = [[b(p, f"{title}: {vals.get(o['send'].get(k), 'طبق تنظیمات')}", "m", "s_" + k)]
             for k, (title, vals) in SEND.items()]
    elif name.startswith("s_"):
        k = name[2:]
        title, vals = SEND[k]
        text = title + ":"
        r = [[b(p, mark(o["send"].get(k) == v, label), "send", k, v)] for v, label in vals.items()]
        back = [b(p, "⬅️ برگشت", "m", "send")]
    return text, r + [back]


async def render(q, p, extra="", keyboard=None):
    text = head(p) + ("\n\n" + extra if extra else "")
    markup = Markup(keyboard or main_menu(p))
    try:
        if q.message.photo:
            await q.edit_message_caption(caption=text[:1024], reply_markup=markup)
        else:
            await q.edit_message_text(text[:4000], reply_markup=markup)
    except Exception:
        pass


async def post(bot, p):
    """پنل را به صورت پیام جدید می‌فرستد (با عکس اگر داشته باشد)."""
    markup = Markup(main_menu(p))
    if p.get("thumb"):
        try:
            await bot.send_photo(p["chat"], p["thumb"], caption=head(p)[:1024], reply_markup=markup)
            return
        except Exception:
            pass
    await bot.send_message(p["chat"], head(p)[:4000], reply_markup=markup)


# ------------------------------ خواندن لینک ----------------------------

def probe_site(p):
    d = engine()
    info = extract(p["url"])
    if info.get("entries"):
        raise ValueError("multi")
    sizes = d._size_by_height(info)
    heights = sorted({f["height"] for f in info.get("formats") or []
                      if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
    subs = list(info.get("subtitles") or {})
    auto = [x for x in info.get("automatic_captions") or {} if x in ("fa", "en", info.get("language"))]
    views = info.get("view_count")
    parts = [info.get("channel") or info.get("uploader"),
             "⏱ " + d._fmt_dur(info.get("duration")),
             f"👁 {views:,}" if views else None]
    p.update(
        title=info.get("title") or "video", info=" • ".join(x for x in parts if x),
        thumb=info.get("thumbnail"), subs=(subs + [x for x in auto if x not in subs])[:15],
        heights=[(h, d._fmt_size(sizes.get(h))) for h in heights],
        chapters=[(f"{c.get('title', '')[:40]} [{d._fmt_dur(c.get('start_time'))}]",
                   c["start_time"], c["end_time"]) for c in info.get("chapters") or []],
        channel=info.get("channel_url"),
        duration=info.get("duration"), meta=ytpro.metadata(info),
        fmts=ytpro.compact_formats(info), thumbs=ytpro.thumb_candidates(info),
        can_list=bool(info.get("channel_url") and "youtu" in p["url"]))
    p["msubs"], p["asubs"] = ytpro.sub_langs(info)
    p["alangs"] = ytpro.audio_langs(p["fmts"])


async def open_link(bot, p):
    """لینک را می‌خواند و سپس پنل را می‌فرستد."""
    wait = await bot.send_message(p["chat"], "🔎 در حال خواندن لینک…")
    try:
        await asyncio.to_thread(probe_site, p)
    except Exception as e:
        keys = [[b(p, "⬇️ دانلود عادی", "plain")]]
        print("probe failed:", p["url"], str(e)[:300])
        await wait.edit_text("⚠️ لینک خوانده نشد.\n" + ytpro.friendly_error(e),
                             reply_markup=Markup(keys))
        return False
    await wait.delete()
    await post(bot, p)
    return True


# ------------------------------- پلی‌لیست ------------------------------

def list_text(p):
    items = p["items"]
    pages = max(1, (len(items) - 1) // PAGE + 1)
    total = p.get("list_total")
    count = f"نمایش {len(items)} از {total} ویدیو" if total and total > len(items) else f"{len(items)} ویدیو"
    head = f"📂 {(p.get('list_title') or 'پلی‌لیست')[:100]}\n"
    if pages > 1:
        head += f"{count} • صفحه {p['page'] + 1} از {pages}\n"
    else:
        head += count + "\n"
    hint = "روی هر ویدیو بزن تا انتخاب شود و جزئیات و پوسترش را ببینی؛ برای لغو دوباره بزن."
    return head + (hint if BTN_STYLE else hint[:-1] + " (نشان ●).")


def list_view(p):
    items = p["items"]
    pages = max(1, (len(items) - 1) // PAGE + 1)
    page = max(0, min(p["page"], pages - 1))
    p["page"] = page
    r = []
    for i in range(page * PAGE, min(len(items), (page + 1) * PAGE)):
        dur = items[i].get("duration")
        tail = f" • {engine()._fmt_dur(dur)}" if dur else ""
        title = " ".join(str(items[i].get("title") or "?").split())[:40]
        label = f"{i + 1}. {title}{tail}"
        on = i in p["sel"]
        if on and not BTN_STYLE:
            label = "● " + label
        r.append([b(p, label, "tick", i, style="success" if on else None)])
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(b(p, "صفحه قبل", "page", page - 1))
        if page < pages - 1:
            nav.append(b(p, "صفحه بعد", "page", page + 1))
        r.append(nav)
    count = len(p["sel"])
    if count:
        r.append([b(p, f"⬇️ دانلود {count} ویدیو", "dl", style="success")])
    else:
        r.append([b(p, f"⬇️ دانلود همه ({len(items)} ویدیو)", "dl", style="primary")])
    r.append([b(p, "بستن", "close", style="danger")])
    return Markup(r)


async def refresh_list(q, p):
    try:
        await q.edit_message_text(list_text(p), reply_markup=list_view(p))
    except Exception:
        pass


def detail_caption(info):
    d = engine()
    title = " ".join(str(info.get("title") or "ویدیو").split())[:140]
    author = info.get("channel") or info.get("uploader") or info.get("creator") or ""
    dur = info.get("duration")
    views = info.get("view_count")
    meta = []
    if author:
        meta.append(str(author))
    if dur:
        meta.append("⏱ " + d._fmt_dur(dur))
    if views:
        meta.append(f"👁 {views:,}")

    sizes = d._size_by_height(info) or {}
    if not sizes:  # پشتیبان برای سایت‌هایی مثل اینستاگرام که اندازه در فرمت متفاوت می‌آید
        for f in info.get("formats") or []:
            h = f.get("height")
            sz = f.get("filesize") or f.get("filesize_approx")
            if h and sz:
                sizes[h] = max(sizes.get(h, 0), sz)
    best_h = max(sizes) if sizes else None
    size_txt = d._fmt_size(sizes.get(best_h)) if best_h else "نامشخص"
    if size_txt == "?":
        size_txt = "نامشخص"
    quality = f"بالاترین ({best_h}p)" if best_h else "بالاترین"

    lines = [f"🎬 {title}"]
    if meta:
        lines.append(" • ".join(meta))
    lines += ["", "فرمت: 🎬 MP4", f"کیفیت: {quality}", f"حجم تقریبی: {size_txt}"]
    return "\n".join(lines)[:1020]


def detail_thumb_urls(info):
    urls = ytpro.thumb_candidates(info) if info.get("id") else []
    if info.get("thumbnail"):
        urls.append(info["thumbnail"])
    urls += [t.get("url") for t in reversed(info.get("thumbnails") or []) if t.get("url")]
    out = []
    for u in urls:
        if u and u.startswith("http") and u not in out:
            out.append(u)
    return out[:8]


async def render_detail(bot, p, caption, poster, thumb_url):
    """یک کارت جزئیات در چت نگه می‌دارد و با هر انتخاب به‌روزش می‌کند (هم عکس هم متن)."""
    msg_id = p.get("detail_msg_id")
    photo_ready = bool(poster or thumb_url)
    if msg_id and bool(p.get("detail_is_photo")) == photo_ready:
        try:
            if photo_ready:
                if poster:
                    data, ext = poster
                    media = InputMediaPhoto(
                        media=InputFile(io.BytesIO(data), filename=f"poster.{ext}"), caption=caption)
                else:
                    media = InputMediaPhoto(media=thumb_url, caption=caption)
                await bot.edit_message_media(chat_id=p["chat"], message_id=msg_id, media=media)
            else:
                await bot.edit_message_text(chat_id=p["chat"], message_id=msg_id, text=caption)
            return
        except Exception:
            pass

    # اگر ویرایش ممکن نبود، کارت قبلی پاک می‌شود تا همیشه فقط یک کارت جزئیات در چت بماند
    if msg_id:
        try:
            await bot.delete_message(chat_id=p["chat"], message_id=msg_id)
        except Exception:
            pass
        p["detail_msg_id"] = None

    if poster:
        try:
            data, ext = poster
            m = await bot.send_photo(p["chat"], InputFile(io.BytesIO(data), filename=f"poster.{ext}"),
                                     caption=caption)
            p["detail_msg_id"], p["detail_is_photo"] = m.message_id, True
            return
        except Exception:
            pass
    if thumb_url:
        try:
            m = await bot.send_photo(p["chat"], thumb_url, caption=caption)
            p["detail_msg_id"], p["detail_is_photo"] = m.message_id, True
            return
        except Exception:
            pass
    m = await bot.send_message(p["chat"], caption)
    p["detail_msg_id"], p["detail_is_photo"] = m.message_id, False


async def show_item_details(bot, p, idx):
    """جزئیات کامل و پوستر ویدیوی انتخاب‌شده را برای یوتیوب/اینستاگرام می‌خواند و نشان می‌دهد."""
    if not (0 <= idx < len(p.get("items", []))):
        return
    p["detail_idx"] = idx
    cache = p.setdefault("detail_cache", {})
    if idx in cache:
        caption, poster, thumb_url = cache[idx]
    else:
        url = video_url(p["items"][idx])
        try:
            info = await asyncio.to_thread(extract, url, False)
            caption = detail_caption(info)
            poster = await asyncio.to_thread(ytpro.fetch_thumb, detail_thumb_urls(info))
            thumb_url = info.get("thumbnail")
        except Exception as e:
            print("detail failed:", url, str(e)[:200])
            if p.get("detail_idx") == idx:
                await bot.send_message(p["chat"], "⚠️ جزئیات این ویدیو خوانده نشد.\n" + ytpro.friendly_error(e))
            return
        if len(cache) >= 20:
            cache.pop(next(iter(cache)))
        cache[idx] = (caption, poster, thumb_url)
    # اگر کاربر در همین فاصله روی ویدیوی دیگری زده باشد، کارت قبلی را دوباره نکشیم جلو
    if p.get("detail_idx") != idx:
        return
    await render_detail(bot, p, caption, poster, thumb_url)


def quality_keys(p):
    keys = [[b(p, x, "all", h) for x, h in
             (("⭐ بهترین", 0), ("1080p", 1080), ("720p", 720), ("480p", 480))],
            [b(p, "🎵 فقط صدا", "all", "audio")]]
    return Markup(keys)


def video_url(entry):
    u = entry.get("webpage_url") or entry.get("url") or ""
    return u if u.startswith("http") else "https://www.youtube.com/watch?v=" + entry["id"]


def _entries(info):
    return [e for e in info.get("entries") or []
            if e and e.get("title") not in ("[Private video]", "[Deleted video]")]


async def open_list(bot, p):
    lst = (parse_qs(urlparse(p["url"]).query).get("list") or [""])[0]
    if lst and not lst.startswith(("RD", "UL")):
        target = "https://www.youtube.com/playlist?list=" + lst
    elif p.get("channel"):
        target = ytpro.channel_target(p["channel"])
    elif urlparse(p["url"]).path.startswith("/playlist"):
        target = p["url"]
    else:
        target = ytpro.channel_target(p["url"])
    wait = await bot.send_message(p["chat"], "🔎 در حال خواندن لیست…")
    try:
        info = await asyncio.to_thread(extract, target, True)
        items = _entries(info)
        if not items:
            raise ValueError("empty list")
    except Exception as e:
        print("list failed:", target, str(e)[:300])
        await wait.edit_text("⚠️ لیست خوانده نشد.\n" + ytpro.friendly_error(e))
        return
    p.update(items=items, page=0, sel=set(), list_url=target,
             list_title=info.get("title") or "Playlist",
             list_total=info.get("playlist_count") or info.get("playlist_nentries"))
    await wait.delete()
    await bot.send_message(p["chat"], list_text(p), reply_markup=list_view(p))


# ------------------------------- دانلود --------------------------------

def new_job(spec):
    key = uuid.uuid4().hex[:8]
    JOBS[key] = spec
    return spec["url"].split("#")[0] + "#job=" + key


def can_batch(uid):
    """ytplan این را برای کاربران رایگان محدود می‌کند."""
    return True


async def submit_many(bot, chat_id, u, specs):
    async def reply(text):
        await bot.send_message(chat_id, text)

    await B.submit(bot, chat_id, u, [new_job(s) for s in specs], reply)


def make_spec(opt, url, title):
    # کپی عمیق: worker تنظیمات ارسال را تغییر می‌دهد و نباید روی پنل اثر بگذارد
    return {**copy.deepcopy(opt), "kind": "site", "url": url, "title": title, "mode": "download"}


async def start(bot, p, u, url, title):
    await submit_many(bot, p["chat"], u, [make_spec(p["opt"], url, title)])


async def send_thumb(bot, p):
    got = await asyncio.to_thread(ytpro.fetch_thumb, p.get("thumbs") or [])
    if got:
        data, ext = got
        name = (ytpro.clean_filename(p["title"], 120) or "thumbnail") + "." + ext
        await bot.send_document(p["chat"], io.BytesIO(data), filename=name)
        return
    try:
        await bot.send_document(p["chat"], p["thumb"])
    except Exception:
        await bot.send_message(p["chat"], p["thumb"])


async def send_meta(bot, p):
    d, meta = engine(), p["meta"]
    name = ytpro.clean_filename(p["title"], 100) or "video"
    text = ytpro.meta_text(meta, d._fmt_dur)
    await bot.send_document(p["chat"], io.BytesIO(text.encode("utf-8")), filename=name + ".txt")
    await bot.send_document(p["chat"], io.BytesIO(ytpro.meta_json(meta)), filename=name + ".json")


# ------------------------------- ورودی‌ها ------------------------------

async def on_button(update, context, u):
    q = update.callback_query
    data, chat_id, bot = q.data or "", q.message.chat_id, context.bot

    if not data.startswith("lp:"):
        return False
    _, pid, cmd, *args = data.split(":")
    p = PANELS.get(pid)
    if not p or p["chat"] != chat_id or p["uid"] != u["uid"]:
        await q.answer("این پنل قدیمی است؛ لینک را دوباره بفرست.", show_alert=True)
        return True
    await q.answer()
    o = p["opt"]

    if cmd == "m":
        if args[0] == "main":
            await render(q, p)
        else:
            text, keys = sub_menu(p, args[0])
            await render(q, p, text, keys)
    elif cmd == "set":
        key, val = args[0], ":".join(args[1:])
        if val == "0":
            o.pop(key, None)
        else:
            o[key] = int(val) if key == "h" else val
        await render(q, p)
    elif cmd == "audio":
        o["audio_only"] = not o.get("audio_only")
        await render(q, p)
    elif cmd == "send":
        o["send"][args[0]] = args[1]
        text, keys = sub_menu(p, "send")
        await render(q, p, text, keys)
    elif cmd == "chap":
        _, a, z = p["chapters"][int(args[0])]
        o["range"] = f"{a}-{z}"
        await render(q, p)
    elif cmd == "ask":
        what = args[0] if args else "range"
        WAIT[chat_id] = (pid, what)
        await bot.send_message(chat_id, "نام دلخواه فایل را بفرست (بدون پسوند):" if what == "name"
                               else "بازه را بفرست، مثلاً 2:00-5:00")
    elif cmd == "thumb":
        B.spawn(send_thumb(bot, p))
    elif cmd == "meta":
        B.spawn(send_meta(bot, p))
    elif cmd == "sublang":
        o["sub"], o["subauto"] = args[1], args[0] == "a"
        await render(q, p)
    elif cmd == "nosub":
        for k in ("sub", "subauto", "subonly"):
            o.pop(k, None)
        await render(q, p)
    elif cmd in ("subonly", "precise"):
        o[cmd] = not o.get(cmd)
        await render(q, p)
    elif cmd == "list":
        B.spawn(open_list(bot, p))
    elif cmd in ("page", "tick"):
        idx = None
        if cmd == "page":
            p["page"] = int(args[0])
        else:
            idx = int(args[0])
            if 0 <= idx < len(p["items"]):
                p["sel"] ^= {idx}
        await refresh_list(q, p)
        if idx is not None and 0 <= idx < len(p["items"]):
            B.spawn(show_item_details(bot, p, idx))
    elif cmd == "dl":
        n = len(p["sel"]) or len(p["items"])
        await bot.send_message(chat_id, f"{n} ویدیو. با چه کیفیتی؟",
                               reply_markup=quality_keys(p))
    elif cmd == "all":
        opt = {"send": {}}
        if args[0] == "audio":
            opt["audio_only"] = True
        elif args[0] != "0":
            opt["h"] = int(args[0])
        if p.get("batch"):                      # چند لینک
            entries = [(x, "") for x in p["batch"]]
        else:                                   # پلی‌لیست / کانال
            chosen = p["sel"] or set(range(len(p["items"])))
            entries = [(video_url(e), e.get("title") or "video")
                       for i, e in enumerate(p["items"]) if i in chosen]
        specs = []
        for url, title in entries:
            if not await B.check_url(u, url):
                specs.append(make_spec(opt, url, title))
        try:
            await q.message.delete()            # جلوی شروع دوباره با دوبار زدن
        except Exception:
            pass
        await submit_many(bot, chat_id, u, specs)
    elif cmd == "plain":
        async def reply(text):
            await bot.send_message(chat_id, text)
        await B.submit(bot, chat_id, u, [p["url"]], reply)
    elif cmd == "go":
        await start(bot, p, u, p["url"], p["title"])
    elif cmd == "close":
        if p.get("detail_msg_id"):
            try:
                await bot.delete_message(chat_id=chat_id, message_id=p["detail_msg_id"])
            except Exception:
                pass
            p["detail_msg_id"] = None
        await q.message.delete()
    return True


async def on_text(update, context, u, text):
    """True یعنی پیام همین‌جا رسیدگی شد."""
    chat_id, bot = update.effective_chat.id, context.bot
    urls = B.extract_urls(text)

    if chat_id in WAIT and not urls:
        pid, what = WAIT.pop(chat_id)
        target = PANELS.get(pid)
        if not target:
            return False
        value = text.strip()
        if what == "name":
            value = ytpro.clean_filename(value)
            error = None if value else "❌ این نام قابل استفاده نیست؛ نام دیگری بفرست."
        else:
            error = None
            try:
                a, z = engine()._parse_time_range(text)
                total = target.get("duration")
                if not 0 <= a < z or (total and a >= total):
                    raise ValueError
            except (ValueError, TypeError):
                error = "❌ بازه نادرست است. مثال: 2:00-5:00 (باید داخل مدت ویدیو باشد)"
        if error:
            WAIT[chat_id] = (pid, what)
            await bot.send_message(chat_id, error)
            return True
        target["opt"][what] = value
        await post(bot, target)
        return True

    # اگر کنار لینک‌ها لینک تبلیغاتی و نامربوط هم بود، فقط پشتیبانی‌شده‌ها
    supported = [x for x in urls if B.is_supported((urlparse(x).hostname or "").lower())]
    urls = supported or urls

    if len(urls) > 1 and can_batch(u["uid"]) and all(
            ytpro.is_yt(x) and not ytpro.is_list_url(x) for x in urls):
        p = new_panel(chat_id, u["uid"], urls[0])
        p["batch"] = urls[:list_size()]
        await update.message.reply_text(f"🔗 {len(p['batch'])} لینک دریافت شد. با چه کیفیتی؟",
                                        reply_markup=quality_keys(p))
        return True

    if len(urls) != 1:
        if urls and supported:
            await B.submit(bot, chat_id, u, urls, update.message.reply_text)
            return True
        return False            # متن معمولی → رفتار قبلی بات
    WAIT.pop(chat_id, None)
    url = urls[0].split("#")[0]
    host = (urlparse(url).hostname or "").lower()
    if "beeg" in host:
        return False            # Beeg مسیر مخصوص خودش را دارد
    error = await B.check_url(u, url)
    if error:
        await update.message.reply_text(B.T(B.ulang(u), error))
        return True

    p = new_panel(chat_id, u["uid"], url)
    B.spawn(open_list(bot, p) if ytpro.is_list_url(url) else open_link(bot, p))
    return True
