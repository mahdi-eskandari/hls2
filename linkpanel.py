# """
# linkpanel.py — پنل ابزارهای هر لینک + ابزارهای HLS برای بات.
# کنار فایل بات و downloader.py قرار می‌گیرد.
# """
# import asyncio
# import ipaddress
# import json
# import os
# import re
# import socket
# import sys
# import uuid
# from urllib.parse import parse_qs, urlparse

# from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

# B = None          # ماژول بات
# PANELS = {}       # pid -> panel
# ADV = {}          # chat_id -> پیش‌تنظیم ابزار استریم
# WAIT = {}         # chat_id -> (pid | None, نوع ورودی)
# JOBS = {}         # key -> spec
# PAGE = 8

# TOOLS = {"m3u8": "🔗 M3U8 Downloader", "analyze": "🔍 HLS Analyzer",
#          "quality": "🎛 Quality Selector", "subs": "🎚 Audio & Subtitle",
#          "range": "⏱ Time Range", "inspect": "🧪 Stream Inspector"}
# ABOUT = {
#     "m3u8": "دانلود کامل استریم (موازی، با Retry و تشخیص سگمنت خراب).",
#     "analyze": "گزارش کیفیت‌ها، Codec، صدا، زیرنویس و نوع Playlist.",
#     "quality": "انتخاب کیفیت. می‌توانی از قبل کیفیت دلخواه را تعیین کنی.",
#     "subs": "انتخاب ترک‌های صدا و زیرنویس و نوع خروجی.",
#     "range": "دانلود فقط یک بازه. بازه را الان یا بعد از لینک وارد کن.",
#     "inspect": "بررسی سالم بودن Playlist و سگمنت‌ها قبل از دانلود.",
# }
# OUT = {"mp4": "🎬 یک MP4 با همه ترک‌ها", "sep": "📦 فایل‌های جدا",
#        "audio": "🎵 فقط صدا", "subs": "💬 فقط زیرنویس"}
# SEND = {
#     "send_as": ("ارسال به صورت", {"video": "ویدیو", "file": "فایل"}),
#     "compress": ("فشرده‌سازی", {"off": "خاموش", "auto": "تا ۵۰MB", "720": "720p", "480": "480p"}),
#     "toolarge": ("اگر بزرگ‌تر از ۵۰MB", {"ask": "بپرس", "compress": "فشرده", "split": "تقسیم"}),
# }


# def init(bot_module):
#     global B
#     B = bot_module


# # ------------------------------ موتور HLS ------------------------------

# def engine():
#     """downloader را برمی‌گرداند و جلوی خواندن فایل‌های سرور / شبکه داخلی را می‌گیرد."""
#     import downloader as d

#     if getattr(d, "_guarded", False):
#         return d
#     original = d.HlsClient.get

#     def check(url):
#         p = urlparse(url)
#         if p.scheme not in ("http", "https") or not p.hostname:
#             raise d.HlsError("blocked address")
#         if os.environ.get("BLOCK_PRIVATE", "1") == "0":
#             return
#         try:
#             for info in socket.getaddrinfo(p.hostname, None):
#                 if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
#                     raise d.HlsError("blocked address")
#         except OSError:
#             raise d.HlsError("host not found")

#     def safe_get(self, url, *a, **kw):
#         check(url)
#         data, final = original(self, url, *a, **kw)
#         check(final)
#         return data, final

#     d.HlsClient.get, d._guarded = safe_get, True
#     return d


# def client_for(d, spec):
#     headers = {"Referer": spec["referer"]} if spec.get("referer") else {}
#     return d.HlsClient(headers)


# # ------------------------------- Worker --------------------------------

# def runner(url, env, default_code):
#     """اگر کار از پنل آمده باشد worker را اجرا می‌کند، وگرنه همان downloader.main()."""
#     key = urlparse(url).fragment
#     if not key.startswith("job=") or key[4:] not in JOBS:
#         return default_code
#     env["DL_JOB"] = json.dumps(JOBS[key[4:]])
#     here = os.path.dirname(os.path.abspath(__file__))
#     return f"import sys; sys.path.insert(0, {here!r}); import linkpanel; linkpanel.worker()"


# def overrides(url):
#     key = urlparse(url).fragment
#     return JOBS.get(key[4:], {}).get("send", {}) if key.startswith("job=") else {}


# def worker():
#     spec = json.loads(os.environ["DL_JOB"])
#     try:
#         if spec["kind"] == "hls":
#             _work_hls(spec)
#         else:
#             _work_site(spec)
#     except Exception as e:
#         print("Note: خطا: " + " ".join(str(e).split())[:110])
#         raise


# def _work_hls(spec):
#     d = engine()
#     client = client_for(d, spec)
#     master = d._hls_load(client, spec["url"])
#     if spec["mode"] == "inspect":
#         target = d._hls_load(client, master["variants"][0]["url"]) if master["variants"] else master
#         d._hls_health(client, target, 0 if spec.get("all") else 30)
#         return

#     def answer(prompt=""):
#         rules = (("Choose quality", spec.get("q", "1")),
#                  ("One MP4", "2" if spec["out"] == "sep" else "1"),
#                  ("Record how many", spec.get("minutes", "1")),
#                  ("Only a time range", "y" if spec.get("range") else "n"),
#                  ("Time range like", spec.get("range", "")),
#                  ("Frame-accurate", "y" if spec.get("precise") else "n"),
#                  ("Filename", d._safe_name(spec.get("title"), "hls_video")))
#         return str(next((v for k, v in rules if k in prompt), ""))

#     def tracks(master_pl, variant, kind):
#         group = variant["audio" if kind == "AUDIO" else "subs"] if variant else ""
#         items = [m for m in master_pl["media"] if m["type"] == kind and m["url"]
#                  and (not group or m["group"] == group)]
#         wanted = spec.get("audio" if kind == "AUDIO" else "sub")
#         if wanted is None:                      # انتخاب نشده → صدای پیش‌فرض
#             if kind != "AUDIO":
#                 return items if spec["out"] == "subs" else []
#             return [m for m in items if m["default"]][:1] or items[:1]
#         return [m for m in items if f"{m['lang']}|{m['name']}" in wanted]

#     def show(*args, **kw):
#         text = " ".join(str(a) for a in args)
#         m = re.match(r"\r?\[\w+\] (\d+)/(\d+)\s+([\d.]+ \w+)\s+([\d.]+ \w+)/s", text)
#         if m:
#             n, total = int(m.group(1)), int(m.group(2))
#             text = (f"[download] {100 * n / total:.1f}% of ~ {m.group(3)} "
#                     f"at {m.group(4)}/s (frag {n}/{total})")
#         elif re.search(r"Error|Invalid|could not|No separate|No output|دانلود نمی", text):
#             text = "Note: " + " ".join(text.split())[:110]
#         print(text.replace("\r", ""), flush=True)

#     d.input, d.print, d._hls_ask_tracks = answer, show, tracks
#     print(f"Video: {spec.get('title', 'HLS stream')}")
#     action = {"sep": "tracks", "audio": "audio", "subs": "subs"}.get(spec["out"])
#     if not action:
#         action = "range" if spec.get("range") else ("tracks" if spec.get("sub") else "full")
#     d._hls_download(client, master, action)


# def ydl_base(url):
#     """کوکی‌ها مثل خود downloader."""
#     d = engine()
#     host = (urlparse(url).hostname or "").lower()
#     opts = {"noplaylist": True, "retries": 5, "quiet": True, "no_warnings": True}
#     if "youtu" in host:
#         profiles = d._find_youtube_profile()
#         opts.update({"cookiesfrombrowser": ("firefox", profiles[0])} if profiles
#                     else d._cookie_file_only("youtube"))
#     else:
#         for site in ("instagram", "pornhub", "tiktok"):
#             if site in host:
#                 opts.update(d._cookie_file_only(site) if site == "tiktok" else d._cookie_opts(site))
#     return opts


# def extract(url, flat=False):
#     d = engine()
#     opts = ydl_base(url)
#     if flat:
#         opts.update(noplaylist=False, extract_flat="in_playlist",
#                     playlistend=int(os.environ.get("PLAYLIST_MAX", "50")))
#     try:
#         with d.yt_dlp.YoutubeDL(opts) as y:
#             return y.extract_info(url, download=False)
#     except Exception as e:
#         if "cookie" not in str(e).lower():
#             raise
#         opts.pop("cookiesfrombrowser", None)
#         with d.yt_dlp.YoutubeDL(opts) as y:
#             return y.extract_info(url, download=False)


# def _work_site(spec):
#     d = engine()
#     url, h = spec["url"], spec.get("h")
#     opts = ydl_base(url)
#     opts.update(quiet=False, outtmpl="%(title).80s.%(ext)s", merge_output_format="mp4",
#                 fragment_retries=10, concurrent_fragment_downloads=4)
#     limit = f"[height<={h}]" if h else ""
#     opts["format"] = f"bestvideo{limit}+bestaudio/best{limit}/best"
#     if spec.get("audio_only"):
#         opts["format"] = "bestaudio/best"
#         opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]
#     if spec.get("sub"):
#         opts.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=[spec["sub"]])
#         opts.setdefault("postprocessors", []).append(
#             {"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"})
#     if spec.get("range"):
#         a, b = d._parse_time_range(spec["range"])
#         opts["download_ranges"] = d.yt_dlp.utils.download_range_func(None, [(a, b)])
#         opts["force_keyframes_at_cuts"] = bool(spec.get("precise"))
#     d._locate_ffmpeg(opts)
#     print(f"Video: {spec.get('title', 'video')}", flush=True)
#     with d.yt_dlp.YoutubeDL(opts) as y:
#         y.download([url])


# # ------------------------------ نمایش پنل ------------------------------

# def new_panel(chat_id, uid, url, kind):
#     mine = [k for k, p in PANELS.items() if p["chat"] == chat_id]
#     for k in mine[:-9]:
#         PANELS.pop(k, None)
#     pid = uuid.uuid4().hex[:6]
#     PANELS[pid] = {"id": pid, "chat": chat_id, "uid": uid, "url": url, "kind": kind,
#                    "title": "", "opt": {"out": "mp4", "send": {}}, "page": 0, "sel": set()}
#     return PANELS[pid]


# def b(p, label, *cmd):
#     return Btn(label[:60], callback_data=":".join(["lp", p["id"], *map(str, cmd)]))


# def rows(buttons, n=2):
#     return [buttons[i:i + n] for i in range(0, len(buttons), n)]


# def mark(on, label):
#     return ("✅ " if on else "") + label


# def head(p):
#     o = p["opt"]
#     lines = [f"🎬 {p['title'][:150]}", p.get("info", "")]
#     chosen = []
#     if p["kind"] == "hls":
#         v = p["master"]["variants"]
#         if v:
#             chosen.append("کیفیت: " + engine()._hls_vlabel(v[int(o.get("q", 1)) - 1]))
#         chosen.append("خروجی: " + OUT[o["out"]])
#     else:
#         chosen.append("کیفیت: " + (f"{o['h']}p" if o.get("h") else "بهترین"))
#         if o.get("audio_only"):
#             chosen.append("🎵 فقط صدا")
#     if o.get("range"):
#         chosen.append("⏱ " + o["range"] + (" (دقیق)" if o.get("precise") else ""))
#     if o.get("sub"):
#         n = len(o["sub"]) if isinstance(o["sub"], list) else o["sub"]
#         chosen.append(f"💬 زیرنویس: {n}")
#     return "\n".join(x for x in lines + [""] + chosen if x is not None)[:900]


# def main_menu(p):
#     o = p["opt"]
#     btns = [b(p, "🎛 کیفیت", "m", "q"), b(p, "⏱ برش", "m", "cut")]
#     if p["kind"] == "hls":
#         btns += [b(p, "🎚 صدا", "m", "aud"), b(p, "💬 زیرنویس", "m", "sub"),
#                  b(p, "📤 نوع خروجی", "m", "out"), b(p, "🔍 تحلیل", "m", "an"),
#                  b(p, "🧪 بررسی سلامت", "inspect"), b(p, "🌐 Referer", "ask", "referer")]
#         if p.get("live"):
#             btns.append(b(p, f"🔴 ضبط: {o.get('minutes', '1')} دقیقه", "m", "live"))
#     else:
#         btns += [b(p, mark(o.get("audio_only"), "🎵 استخراج صدا"), "audio"),
#                  b(p, "💬 زیرنویس", "m", "sub")]
#         if p.get("chapters"):
#             btns.append(b(p, "📑 بخش‌ها", "m", "ch"))
#         if p.get("can_list"):
#             btns.append(b(p, "📂 پلی‌لیست / کانال", "list"))
#         if p.get("thumb"):
#             btns.append(b(p, "🖼 دانلود کاور", "thumb"))
#     btns.append(b(p, "⚙️ نحوه ارسال", "m", "send"))
#     return rows(btns) + [[b(p, "⬇️ شروع دانلود", "go")], [b(p, "✖️ بستن", "close")]]


# def sub_menu(p, name):
#     """برمی‌گرداند (متن اضافه، ردیف‌ها)."""
#     o, back = p["opt"], [b(p, "⬅️ برگشت", "m", "main")]
#     r, text = [], ""
#     if name == "q":
#         if p["kind"] == "hls":
#             d = engine()
#             r = [[b(p, mark(str(o.get("q", "1")) == str(i), d._hls_vlabel(v)), "set", "q", i)]
#                  for i, v in enumerate(p["master"]["variants"][:12], 1)]
#             text = "کیفیت را انتخاب کن:" if r else "این لینک فقط یک کیفیت دارد."
#         else:
#             r = [[b(p, mark(not o.get("h"), "⭐ بهترین"), "set", "h", 0)]]
#             r += [[b(p, mark(o.get("h") == h, f"{h}p  {size}"), "set", "h", h)]
#                   for h, size in p["heights"][:10]]
#     elif name == "cut":
#         text = "بازه‌ی برش:"
#         r = [[b(p, "✏️ وارد کردن زمان", "ask", "range")],
#              [b(p, mark(o.get("precise"), "🎯 برش دقیق (کندتر)"), "flip", "precise")],
#              [b(p, "🗑 کل ویدیو", "set", "range", 0)]]
#     elif name in ("aud", "sub") and p["kind"] == "hls":
#         kind, key = ("AUDIO", "audio") if name == "aud" else ("SUBTITLES", "sub")
#         p["tracks"] = [m for m in p["master"]["media"] if m["type"] == kind and m["url"]]
#         chosen = o.get(key) or []
#         seen = []
#         for i, m in enumerate(p["tracks"]):
#             tid = f"{m['lang']}|{m['name']}"
#             if tid not in seen:
#                 seen.append(tid)
#                 r.append([b(p, mark(tid in chosen, f"{m['name']} ({m['lang']})"), "track", key, i)])
#         text = "چند مورد را می‌توانی انتخاب کنی:" if r else "ترک جداگانه‌ای وجود ندارد."
#     elif name == "sub":
#         r = rows([b(p, mark(o.get("sub") == x, x), "set", "sub", x) for x in p["subs"]], 3)
#         r.append([b(p, "🚫 بدون زیرنویس", "set", "sub", 0)])
#         text = "زبان زیرنویس (فایل SRT):" if p["subs"] else "زیرنویسی پیدا نشد."
#     elif name == "out":
#         r = [[b(p, mark(o["out"] == k, v), "set", "out", k)] for k, v in OUT.items()]
#     elif name == "live":
#         r = [rows([b(p, f"{m} دقیقه", "set", "minutes", m) for m in (1, 5, 15, 30)], 4)[0]]
#     elif name == "ch":
#         r = [[b(p, f"{c[0]}", "chap", i)] for i, c in enumerate(p["chapters"][:20])]
#         text = "کدام بخش دانلود شود؟"
#     elif name == "an":
#         text = "چه گزارشی؟"
#         r = [[b(p, "📊 کیفیت‌ها و Codec", "an", "v")], [b(p, "🎚 صدا و زیرنویس", "an", "t")],
#              [b(p, "🧩 Playlist و سگمنت‌ها", "an", "s")]]
#     elif name == "send":
#         r = [[b(p, f"{title}: {vals.get(o['send'].get(k), 'طبق تنظیمات')}", "m", "s_" + k)]
#              for k, (title, vals) in SEND.items()]
#     elif name.startswith("s_"):
#         k = name[2:]
#         title, vals = SEND[k]
#         text = title + ":"
#         r = [[b(p, mark(o["send"].get(k) == v, label), "send", k, v)] for v, label in vals.items()]
#         back = [b(p, "⬅️ برگشت", "m", "send")]
#     return text, r + [back]


# async def render(q, p, extra="", keyboard=None):
#     text = head(p) + ("\n\n" + extra if extra else "")
#     markup = Markup(keyboard or main_menu(p))
#     try:
#         if q.message.photo:
#             await q.edit_message_caption(caption=text[:1024], reply_markup=markup)
#         else:
#             await q.edit_message_text(text[:4000], reply_markup=markup)
#     except Exception:
#         pass


# async def post(bot, p):
#     """پنل را به صورت پیام جدید می‌فرستد (با عکس اگر داشته باشد)."""
#     markup = Markup(main_menu(p))
#     if p.get("thumb"):
#         try:
#             await bot.send_photo(p["chat"], p["thumb"], caption=head(p), reply_markup=markup)
#             return
#         except Exception:
#             pass
#     await bot.send_message(p["chat"], head(p), reply_markup=markup)


# # ------------------------------ خواندن لینک ----------------------------

# def probe_hls(p):
#     d = engine()
#     client = client_for(d, p["opt"])
#     master = d._hls_load(client, p["url"])
#     media = d._hls_load(client, master["variants"][0]["url"]) if master["variants"] else master
#     enc, ok = d._hls_encryption(media)
#     name = os.path.splitext(os.path.basename(urlparse(p["url"]).path))[0] or "stream"
#     p.update(master=master, media=media, live=not media["endlist"], title=p["title"] or name,
#              info=f"📡 {d._hls_kind(master)} • ⏱ {d._fmt_dur(d._hls_duration(media))} • 🔐 {enc}")


# def probe_site(p):
#     d = engine()
#     info = extract(p["url"])
#     if info.get("entries"):
#         raise ValueError("multi")
#     sizes = d._size_by_height(info)
#     heights = sorted({f["height"] for f in info.get("formats") or []
#                       if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
#     subs = list(info.get("subtitles") or {})
#     auto = [x for x in info.get("automatic_captions") or {} if x in ("fa", "en", info.get("language"))]
#     views = info.get("view_count")
#     parts = [info.get("channel") or info.get("uploader"),
#              "⏱ " + d._fmt_dur(info.get("duration")),
#              f"👁 {views:,}" if views else None]
#     p.update(
#         title=info.get("title") or "video", info=" • ".join(x for x in parts if x),
#         thumb=info.get("thumbnail"), subs=(subs + [x for x in auto if x not in subs])[:15],
#         heights=[(h, d._fmt_size(sizes.get(h))) for h in heights],
#         chapters=[(f"{c.get('title', '')[:40]} [{d._fmt_dur(c.get('start_time'))}]",
#                    c["start_time"], c["end_time"]) for c in info.get("chapters") or []],
#         channel=info.get("channel_url"),
#         can_list=bool(info.get("channel_url") and "youtu" in p["url"]))


# async def open_link(bot, p):
#     wait = await bot.send_message(p["chat"], "🔎 در حال خواندن لینک…")
#     try:
#         await asyncio.to_thread(probe_hls if p["kind"] == "hls" else probe_site, p)
#     except Exception as e:
#         keys = [[b(p, "🌐 وارد کردن Referer", "ask", "referer")]] if p["kind"] == "hls" \
#             else [[b(p, "⬇️ دانلود عادی", "plain")]]
#         await wait.edit_text("⚠️ لینک خوانده نشد:\n" + str(e)[:200], reply_markup=Markup(keys))
#         return
#     await wait.delete()
#     tool = p.get("tool")
#     if tool == "inspect":
#         await inspect(bot, p)
#     await post(bot, p)
#     if tool == "analyze":
#         await bot.send_message(p["chat"], report(p, "v")[:4000])


# def report(p, part):
#     d, m = engine(), p["master"]
#     if part == "v":
#         lines = [f"📊 نوع: {d._hls_kind(m)} | Variant: {len(m['variants'])}"]
#         for v in m["variants"]:
#             lines.append(f"\n• {d._hls_vlabel(v)}\n  Codec: {d._hls_codecs(v['codecs'])}\n"
#                          f"  Bandwidth: {v['bw']:,} | Audio: {v['audio'] or '-'} | Sub: {v['subs'] or '-'}")
#     elif part == "t":
#         lines = ["🎚 ترک‌ها:"] + [f"• {t['type']} [{t['group']}] {t['name']} ({t['lang']})"
#                                  f"{' ⭐' if t['default'] else ''}" for t in m["media"]]
#     else:
#         pl = p["media"]
#         lines = [f"🧩 {d._hls_kind(pl)}", f"سگمنت‌ها: {len(pl['segments'])}",
#                  f"مدت: {d._fmt_dur(d._hls_duration(pl))}", f"Target: {pl['target']}s",
#                  f"Discontinuity: {pl['discontinuities']}", f"رمزنگاری: {d._hls_encryption(pl)[0]}"]
#     return "\n".join(lines)


# async def inspect(bot, p, full=False):
#     wait = await bot.send_message(p["chat"], "🧪 در حال بررسی سگمنت‌ها…")
#     env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
#     env["DL_JOB"] = json.dumps({"kind": "hls", "mode": "inspect", "url": p["url"],
#                                 "referer": p["opt"].get("referer"), "all": full})
#     here = os.path.dirname(os.path.abspath(__file__))
#     proc = await asyncio.create_subprocess_exec(
#         sys.executable, "-u", "-c",
#         f"import sys; sys.path.insert(0, {here!r}); import linkpanel; linkpanel.worker()",
#         env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
#     try:
#         out, _ = await asyncio.wait_for(proc.communicate(), 600)
#     except asyncio.TimeoutError:
#         proc.kill()
#         out = b"timeout"
#     await wait.edit_text("🧪 Stream Inspector\n" + out.decode("utf-8", "replace")[-3500:])


# # ------------------------------- پلی‌لیست ------------------------------

# def list_view(p):
#     items, page = p["items"], p["page"]
#     r = []
#     for i in range(page * PAGE, min(len(items), (page + 1) * PAGE)):
#         r.append([b(p, items[i].get("title") or "?", "item", i),
#                   b(p, "✅" if i in p["sel"] else "⬜", "tick", i)])
#     pages = (len(items) - 1) // PAGE + 1
#     r.append([b(p, "◀️", "page", max(0, page - 1)), b(p, f"{page + 1}/{pages}", "page", page),
#               b(p, "▶️", "page", min(pages - 1, page + 1))])
#     r.append([b(p, f"⬇️ انتخاب‌شده‌ها ({len(p['sel'])})", "multi"), b(p, "✖️ بستن", "close")])
#     return Markup(r)


# def video_url(entry):
#     u = entry.get("webpage_url") or entry.get("url") or ""
#     return u if u.startswith("http") else "https://www.youtube.com/watch?v=" + entry["id"]


# async def open_list(bot, p):
#     lst = (parse_qs(urlparse(p["url"]).query).get("list") or [""])[0]
#     if lst and not lst.startswith(("RD", "UL")):
#         target = "https://www.youtube.com/playlist?list=" + lst
#     elif p.get("channel"):
#         target = p["channel"].rstrip("/") + "/videos"
#     else:
#         target = p["url"]
#     try:
#         info = await asyncio.to_thread(extract, target, True)
#         items = [e for e in info.get("entries") or [] if e]
#         if not items:
#             raise ValueError("empty list")
#     except Exception as e:
#         await bot.send_message(p["chat"], "⚠️ لیست خوانده نشد: " + str(e)[:200])
#         return
#     p.update(items=items, page=0, sel=set())
#     await bot.send_message(p["chat"], f"📂 {info.get('title', 'Playlist')[:100]}\n"
#                            "روی عنوان بزن تا جزئیات و ابزارها بیاید؛ با ⬜ چندتا انتخاب کن.",
#                            reply_markup=list_view(p))


# # ------------------------------- دانلود --------------------------------

# async def start(bot, p, u, url, title):
#     key = uuid.uuid4().hex[:8]
#     JOBS[key] = {**p["opt"], "kind": p["kind"], "url": url, "title": title, "mode": "download"}

#     async def reply(text):
#         await bot.send_message(p["chat"], text)

#     await B.submit(bot, p["chat"], u, [url.split("#")[0] + "#job=" + key], reply)


# # ------------------------------- ورودی‌ها ------------------------------

# def adv_view(chat_id):
#     a = ADV[chat_id]
#     tool, o = a["tool"], a["opt"]
#     x = lambda label, *cmd: Btn(label, callback_data=":".join(["adv", "o", *cmd]))
#     r = []
#     if tool == "quality":
#         r = [[x(mark(o.get("want") == h, h + "p"), "want", h) for h in ("1080", "720", "480")]]
#     elif tool == "range":
#         r = [[x("✏️ وارد کردن بازه", "range")],
#              [x(mark(o.get("precise"), "🎯 برش دقیق"), "precise")]]
#     elif tool == "subs":
#         r = [[x(mark(o.get("out") == k, v), "out", k)] for k, v in OUT.items()]
#     elif tool == "inspect":
#         r = [[x(mark(o.get("all"), "همه سگمنت‌ها بررسی شوند"), "all")]]
#     r.append([x(mark(o.get("referer"), "🌐 Referer (اختیاری)"), "referer")])
#     r.append([Btn("⬅️ ابزارها", callback_data="adv:open")])
#     chosen = f"\n⏱ {o['range']}" if o.get("range") else ""
#     return f"{TOOLS[tool]}\n{ABOUT[tool]}{chosen}\n\n👇 حالا لینک m3u8 را بفرست.", Markup(r)


# async def on_button(update, context, u):
#     q = update.callback_query
#     data, chat_id, bot = q.data or "", q.message.chat_id, context.bot

#     if data == "adv:open":
#         ADV.pop(chat_id, None)
#         WAIT.pop(chat_id, None)
#         await q.answer()
#         keys = rows([Btn(v, callback_data="adv:t:" + k) for k, v in TOOLS.items()])
#         await bot.send_message(chat_id, "📡 دانلودر استریم پیشرفته\nیک ابزار انتخاب کن:",
#                                reply_markup=Markup(keys + [[Btn("✖️ بستن", callback_data="close")]]))
#         return True

#     if data.startswith("adv:"):
#         parts = data.split(":")
#         await q.answer()
#         if parts[1] == "t":
#             ADV[chat_id] = {"tool": parts[2], "opt": {}}
#         elif chat_id not in ADV:
#             return True
#         else:
#             o, key = ADV[chat_id]["opt"], parts[2]
#             if key in ("range", "referer"):
#                 WAIT[chat_id] = (None, key)
#                 await bot.send_message(chat_id, "بازه را بفرست، مثلاً 1:00-2:30" if key == "range"
#                                        else "آدرس Referer را بفرست:")
#                 return True
#             o[key] = parts[3] if len(parts) > 3 else not o.get(key)
#         text, markup = adv_view(chat_id)
#         if parts[1] == "t":
#             await bot.send_message(chat_id, text, reply_markup=markup)
#         else:
#             await q.edit_message_text(text, reply_markup=markup)
#         return True

#     if not data.startswith("lp:"):
#         return False
#     _, pid, cmd, *args = data.split(":")
#     p = PANELS.get(pid)
#     if not p or p["chat"] != chat_id or p["uid"] != u["uid"]:
#         await q.answer("این پنل قدیمی است؛ لینک را دوباره بفرست.", show_alert=True)
#         return True
#     await q.answer()
#     o = p["opt"]

#     if cmd == "m":
#         if args[0] == "main":
#             await render(q, p)
#         else:
#             text, keys = sub_menu(p, args[0])
#             await render(q, p, text, keys)
#     elif cmd == "set":
#         key, val = args[0], ":".join(args[1:])
#         if val == "0":
#             o.pop(key, None)
#         else:
#             o[key] = int(val) if key == "h" else val
#         await render(q, p)
#     elif cmd == "flip":
#         o[args[0]] = not o.get(args[0])
#         text, keys = sub_menu(p, "cut")
#         await render(q, p, text, keys)
#     elif cmd == "audio":
#         o["audio_only"] = not o.get("audio_only")
#         await render(q, p)
#     elif cmd == "track":
#         key, m = args[0], p["tracks"][int(args[1])]
#         chosen = set(o.get(key) or []) ^ {f"{m['lang']}|{m['name']}"}
#         o[key] = sorted(chosen)
#         if not chosen:
#             o.pop(key)
#         text, keys = sub_menu(p, "aud" if key == "audio" else "sub")
#         await render(q, p, text, keys)
#     elif cmd == "send":
#         o["send"][args[0]] = args[1]
#         text, keys = sub_menu(p, "send")
#         await render(q, p, text, keys)
#     elif cmd == "chap":
#         _, a, z = p["chapters"][int(args[0])]
#         o["range"] = f"{a}-{z}"
#         await render(q, p)
#     elif cmd == "ask":
#         WAIT[chat_id] = (pid, args[0])
#         await bot.send_message(chat_id, "بازه را بفرست، مثلاً 1:00-2:30" if args[0] == "range"
#                                else "آدرس Referer را بفرست:")
#     elif cmd == "an":
#         await bot.send_message(chat_id, report(p, args[0])[:4000])
#     elif cmd == "inspect":
#         B.spawn(inspect(bot, p))
#     elif cmd == "thumb":
#         try:
#             await bot.send_document(chat_id, p["thumb"])
#         except Exception:
#             await bot.send_message(chat_id, p["thumb"])
#     elif cmd == "list":
#         B.spawn(open_list(bot, p))
#     elif cmd in ("page", "tick"):
#         if cmd == "page":
#             p["page"] = int(args[0])
#         else:
#             p["sel"] ^= {int(args[0])}
#         try:
#             await q.edit_message_reply_markup(list_view(p))
#         except Exception:
#             pass
#     elif cmd == "item":
#         url = video_url(p["items"][int(args[0])])
#         if not await B.check_url(u, url):
#             B.spawn(open_link(bot, new_panel(chat_id, u["uid"], url, "site")))
#     elif cmd == "multi":
#         if not p["sel"]:
#             await bot.send_message(chat_id, "حداقل یک ویدیو را انتخاب کن.")
#             return True
#         keys = [[b(p, x, "all", h) for x, h in (("⭐ بهترین", 0), ("720p", 720), ("480p", 480))],
#                 [b(p, "🎵 فقط صدا", "all", "audio")]]
#         await bot.send_message(chat_id, "با چه کیفیتی؟", reply_markup=Markup(keys))
#     elif cmd == "all":
#         o.clear()
#         o.update(out="mp4", send={})
#         if args[0] == "audio":
#             o["audio_only"] = True
#         elif args[0] != "0":
#             o["h"] = int(args[0])
#         for i in sorted(p["sel"]):
#             e = p["items"][i]
#             if not await B.check_url(u, video_url(e)):
#                 await start(bot, p, u, video_url(e), e.get("title") or "video")
#     elif cmd == "plain":
#         async def reply(text):
#             await bot.send_message(chat_id, text)
#         await B.submit(bot, chat_id, u, [p["url"]], reply)
#     elif cmd == "go":
#         await start(bot, p, u, p["url"], p["title"])
#     elif cmd == "close":
#         await q.message.delete()
#     return True


# async def on_text(update, context, u, text):
#     """True یعنی پیام همین‌جا رسیدگی شد."""
#     chat_id, bot = update.effective_chat.id, context.bot
#     urls = B.extract_urls(text)

#     if chat_id in WAIT and not urls:
#         pid, what = WAIT.pop(chat_id)
#         target = PANELS.get(pid) if pid else ADV.get(chat_id)
#         if not target:
#             return False
#         if what == "range":
#             try:
#                 a, z = engine()._parse_time_range(text)
#                 if not 0 <= a < z:
#                     raise ValueError
#             except ValueError:
#                 WAIT[chat_id] = (pid, what)
#                 await bot.send_message(chat_id, "❌ فرمت درست: 1:00-2:30")
#                 return True
#         target["opt"][what] = text.strip()
#         if not pid:
#             view, markup = adv_view(chat_id)
#             await bot.send_message(chat_id, view, reply_markup=markup)
#         elif what == "referer" and "master" not in target:
#             B.spawn(open_link(bot, target))
#         else:
#             await post(bot, target)
#         return True

#     if len(urls) != 1:
#         return False            # متن معمولی یا چند لینک → رفتار قبلی بات
#     WAIT.pop(chat_id, None)
#     url = urls[0].split("#")[0]
#     host = (urlparse(url).hostname or "").lower()
#     adv = ADV.pop(chat_id, None)
#     is_hls = ".m3u8" in url.lower() or bool(adv)
#     if "beeg" in host:
#         return False
#     if adv and "youtu" in host:
#         await update.message.reply_text("❌ ابزارهای استریم فقط برای m3u8 است، نه یوتیوب.")
#         return True
#     error = await B.check_url(u, url)
#     if error:
#         await update.message.reply_text(B.T(B.ulang(u), error))
#         return True

#     p = new_panel(chat_id, u["uid"], url, "hls" if is_hls else "site")
#     if adv:
#         opt = dict(adv["opt"])
#         p["tool"], p["want"] = adv["tool"], opt.pop("want", None)
#         p["opt"].update(opt)

#     async def run():
#         await open_link(bot, p)
#         if p.get("want") and p.get("master"):
#             fits = [i for i, v in enumerate(p["master"]["variants"], 1) if v["h"] <= int(p["want"])]
#             if fits:
#                 p["opt"]["q"] = fits[0]
#                 await bot.send_message(chat_id, f"🎛 کیفیت {p['want']}p انتخاب شد؛ «شروع دانلود» را بزن.")

#     B.spawn(run())
#     return True









































"""
linkpanel.py — پنل ابزارهای هر لینک + ابزارهای HLS برای بات.
کنار فایل بات و downloader.py قرار می‌گیرد.

راهنمای جریان ابزارها (نسخه‌ی اصلاح‌شده):
  ۱) کاربر ابزار را انتخاب می‌کند → بات فقط می‌گوید «لینک را بفرست».
  ۲) کاربر لینک را می‌فرستد → لینک خوانده می‌شود (Probe).
  ۳) بعد از خوانده شدن لینک، پنل کامل + تنظیمات همان ابزار نمایش داده می‌شود.
این ترتیب برای همه‌ی ابزارها و برای لینک‌های عادی سایت‌ها هم یکسان است.
"""
import asyncio
import ssl
ssl._create_default_https_context = ssl._create_unverified_context
import gzip
import asyncio
import gzip
import ipaddress
import json
import os
import re
import socket
import sys
import uuid
from urllib.parse import parse_qs, urlparse

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

B = None          # ماژول بات
PANELS = {}       # pid -> panel
ADV = {}          # chat_id -> ابزار انتخاب‌شده (فقط نام ابزار؛ تنظیمات بعد از خواندن لینک)
WAIT = {}         # chat_id -> (pid | None, نوع ورودی)
JOBS = {}         # key -> spec
PAGE = 8

TOOLS = {"m3u8": "🔗 M3U8 Downloader", "analyze": "🔍 HLS Analyzer",
         "quality": "🎛 Quality Selector", "subs": "🎚 Audio & Subtitle",
         "range": "⏱ Time Range", "inspect": "🧪 Stream Inspector"}
ABOUT = {
    "m3u8": "دانلود کامل استریم (موازی، با Retry و تشخیص سگمنت خراب).",
    "analyze": "گزارش کیفیت‌ها، Codec، صدا، زیرنویس و نوع Playlist.",
    "quality": "انتخاب کیفیت — بعد از خوانده شدن لینک، لیست کیفیت‌ها را می‌بینی.",
    "subs": "انتخاب ترک‌های صدا و زیرنویس و نوع خروجی — بعد از لینک.",
    "range": "دانلود فقط یک بازه — بعد از خوانده شدن لینک، بازه را تعیین کن.",
    "inspect": "بررسی سالم بودن Playlist و سگمنت‌ها قبل از دانلود.",
}
OUT = {"mp4": "🎬 یک MP4 با همه ترک‌ها", "sep": "📦 فایل‌های جدا",
       "audio": "🎵 فقط صدا", "subs": "💬 فقط زیرنویس"}
SEND = {
    "send_as": ("ارسال به صورت", {"video": "ویدیو", "file": "فایل"}),
    "compress": ("فشرده‌سازی", {"off": "خاموش", "auto": "تا ۵۰MB", "720": "720p", "480": "480p"}),
    "toolarge": ("اگر بزرگ‌تر از ۵۰MB", {"ask": "بپرس", "compress": "فشرده", "split": "تقسیم"}),
}


def init(bot_module):
    global B
    B = bot_module


# ------------------------------ موتور HLS ------------------------------

def engine():
    """downloader را برمی‌گرداند و جلوی خواندن فایل‌های سرور / شبکه داخلی را می‌گیرد."""
    import downloader as d
    import ssl
    
    # رفع مشکل SSL certificate
    ssl._create_default_https_context = ssl._create_unverified_context

    if getattr(d, "_guarded", False):
        return d
    original = d.HlsClient.get

    def check(url):
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise d.HlsError("blocked address")
        if os.environ.get("BLOCK_PRIVATE", "1") == "0":
            return
        try:
            ipaddress.ip_address(p.hostname)
            literal = True          # خود لینک IP است
        except ValueError:
            literal = False
        fake_nets = (ipaddress.ip_network("198.18.0.0/15"),
                     ipaddress.ip_network("fc00::/18"))
        try:
            for info in socket.getaddrinfo(p.hostname, None):
                ip = ipaddress.ip_address(info[4][0].split("%")[0])
                if not literal and any(ip in n for n in fake_nets):
                    continue        # IP ساختگی VPN / پروکسی
                if not ip.is_global:
                    raise d.HlsError(f"blocked address ({p.hostname} -> {ip})")
        except OSError:
            raise d.HlsError("host not found")

    def safe_get(self, url, *a, **kw):
        check(url)
        data, final = original(self, url, *a, **kw)
        check(final)
        # خیلی از سرورها با دیدن UA فایرفاکس پلی‌لیست را gzip می‌کنند؛
        # بدون این خط کل بدنه به‌صورت باینری خوانده می‌شد و لینک «خوانده نشد» گزارش می‌شد.
        if isinstance(data, bytes) and data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        return data, final

    d.HlsClient.get, d._guarded = safe_get, True
    return d


def client_for(d, spec):
    headers = {"Referer": spec["referer"]} if spec.get("referer") else {}
    headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    return d.HlsClient(headers)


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
        if spec["kind"] == "hls":
            _work_hls(spec)
        else:
            _work_site(spec)
    except Exception as e:
        print("Note: خطا: " + " ".join(str(e).split())[:110])
        raise


def _work_hls(spec):
    d = engine()
    client = client_for(d, spec)
    master = d._hls_load(client, spec["url"])
    if spec["mode"] == "inspect":
        target = d._hls_load(client, master["variants"][0]["url"]) if master["variants"] else master
        d._hls_health(client, target, 0 if spec.get("all") else 30)
        return

    def answer(prompt=""):
        rules = (("Choose quality", spec.get("q", "1")),
                 ("One MP4", "2" if spec["out"] == "sep" else "1"),
                 ("Record how many", spec.get("minutes", "1") if spec.get("live") else "0"),
                 ("Only a time range", "y" if spec.get("range") else "n"),
                 ("Time range like", spec.get("range", "")),
                 ("Filename", d._safe_name(spec.get("title"), "hls_video")))
        return str(next((v for k, v in rules if k in prompt), ""))

    def tracks(master_pl, variant, kind):
        group = variant["audio" if kind == "AUDIO" else "subs"] if variant else ""
        items = [m for m in master_pl["media"] if m["type"] == kind and m["url"]
                 and (not group or m["group"] == group)]
        wanted = spec.get("audio" if kind == "AUDIO" else "sub")
        if wanted is None:                      # انتخاب نشده → صدای پیش‌فرض
            if kind != "AUDIO":
                return items if spec["out"] == "subs" else []
            return [m for m in items if m["default"]][:1] or items[:1]
        return [m for m in items if f"{m['lang']}|{m['name']}" in wanted]

    def show(*args, **kw):
        text = " ".join(str(a) for a in args)
        m = re.match(r"\r?\[\w+\] (\d+)/(\d+)\s+([\d.]+ \w+)\s+([\d.]+ \w+)/s", text)
        if m:
            n, total = int(m.group(1)), int(m.group(2))
            text = (f"[download] {100 * n / total:.1f}% of ~ {m.group(3)} "
                    f"at {m.group(4)}/s (frag {n}/{total})")
        elif re.search(r"Error|Invalid|could not|No separate|No output|دانلود نمی", text):
            text = "Note: " + " ".join(text.split())[:110]
        print(text.replace("\r", ""), flush=True)

    d.input, d.print, d._hls_ask_tracks = answer, show, tracks
    print(f"Video: {spec.get('title', 'HLS stream')}")
    action = {"sep": "tracks", "audio": "audio", "subs": "subs"}.get(spec["out"])
    if not action:
        action = "range" if spec.get("range") else ("tracks" if spec.get("sub") else "full")
    d._hls_download(client, master, action)


def ydl_base(url):
    """کوکی‌ها مثل خود downloader."""
    d = engine()
    host = (urlparse(url).hostname or "").lower()
    opts = {"noplaylist": True, "retries": 5, "quiet": True, "no_warnings": True}
    if "youtu" in host:
        profiles = d._find_youtube_profile()
        opts.update({"cookiesfrombrowser": ("firefox", profiles[0])} if profiles
                    else d._cookie_file_only("youtube"))
    else:
        for site in ("instagram", "pornhub", "tiktok"):
            if site in host:
                opts.update(d._cookie_file_only(site) if site == "tiktok" else d._cookie_opts(site))
    return opts


def extract(url, flat=False):
    d = engine()
    opts = ydl_base(url)
    if flat:
        opts.update(noplaylist=False, extract_flat="in_playlist",
                    playlistend=int(os.environ.get("PLAYLIST_MAX", "50")))
    try:
        with d.yt_dlp.YoutubeDL(opts) as y:
            return y.extract_info(url, download=False)
    except Exception as e:
        if "cookie" not in str(e).lower():
            raise
        opts.pop("cookiesfrombrowser", None)
        with d.yt_dlp.YoutubeDL(opts) as y:
            return y.extract_info(url, download=False)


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
        a, b = d._parse_time_range(spec["range"])
        opts["download_ranges"] = d.yt_dlp.utils.download_range_func(None, [(a, b)])
    d._locate_ffmpeg(opts)
    print(f"Video: {spec.get('title', 'video')}", flush=True)
    with d.yt_dlp.YoutubeDL(opts) as y:
        y.download([url])


# ------------------------------ نمایش پنل ------------------------------

def new_panel(chat_id, uid, url, kind):
    mine = [k for k, p in PANELS.items() if p["chat"] == chat_id]
    for k in mine[:-9]:
        PANELS.pop(k, None)
    pid = uuid.uuid4().hex[:6]
    PANELS[pid] = {"id": pid, "chat": chat_id, "uid": uid, "url": url, "kind": kind,
                   "title": "", "opt": {"out": "mp4", "send": {}}, "page": 0, "sel": set()}
    return PANELS[pid]


def b(p, label, *cmd):
    return Btn(label[:60], callback_data=":".join(["lp", p["id"], *map(str, cmd)]))


def rows(buttons, n=2):
    return [buttons[i:i + n] for i in range(0, len(buttons), n)]


def mark(on, label):
    return ("✅ " if on else "") + label


def head(p):
    o = p["opt"]
    lines = [f"🎬 {p['title'][:150]}", p.get("info", "")]
    chosen = []
    if p["kind"] == "hls":
        v = p["master"]["variants"]
        qi = int(o.get("q", 1) or 1)
        if v and 1 <= qi <= len(v):
            chosen.append("کیفیت: " + engine()._hls_vlabel(v[qi - 1]))
        chosen.append("خروجی: " + OUT[o["out"]])
    else:
        chosen.append("کیفیت: " + (f"{o['h']}p" if o.get("h") else "بهترین"))
        if o.get("audio_only"):
            chosen.append("🎵 فقط صدا")
    if o.get("range"):
        chosen.append("⏱ " + o["range"])
    if o.get("sub"):
        n = len(o["sub"]) if isinstance(o["sub"], list) else o["sub"]
        chosen.append(f"💬 زیرنویس: {n}")
    return "\n".join(x for x in lines + [""] + chosen if x is not None)[:900]


def main_menu(p):
    o = p["opt"]
    btns = [b(p, "🎛 کیفیت", "m", "q"), b(p, "⏱ برش", "m", "cut")]
    if p["kind"] == "hls":
        btns += [b(p, "🎚 صدا", "m", "aud"), b(p, "💬 زیرنویس", "m", "sub"),
                 b(p, "📤 نوع خروجی", "m", "out"), b(p, "🔍 تحلیل", "m", "an"),
                 b(p, "🧪 بررسی سلامت", "inspect"), b(p, "🌐 Referer", "ask", "referer")]
        if p.get("live"):
            btns.append(b(p, f"🔴 ضبط: {o.get('minutes', '1')} دقیقه", "m", "live"))
    else:
        btns += [b(p, mark(o.get("audio_only"), "🎵 استخراج صدا"), "audio"),
                 b(p, "💬 زیرنویس", "m", "sub")]
        if p.get("chapters"):
            btns.append(b(p, "📑 بخش‌ها", "m", "ch"))
        if p.get("can_list"):
            btns.append(b(p, "📂 پلی‌لیست / کانال", "list"))
        if p.get("thumb"):
            btns.append(b(p, "🖼 دانلود کاور", "thumb"))
    btns.append(b(p, "⚙️ نحوه ارسال", "m", "send"))
    return rows(btns) + [[b(p, "⬇️ شروع دانلود", "go")], [b(p, "✖️ بستن", "close")]]


def track_rows(p, name):
    """ردیف‌های انتخاب ترک برای صدا ('aud') یا زیرنویس ('sub').
    خروجی: (متن, ردیف‌ها) — بدون دکمه برگشت. لیست ترک‌ها جداگانه نگه داشته می‌شود
    تا انتخاب هم‌زمان صدا و زیرنویس قاطی نشود."""
    kind, key = ("AUDIO", "audio") if name == "aud" else ("SUBTITLES", "sub")
    p["tracks_" + key] = [m for m in p["master"]["media"] if m["type"] == kind and m["url"]]
    tracks = p["tracks_" + key]
    chosen = set(p["opt"].get(key) or [])
    seen, r = set(), []
    for i, m in enumerate(tracks):
        tid = f"{m['lang']}|{m['name']}"
        if tid in seen:
            continue
        seen.add(tid)
        r.append([b(p, mark(tid in chosen, f"{m['name']} ({m['lang']})"), "track", key, i)])
    text = "چند مورد را می‌توانی انتخاب کنی:" if r else "ترک جداگانه‌ای وجود ندارد."
    return text, r


def sub_menu(p, name):
    """برمی‌گرداند (متن اضافه، ردیف‌ها)."""
    o, back = p["opt"], [b(p, "⬅️ برگشت", "m", "main")]
    r, text = [], ""
    if name == "q":
        if p["kind"] == "hls":
            d = engine()
            r = [[b(p, mark(str(o.get("q", "1")) == str(i), d._hls_vlabel(v)), "set", "q", i)]
                 for i, v in enumerate(p["master"]["variants"][:30], 1)]
            text = "کیفیت را انتخاب کن:" if r else "این لینک فقط یک کیفیت دارد."
        else:
            r = [[b(p, mark(not o.get("h"), "⭐ بهترین"), "set", "h", 0)]]
            r += [[b(p, mark(o.get("h") == h, f"{h}p  {size}"), "set", "h", h)]
                  for h, size in p["heights"][:10]]
    elif name == "cut":
        text = "بازه‌ی برش:"
        r = [[b(p, "✏️ وارد کردن زمان", "ask", "range")],
             [b(p, "🗑 کل ویدیو", "set", "range", 0)]]
    elif name in ("aud", "sub") and p["kind"] == "hls":
        text, r = track_rows(p, name)
    elif name == "sub":
        r = rows([b(p, mark(o.get("sub") == x, x), "set", "sub", x) for x in p["subs"]], 3)
        r.append([b(p, "🚫 بدون زیرنویس", "set", "sub", 0)])
        text = "زبان زیرنویس (فایل SRT):" if p["subs"] else "زیرنویسی پیدا نشد."
    elif name == "out":
        r = [[b(p, mark(o["out"] == k, v), "set", "out", k)] for k, v in OUT.items()]
    elif name == "live":
        r = [rows([b(p, f"{m} دقیقه", "set", "minutes", m) for m in (1, 5, 15, 30)], 4)[0]]
    elif name == "ch":
        r = [[b(p, f"{c[0]}", "chap", i)] for i, c in enumerate(p["chapters"][:20])]
        text = "کدام بخش دانلود شود؟"
    elif name == "an":
        text = "چه گزارشی؟"
        r = [[b(p, "📊 کیفیت‌ها و Codec", "an", "v")], [b(p, "🎚 صدا و زیرنویس", "an", "t")],
             [b(p, "🧩 Playlist و سگمنت‌ها", "an", "s")]]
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


def subs_menu(p):
    """منوی ترکیبی ابزار Audio & Subtitle: صدا + زیرنویس + نوع خروجی — یکجا."""
    _, ra = track_rows(p, "aud")
    _, rs = track_rows(p, "sub")
    out_rows = rows([b(p, mark(p["opt"]["out"] == k, v), "set", "out", k)
                     for k, v in OUT.items()])
    text = ("🎚 صدا و 💬 زیرنویس — هر چند تا را خواستی انتخاب کن؛ "
            "نوع خروجی را هم همین‌جا تعیین کن.")
    return text, ra + rs + out_rows + [[b(p, "⬅️ برگشت", "m", "main")],
                                       [b(p, "✖️ بستن", "close")]]


def tool_menu(p, menu):
    """(متن، ردیف‌ها) برای جایگزین کردن پنل اصلی با منوی ابزار انتخاب‌شده."""
    if menu == "subs":
        return subs_menu(p)
    return sub_menu(p, menu)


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


async def post(bot, p, menu=None):
    """پنل را به صورت پیام جدید می‌فرستد (با عکس اگر داشته باشد).
    اگر menu داده شود، به‌جای منوی اصلی، منوی همان ابزار نمایش داده می‌شود."""
    text, keys = tool_menu(p, menu) if menu else ("", main_menu(p))
    text = head(p) + ("\n\n" + text if text else "")
    markup = Markup(keys)
    if p.get("thumb"):
        try:
            await bot.send_photo(p["chat"], p["thumb"], caption=text[:1024], reply_markup=markup)
            return
        except Exception:
            pass
    await bot.send_message(p["chat"], text[:4000], reply_markup=markup)


# ------------------------------ خواندن لینک ----------------------------

def probe_hls(p):
    d = engine()
    client = client_for(d, p["opt"])
    client.retries = 3  # فقط ۳ بار تلاش کن، نه ۵ بار
    master = d._hls_load(client, p["url"])
    media = d._hls_load(client, master["variants"][0]["url"]) if master["variants"] else master
    enc, ok = d._hls_encryption(media)
    name = os.path.splitext(os.path.basename(urlparse(p["url"]).path))[0] or "stream"
    p.update(master=master, media=media, live=not media["endlist"], title=p["title"] or name,
             info=f"📡 {d._hls_kind(master)} • ⏱ {d._fmt_dur(d._hls_duration(media))} • 🔐 {enc}")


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
        can_list=bool(info.get("channel_url") and "youtu" in p["url"]))


async def open_link(bot, p, menu=None):
    """فقط لینک را می‌خواند و پنل را می‌فرستد. اگر menu داده شود، پنل با منوی همان ابزار باز می‌شود."""
    wait = await bot.send_message(p["chat"], "🔎 در حال خواندن لینک…")
    try:
        await asyncio.to_thread(probe_hls if p["kind"] == "hls" else probe_site, p)
    except Exception as e:
        keys = [[b(p, "🌐 وارد کردن Referer", "ask", "referer")]] if p["kind"] == "hls" \
            else [[b(p, "⬇️ دانلود عادی", "plain")]]
        hint = "\n\nاگر لینک به هدر (مثل Referer) نیاز دارد، اول «🌐 وارد کردن Referer» را بزن." \
            if p["kind"] == "hls" and ("403" in str(e) or "401" in str(e)) else ""
        await wait.edit_text("⚠️ لینک خوانده نشد:\n" + str(e)[:200] + hint,
                             reply_markup=Markup(keys))
        return False
    await wait.delete()
    await post(bot, p, menu)
    return True


async def tool_assist(bot, p):
    """منوی ابزار داخل خود پنل باز می‌شود (menu در open_link)؛
    فقط inspect یک بررسی جداگانه را شروع می‌کند."""
    if p.get("tool") == "inspect":
        B.spawn(inspect(bot, p))


def report(p, part):
    d, m = engine(), p["master"]
    if part == "v":
        lines = [f"📊 نوع: {d._hls_kind(m)} | Variant: {len(m['variants'])}"]
        for v in m["variants"]:
            lines.append(f"\n• {d._hls_vlabel(v)}\n  Codec: {d._hls_codecs(v['codecs'])}\n"
                         f"  Bandwidth: {v['bw']:,} | Audio: {v['audio'] or '-'} | Sub: {v['subs'] or '-'}")
    elif part == "t":
        lines = ["🎚 ترک‌ها:"] + [f"• {t['type']} [{t['group']}] {t['name']} ({t['lang']})"
                                 f"{' ⭐' if t['default'] else ''}" for t in m["media"]]
    else:
        pl = p["media"]
        lines = [f"🧩 {d._hls_kind(pl)}", f"سگمنت‌ها: {len(pl['segments'])}",
                 f"مدت: {d._fmt_dur(d._hls_duration(pl))}", f"Target: {pl['target']}s",
                 f"Discontinuity: {pl['discontinuities']}", f"رمزنگاری: {d._hls_encryption(pl)[0]}"]
    return "\n".join(lines)


async def inspect(bot, p, full=False):
    wait = await bot.send_message(p["chat"], "🧪 در حال بررسی سگمنت‌ها…")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    env["DL_JOB"] = json.dumps({"kind": "hls", "mode": "inspect", "url": p["url"],
                                "referer": p["opt"].get("referer"), "all": full})
    here = os.path.dirname(os.path.abspath(__file__))
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-u", "-c",
        f"import sys; sys.path.insert(0, {here!r}); import linkpanel; linkpanel.worker()",
        env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), 600)
    except asyncio.TimeoutError:
        proc.kill()
        out = b"timeout"
    await wait.edit_text("🧪 Stream Inspector\n" + out.decode("utf-8", "replace")[-3500:])


# ------------------------------- پلی‌لیست ------------------------------

def list_view(p):
    items, page = p["items"], p["page"]
    r = []
    for i in range(page * PAGE, min(len(items), (page + 1) * PAGE)):
        r.append([b(p, items[i].get("title") or "?", "item", i),
                  b(p, "✅" if i in p["sel"] else "⬜", "tick", i)])
    pages = (len(items) - 1) // PAGE + 1
    r.append([b(p, "◀️", "page", max(0, page - 1)), b(p, f"{page + 1}/{pages}", "page", page),
              b(p, "▶️", "page", min(pages - 1, page + 1))])
    r.append([b(p, f"⬇️ انتخاب‌شده‌ها ({len(p['sel'])})", "multi"), b(p, "✖️ بستن", "close")])
    return Markup(r)


def video_url(entry):
    u = entry.get("webpage_url") or entry.get("url") or ""
    return u if u.startswith("http") else "https://www.youtube.com/watch?v=" + entry["id"]


async def open_list(bot, p):
    lst = (parse_qs(urlparse(p["url"]).query).get("list") or [""])[0]
    if lst and not lst.startswith(("RD", "UL")):
        target = "https://www.youtube.com/playlist?list=" + lst
    elif p.get("channel"):
        target = p["channel"].rstrip("/") + "/videos"
    else:
        target = p["url"]
    try:
        info = await asyncio.to_thread(extract, target, True)
        items = [e for e in info.get("entries") or [] if e]
        if not items:
            raise ValueError("empty list")
    except Exception as e:
        await bot.send_message(p["chat"], "⚠️ لیست خوانده نشد: " + str(e)[:200])
        return
    p.update(items=items, page=0, sel=set())
    await bot.send_message(p["chat"], f"📂 {info.get('title', 'Playlist')[:100]}\n"
                           "روی عنوان بزن تا جزئیات و ابزارها بیاید؛ با ⬜ چندتا انتخاب کن.",
                           reply_markup=list_view(p))


# ------------------------------- دانلود --------------------------------

async def start(bot, p, u, url, title):
    key = uuid.uuid4().hex[:8]
    JOBS[key] = {**p["opt"], "kind": p["kind"], "url": url, "title": title, "mode": "download"}

    async def reply(text):
        await bot.send_message(p["chat"], text)

    await B.submit(bot, p["chat"], u, [url.split("#")[0] + "#job=" + key], reply)


# ------------------------------- ورودی‌ها ------------------------------

async def on_button(update, context, u):
    q = update.callback_query
    data, chat_id, bot = q.data or "", q.message.chat_id, context.bot

    # ---- انتخاب ابزار: فقط «لینک را بفرست» نمایش داده می‌شود؛
    #      همه‌ی تنظیمات بعد از خوانده شدن لینک روی پنل می‌آید. ----
    if data == "adv:open":
        ADV.pop(chat_id, None)
        WAIT.pop(chat_id, None)
        await q.answer()
        keys = rows([Btn(v, callback_data="adv:t:" + k) for k, v in TOOLS.items()])
        await bot.send_message(chat_id,
                               "📡 دانلودر استریم پیشرفته\n"
                               "یک ابزار انتخاب کن؛ اول لینک را می‌فرستی، "
                               "بعد همه‌ی تنظیمات را می‌بینی:",
                               reply_markup=Markup(keys + [[Btn("✖️ بستن", callback_data="close")]]))
        return True

    if data.startswith("adv:"):
        parts = data.split(":")
        await q.answer()
        if len(parts) >= 3 and parts[1] == "t" and parts[2] in TOOLS:
            tool = parts[2]
            ADV[chat_id] = {"tool": tool, "opt": {}}
            await bot.send_message(
                chat_id,
                f"{TOOLS[tool]}\n{ABOUT[tool]}\n\n👇 حالا لینک m3u8 / HLS را بفرست.",
                reply_markup=Markup([[Btn("✖️ بستن", callback_data="close")]]))
        return True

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
    elif cmd == "track":
        key = args[0]
        m = p["tracks_" + key][int(args[1])]
        chosen = set(o.get(key) or []) ^ {f"{m['lang']}|{m['name']}"}
        o[key] = sorted(chosen)
        if not chosen:
            o.pop(key)
        text, keys = sub_menu(p, "aud" if key == "audio" else "sub")
        await render(q, p, text, keys)
    elif cmd == "send":
        o["send"][args[0]] = args[1]
        text, keys = sub_menu(p, "send")
        await render(q, p, text, keys)
    elif cmd == "chap":
        _, a, z = p["chapters"][int(args[0])]
        o["range"] = f"{a}-{z}"
        await render(q, p)
    elif cmd == "ask":
        WAIT[chat_id] = (pid, args[0])
        await bot.send_message(chat_id, "بازه را بفرست، مثلاً 1:00-2:30" if args[0] == "range"
                               else "آدرس Referer را بفرست:")
    elif cmd == "an":
        await bot.send_message(chat_id, report(p, args[0])[:4000])
    elif cmd == "inspect":
        B.spawn(inspect(bot, p))
    elif cmd == "thumb":
        try:
            await bot.send_document(chat_id, p["thumb"])
        except Exception:
            await bot.send_message(chat_id, p["thumb"])
    elif cmd == "list":
        B.spawn(open_list(bot, p))
    elif cmd in ("page", "tick"):
        if cmd == "page":
            p["page"] = int(args[0])
        else:
            p["sel"] ^= {int(args[0])}
        try:
            await q.edit_message_reply_markup(list_view(p))
        except Exception:
            pass
    elif cmd == "item":
        url = video_url(p["items"][int(args[0])])
        if not await B.check_url(u, url):
            B.spawn(open_link(bot, new_panel(chat_id, u["uid"], url, "site")))
    elif cmd == "multi":
        if not p["sel"]:
            await bot.send_message(chat_id, "حداقل یک ویدیو را انتخاب کن.")
            return True
        keys = [[b(p, x, "all", h) for x, h in (("⭐ بهترین", 0), ("720p", 720), ("480p", 480))],
                [b(p, "🎵 فقط صدا", "all", "audio")]]
        await bot.send_message(chat_id, "با چه کیفیتی؟", reply_markup=Markup(keys))
    elif cmd == "all":
        o.clear()
        o.update(out="mp4", send={})
        if args[0] == "audio":
            o["audio_only"] = True
        elif args[0] != "0":
            o["h"] = int(args[0])
        for i in sorted(p["sel"]):
            e = p["items"][i]
            if not await B.check_url(u, video_url(e)):
                await start(bot, p, u, video_url(e), e.get("title") or "video")
    elif cmd == "plain":
        async def reply(text):
            await bot.send_message(chat_id, text)
        await B.submit(bot, chat_id, u, [p["url"]], reply)
    elif cmd == "go":
        await start(bot, p, u, p["url"], p["title"])
    elif cmd == "close":
        await q.message.delete()
    return True


async def on_text(update, context, u, text):
    """True یعنی پیام همین‌جا رسیدگی شد."""
    chat_id, bot = update.effective_chat.id, context.bot
    urls = B.extract_urls(text)

    if chat_id in WAIT and not urls:
        pid, what = WAIT.pop(chat_id)
        target = PANELS.get(pid) if pid else ADV.get(chat_id)
        if not target:
            return False
        if what == "range":
            try:
                a, z = engine()._parse_time_range(text)
                if not 0 <= a < z:
                    raise ValueError
            except ValueError:
                WAIT[chat_id] = (pid, what)
                await bot.send_message(chat_id, "❌ فرمت درست: 1:00-2:30")
                return True
        if pid:
            target["opt"][what] = text.strip()
            if what == "referer" and "master" not in target:
                B.spawn(open_link(bot, target))
            else:
                await post(bot, target)
        return True

    if len(urls) != 1:
        return False            # متن معمولی یا چند لینک → رفتار قبلی بات
    WAIT.pop(chat_id, None)
    url = urls[0].split("#")[0]
    host = (urlparse(url).hostname or "").lower()
    adv = ADV.pop(chat_id, None)
    is_hls = ".m3u8" in url.lower() or bool(adv)
    if "beeg" in host:
        return False
    if adv and "youtu" in host:
        await update.message.reply_text("❌ ابزارهای استریم فقط برای m3u8 است، نه یوتیوب.")
        return True
    error = await B.check_url(u, url)
    if error:
        await update.message.reply_text(B.T(B.ulang(u), error))
        return True

    p = new_panel(chat_id, u["uid"], url, "hls" if is_hls else "site")
    if adv:
        p["tool"] = adv["tool"]
        p["opt"].update(adv["opt"])

    async def run():
        # ترتیب درست: اول لینک خوانده می‌شود، بعد پنل با منوی همان ابزار باز می‌شود
        tool = p.get("tool")
        menu = tool if (tool in ("quality", "range", "analyze", "subs")
                        and p["kind"] == "hls" and p.get("master")) else None
        if await open_link(bot, p, menu):
            await tool_assist(bot, p)

    B.spawn(run())
    return True