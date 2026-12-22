

# """
# Telegram bot wrapper for downloader.py  (v8 — sizes, default filename, playlist picker)

# The bot runs downloader.main() in a subprocess, relays ONLY what matters to
# Telegram (video title, quality list with sizes, filename, progress bar, playlist
# picker) and feeds the user's answers to its input() calls.

# What's new in v8
#   * Quality buttons show the estimated size of every quality (e.g. "240p • 15.2 MB").
#   * The filename prompt shows the default name (the video title); one tap accepts it.
#     "Auto" filename now means "use the video title".
#   * Playlist / channel picker: send a YouTube video and the bot can offer the other
#     videos of the channel; playlist, channel, Pornhub model/channel and TikTok profile
#     links show a paged checklist.  Setting: "Suggest channel videos" (on/off).

# Environment variables
#   BOT_TOKEN       (required)  token from @BotFather
#   MONGO_URI       mongodb://localhost:27017   (default)
#   MONGO_DB        dlbot                       (default)
#   MIGRATE_SQLITE  1 = import the old bot.db into MongoDB once, then rename it
#   ADMIN_IDS       comma separated Telegram numeric IDs of admins
#                   (if empty, ALLOWED_USERS are used as admins)
#   ALLOWED_USERS   old variable; these IDs are pre-approved
#   REGISTRATION    open (default) | approval | invite
#   DEFAULT_LANG    fa (default) | en
#   DAILY_COUNT     downloads per user per day   (default 30, 0 = unlimited)
#   DAILY_MB        traffic per user per day, MB (default 1536 = 1.5 GB, 0 = unlimited)
#   KEEP_QUOTA_MB   saved-files quota per user   (default 4000, 0 = unlimited)
#   KEEP_DAYS       auto-delete saved files after N days (default 7, 0 = never)
#   MAX_JOBS        parallel downloads for the whole bot (default 2)
#   MAX_QUEUE       queue length per user (default 10)
#   MAX_CHANNELS    channels/groups per user (default 10)
#   PLAYLIST_MAX    max videos read from a playlist (default 50)
#   GROUP_LINKS     1 (default) = react to video links posted in groups, 0 = off
#   GROUP_DOMAINS   comma list of sites the bot reacts to in groups (".m3u8" = any m3u8 link)
#   SESSION_HOURS   PIN auto-lock after N hours idle (default 12)
#   SUPPORT_ID      Telegram numeric ID of the support person (shown to users)
#   ADMIN_ONLY_DOMAINS  comma list, only admins may use them
#   BLOCKED_DOMAINS     comma list nobody (except admins) may use
#   BLOCK_PRIVATE       1 (default) = refuse localhost / LAN addresses

# Install:  pip install "python-telegram-bot>=20" imageio-ffmpeg pymongo
# """

# import asyncio
# import hashlib
# import hmac
# import ipaddress
# import json
# import os
# import re
# import secrets
# import shutil
# import socket
# import sqlite3
# import subprocess
# import sys
# import time
# import uuid
# from pathlib import Path
# from datetime import datetime
# from urllib.parse import parse_qs, urlencode, urlparse

# from bson import ObjectId
# from pymongo import MongoClient
# from pymongo.errors import DuplicateKeyError
# import linkpanel

# from telegram import (
#     BotCommand,
#     InlineKeyboardButton,
#     InlineKeyboardMarkup,
#     Update,
# )
# from telegram.ext import (
#     Application,
#     CallbackQueryHandler,
#     CommandHandler,
#     ContextTypes,
#     MessageHandler,
#     filters,
# )

# # ---------------------------------------------------------------------
# # Config
# # ---------------------------------------------------------------------


# def _ids(name):
#     out = set()
#     for x in os.environ.get(name, "").replace(" ", "").split(","):
#         if x.lstrip("-").isdigit():
#             out.add(int(x))
#     return out


# def _int(name, default):
#     try:
#         return int(os.environ.get(name, default))
#     except ValueError:
#         return default


# def _list(name, default=""):
#     return [x.strip().lower() for x in os.environ.get(name, default).split(",") if x.strip()]


# BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
# MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
# MONGO_DB = os.environ.get("MONGO_DB", "dlbot")
# LEGACY = _ids("ALLOWED_USERS")
# ADMINS = _ids("ADMIN_IDS") or set(LEGACY)
# REGISTRATION = os.environ.get("REGISTRATION", "open").lower()
# if REGISTRATION not in ("open", "approval", "invite"):
#     REGISTRATION = "open"
# DEFAULT_LANG = os.environ.get("DEFAULT_LANG", "fa").lower()
# if DEFAULT_LANG not in ("fa", "en"):
#     DEFAULT_LANG = "fa"

# DAILY_COUNT = _int("DAILY_COUNT", 30)
# DAILY_MB = _int("DAILY_MB", 1536)          # 1.5 GB free tier
# KEEP_QUOTA_MB = _int("KEEP_QUOTA_MB", 4000)
# KEEP_DAYS = _int("KEEP_DAYS", 7)
# MAX_JOBS = max(1, _int("MAX_JOBS", 2))
# MAX_QUEUE = _int("MAX_QUEUE", 10)
# MAX_CHANNELS = max(1, _int("MAX_CHANNELS", 10))
# PLAYLIST_MAX = max(2, _int("PLAYLIST_MAX", 50))
# GROUP_LINKS = os.environ.get("GROUP_LINKS", "1") != "0"
# GROUP_DOMAINS = _list(
#     "GROUP_DOMAINS",
#     "youtube.com,youtu.be,pornhub.com,beeg.com,instagram.com,tiktok.com,twitter.com,x.com,"
#     "facebook.com,fb.watch,vimeo.com,twitch.tv,reddit.com,dailymotion.com,.m3u8",
# )
# SESSION_HOURS = max(1, _int("SESSION_HOURS", 12))
# SUPPORT_ID = next(iter(_ids("SUPPORT_ID")), None) or (next(iter(ADMINS), None))
# ADMIN_ONLY_DOMAINS = _list("ADMIN_ONLY_DOMAINS", "")
# BLOCKED_DOMAINS = _list("BLOCKED_DOMAINS")
# BLOCK_PRIVATE = os.environ.get("BLOCK_PRIVATE", "1") != "0"
# # special area (adult sites): only admins, VIPs and users who were granted access / know the password
# ADULT_PASSWORD = os.environ.get("ADULT_PASSWORD", "")
# ADULT_DOMAINS = _list("ADULT_DOMAINS", "pornhub,beeg")

# BASE_DIR = Path(__file__).resolve().parent
# JOBS_DIR = BASE_DIR / "jobs"
# DOWNLOADS_DIR = BASE_DIR / "downloads"
# FFBIN_DIR = BASE_DIR / "ffmpeg_bin"

# MAX_UPLOAD = 49 * 1024 * 1024      # Telegram bot upload limit is 50 MB
# TARGET_SIZE = 46 * 1024 * 1024     # target when compressing "to fit"
# IDLE_FLUSH = 0.8                   # seconds of silence = a prompt is waiting
# PAGE = 6                           # items per page in lists
# SEL_PAGE = 8                       # videos per page in the playlist picker

# ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# PROGRESS = re.compile(
#     r"\[download\]\s+(\d+(?:\.\d+)?)%\s+of\s+~?\s*([\d.]+\s*\w+)"
#     r"(?:\s+at\s+(Unknown B/s|[\d.]+\s*\w+/s))?"
#     r"(?:\s+ETA\s+([\d:]+|Unknown))?"
#     r"(?:\s+\(frag\s+(\d+)/(\d+)\))?"
# )
# OPTION_RE = re.compile(r"^(\d+)\.\s+(\d+)p\b")
# SIZE_RE = re.compile(r"~\s*(\d[\d.]*\s*[KMG]?B)\b")
# VIDEO_LINE = re.compile(r"^Video:\s*(.+)$")
# LIST_LINE = re.compile(r"^List:\s*(.*?)\s*\((\d+) items\)\s*$")
# ITEM_LINE = re.compile(r"^(\d+)\)\s+(.*?)\s+\[([^\]]*)\]\s*$")
# SELECT_PROMPT = re.compile(r"^select videos", re.I)
# QUALITY_PROMPT = re.compile(r"(choose quality|شماره کیفیت)", re.I)
# NAME_PROMPT = re.compile(r"(^filename\b.*:\s*$|نام فایل)", re.I)
# NAME_DEFAULT = re.compile(r"\[(.*)\]\s*:\s*$")
# YN_PROMPT = re.compile(r"\(y/N\)", re.I)
# COOKIE_PROMPT = re.compile(r"firefox cookies", re.I)
# HEADER_PROMPT = re.compile(r"^(Referer|Origin|User-Agent|Cookie):$", re.I)
# URL_LINE = re.compile(r"^https?://\S+$", re.I)
# CHAPTER_LINE = re.compile(r"^C\s+(\d+)\)\s+(.*?)\s+\[([0-9:]+)-([0-9:]+)\]\s*$")
# AUDIO_LINE = re.compile(r"^A\s+(\d+)\)\s+(.*?)\s*$")
# EST_LINE = re.compile(r"^Est:\s*(\d+)\.\s*(.*?)\s+~(\S+)\s*$")
# NOTE_LINE = re.compile(r"^Note:\s*(.*?)\s*$")
# CHAPTER_PROMPT = re.compile(r"(chapter number|شماره بخش)", re.I)
# AUDIO_PROMPT = re.compile(r"(choose audio|انتخاب صدا)", re.I)
# RANGE_PROMPT = re.compile(r"(time range|بازه زمانی)", re.I)

# SKIP_SUFFIX = (".part", ".ytdl", ".temp", ".tmp")

# RUNNER = (
#     "import sys; sys.path.insert(0, {base!r}); "
#     "import downloader; downloader.main()"
# )


# def bar_line(pct, size="", speed="", eta="", cur=None, tot=None):
#     """Render a Telegram-friendly download progress bar."""
#     n = 10
#     f = max(0, min(n, int(round(pct / 100 * n))))
#     line = f"📥 {pct:5.1f}% " + "🟩" * f + "⬜" * (n - f)
#     if size:
#         line += f" • 💾 {size.strip()}"
#     if speed and "unknown" not in speed.lower():
#         line += f" • ⚡ {speed.strip()}"
#     if cur and tot:
#         line += f" • 🧩 {cur}/{tot}"
#     if eta and eta.lower() != "unknown":
#         line += f" • ⏱ {eta}"
#     return line


# # ---------------------------------------------------------------------
# # Texts  (fa, en)
# # ---------------------------------------------------------------------

# STR = {
#     "start": ("👋 یک لینک ویدیو بفرستید تا شروع کنم.\nچند لینک (هر کدام در یک خط) = صف دانلود.",
#               "👋 Send me a video link to start.\nSeveral links (one per line) are queued."),
#     "terms": ("📜 شرایط استفاده\n\n• این ربات فقط برای افراد ۱۸ سال به بالا است.\n"
#               "• مسئولیت محتوای دانلودشده، رعایت قوانین و حقوق کپی‌رایت با خود شماست.\n"
#               "• دانلود محتوای غیرقانونی ممنوع است و باعث مسدود شدن حساب می‌شود.\n"
#               "• برای امنیت و مدیریت، لینک‌ها و حجم مصرفی ثبت می‌شود.",
#               "📜 Terms of use\n\n• This bot is for adults (18+) only.\n"
#               "• You are responsible for the content you download and for obeying the law and copyright rules.\n"
#               "• Illegal content is forbidden and leads to a ban.\n"
#               "• Links and traffic are logged for management and security."),
#     "accept": ("✅ ۱۸ سال به بالا هستم و می‌پذیرم", "✅ I'm 18+ and I accept"),
#     "need_invite": ("🎟 برای استفاده از ربات به کد دعوت نیاز دارید.\nکد را اینطور بفرستید: /redeem کد",
#                     "🎟 You need an invite code to use this bot.\nSend it like: /redeem CODE"),
#     "invite_ok": ("✅ کد پذیرفته شد.", "✅ Code accepted."),
#     "invite_bad": ("❌ کد نامعتبر یا استفاده‌شده است.", "❌ Invalid or used-up code."),
#     "invite_usage": ("استفاده: /redeem کد", "Usage: /redeem CODE"),
#     "pending": ("⏳ درخواست شما ثبت شد و منتظر تأیید مدیر است. بعد از تأیید خبرتان می‌کنم.",
#                 "⏳ Your request was sent and is waiting for admin approval. I'll tell you once approved."),
#     "approved": ("✅ حساب شما فعال شد! یک لینک ویدیو بفرستید.", "✅ Your account is active! Send a video link."),
#     "banned": ("🚫 دسترسی شما به ربات مسدود شده است.", "🚫 Your access to this bot has been blocked."),
#     "maint": ("🛠 ربات موقتاً در حال تعمیر است. کمی بعد تلاش کنید.", "🛠 The bot is under maintenance. Try again later."),
#     "locked": ("🔒 حساب شما قفل است. رمز (PIN) خود را بفرستید:", "🔒 Your account is locked. Send your PIN:"),
#     "unlocked": ("🔓 قفل باز شد. حالا دستور یا لینک را بفرستید.", "🔓 Unlocked. Now send your command or link."),
#     "badpin": ("❌ رمز اشتباه است. تلاش باقی‌مانده: {n}", "❌ Wrong PIN. Attempts left: {n}"),
#     "pinlock": ("⛔ تلاش‌های زیاد. {m} دقیقه صبر کنید.", "⛔ Too many attempts. Wait {m} min."),
#     "setpin_ask": ("🔐 رمز جدید (۴ تا ۱۲ کاراکتر) را بفرستید. پیام شما بلافاصله پاک می‌شود.",
#                    "🔐 Send a new PIN (4-12 characters). Your message is deleted right away."),
#     "pin_len": ("⚠️ رمز باید ۴ تا ۱۲ کاراکتر باشد. دوباره /pin بزنید.", "⚠️ PIN must be 4-12 characters. Use /pin again."),
#     "pin_set": ("✅ رمز تنظیم شد. بعد از {h} ساعت عدم فعالیت ربات قفل می‌شود. /lock = قفل فوری.",
#                 "✅ PIN set. The bot locks after {h}h idle. /lock = lock now."),
#     "pin_removed": ("✅ رمز حذف شد.", "✅ PIN removed."),
#     "pin_none": ("شما رمزی تنظیم نکرده‌اید. /pin", "You have no PIN. Use /pin"),
#     "locked_now": ("🔒 قفل شد.", "🔒 Locked."),
#     "rate": ("🐢 آرام‌تر! پیام‌ها خیلی زیاد است.", "🐢 Slow down! Too many messages."),
#     "q_count": ("📊 سهمیه امروز شما ({n} دانلود) تمام شده. فردا دوباره امتحان کنید.",
#                 "📊 Your daily quota ({n} downloads) is used up. Try again tomorrow."),
#     "q_mb": ("📊 سقف رایگان روزانه ({n} MB) تمام شد.\n"
#              "برای ادامه باید اشتراک تهیه کنید.\n"
#              "از /support با پشتیبانی در ارتباط باشید.",
#              "📊 Free daily limit ({n} MB) reached.\n"
#              "You need a subscription to continue.\n"
#              "Contact support via /support."),
#     "badurl": ("❌ لینک معتبر نیست.", "❌ Invalid link."),
#     "private": ("🛡 این آدرس مجاز نیست.", "🛡 This address is not allowed."),
#     "restricted": ("🛡 این سایت فقط برای مدیر مجاز است.", "🛡 This site is restricted to the admin."),
#     "blocked": ("🛡 این سایت مسدود است.", "🛡 This site is blocked."),
#     "dup": ("🔁 این لینک همین الان در حال اجرا یا در صف است.", "🔁 This link is already running or queued."),
#     "qfull": ("📋 صف پر است (حداکثر {n}).", "📋 Queue is full (max {n})."),
#     "queued_n": ("➕ {n} لینک به صف اضافه شد (طول صف: {pos}).", "➕ {n} link(s) queued (queue length: {pos})."),
#     "send_link": ("لینک ویدیو را بفرستید (با http شروع شود).", "Send a video link (starting with http)."),
#     "busy_wait": ("⏳ فایل در حال پردازش است. صبر کنید (یا لغو کنید).", "⏳ Still processing the file. Wait (or cancel)."),
#     "nothing": ("کاری در حال اجرا نیست.", "Nothing is running."),
#     "cancelled": ("❌ لغو شد.", "❌ Cancelled."),
#     "cancelling": ("در حال لغو…", "Cancelling…"),
#     "waiting_slot": ("🕒 همه ظرفیت‌ها پر است؛ در انتظار نوبت…", "🕒 All download slots are busy; waiting for a turn…"),
#     "next_q": ("▶️ نفر بعدی صف ({left} باقی‌مانده):\n{url}", "▶️ Next in queue ({left} left after this):\n{url}"),
#     "no_file": ("⚠️ دانلود ناموفق بود. دوباره تلاش کنید.", "⚠️ Download failed. Please try again."),
#     "ffmpeg_missing": ("⚠️ ffmpeg پیدا نشد. اجرا کنید: pip install imageio-ffmpeg", "⚠️ ffmpeg not found. Run: pip install imageio-ffmpeg"),
#     "compressing": ("🗜 در حال فشرده‌سازی… {p}%", "🗜 Compressing… {p}%"),
#     "splitting": ("✂️ در حال تقسیم به چند بخش…", "✂️ Splitting into parts…"),
#     "extracting": ("🎵 در حال استخراج صدا…", "🎵 Extracting audio…"),
#     "no_duration": ("⚠️ مدت ویدیو خوانده نشد.", "⚠️ Could not read video duration."),
#     "too_long": ("⚠️ ویدیو برای ۵۰ مگابایت خیلی طولانی است.", "⚠️ Video is too long to fit into 50 MB."),
#     "compress_fail": ("⚠️ فشرده‌سازی ناموفق بود:\n{e}", "⚠️ Compression failed:\n{e}"),
#     "split_fail": ("⚠️ تقسیم ناموفق بود:\n{e}", "⚠️ Split failed:\n{e}"),
#     "audio_fail": ("⚠️ استخراج صدا ناموفق بود:\n{e}", "⚠️ Audio extraction failed:\n{e}"),
#     "upload_fail": ("⚠️ آپلود {n} ناموفق بود: {e}", "⚠️ Upload of {n} failed: {e}"),
#     "too_big_upload": ("⚠️ {n} حجمش {s} است — برای آپلود زیادی بزرگ است.", "⚠️ {n} is {s} — too big to upload."),
#     "parts": ("✂️ ارسال {n} بخش…", "✂️ Sending {n} parts…"),
#     "part": ("✂️ بخش {l}", "✂️ Part {l}"),
#     "saved_pc": ("💾 روی PC ذخیره شد:\n{p}", "💾 Saved on PC:\n{p}"),
#     "save_fail": ("⚠️ ذخیره نسخه روی PC ناموفق بود: {e}", "⚠️ Could not save a copy: {e}"),
#     "keep_quota": ("⚠️ سهمیه فضای ذخیره‌سازی شما پر است؛ فایل ذخیره نشد. از /files چیزی پاک کنید.",
#                    "⚠️ Your storage quota is full; the file was not saved. Delete something in /files."),
#     "not_uploaded": ("ℹ️ {n} ({s}) آپلود نشد (خیلی بزرگ).", "ℹ️ {n} ({s}) was not uploaded (too big)."),
#     "ask_big": ("📦 فایل {s} است و از سقف تلگرام (۵۰MB) بزرگ‌تر است. چه کنم؟",
#                 "📦 The file is {s}, bigger than Telegram's 50 MB limit. What now?"),
#     "btn_compress": ("🗜 فشرده‌سازی تا ۵۰MB", "🗜 Compress to fit 50MB"),
#     "btn_split": ("✂️ تقسیم به چند بخش", "✂️ Split into parts"),
#     "btn_keep": ("💾 فقط روی PC بماند", "💾 Keep on PC only"),
#     "bot_error": ("⚠️ خطای ربات: {e}", "⚠️ Bot error: {e}"),
#     "outdated": ("لیست قدیمی است؛ دوباره /files بزنید.", "List is outdated, send /files again."),
#     "gone": ("فایل دیگر وجود ندارد.", "File no longer exists."),
#     "busy_job": ("کار دیگری در حال اجراست. صبر کنید یا لغو کنید.", "Busy with another job. Wait or cancel it first."),
#     "working": ("در حال انجام…", "Working…"),
#     "deleted": ("حذف شد.", "Deleted."),
#     "no_files": ("📂 فایلی ذخیره نشده است.", "📂 No saved files."),
#     "files_head": ("📂 فایل‌های ذخیره‌شده شما (صفحه {p}/{t}) — {u}", "📂 Your saved files (page {p}/{t}) — {u}"),
#     "files_legend": ("📤 ارسال   🗜 فشرده و ارسال   ✂️ تقسیم و ارسال   🎵 صدا   🗑 حذف",
#                      "📤 send   🗜 compress & send   ✂️ split & send   🎵 audio   🗑 delete"),
#     "del_all": ("🗑 حذف همه", "🗑 Delete all"),
#     "del_all_sure": ("⚠️ همه فایل‌ها حذف شود؟", "⚠️ Delete ALL saved files?"),
#     "yes_del": ("✅ بله، حذف کن", "✅ Yes, delete"),
#     "processing": ("⏳ در حال پردازش {n}", "⏳ Processing {n}"),
#     "hist_empty": ("📜 تاریخچه خالی است.", "📜 History is empty."),
#     "hist_head": ("📜 آخرین دانلودها (🔁 = دانلود دوباره)", "📜 Recent downloads (🔁 = download again)"),
#     "hist_clear": ("🧹 پاک کردن تاریخچه", "🧹 Clear history"),
#     "hist_cleared": ("تاریخچه پاک شد.", "History cleared."),
#     "close": ("✖️ بستن", "✖️ Close"),
#     "skip": ("⏭ رد کردن", "⏭ Skip"),
#     "auto_name": ("📝 نام خودکار (عنوان ویدیو)", "📝 Auto (video title)"),
#     "yes": ("✅ بله", "✅ Yes"),
#     "no": ("🚫 نه", "🚫 No"),
#     "b_settings": ("⚙️ تنظیمات", "⚙️ Settings"),
#     "b_files": ("📂 فایل‌ها", "📂 Files"),
#     "b_help": ("❓ راهنما", "❓ Help"),
#     "b_history": ("📜 تاریخچه", "📜 History"),
#     "b_pin": ("🔐 رمز PIN", "🔐 PIN"),
#     "b_me": ("👤 پروفایل", "👤 Profile"),
#     "b_channels": ("📡 کانال‌ها", "📡 Channels"),
#     "b_support": ("🛎 پشتیبانی", "🛎 Support"),
#     # ---- playlist picker ----------------------------------------
#     "sel_head": ("📋 {t} — {n} ویدیو • انتخاب‌شده: {k}", "📋 {t} — {n} videos • selected: {k}"),
#     "sel_all": ("☑️ همه", "☑️ All"),
#     "sel_none": ("⬜ هیچ‌کدام", "⬜ None"),
#     "sel_go": ("⬇️ دانلود ({n})", "⬇️ Download ({n})"),
#     "sel_one": ("🔗 فقط همین لینک", "🔗 Only this link"),
#     "sel_empty": ("حداقل یک ویدیو را انتخاب کنید.", "Select at least one video."),
#     # ---- advanced stream downloader (HLS) -------------------------
#     "b_adv": ("📡 دانلودر استریم پیشرفته", "📡 Advanced Stream Downloader"),
#     "adv_head": ("📡 دانلودر استریم پیشرفته\n\nیک ابزار را انتخاب کنید؛ بعد لینک m3u8 / HLS خود را بفرستید:",
#                  "📡 Advanced Stream Downloader\n\nPick a tool, then send your m3u8 / HLS link:"),
#     "adv_m3u8": ("🔗 M3U8 Downloader", "🔗 M3U8 Downloader"),
#     "adv_analyze": ("🔍 HLS Analyzer", "🔍 HLS Analyzer"),
#     "adv_quality": ("🎛 Quality Selector", "🎛 Quality Selector"),
#     "adv_media": ("🎚 Audio & Subtitle", "🎚 Audio & Subtitle"),
#     "adv_range": ("⏱ Time Range", "⏱ Time Range"),
#     "adv_inspect": ("🧪 Stream Inspector", "🧪 Stream Inspector"),
#     "adv_hint": ("📡 ابزار: {t}\nحالا لینک m3u8 / HLS را بفرستید.", "📡 Tool: {t}\nNow send the m3u8 / HLS link."),
#     "adv_bad": ("❌ این ابزار فقط برای لینک‌های استریم (m3u8 / HLS) است، نه یوتیوب.",
#                 "❌ This tool is only for stream links (m3u8 / HLS), not YouTube."),
#     # ---- site shortcuts / special area ----------------------------
#     "b_special": ("🔐 بخش ویژه", "🔐 Special area"),
#     "b_yt": ("▶️ یوتیوب", "▶️ YouTube"),
#     "b_ig": ("📸 اینستاگرام", "📸 Instagram"),
#     "b_tt": ("🎵 تیک‌تاک", "🎵 TikTok"),
#     "b_ph": ("Pornhub", "Pornhub"),
#     "b_bg": ("Beeg", "Beeg"),
#     "site_yt": ("▶️ یوتیوب\n\nلینک ویدیو، Shorts، پلی‌لیست یا کانال را بفرستید.\n"
#                 "• کیفیت‌ها با جزئیات کامل (FPS، کدک، HDR، بیت‌ریت، حجم) نمایش داده می‌شوند.\n"
#                 "• ویدیوی چندبخشی (Chapter): فقط همان بخش را دانلود کنید.\n"
#                 "• ویدیوی چندزبانه: ترک صوتی را قبل از دانلود انتخاب کنید.\n"
#                 "• بعد از لینک ویدیو می‌توانید ویدیوهای دیگر همان کانال را هم انتخاب کنید "
#                 "(تنظیمات ← «ویدیوهای کانال»).\n• چند لینک (هر کدام در یک خط) = صف.",
#                 "▶️ YouTube\n\nSend a video, Shorts, playlist or channel link.\n"
#                 "• Qualities are shown in full detail (FPS, codec, HDR, bitrate, size).\n"
#                 "• Chaptered videos: download just one chapter.\n"
#                 "• Multi-language videos: pick the audio track before downloading.\n"
#                 "• After a video link you can pick other videos of the same channel "
#                 "(Settings → \"Channel videos\").\n• Several links (one per line) = queue."),
#     "site_ig": ("📸 اینستاگرام\n\nلینک پست، ریلز یا آلبوم را بفرستید.\n"
#                 "• آلبوم‌های چندتایی با هم دانلود می‌شوند.\n• محتوای خصوصی دانلود نمی‌شود.",
#                 "📸 Instagram\n\nSend a post, reel or album link.\n"
#                 "• Multi-item albums are downloaded together.\n• Private content cannot be downloaded."),
#     "site_tt": ("🎵 تیک‌تاک\n\nلینک ویدیو را بفرستید (tiktok.com یا vm.tiktok.com).\n"
#                 "• لینک پروفایل (@name) لیست ویدیوها را برای انتخاب نشان می‌دهد.",
#                 "🎵 TikTok\n\nSend a video link (tiktok.com or vm.tiktok.com).\n"
#                 "• A profile link (@name) shows a list of videos to pick from."),
#     "site_ph": ("Pornhub\n\nلینک ویدیو، پلی‌لیست یا صفحهٔ مدل/کانال را بفرستید.",
#                 "Pornhub\n\nSend a video, playlist or model/channel link."),
#     "site_bg": ("Beeg\n\nلینک صفحهٔ ویدیو را بفرستید. پیدا کردن کیفیت‌ها چند ثانیه طول می‌کشد.",
#                 "Beeg\n\nSend the video page link. Finding the qualities takes a few seconds."),
#     "sp_head": ("🔐 بخش ویژه\n\nلینک ویژه خود را بفرستید:", "🔐 Special area\n\nSend your special link:"),
#     "sp_ask": ("🔐 این بخش قفل است.\nرمز دسترسی را بفرستید (پیام شما بلافاصله پاک می‌شود).\n"
#                "فقط یک بار لازم است؛ بعد از آن دسترسی شما دائمی می‌شود.",
#                "🔐 This area is locked.\nSend the access password (your message is deleted right away).\n"
#                "You only need it once; after that your access is permanent."),
#     "sp_nopw": ("🔐 این بخش فقط برای کاربران مجاز است. برای دسترسی با پشتیبانی تماس بگیرید: /support",
#                 "🔐 This area is for authorized users only. Contact support for access: /support"),
#     "sp_ok": ("✅ دسترسی فعال شد. دیگر نیازی به رمز نیست.", "✅ Access granted. You won't need the password again."),
#     "sp_bad": ("❌ رمز اشتباه است. تلاش باقی‌مانده: {n}", "❌ Wrong password. Attempts left: {n}"),
#     "sp_lock": ("⛔ تلاش‌های زیاد. {m} دقیقه صبر کنید.", "⛔ Too many attempts. Wait {m} min."),
#     "adult_locked": ("🔐 این سایت فقط برای کاربران مجاز است. از «بخش ویژه» (/special) وارد شوید.",
#                      "🔐 This site is for authorized users only. Open the special area (/special)."),
#         "opt_head": ("⚙️ این لینک را چطور دانلود کنم؟", "⚙️ How should I download this link?"),
#     "opt_normal": ("⬇️ دانلود عادی", "⬇️ Normal download"),
#     "opt_audio": ("🎵 فقط صدا", "🎵 Audio only"),
#     "opt_range": ("⏱ بازه زمانی (مثلاً 30:00-45:00)", "⏱ Time range (e.g. 30:00-45:00)"),
#     "opt_subs": ("💬 با زیرنویس", "💬 With subtitles"),
#     "site_wrong": ("❌ الان روی حالت «{s}» هستید و فقط لینک همان سایت قبول می‌شود.\nبرای سایت دیگر /start بزنید و آن را انتخاب کنید.",
#                    "❌ You are in \"{s}\" mode; only links from that site are accepted.\nUse /start and pick another site."),
#     "settings_text": (
#         "⚙️ تنظیمات (روی هر دکمه بزنید تا عوض شود)\n\n"
#         "🎯 کیفیت: انتخاب خودکار به‌جای پرسیدن\n"
#         "📝 نام فایل: خودکار = عنوان ویدیو\n"
#         "📋 پیشنهاد ویدیوهای کانال: بعد از لینک یوتیوب بپرس ویدیوهای دیگر کانال هم لیست شود\n"
#         "🗜 فشرده‌سازی: کم کردن حجم با ffmpeg\n"
#         "📦 اگر بیشتر از ۵۰MB بود: بپرس / فشرده / تقسیم / فقط روی PC\n"
#         "📤 ارسال به صورت: ویدیو، فایل یا فقط صدا (m4a)\n"
#         "📡 مقصد ارسال: بپرس هر بار / فقط ربات / ربات + کانال‌های ⭐ / فقط کانال‌های ⭐ (داخل ربات نفرستد)\n"
#         "💾 نگه‌داشتن نسخه روی PC\n"
#         "🗑 حذف بعد از ارسال: فایل‌های /files بعد از ارسال موفق پاک شوند\n"
#         "💬 کپشن: نام، حجم و مدت زیر ویدیو\n"
#         "🙈 اسپویلر: تار کردن پیش‌نمایش ویدیو\n"
#         "🛡 محافظت: جلوگیری از فوروارد و ذخیره\n"
#         "🌐 زبان ربات\n\n"
#         "برای مدیریت کانال‌ها و گروه‌ها: /channels",
#         "⚙️ Settings (tap a button to change it)\n\n"
#         "🎯 Quality: pick automatically instead of asking\n"
#         "📝 Filename: auto = the video title\n"
#         "📋 Suggest channel videos: after a YouTube link, offer the channel's other videos\n"
#         "🗜 Compression: shrink videos with ffmpeg\n"
#         "📦 If over 50MB: ask / compress / split / keep on PC\n"
#         "📤 Send as: video, file or audio only (m4a)\n"
#         "📡 Destination: ask each time / bot only / bot + ⭐ channels / ⭐ channels only (not in the bot)\n"
#         "💾 Keep a copy on the PC\n"
#         "🗑 Delete after send: remove /files items after a successful send\n"
#         "💬 Caption: name, size and duration under the video\n"
#         "🙈 Spoiler: blur the video preview\n"
#         "🛡 Protect: block forwarding and saving\n"
#         "🌐 Bot language\n\n"
#         "Manage channels and groups: /channels"),
#     "help": (
#         "📖 راهنما\n\n"
#         "• لینک ویدیو را بفرستید (یوتیوب، سرویس‌های ویژه، m3u8 و …).\n"
#         "• با دکمه‌ها به سؤال‌ها جواب بدهید (یا تایپ کنید). کنار هر کیفیت حجم تقریبی آن نوشته می‌شود.\n"
#         "• لینک پلی‌لیست/کانال (یا ویدیوی یوتیوب + «ویدیوهای بیشتر») = لیست قابل انتخاب.\n"
#         "• چند لینک (هر کدام در یک خط) یا /add لینک = صف.\n"
#         "• ویدیوی بزرگ را فشرده یا تقسیم کنید (/settings).\n"
#         "• چند کانال/گروه اضافه کنید (/channels) و برای هر ویدیو انتخاب کنید به کدام‌ها برود، "
#         "و اینکه داخل ربات هم فرستاده شود یا نه.\n\n"
#         "دستورها:\n"
#         "/me پروفایل و مصرف امروز\n"
#         "/settings تنظیمات\n"
#         "/files فایل‌های ذخیره‌شده\n"
#         "/history تاریخچه دانلود\n"
#         "/queue نمایش صف  •  /clearqueue خالی کردن صف\n"
#         "/cancel لغو کار فعلی\n"
#         "/channels مدیریت کانال‌ها و گروه‌ها\n"
#         "/support پشتیبانی\n"
#         "/pin تنظیم رمز  •  /removepin حذف رمز  •  /lock قفل فوری\n"
#         "/redeem کد دعوت",
#         "📖 Help\n\n"
#         "• Send a video link (YouTube, special services, m3u8, …).\n"
#         "• Answer the questions with the buttons (or type). Every quality shows its approximate size.\n"
#         "• A playlist/channel link (or a YouTube video + \"more videos\") shows a selectable list.\n"
#         "• Several links (one per line) or /add <link> = queue.\n"
#         "• Compress or split big videos (/settings).\n"
#         "• Add several channels/groups (/channels) and choose per video where it goes, "
#         "and whether it is also sent inside the bot.\n\n"
#         "Commands:\n"
#         "/me profile and today's usage\n"
#         "/settings options\n"
#         "/files saved files\n"
#         "/history download history\n"
#         "/queue show queue  •  /clearqueue empty it\n"
#         "/cancel stop the current job\n"
#         "/channels manage channels and groups\n"
#         "/support contact support\n"
#         "/pin set PIN  •  /removepin remove it  •  /lock lock now\n"
#         "/redeem invite code"),
#     "profile": (
#         "👤 پروفایل\n\nشناسه: {uid}\nنقش: {role}\nوضعیت: {status}\nعضویت: {joined}\n\n"
#         "📊 امروز: {cnt}/{lc} دانلود\n"
#         "💾 حجم امروز: {mbu} MB\n"
#         "📉 باقی‌مانده امروز: {remain} MB\n"
#         "📈 سقف مجاز روزانه: {lm} MB\n"
#         "🧮 مجموع: {jobs} دانلود • {total}\n"
#         "📂 فایل‌های ذخیره‌شده: {kept} / {kq}\n"
#         "🔐 قفل PIN: {pin}\n"
#         "📡 کانال/گروه: {ch}",
#         "👤 Profile\n\nID: {uid}\nRole: {role}\nStatus: {status}\nJoined: {joined}\n\n"
#         "📊 Today: {cnt}/{lc} downloads\n"
#         "💾 Used today: {mbu} MB\n"
#         "📉 Remaining today: {remain} MB\n"
#         "📈 Daily limit: {lm} MB\n"
#         "🧮 Total: {jobs} downloads • {total}\n"
#         "📂 Saved files: {kept} / {kq}\n"
#         "🔐 PIN lock: {pin}\n"
#         "📡 Channels/groups: {ch}"),
#     "support": (
#         "🛎 پشتیبانی\n\n"
#         "اگر مشکلی پیش آمد، اسکرین‌شات بگیرید و برای پشتیبانی بفرستید:\n"
#         "👉 {link}\n\n"
#         "یا مستقیم پیام بدهید (آیدی عددی: {sid}).",
#         "🛎 Support\n\n"
#         "If something goes wrong, take a screenshot and message support:\n"
#         "👉 {link}\n\n"
#         "Or message directly (numeric ID: {sid})."),
#     "support_none": (
#         "🛎 پشتیبانی هنوز تنظیم نشده است. بعداً دوباره امتحان کنید.",
#         "🛎 Support is not configured yet. Try again later."),
#     # ---- channels --------------------------------------------------
#     "ch_head": (
#         "📡 کانال‌ها و گروه‌های شما ({n}/{m})\n\n{items}\n\n"
#         "⭐ = مقصد پیش‌فرض (در حالت «بپرس» از قبل انتخاب می‌شود، و در حالت‌های «ربات + کانال‌ها» و «فقط کانال‌ها» خودکار استفاده می‌شود)\n"
#         "🗑 = حذف از لیست\n\n"
#         "مقصد ارسال را در /settings → «مقصد ارسال» تنظیم کنید.",
#         "📡 Your channels and groups ({n}/{m})\n\n{items}\n\n"
#         "⭐ = default destination (pre-selected in \"Ask\" mode, and used automatically in \"Bot + channels\" and \"Channels only\" modes)\n"
#         "🗑 = remove from the list\n\n"
#         "Choose where videos go in /settings → \"Destination\"."),
#     "ch_empty": ("هنوز کانال یا گروهی اضافه نکرده‌اید.", "You haven't added any channel or group yet."),
#     "ch_add": ("➕ افزودن کانال/گروه", "➕ Add channel/group"),
#     "ch_ask": (
#         "📡 یکی از این‌ها را بفرستید:\n"
#         "• @username کانال/گروه\n"
#         "• لینک t.me/username\n"
#         "• آیدی عددی مثل -1001234567890\n"
#         "• یا یک پیام را از آن کانال/گروه برای من فوروارد کنید\n\n"
#         "شرایط: ربات باید ادمین آن کانال/گروه باشد (با اجازهٔ ارسال پیام) و شما هم باید ادمین همان‌جا باشید.",
#         "📡 Send one of these:\n"
#         "• the @username of the channel/group\n"
#         "• a t.me/username link\n"
#         "• a numeric ID like -1001234567890\n"
#         "• or forward any message from that channel/group to me\n\n"
#         "Requirements: the bot must be an admin there (allowed to post) and you must be an admin of it too."),
#     "ch_added": ("✅ «{c}» اضافه شد.", "✅ \"{c}\" added."),
#     "ch_bad": ("❌ کانال/گروه پیدا نشد یا ربات به آن دسترسی ندارد.", "❌ Channel/group not found or the bot has no access."),
#     "ch_notadmin_bot": ("❌ ربات در آن‌جا ادمین نیست (یا اجازهٔ ارسال پیام ندارد). ابتدا ربات را ادمین کنید.",
#                         "❌ The bot is not an admin there (or can't post). Make the bot an admin first."),
#     "ch_notadmin_user": ("❌ شما در آن کانال/گروه ادمین نیستید.", "❌ You are not an admin of that channel/group."),
#     "ch_dup": ("این کانال/گروه قبلاً اضافه شده است.", "This channel/group is already in your list."),
#     "ch_full": ("حداکثر {n} کانال/گروه می‌توانید داشته باشید.", "You can have at most {n} channels/groups."),
#     "ch_removed": ("حذف شد.", "Removed."),
#     "ch_send_fail": ("⚠️ ارسال به «{c}» ناموفق بود: {e}", "⚠️ Sending to \"{c}\" failed: {e}"),
#     "ch_done": ("✅ ارسال شد به: {c}", "✅ Sent to: {c}"),
#     "dest_ask": (
#         "📡 این ویدیو به کجا ارسال شود؟\nروی هر گزینه بزنید تا روشن/خاموش شود، بعد «ارسال» را بزنید.\n"
#         "اگر «همین ربات» را خاموش کنید، فایل داخل ربات فرستاده نمی‌شود.",
#         "📡 Where should this video go?\nTap an option to toggle it, then press \"Send\".\n"
#         "If you turn off \"This bot\", the file is not sent inside the bot."),
#     "uploading": ("⬆️ در حال آپلود {n} …", "⬆️ Uploading {n} …"),
#     "preparing": ("⚙️ در حال آماده‌سازی…", "⚙️ Preparing…"),
#     "done": ("✅ انجام شد", "✅ Done"),
#     "send_failed": ("⚠️ ارسال انجام نشد", "⚠️ Nothing was sent"),
#     "dest_bot": ("🤖 همین ربات", "🤖 This bot"),
#     "dest_go": ("🚀 ارسال", "🚀 Send"),
#     "dest_none": ("حداقل یک مقصد را انتخاب کنید.", "Select at least one destination."),
#     "on": ("روشن", "on"),
#     "off": ("خاموش", "off"),
# }


# def T(lang, key, **kw):
#     pair = STR[key]
#     s = pair[0] if lang == "fa" else pair[1]
#     return s.format(**kw) if kw else s


# def pick(pair, lang):
#     return pair[0] if lang == "fa" else pair[1]


# # ---------------------------------------------------------------------
# # Settings definitions
# # ---------------------------------------------------------------------

# DEFAULTS = {
#     "quality": "ask",
#     "name": "auto",
#     "more": "on",
#     "compress": "off",
#     "toolarge": "ask",
#     "send_as": "video",
#     "dest": "ask",
#     "keep": "off",
#     "autodel": "on",
#     "caption": "on",
#     "spoiler": "off",
#     "protect": "off",
#     "lang": DEFAULT_LANG,
# }

# CHOICES = {
#     "quality": ["ask", "best", "1080", "720", "480", "360", "lowest"],
#     "name": ["ask", "auto"],
#     "more": ["on", "off"],
#     "compress": ["off", "auto", "720", "480", "360"],
#     "toolarge": ["ask", "compress", "split", "pc"],
#     "send_as": ["video", "file", "audio"],
#     "dest": ["ask", "bot", "both", "channels"],
#     "keep": ["off", "on"],
#     "autodel": ["on", "off"],
#     "caption": ["on", "off"],
#     "spoiler": ["off", "on"],
#     "protect": ["off", "on"],
#     "lang": ["fa", "en"],
# }

# TITLES = {
#     "quality": ("🎯 کیفیت", "🎯 Quality"),
#     "name": ("📝 نام فایل", "📝 Filename"),
#     "more": ("📋 ویدیوهای کانال", "📋 Channel videos"),
#     "compress": ("🗜 فشرده‌سازی", "🗜 Compression"),
#     "toolarge": ("📦 اگر >50MB", "📦 If >50MB"),
#     "send_as": ("📤 ارسال به صورت", "📤 Send as"),
#     "dest": ("📡 مقصد ارسال", "📡 Destination"),
#     "keep": ("💾 نسخه روی PC", "💾 Keep copy on PC"),
#     "autodel": ("🗑 حذف بعد از ارسال", "🗑 Delete after send"),
#     "caption": ("💬 کپشن", "💬 Caption"),
#     "spoiler": ("🙈 اسپویلر", "🙈 Spoiler"),
#     "protect": ("🛡 محافظت", "🛡 Protect"),
#     "lang": ("🌐 زبان", "🌐 Language"),
# }

# _ON = ("روشن", "On")
# _OFF = ("خاموش", "Off")
# VALUES = {
#     "quality": {
#         "ask": ("بپرس", "Ask me"), "best": ("بهترین", "Best"), "1080": ("1080p", "1080p"),
#         "720": ("720p", "720p"), "480": ("480p", "480p"), "360": ("360p", "360p"),
#         "lowest": ("کمترین", "Lowest"),
#     },
#     "name": {"ask": ("بپرس", "Ask me"), "auto": ("خودکار (عنوان)", "Auto (title)")},
#     "more": {"on": _ON, "off": _OFF},
#     "compress": {
#         "off": _OFF, "auto": ("خودکار (تا ۵۰MB)", "Auto (fit 50MB)"),
#         "720": ("همیشه 720p", "Always 720p"), "480": ("همیشه 480p", "Always 480p"),
#         "360": ("همیشه 360p", "Always 360p"),
#     },
#     "toolarge": {
#         "ask": ("بپرس", "Ask me"), "compress": ("فشرده کن", "Compress"),
#         "split": ("تقسیم کن", "Split"), "pc": ("فقط روی PC", "PC only"),
#     },
#     "send_as": {"video": ("ویدیو", "Video"), "file": ("فایل", "File"), "audio": ("فقط صدا", "Audio only")},
#     "dest": {
#         "ask": ("هر بار بپرس", "Ask each time"),
#         "bot": ("فقط ربات", "Bot only"),
#         "both": ("ربات + کانال‌های ⭐", "Bot + ⭐ channels"),
#         "channels": ("فقط کانال‌های ⭐ (نه ربات)", "⭐ channels only (not bot)"),
#     },
#     "keep": {"off": _OFF, "on": _ON},
#     "autodel": {"on": _ON, "off": _OFF},
#     "caption": {"on": _ON, "off": _OFF},
#     "spoiler": {"off": _OFF, "on": _ON},
#     "protect": {"off": _OFF, "on": _ON},
#     "lang": {"fa": ("فارسی", "فارسی"), "en": ("English", "English")},
# }

# # ---------------------------------------------------------------------
# # Database (MongoDB)
# # ---------------------------------------------------------------------

# MC = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
# MDB = MC[MONGO_DB]
# USERS = MDB["users"]        # _id = telegram uid
# USAGE = MDB["usage"]        # _id = "uid:YYYY-MM-DD"
# HIST = MDB["history"]
# INVITES = MDB["invites"]    # _id = code
# KV = MDB["kv"]              # _id = key
# CHANNELS = MDB["channels"]  # one doc per (user, channel/group)
# CACHE = MDB["cache"]        # url+quality -> telegram file_id (NO video data, just an id)
# GLINKS = MDB["glinks"]      # links seen in groups, waiting to be opened in private chat
# FILES = MDB["files"]        # metadata of files kept on disk (/files)

# USER_DEFAULTS = {
#     "username": "", "name": "", "role": "user", "status": "pending",
#     "terms": 0, "joined": 0, "last_seen": 0, "settings": {},
#     "lim_count": None, "lim_mb": None, "jobs": 0, "bytes": 0,
#     "pin_salt": None, "pin_hash": None, "unlocked_until": 0,
#     "fails": 0, "locked_until": 0,
#     "adult": 0, "adult_fails": 0, "adult_locked": 0,
# }


# def init_db():
#     MC.admin.command("ping")
#     USAGE.create_index([("uid", 1), ("day", 1)])
#     HIST.create_index([("uid", 1), ("_id", -1)])
#     CHANNELS.create_index([("uid", 1), ("chat_id", 1)], unique=True)
#     FILES.create_index([("uid", 1), ("ts", -1)])
#     FILES.create_index("path")
#     USERS.create_index("status")
#     GLINKS.create_index("created", expireAfterSeconds=86400)   # group links expire after 24h


# def _norm(d):
#     if d is None:
#         return None
#     out = dict(USER_DEFAULTS)
#     out.update(d)
#     out["uid"] = d["_id"]
#     if not isinstance(out.get("settings"), dict):
#         out["settings"] = {}
#     return out


# def kv_get(k, default=""):
#     r = KV.find_one({"_id": k})
#     return r["v"] if r else default


# def kv_set(k, v):
#     KV.update_one({"_id": k}, {"$set": {"v": v}}, upsert=True)


# def get_user(uid):
#     return _norm(USERS.find_one({"_id": uid}))


# def upd(uid, **fields):
#     USERS.update_one({"_id": uid}, {"$set": fields})


# def ensure_user(tu):
#     now = int(time.time())
#     row = get_user(tu.id)
#     uname = tu.username or ""
#     name = tu.full_name or ""
#     if row is None:
#         if tu.id in ADMINS:
#             role, status = "admin", "active"
#         elif tu.id in LEGACY or REGISTRATION == "open":
#             role, status = "user", "active"
#         elif REGISTRATION == "invite":
#             role, status = "user", "new"
#         else:
#             role, status = "user", "pending"
#         doc = dict(USER_DEFAULTS)
#         doc.update({
#             "_id": tu.id, "username": uname, "name": name, "role": role,
#             "status": status, "joined": now, "last_seen": now, "settings": {},
#         })
#         try:
#             USERS.insert_one(doc)
#         except DuplicateKeyError:
#             pass
#     else:
#         upd(tu.id, username=uname, name=name, last_seen=now)
#         if tu.id in ADMINS and (row["role"] != "admin" or row["status"] != "active"):
#             upd(tu.id, role="admin", status="active")
#     return get_user(tu.id)


# def ulang(u):
#     l = (u.get("settings") or {}).get("lang")
#     return l if l in ("fa", "en") else DEFAULT_LANG


# def get_settings(uid):
#     st = dict(DEFAULTS)
#     row = get_user(uid)
#     if row:
#         st.update(row["settings"])
#     for k in DEFAULTS:
#         if st.get(k) not in CHOICES[k]:
#             st[k] = DEFAULTS[k]
#     return st


# def save_setting(uid, key, value):
#     USERS.update_one({"_id": uid}, {"$set": {f"settings.{key}": value}})


# def today():
#     return time.strftime("%Y-%m-%d")


# def usage_today(uid):
#     r = USAGE.find_one({"_id": f"{uid}:{today()}"})
#     return (r.get("cnt", 0), r.get("bytes", 0)) if r else (0, 0)


# def add_usage(uid, cnt=0, nbytes=0):
#     USAGE.update_one(
#         {"_id": f"{uid}:{today()}"},
#         {"$setOnInsert": {"uid": uid, "day": today()},
#          "$inc": {"cnt": cnt, "bytes": nbytes}},
#         upsert=True,
#     )
#     inc = {}
#     if cnt:
#         inc["jobs"] = cnt
#     if nbytes:
#         inc["bytes"] = nbytes
#     if inc:
#         USERS.update_one({"_id": uid}, {"$inc": inc})


# def limits(u):
#     """(daily_count, daily_mb) – 0 means unlimited."""
#     if u["role"] == "admin":
#         return 0, 0
#     mult = 3 if u["role"] == "vip" else 1
#     c = u["lim_count"] if u["lim_count"] is not None else DAILY_COUNT * mult
#     m = u["lim_mb"] if u["lim_mb"] is not None else DAILY_MB * mult
#     return c, m


# def check_quota(u):
#     lang = ulang(u)
#     c, m = limits(u)
#     cnt, by = usage_today(u["uid"])
#     if c and cnt >= c:
#         return T(lang, "q_count", n=c)
#     if m and by >= m * 1048576:
#         return T(lang, "q_mb", n=m)
#     return None


# def add_history(uid, url, name, size, ok):
#     HIST.insert_one({"uid": uid, "ts": int(time.time()), "url": url,
#                      "name": name, "size": size, "ok": 1 if ok else 0})
#     old = list(HIST.find({"uid": uid}, {"_id": 1}).sort("_id", -1).skip(100))
#     if old:
#         HIST.delete_many({"_id": {"$in": [o["_id"] for o in old]}})


# # ---- channels -------------------------------------------------------

# def user_channels(uid):
#     return list(CHANNELS.find({"uid": uid}).sort("added", 1))


# def chat_target(chat_id):
#     s = str(chat_id)
#     return int(s) if s.lstrip("-").isdigit() else s


# def parse_chat_ref(text):
#     """Turn what the user typed into something get_chat() accepts (or None)."""
#     t = (text or "").strip()
#     if not t:
#         return None
#     if t.lstrip("-").isdigit():
#         return int(t)
#     m = re.search(r"t(?:elegram)?\.me/c/(\d+)", t)
#     if m:
#         return int("-100" + m.group(1))
#     m = re.search(r"t(?:elegram)?\.me/([A-Za-z][A-Za-z0-9_]{3,})", t)
#     if m and m.group(1).lower() not in ("joinchat", "addlist"):
#         return "@" + m.group(1)
#     if t.startswith("@") and re.fullmatch(r"@[A-Za-z][A-Za-z0-9_]{3,}", t):
#         return t
#     if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,}", t):
#         return "@" + t
#     return None


# def fwd_chat_id(msg):
#     fc = getattr(msg, "forward_from_chat", None)
#     if fc:
#         return fc.id
#     fo = getattr(msg, "forward_origin", None)
#     c = getattr(fo, "chat", None) or getattr(fo, "sender_chat", None)
#     return c.id if c else None


# async def add_channel(bot, u, ref):
#     """Validate and store a channel/group. Returns (message_key, title)."""
#     uid = u["uid"]
#     if ref is None:
#         return "ch_bad", ""
#     if CHANNELS.count_documents({"uid": uid}) >= MAX_CHANNELS:
#         return "ch_full", ""
#     try:
#         chat = await bot.get_chat(ref)
#     except Exception:
#         return "ch_bad", ""
#     try:
#         me = await bot.get_chat_member(chat.id, bot.id)
#         if me.status not in ("administrator", "creator"):
#             return "ch_notadmin_bot", ""
#         if getattr(me, "can_post_messages", True) is False:
#             return "ch_notadmin_bot", ""
#     except Exception:
#         return "ch_notadmin_bot", ""
#     if u["role"] != "admin":
#         # a user may only add chats where HE is admin (nobody can spam other people's channels)
#         try:
#             um = await bot.get_chat_member(chat.id, uid)
#             if um.status not in ("administrator", "creator"):
#                 return "ch_notadmin_user", ""
#         except Exception:
#             return "ch_notadmin_user", ""
#     title = chat.title or (("@" + chat.username) if chat.username else str(chat.id))
#     try:
#         CHANNELS.insert_one({
#             "uid": uid, "chat_id": str(chat.id), "title": title[:60],
#             "default": False, "added": time.time(),
#         })
#     except DuplicateKeyError:
#         return "ch_dup", title
#     return "ch_added", title


# # ---- saved files (metadata only; the video stays on disk) -----------

# def user_dir(uid):
#     d = DOWNLOADS_DIR / str(uid)
#     d.mkdir(parents=True, exist_ok=True)
#     return d


# def register_file(uid, path):
#     p = Path(path)
#     try:
#         FILES.insert_one({"uid": uid, "name": p.name, "path": str(p),
#                           "size": p.stat().st_size, "ts": int(time.time())})
#     except Exception:
#         pass


# def remove_file_record(path):
#     FILES.delete_many({"path": str(path)})


# def list_user_files(uid):
#     out = []
#     for d in FILES.find({"uid": uid}).sort("ts", -1):
#         if Path(d["path"]).exists():
#             out.append(d)
#         else:
#             FILES.delete_one({"_id": d["_id"]})   # stale record
#     return out


# def sync_files():
#     """Register files that already exist in downloads/ but are not in MongoDB yet."""
#     known = {d["path"] for d in FILES.find({}, {"path": 1})}
#     owner = next(iter(sorted(ADMINS)), None)
#     for p in DOWNLOADS_DIR.rglob("*"):
#         if not p.is_file() or str(p) in known:
#             continue
#         if p.parent != DOWNLOADS_DIR and p.parent.name.isdigit():
#             uid = int(p.parent.name)
#         else:
#             uid = owner
#         if uid is None:
#             continue
#         st = p.stat()
#         FILES.insert_one({"uid": uid, "name": p.name, "path": str(p),
#                           "size": st.st_size, "ts": int(st.st_mtime)})


# def migrate_sqlite():
#     """One-time import of the old SQLite bot.db (set MIGRATE_SQLITE=1)."""
#     old = BASE_DIR / "bot.db"
#     if os.environ.get("MIGRATE_SQLITE") != "1" or not old.exists():
#         return
#     con = sqlite3.connect(str(old))
#     con.row_factory = sqlite3.Row
#     n = 0
#     for r in con.execute("SELECT * FROM users"):
#         d = dict(r)
#         uid = d.pop("uid")
#         if USERS.find_one({"_id": uid}):
#             continue
#         try:
#             d["settings"] = json.loads(d.get("settings") or "{}")
#         except Exception:
#             d["settings"] = {}
#         fwd = d["settings"].pop("forward", None)
#         ch = (d.pop("channel", "") or "").strip()
#         d["_id"] = uid
#         USERS.insert_one(d)
#         if ch:
#             try:
#                 CHANNELS.insert_one({"uid": uid, "chat_id": ch, "title": ch,
#                                      "default": True, "added": time.time()})
#                 if fwd == "on":
#                     save_setting(uid, "dest", "both")
#             except Exception:
#                 pass
#         n += 1
#     for r in con.execute("SELECT * FROM usage"):
#         USAGE.update_one({"_id": f"{r['uid']}:{r['day']}"},
#                          {"$set": {"uid": r["uid"], "day": r["day"],
#                                    "cnt": r["cnt"], "bytes": r["bytes"]}}, upsert=True)
#     for r in con.execute("SELECT * FROM invites"):
#         INVITES.update_one({"_id": r["code"]},
#                            {"$setOnInsert": {"uses": r["uses"], "created_by": r["created_by"]}},
#                            upsert=True)
#     for r in con.execute("SELECT * FROM history ORDER BY id"):
#         HIST.insert_one({"uid": r["uid"], "ts": r["ts"], "url": r["url"],
#                          "name": r["name"], "size": r["size"], "ok": r["ok"]})
#     con.close()
#     old.rename(BASE_DIR / "bot.db.migrated")
#     print(f"SQLite -> MongoDB migration done ({n} users).")


# # ---------------------------------------------------------------------
# # PIN helpers
# # ---------------------------------------------------------------------

# def hash_pin(pin, salt):
#     return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 200_000)


# def verify_pin(u, pin):
#     if not u["pin_hash"] or not u["pin_salt"]:
#         return False
#     return hmac.compare_digest(hash_pin(pin, bytes(u["pin_salt"])), bytes(u["pin_hash"]))


# # ---------------------------------------------------------------------
# # State
# # ---------------------------------------------------------------------

# sessions = {}   # chat_id -> Session
# queues = {}     # chat_id -> [(uid, url)]
# listings = {}   # chat_id -> [file docs]  (for /files)
# background = set()
# RATE = {}       # uid -> [timestamps]
# JOB_SEM = None
# FFMPEG = None
# HLS_TOOL = {}   # chat_id -> downloader DL_HLS_MODE value ("analyze" / "range" / "subs" / "")
# PENDING = {}     # chat_id -> (uid, url) منتظر انتخاب از منوی گزینه‌ها
# SITE_MODE = {}   # chat_id -> "yt" | "ig" | "tt" | "ph" | "bg"
# SITE_HOSTS = {
#     "yt": ("youtube.com", "youtu.be"),
#     "ig": ("instagram.com", "instagr.am"),
#     "tt": ("tiktok.com",),
#     "ph": ("pornhub",),
#     "bg": ("beeg",),
# }



# class Session:
#     def __init__(self, job_dir, u, url):
#         self.proc = None
#         self.dir = job_dir
#         self.uid = u["uid"]
#         self.role = u["role"]
#         self.lang = ulang(u)
#         self.url = url
#         self.cancelled = False
#         self.ff = None
#         self.fut = None
#         # ---- what the user sees (one message, edited in place) ----
#         self.log_msg = None
#         self.last_log_edit = 0.0
#         self.last_key = None
#         self.quality_txt = None
#         self.name_seen = False
#         self.name_default = ""     # default filename offered by the downloader (video title)
#         self.video_title = ""      # "Title [duration]" line
#         self.bar = None
#         self.bar_size = ""
#         # ---- question currently waiting for an answer ----
#         self.ask = None
#         self.ask_text = ""
#         self.ask_handled = False
#         self.markup = None
#         self.options = []
#         self.sizes = {}            # height -> "15.2 MB"
#         self.seen_h = set()
#         # ---- playlist picker ----
#         self.items = []            # [(idx, title, duration)]
#         self.sel = set()
#         self.sel_page = 0
#         self.list_title = ""
#         # ---- destinations for the finished file ----
#         self.stage = ""            # current step text shown in the ONE status message
#         self.delivered = False
#         self.dest = None           # {"bot": bool, "chs": [channel docs]}
#         self.dest_sel = None       # live selection while the user chooses
#         self.dest_chs = []
#         # ---- new downloader features (chapters / audio tracks / notes) ----
#         self.chapters = []         # [(i, title, start, end)]  "C i) title [a-b]"
#         self.audio_tracks = []     # [(i, label)]              "A i) lang • codec • kbps"
#         self.notes = []            # "Note:" / "Est:" lines relayed to the user
#         self.hls_tool = ""         # DL_HLS_MODE for the advanced stream tools

#     def alive(self):
#         return self.proc is not None and self.proc.returncode is None


# def spawn(coro):
#     task = asyncio.create_task(coro)
#     background.add(task)
#     task.add_done_callback(background.discard)


# def setup_ffmpeg():
#     """Find ffmpeg (system or imageio-ffmpeg) and make it visible on PATH."""
#     global FFMPEG
#     found = shutil.which("ffmpeg")
#     if found:
#         FFMPEG = found
#         return
#     try:
#         import imageio_ffmpeg

#         src = imageio_ffmpeg.get_ffmpeg_exe()
#     except Exception:
#         FFMPEG = None
#         return

#     FFBIN_DIR.mkdir(exist_ok=True)
#     target = FFBIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
#     if not target.exists():
#         shutil.copy(src, target)
#         if os.name != "nt":
#             os.chmod(target, 0o755)
#     FFMPEG = str(target)
#     os.environ["PATH"] = str(FFBIN_DIR) + os.pathsep + os.environ.get("PATH", "")


# # ---------------------------------------------------------------------
# # Helpers
# # ---------------------------------------------------------------------

# def kb(rows_, cancel=True):
#     rows_ = list(rows_)
#     if cancel:
#         rows_.append([InlineKeyboardButton("❌ لغو | Cancel", callback_data="cancel")])
#     return InlineKeyboardMarkup(rows_)


# CANCEL_KB = kb([])


# def mb(n):
#     return f"{n / 1048576:.1f} MB"


# def fmt_dur(sec):
#     sec = int(sec)
#     h, r = divmod(sec, 3600)
#     m, s = divmod(r, 60)
#     return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# def fmt_time(ts):
#     return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "-"


# def auto_name():
#     return "video_" + time.strftime("%Y%m%d_%H%M%S")


# def unique_path(folder, name):
#     p = folder / name
#     i = 1
#     while p.exists():
#         p = folder / f"{Path(name).stem}_{i}{Path(name).suffix}"
#         i += 1
#     return p


# def dir_size(d):
#     total = 0
#     try:
#         for f in Path(d).rglob("*"):
#             if f.is_file():
#                 total += f.stat().st_size
#     except Exception:
#         pass
#     return total


# def save_to_pc(f, uid, role):
#     d = user_dir(uid)
#     if role != "admin" and KEEP_QUOTA_MB:
#         if dir_size(d) + f.stat().st_size > KEEP_QUOTA_MB * 1048576:
#             raise ValueError("quota")
#     dest = unique_path(d, f.name)
#     shutil.move(str(f), str(dest))
#     register_file(uid, dest)
#     return dest


# def kill_tree(proc):
#     try:
#         if os.name == "nt":
#             subprocess.run(
#                 ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
#                 capture_output=True,
#             )
#         else:
#             proc.kill()
#     except Exception:
#         pass


# def extract_urls(text):
#     lines = [l.strip() for l in text.splitlines() if l.strip()]
#     if lines and all(URL_LINE.match(l) for l in lines):
#         return lines
#     return []


# def pick_quality(options, pref):
#     if not options or pref == "ask":
#         return None
#     if pref == "best":
#         return max(options, key=lambda o: o[1])
#     if pref == "lowest":
#         return min(options, key=lambda o: o[1])
#     target = int(pref)
#     below = [o for o in options if o[1] <= target]
#     if below:
#         return max(below, key=lambda o: o[1])
#     return min(options, key=lambda o: o[1])


# async def send_text(bot, chat_id, text, markup=None):
#     text = text.strip()
#     chunks = []
#     while text:
#         chunks.append(text[:4000])
#         text = text[4000:]
#     for i, c in enumerate(chunks):
#         last = i == len(chunks) - 1
#         await bot.send_message(chat_id, c, reply_markup=markup if last else None)


# async def feed(s, text):
#     try:
#         s.proc.stdin.write((text + "\n").encode("utf-8"))
#         await s.proc.stdin.drain()
#         return True
#     except Exception:
#         return False


# async def is_private_host(host):
#     loop = asyncio.get_running_loop()
#     try:
#         infos = await loop.run_in_executor(None, socket.getaddrinfo, host, None)
#     except Exception:
#         return False
#     for i in infos:
#         try:
#             ip = ipaddress.ip_address(i[4][0].split("%")[0])
#         except ValueError:
#             continue
#         if (ip.is_private or ip.is_loopback or ip.is_link_local
#                 or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
#             return True
#     return False


# def has_adult(u):
#     """Special area (adult sites): admin, VIP, or a user who was granted access / unlocked it."""
#     return u["role"] in ("admin", "vip") or bool(u.get("adult"))


# async def check_url(u, url):
#     """Returns an error key (see STR) or None."""
#     p = urlparse(url)
#     if p.scheme not in ("http", "https") or not p.hostname:
#         return "badurl"
#     if u["role"] == "admin":
#         return None
#     host = p.hostname.lower()
#     if any(d in host for d in BLOCKED_DOMAINS):
#         return "blocked"
#     if any(d in host for d in ADMIN_ONLY_DOMAINS):
#         return "restricted"
#     if any(d in host for d in ADULT_DOMAINS) and not has_adult(u):
#         return "adult_locked"
#     if BLOCK_PRIVATE and await is_private_host(host):
#         return "private"
#     return None


# async def notify_admins(bot, text, markup=None):
#     for aid in ADMINS:
#         try:
#             await bot.send_message(aid, text, reply_markup=markup)
#         except Exception:
#             pass


# # ---------------------------------------------------------------------
# # Access gate (accounts, terms, lock, rate limit)
# # ---------------------------------------------------------------------

# def rate_ok(uid):
#     now = time.time()
#     lst = [t for t in RATE.get(uid, []) if now - t < 10]
#     lst.append(now)
#     RATE[uid] = lst
#     return len(lst) <= 10


# async def handle_locked(update, context, u):
#     bot = context.bot
#     cid = update.effective_chat.id
#     lang = ulang(u)
#     now = int(time.time())

#     if u["locked_until"] > now:
#         await bot.send_message(cid, T(lang, "pinlock", m=(u["locked_until"] - now) // 60 + 1))
#         return None

#     msg = update.message
#     if (msg and msg.text and not msg.text.startswith("/")
#             and context.user_data.get("await_pin")):
#         try:
#             await msg.delete()
#         except Exception:
#             pass
#         if verify_pin(u, msg.text.strip()):
#             upd(u["uid"], unlocked_until=now + SESSION_HOURS * 3600, fails=0)
#             context.user_data.pop("await_pin", None)
#             await bot.send_message(cid, T(lang, "unlocked"))
#         else:
#             fails = u["fails"] + 1
#             if fails >= 5:
#                 upd(u["uid"], fails=0, locked_until=now + 300)
#                 await bot.send_message(cid, T(lang, "pinlock", m=5))
#             else:
#                 upd(u["uid"], fails=fails)
#                 await bot.send_message(cid, T(lang, "badpin", n=5 - fails))
#         return None

#     context.user_data["await_pin"] = True
#     await bot.send_message(cid, T(lang, "locked"))
#     return None


# async def gate(update, context):
#     """Return the user row if the request may proceed, else None (already answered)."""
#     tu = update.effective_user
#     chat = update.effective_chat
#     if not tu or tu.is_bot or not chat or chat.type != "private":
#         return None
#     bot = context.bot
#     cid = chat.id
#     u = ensure_user(tu)
#     lang = ulang(u)

#     if u["status"] == "banned":
#         if update.message:
#             await bot.send_message(cid, T(lang, "banned"))
#         return None

#     if not u["terms"]:
#         await bot.send_message(
#             cid, T(lang, "terms"),
#             reply_markup=InlineKeyboardMarkup(
#                 [[InlineKeyboardButton(T(lang, "accept"), callback_data="terms:ok")]]
#             ),
#         )
#         return None

#     if u["status"] == "new":
#         await bot.send_message(cid, T(lang, "need_invite"))
#         return None
#     if u["status"] == "pending":
#         await bot.send_message(cid, T(lang, "pending"))
#         return None

#     if kv_get("maint") == "1" and u["role"] != "admin":
#         await bot.send_message(cid, T(lang, "maint"))
#         return None

#     now = int(time.time())
#     if u["pin_hash"]:
#         if u["unlocked_until"] < now:
#             return await handle_locked(update, context, u)
#         upd(u["uid"], unlocked_until=now + SESSION_HOURS * 3600)

#     if not rate_ok(tu.id):
#         if update.message:
#             await bot.send_message(cid, T(lang, "rate"))
#         return None
#     return u


# # ---------------------------------------------------------------------
# # ffmpeg tools
# # ---------------------------------------------------------------------

# async def probe(f):
#     info = {"duration": None, "width": None, "height": None}
#     if not FFMPEG:
#         return info
#     try:
#         p = await asyncio.create_subprocess_exec(
#             FFMPEG, "-hide_banner", "-i", str(f),
#             stdout=asyncio.subprocess.PIPE,
#             stderr=asyncio.subprocess.PIPE,
#         )
#         _, err = await p.communicate()
#         txt = err.decode("utf-8", "replace")
#         m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
#         if m:
#             info["duration"] = (
#                 int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
#             )
#         m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", txt)
#         if m:
#             info["width"], info["height"] = int(m.group(1)), int(m.group(2))
#     except Exception:
#         pass
#     return info


# async def make_thumb(f):
#     out = JOBS_DIR / (uuid.uuid4().hex[:8] + ".jpg")
#     try:
#         p = await asyncio.create_subprocess_exec(
#             FFMPEG, "-y", "-nostdin", "-ss", "1", "-i", str(f),
#             "-frames:v", "1", "-vf", "scale=320:-2", str(out),
#             stdout=asyncio.subprocess.DEVNULL,
#             stderr=asyncio.subprocess.DEVNULL,
#         )
#         await asyncio.wait_for(p.wait(), timeout=30)
#         if out.exists():
#             return out.read_bytes()
#     except Exception:
#         pass
#     finally:
#         try:
#             out.unlink()
#         except Exception:
#             pass
#     return None


# async def compress(bot, chat_id, s, f, fit=False, height=None):
#     lang = s.lang
#     if not FFMPEG:
#         await bot.send_message(chat_id, T(lang, "ffmpeg_missing"))
#         return None

#     info = await probe(f)
#     dur = info["duration"]
#     out = s.dir / (f.stem + ".c.mp4")
#     target_h = height
#     cmd = [FFMPEG, "-y", "-nostdin", "-i", str(f)]

#     if fit:
#         if not dur:
#             await bot.send_message(chat_id, T(lang, "no_duration"))
#             return None
#         v_bps = int(TARGET_SIZE * 8 / dur) - 96_000
#         if v_bps < 120_000:
#             await bot.send_message(chat_id, T(lang, "too_long"))
#             return None
#         target_h = (
#             720 if v_bps > 1_500_000
#             else 480 if v_bps > 700_000
#             else 360 if v_bps > 300_000
#             else 240
#         )
#         cmd += [
#             "-c:v", "libx264", "-preset", "veryfast",
#             "-b:v", str(v_bps), "-maxrate", str(int(v_bps * 1.2)),
#             "-bufsize", str(v_bps * 2),
#         ]
#     else:
#         cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28"]

#     if target_h and (not info["height"] or info["height"] > target_h):
#         cmd += ["-vf", f"scale=-2:{target_h}"]

#     cmd += [
#         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
#         "-movflags", "+faststart", "-progress", "pipe:1", "-nostats",
#         str(out),
#     ]

#     status = await stage_status(bot, chat_id, s, T(lang, "compressing", p=0))
#     proc = await asyncio.create_subprocess_exec(
#         *cmd,
#         stdout=asyncio.subprocess.PIPE,
#         stderr=asyncio.subprocess.STDOUT,
#     )
#     s.ff = proc
#     tail = []
#     last_edit = 0.0

#     try:
#         while True:
#             line = await proc.stdout.readline()
#             if not line:
#                 break
#             t = line.decode("utf-8", "replace").strip()
#             if t.startswith(("out_time_us=", "out_time_ms=")):
#                 try:
#                     sec = int(t.split("=", 1)[1]) / 1_000_000
#                 except ValueError:
#                     continue
#                 if dur and time.time() - last_edit >= 4:
#                     last_edit = time.time()
#                     pct = min(99, int(sec / dur * 100))
#                     try:
#                         await status.edit_text(T(lang, "compressing", p=pct), reply_markup=CANCEL_KB)
#                     except Exception:
#                         pass
#             else:
#                 tail.append(t)
#                 tail = tail[-6:]
#         await proc.wait()
#     finally:
#         s.ff = None
#         try:
#             await status.delete()
#         except Exception:
#             pass

#     if s.cancelled:
#         return None
#     if proc.returncode != 0 or not out.exists():
#         await bot.send_message(chat_id, T(lang, "compress_fail", e="\n".join(tail[-4:])))
#         return None
#     return out


# async def split_file(bot, chat_id, s, f):
#     lang = s.lang
#     if not FFMPEG:
#         await bot.send_message(chat_id, T(lang, "ffmpeg_missing"))
#         return []
#     info = await probe(f)
#     dur = info["duration"]
#     if not dur:
#         await bot.send_message(chat_id, T(lang, "no_duration"))
#         return []

#     size = f.stat().st_size
#     seg = max(10, int(dur * (TARGET_SIZE / size) * 0.9))
#     suffix = f.suffix or ".mp4"
#     pattern = s.dir / (f.stem + "_part%03d" + suffix)

#     status = await stage_status(bot, chat_id, s, T(lang, "splitting"))
#     proc = await asyncio.create_subprocess_exec(
#         FFMPEG, "-y", "-nostdin", "-i", str(f),
#         "-map", "0:v?", "-map", "0:a?", "-c", "copy",
#         "-f", "segment", "-segment_time", str(seg),
#         "-reset_timestamps", "1", str(pattern),
#         stdout=asyncio.subprocess.DEVNULL,
#         stderr=asyncio.subprocess.PIPE,
#     )
#     s.ff = proc
#     try:
#         _, err = await proc.communicate()
#     finally:
#         s.ff = None
#         try:
#             await status.delete()
#         except Exception:
#             pass

#     if s.cancelled:
#         return []
#     parts = sorted(s.dir.glob(f.stem + "_part*" + suffix))
#     if proc.returncode != 0 or not parts:
#         tail = err.decode("utf-8", "replace").strip().splitlines()[-3:]
#         await bot.send_message(chat_id, T(lang, "split_fail", e="\n".join(tail)))
#         return []
#     return parts


# async def extract_audio(bot, chat_id, s, f):
#     lang = s.lang
#     if not FFMPEG:
#         await bot.send_message(chat_id, T(lang, "ffmpeg_missing"))
#         return None
#     out = s.dir / (f.stem + ".m4a")
#     status = await stage_status(bot, chat_id, s, T(lang, "extracting"))
#     proc = await asyncio.create_subprocess_exec(
#         FFMPEG, "-y", "-nostdin", "-i", str(f), "-vn",
#         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out),
#         stdout=asyncio.subprocess.DEVNULL,
#         stderr=asyncio.subprocess.PIPE,
#     )
#     s.ff = proc
#     try:
#         _, err = await proc.communicate()
#     finally:
#         s.ff = None
#         try:
#             await status.delete()
#         except Exception:
#             pass
#     if s.cancelled:
#         return None
#     if proc.returncode != 0 or not out.exists():
#         tail = err.decode("utf-8", "replace").strip().splitlines()[-3:]
#         await bot.send_message(chat_id, T(lang, "audio_fail", e="\n".join(tail)))
#         return None
#     return out


# # ---------------------------------------------------------------------
# # Destination chooser  (this bot / one or more channels & groups)
# # ---------------------------------------------------------------------

# def dest_markup(s):
#     lang = s.lang
#     sel = s.dest_sel
#     rows_ = [[InlineKeyboardButton(
#         ("✅ " if sel["bot"] else "⬜ ") + T(lang, "dest_bot"), callback_data="dst:b")]]
#     for c in s.dest_chs:
#         cid = str(c["_id"])
#         rows_.append([InlineKeyboardButton(
#             ("✅ " if cid in sel["ch"] else "⬜ ") + "📡 " + c["title"][:40],
#             callback_data=f"dst:c:{cid}")])
#     rows_.append([InlineKeyboardButton(T(lang, "dest_go"), callback_data="dst:go")])
#     return kb(rows_)


# async def ask_dest(bot, chat_id, s, chs):
#     s.dest_chs = chs
#     s.dest_sel = {"bot": True, "ch": {str(c["_id"]) for c in chs if c.get("default")}}
#     fut = asyncio.get_running_loop().create_future()
#     s.fut = fut
#     await set_stage(bot, chat_id, s, T(s.lang, "dest_ask"), dest_markup(s))
#     try:
#         res = await asyncio.wait_for(fut, 600)
#     except asyncio.TimeoutError:
#         res = "go"
#     finally:
#         s.fut = None
#         s.markup = None
#     sel = s.dest_sel
#     s.dest_sel = None
#     if res == "cancel" or s.cancelled:
#         return None
#     use_bot = sel["bot"] or not sel["ch"]
#     return {"bot": use_bot, "chs": [c for c in chs if str(c["_id"]) in sel["ch"]]}


# async def resolve_dest(bot, chat_id, s, st):
#     """Decide (once per job) where the finished file(s) go."""
#     if s.dest is not None:
#         return s.dest
#     chs = user_channels(s.uid)
#     mode = st["dest"]
#     defaults = [c for c in chs if c.get("default")]
#     if not chs or mode == "bot":
#         s.dest = {"bot": True, "chs": []}
#     elif mode == "both":
#         s.dest = {"bot": True, "chs": defaults}
#     elif mode == "channels":
#         s.dest = {"bot": not defaults, "chs": defaults}
#     else:
#         s.dest = await ask_dest(bot, chat_id, s, chs)
#     return s.dest


# # ---------------------------------------------------------------------
# # Sending files
# # ---------------------------------------------------------------------

# async def send_one(bot, chat_id, s, f, st, label="", kind=None):
#     """Upload once, then re-use the Telegram file_id for every other destination."""
#     lang = s.lang
#     size = f.stat().st_size
#     if size > MAX_UPLOAD:
#         await bot.send_message(chat_id, T(lang, "too_big_upload", n=f.name, s=mb(size)))
#         return False

#     kind = kind or st["send_as"]
#     if kind == "video" and f.suffix.lower() != ".mp4":
#         kind = "file"
#     if kind == "audio" and f.suffix.lower() not in (".m4a", ".mp3"):
#         kind = "file"

#     dest = s.dest or {"bot": True, "chs": []}
#     targets = []
#     if dest["bot"]:
#         targets.append(("bot", chat_id))
#     for c in dest["chs"]:
#         targets.append((c["title"], chat_target(c["chat_id"])))
#     if not targets:
#         targets.append(("bot", chat_id))

#     info = await probe(f)
#     cap = None
#     if st["caption"] == "on":
#         cap = f"🎬 {f.name}\n💾 {mb(size)}"
#         if info.get("duration"):
#             cap += f" • ⏱ {fmt_dur(info['duration'])}"
#         if info.get("height"):
#             cap += f" • {info['height']}p"
#         if label:
#             cap += "\n" + T(lang, "part", l=label)

#     common = dict(
#         read_timeout=900, write_timeout=900, connect_timeout=60,
#         protect_content=(st["protect"] == "on"),
#     )
#     dur = int(info["duration"]) if info.get("duration") else None
#     await set_stage(bot, chat_id, s, T(lang, "uploading", n=f.name) + (f" ({label})" if label else ""))
#     thumb = await make_thumb(f) if (kind == "video" and FFMPEG) else None

#     async def _send(target, media, first):
#         kw = dict(caption=cap, **common)
#         if first:
#             kw["filename"] = f.name
#         if kind == "video":
#             kw.update(duration=dur, width=info.get("width"), height=info.get("height"),
#                       supports_streaming=True, has_spoiler=(st["spoiler"] == "on"))
#             if first:
#                 kw["thumbnail"] = thumb
#             m = await bot.send_video(target, media, **kw)
#             return m.video.file_id
#         if kind == "audio":
#             kw.update(title=f.stem, duration=dur)
#             m = await bot.send_audio(target, media, **kw)
#             return m.audio.file_id
#         m = await bot.send_document(target, media, **kw)
#         return m.document.file_id

#     file_id = None
#     ok_names = []
#     for name, target in targets:
#         try:
#             if file_id is None:
#                 with open(f, "rb") as fh:
#                     file_id = await _send(target, fh, True)
#                 add_usage(s.uid, nbytes=size)      # counted once: only one real upload
#             else:
#                 await _send(target, file_id, False)
#             ok_names.append(name)
#         except Exception as e:
#             if name == "bot":
#                 await bot.send_message(chat_id, T(lang, "upload_fail", n=f.name, e=str(e)[:200]))
#             else:
#                 await bot.send_message(chat_id, T(lang, "ch_send_fail", c=name, e=str(e)[:200]))

#     if ok_names:
#         s.delivered = True
#     return bool(ok_names)


# async def ask_choice(bot, chat_id, s, text, options):
#     """options: list of (label, value). Returns the chosen value."""
#     fut = asyncio.get_running_loop().create_future()
#     s.fut = fut
#     markup = kb([[InlineKeyboardButton(l, callback_data="pick:" + v)] for l, v in options])
#     await set_stage(bot, chat_id, s, text, markup)
#     try:
#         return await asyncio.wait_for(fut, 600)
#     except asyncio.TimeoutError:
#         return "pc"
#     finally:
#         s.fut = None
#         s.markup = None


# async def process_file(bot, chat_id, s, f, st, from_pc=False, action=None):
#     """Compress / split / send one file according to settings (or action).
#     Returns True if something was delivered."""
#     lang = s.lang
#     size = f.stat().st_size
#     delivered = False

#     # ---- where should it go? (bot / channels) -----------------------
#     dest = await resolve_dest(bot, chat_id, s, st)
#     if dest is None or s.cancelled:
#         return False

#     ext = f.suffix.lower()
#     if ext in (".srt", ".m4a", ".mka") and size <= MAX_UPLOAD:
#         return await send_one(bot, chat_id, s, f, st, kind="audio" if ext == ".m4a" else "file")

#     # ---- audio only -------------------------------------------------
#     if action == "audio" or (action is None and st["send_as"] == "audio"):
#         a = await extract_audio(bot, chat_id, s, f)
#         if s.cancelled:
#             return False
#         if a:
#             delivered = await send_one(bot, chat_id, s, a, st, kind="audio")
#         if not from_pc and st["keep"] == "on" and not s.cancelled:
#             await keep_copy(bot, chat_id, s, f)
#         return delivered

#     # ---- optional compression --------------------------------------
#     cmode = st["compress"]
#     work = f
#     if action == "compress":
#         c = await compress(bot, chat_id, s, f, fit=size > MAX_UPLOAD)
#         if c:
#             work = c
#     elif action == "split":
#         pass
#     elif cmode == "auto":
#         if size > MAX_UPLOAD:
#             c = await compress(bot, chat_id, s, f, fit=True)
#             if c:
#                 work = c
#     elif cmode in ("720", "480", "360"):
#         c = await compress(bot, chat_id, s, f, height=int(cmode))
#         if c:
#             work = c
#     if s.cancelled:
#         return False

#     # ---- deliver ------------------------------------------------------
#     too_big_final = False
#     if work.stat().st_size <= MAX_UPLOAD:
#         delivered = await send_one(bot, chat_id, s, work, st)
#     else:
#         mode = "split" if action == "split" else st["toolarge"]
#         if mode == "ask":
#             mode = await ask_choice(
#                 bot, chat_id, s,
#                 T(lang, "ask_big", s=mb(work.stat().st_size)),
#                 [(T(lang, "btn_compress"), "compress"),
#                  (T(lang, "btn_split"), "split"),
#                  (T(lang, "btn_keep"), "pc")],
#             )
#             if s.cancelled or mode == "cancel":
#                 return False

#         if mode == "compress":
#             c = await compress(bot, chat_id, s, work, fit=True)
#             if s.cancelled:
#                 return False
#             if c:
#                 work = c
#             if work.stat().st_size <= MAX_UPLOAD:
#                 delivered = await send_one(bot, chat_id, s, work, st)
#                 mode = None
#             else:
#                 mode = "split"

#         if mode == "split":
#             parts = await split_file(bot, chat_id, s, work)
#             if s.cancelled:
#                 return False
#             if parts:
#                 await set_stage(bot, chat_id, s, T(lang, "parts", n=len(parts)))
#                 for i, p in enumerate(parts, 1):
#                     if s.cancelled:
#                         return delivered
#                     if await send_one(bot, chat_id, s, p, st, label=f"{i}/{len(parts)}"):
#                         delivered = True
#             else:
#                 too_big_final = True
#         elif mode is not None:
#             too_big_final = True

#     if too_big_final:
#         await bot.send_message(chat_id, T(lang, "not_uploaded", n=f.name, s=mb(size)))

#     if not from_pc and (st["keep"] == "on" or too_big_final):
#         await keep_copy(bot, chat_id, s, f)
#     return delivered


# async def keep_copy(bot, chat_id, s, f):
#     lang = s.lang
#     try:
#         saved = save_to_pc(f, s.uid, s.role)
#         await bot.send_message(chat_id, T(lang, "saved_pc", p=saved))
#     except ValueError:
#         await bot.send_message(chat_id, T(lang, "keep_quota"))
#     except Exception as e:
#         await bot.send_message(chat_id, T(lang, "save_fail", e=e))


# # ---------------------------------------------------------------------
# # Output relay (subprocess stdout -> ONE Telegram status message)
# # ---------------------------------------------------------------------

# LOG_EDIT_GAP = 2.0     # minimum seconds between edits of the status message


# def render_status(s):
#     fa = s.lang == "fa"
#     lines = []
#     if s.video_title:
#         lines.append("🎬 " + s.video_title)
#     if s.ask == "select":
#         lines.append(T(s.lang, "sel_head", t=s.list_title or "…", n=len(s.items), k=len(s.sel)))
#     if s.quality_txt is not None:
#         line = "🎛 " + ("کیفیت" if fa else "Quality") + ":"
#         if s.quality_txt:
#             line += " " + s.quality_txt
#         lines.append(line)
#     if s.name_seen:
#         line = "✏️ " + ("نام فایل" if fa else "Filename")
#         if s.name_default:
#             line += ": " + s.name_default[:100]
#         elif s.ask == "name":
#             line += ":"
#         lines.append(line)
#     if s.ask in ("yn", "header", "range") and s.ask_text:
#         lines.append(("❓ " if s.ask == "yn" else "✏️ ") + s.ask_text[:300])
#     for n_ in s.notes[-6:]:
#         lines.append("ℹ️ " + n_)
#     if s.stage:
#         lines.append(s.stage)
#     elif s.bar:
#         lines.append(s.bar)
#     return "\n".join(lines)


# async def update_status(bot, chat_id, s, force=False, done=False):
#     """Create / edit the single status message. Skips identical edits."""
#     text = render_status(s)
#     if not text:
#         return
#     now = time.time()
#     if not force and now - s.last_log_edit < LOG_EDIT_GAP:
#         return
#     markup = None if done else (s.markup or CANCEL_KB)
#     key = (text, json.dumps(markup.to_dict(), sort_keys=True) if markup else None)
#     if key == s.last_key:
#         return
#     s.last_log_edit = now
#     try:
#         if s.log_msg is None:
#             s.log_msg = await bot.send_message(chat_id, text, reply_markup=markup)
#         else:
#             await s.log_msg.edit_text(text, reply_markup=markup)
#         s.last_key = key
#     except Exception:
#         pass


# async def set_stage(bot, chat_id, s, text, markup=None, done=False):
#     """Change the step shown in the single status message (download -> upload -> done)."""
#     s.stage = text
#     s.markup = markup
#     await update_status(bot, chat_id, s, force=True, done=done)


# class StageMsg:
#     """Looks like a Telegram message but edits the single status message instead."""

#     def __init__(self, bot, chat_id, s):
#         self.bot, self.chat_id, self.s = bot, chat_id, s

#     async def edit_text(self, text, reply_markup=None):
#         await set_stage(self.bot, self.chat_id, self.s, text)

#     async def delete(self):
#         pass


# async def stage_status(bot, chat_id, s, text):
#     await set_stage(bot, chat_id, s, text)
#     return StageMsg(bot, chat_id, s)


# def final_text(s):
#     lang = s.lang
#     if not s.delivered:
#         return T(lang, "send_failed")
#     d = s.dest or {"bot": True, "chs": []}
#     names = (["🤖"] if d["bot"] else []) + [c["title"] for c in d["chs"]]
#     return T(lang, "done") + " → " + ", ".join(names)


# def quality_label(s, h):
#     sz = s.sizes.get(h)
#     return f"{h}p • {sz}" if sz else f"{h}p"


# def note_answer(s, text, label=None):
#     """Remember what the user answered (button or typed)."""
#     if s.ask == "quality":
#         lab = label
#         if not lab:
#             t = text.strip()
#             hit = next((h for i, h in s.options if str(i) == t), None)
#             lab = quality_label(s, hit) if hit else t
#         s.quality_txt = lab
#         s.options = []
#     elif s.ask == "name":
#         t = text.strip()
#         if t:
#             s.name_default = t
#     elif s.ask == "chapter":
#         fa_ = s.lang == "fa"
#         s.notes.append(("📑 بخش: " if fa_ else "📑 Chapter: ") + (label or text)[:80])
#         s.chapters = []
#     elif s.ask == "audio":
#         fa_ = s.lang == "fa"
#         s.notes.append(("🎚 صدا: " if fa_ else "🎚 Audio: ") + (label or text)[:80])
#         s.audio_tracks = []
#     s.ask = None
#     s.markup = None


# def select_markup(s):
#     """Paged checklist of the videos found in a playlist / channel."""
#     lang = s.lang
#     n = len(s.items)
#     pages = max(1, (n - 1) // SEL_PAGE + 1)
#     s.sel_page = max(0, min(s.sel_page, pages - 1))
#     chunk = s.items[s.sel_page * SEL_PAGE:(s.sel_page + 1) * SEL_PAGE]

#     rows_ = []
#     for idx, title, dur in chunk:
#         mark = "✅" if idx in s.sel else "⬜"
#         tail = f" [{dur}]" if dur and dur != "?" else ""
#         label = f"{mark} {idx}. {title[:36]}{tail}"
#         rows_.append([InlineKeyboardButton(label[:60], callback_data=f"sel:t:{idx}")])

#     nav = []
#     if s.sel_page > 0:
#         nav.append(InlineKeyboardButton("◀️", callback_data=f"sel:p:{s.sel_page - 1}"))
#     nav.append(InlineKeyboardButton(f"{s.sel_page + 1}/{pages}", callback_data=f"sel:p:{s.sel_page}"))
#     if s.sel_page < pages - 1:
#         nav.append(InlineKeyboardButton("▶️", callback_data=f"sel:p:{s.sel_page + 1}"))
#     rows_.append(nav)

#     rows_.append([
#         InlineKeyboardButton(T(lang, "sel_all"), callback_data="sel:all"),
#         InlineKeyboardButton(T(lang, "sel_none"), callback_data="sel:none"),
#     ])
#     rows_.append([InlineKeyboardButton(T(lang, "sel_go", n=len(s.sel)), callback_data="sel:go")])
#     rows_.append([InlineKeyboardButton(T(lang, "sel_one"), callback_data="sel:one")])
#     return kb(rows_)


# async def handle_ask(bot, chat_id, s):
#     """A question is waiting: answer it automatically or show buttons."""
#     lang = s.lang
#     st = get_settings(s.uid)
#     kind = s.ask
#     s.ask_handled = True
#     s.markup = None

#     if kind == "quality":
#         pk = pick_quality(s.options, st["quality"])
#         if pk:
#             s.quality_txt = quality_label(s, pk[1])
#             s.options = []
#             s.ask = None
#             await feed(s, str(pk[0]))
#         elif s.options:
#             ordered = sorted(s.options, key=lambda o: o[1], reverse=True)
#             rows_btns = []
#             for idx, h in ordered:
#                 sz = s.sizes.get(h)
#                 label = f"{h}p  •  💾 {sz}" if sz else f"{h}p"
#                 rows_btns.append([InlineKeyboardButton(label, callback_data=f"ans:{idx}")])
#             s.markup = kb(rows_btns)

#     elif kind == "name":
#         if st["name"] == "auto":
#             # empty answer = the downloader uses its default (the video title)
#             s.ask = None
#             await feed(s, "")
#         else:
#             if s.name_default:
#                 lbl = "✅ " + s.name_default[:40]
#             else:
#                 lbl = T(lang, "auto_name")
#             s.markup = kb([[InlineKeyboardButton(lbl, callback_data="ans:__auto__")]])

#     elif kind == "select":
#         s.sel_page = 0
#         s.markup = select_markup(s)

#     elif kind == "yn":
#         if COOKIE_PROMPT.search(s.ask_text) and s.role != "admin":
#             # never hand the host PC's browser cookies to normal users
#             s.ask = None
#             await feed(s, "n")
#         else:
#             s.markup = kb([[
#                 InlineKeyboardButton(T(lang, "yes"), callback_data="ans:y"),
#                 InlineKeyboardButton(T(lang, "no"), callback_data="ans:n"),
#             ]])

#     elif kind == "header":
#         s.markup = kb([[InlineKeyboardButton(T(lang, "skip"), callback_data="ans:__skip__")]])

#     elif kind == "chapter":
#         fa_ = s.lang == "fa"
#         rows_btns = [
#             [InlineKeyboardButton(f"{i}. {t[:30]} [{a}-{b}]"[:60], callback_data=f"ans:{i}")]
#             for i, t, a, b in s.chapters[:12]
#         ]
#         rows_btns.append([InlineKeyboardButton(
#             "🎬 کل ویدیو" if fa_ else "🎬 Whole video", callback_data="ans:0")])
#         s.markup = kb(rows_btns)

#     elif kind == "audio":
#         rows_btns = [
#             [InlineKeyboardButton(lbl[:60], callback_data=f"ans:{i}")]
#             for i, lbl in s.audio_tracks[:12]
#         ]
#         rows_btns.append([InlineKeyboardButton(
#             T(lang, "skip"), callback_data="ans:0")])
#         s.markup = kb(rows_btns)

#     elif kind == "range":
#         rows_btns = [[InlineKeyboardButton(
#             T(lang, "skip"), callback_data="ans:__skip__")]]
#         s.markup = kb(rows_btns)


# async def process_parts(bot, chat_id, s, parts, idle):
#     for part in parts:
#         # part = ANSI.sub("", part).strip()
#         # if not part:
#         #     print("[DL]", part)   # ← اضافه کن
#         #     # continue

#         part = ANSI.sub("", part).strip()
#         if not part:
#             continue
#         if not part.startswith("[download]"):
#             print("[DL]", part, flush=True)

#         pm = PROGRESS.search(part)
#         if pm:
#             s.bar_size = pm.group(2) or ""
#             s.bar = bar_line(
#                 float(pm.group(1)), s.bar_size,
#                 pm.group(3) or "", pm.group(4) or "",
#                 pm.group(5), pm.group(6),
#             )
#             continue

#         # ---- info lines (must be checked BEFORE the prompts, titles can contain anything)
#         vm = VIDEO_LINE.match(part)
#         if vm:
#             s.video_title = vm.group(1)[:160]
#             s.bar = None
#             s.quality_txt = None
#             s.name_seen = False
#             s.name_default = ""
#             s.chapters = []
#             s.audio_tracks = []
#             s.notes = []
#             continue

#         lm = LIST_LINE.match(part)
#         if lm:
#             s.list_title = lm.group(1)[:80]
#             s.items = []
#             s.sel = set()
#             continue

#         im = ITEM_LINE.match(part)
#         if im:
#             s.items.append((int(im.group(1)), im.group(2), im.group(3)))
#             continue

#         cm = CHAPTER_LINE.match(part)
#         if cm:
#             s.chapters.append((int(cm.group(1)), cm.group(2), cm.group(3), cm.group(4)))
#             continue

#         am = AUDIO_LINE.match(part)
#         if am:
#             s.audio_tracks.append((int(am.group(1)), am.group(2)))
#             continue

#         em = EST_LINE.match(part)
#         if em:
#             s.notes.append(f"{em.group(2)[:50]} ~{em.group(3)}")
#             continue

#         nm = NOTE_LINE.match(part)
#         if nm:
#             s.notes.append(nm.group(1)[:120])
#             continue

#         m = OPTION_RE.match(part)
#         if m:
#             idx, h = int(m.group(1)), int(m.group(2))
#             if idx == 1:
#                 s.options = []
#                 s.sizes = {}
#                 s.seen_h = set()
#             if h not in s.seen_h:
#                 s.seen_h.add(h)
#                 s.options.append((idx, h))
#                 sm = SIZE_RE.search(part)
#                 if sm:
#                     s.sizes[h] = sm.group(1).strip()
#             continue

#         if SELECT_PROMPT.match(part):
#             s.ask = "select"
#             s.ask_handled = False
#         elif NAME_PROMPT.search(part):
#             s.ask = "name"
#             s.ask_handled = False
#             s.name_seen = True
#             nd = NAME_DEFAULT.search(part)
#             s.name_default = nd.group(1).strip() if nd else ""
#         elif YN_PROMPT.search(part):
#             s.ask = "yn"
#             s.ask_handled = False
#             s.ask_text = part
#         elif HEADER_PROMPT.match(part):
#             s.ask = "header"
#             s.ask_handled = False
#             s.ask_text = part
#         elif QUALITY_PROMPT.search(part):
#             s.ask = "quality"
#             s.ask_handled = False
#             s.quality_txt = ""
#         elif CHAPTER_PROMPT.search(part):
#             s.ask = "chapter"
#             s.ask_handled = False
#             s.ask_text = part
#         elif AUDIO_PROMPT.search(part):
#             s.ask = "audio"
#             s.ask_handled = False
#             s.ask_text = part
#         elif RANGE_PROMPT.search(part):
#             s.ask = "range"
#             s.ask_handled = False
#             s.ask_text = part
#         # anything else printed by the downloader is hidden on purpose

#     if s.ask in ("yn", "header") and s.ask_text:
#         s.ask_text = re.sub(r"\s*\(y/N\)\s*:?\s*$", "", s.ask_text, flags=re.I).strip()

#     if idle and s.alive() and s.ask and not s.ask_handled:
#         await handle_ask(bot, chat_id, s)

#     await update_status(bot, chat_id, s, force=idle)


# async def pump(bot, chat_id, s):
#     buf = ""
#     last_action = 0.0
#     while True:
#         try:
#             data = await asyncio.wait_for(s.proc.stdout.read(1024), timeout=IDLE_FLUSH)
#         except asyncio.TimeoutError:
#             data = None

#         if data == b"":
#             break

#         now = time.time()
#         if s.ask is None and not s.bar and now - last_action > 4:
#             last_action = now
#             try:
#                 await bot.send_chat_action(chat_id, "typing")
#             except Exception:
#                 pass

#         idle = data is None
#         if data:
#             buf += data.decode("utf-8", "replace")

#         parts = re.split(r"[\r\n]", buf)
#         if idle:
#             await process_parts(bot, chat_id, s, parts, True)
#             buf = ""
#         else:
#             await process_parts(bot, chat_id, s, parts[:-1], False)
#             buf = parts[-1]

#     if buf:
#         await process_parts(bot, chat_id, s, re.split(r"[\r\n]", buf), True)


# # ---------------------------------------------------------------------
# # Jobs
# # ---------------------------------------------------------------------

# def start_job(bot, chat_id, u, url, hls_tool=""):
#     job_dir = JOBS_DIR / uuid.uuid4().hex[:10]
#     job_dir.mkdir(parents=True)
#     s = Session(job_dir, u, url)
#     s.hls_tool = hls_tool
#     sessions[chat_id] = s
#     spawn(run_job(bot, chat_id, s, url))


# def start_file_job(bot, chat_id, u, path, action):
#     job_dir = JOBS_DIR / uuid.uuid4().hex[:10]
#     job_dir.mkdir(parents=True)
#     s = Session(job_dir, u, "")
#     sessions[chat_id] = s
#     spawn(run_file_job(bot, chat_id, s, path, action))


# def try_start(bot, chat_id, u):
#     """Quota check + usage count. Returns error text or None. (caller starts the job)"""
#     err = check_quota(u)
#     if err:
#         return err
#     add_usage(u["uid"], cnt=1)
#     return None


# async def submit(bot, chat_id, u, urls, reply, hls_tool=""):
#     """Validate links, then start the first one or add to the queue."""
#     lang = ulang(u)
#     uid = u["uid"]

#     seen = set()
#     cur = sessions.get(chat_id)
#     if cur and cur.url:
#         seen.add(cur.url)
#     for _, x in queues.get(chat_id, []):
#         seen.add(x)

#     good = []
#     for url in urls:
#         if url in seen:
#             await reply(T(lang, "dup"))
#             continue
#         err = await check_url(u, url)
#         if err:
#             await reply(T(lang, err) + "\n" + url[:120])
#         else:
#             seen.add(url)
#             good.append(url)
#     if not good:
#         return
#     cap = 50 if u["role"] == "admin" else MAX_QUEUE

#     if chat_id not in sessions:
#         err = try_start(bot, chat_id, u)
#         if err:
#             await reply(err)
#             return
#         first, good = good[0], good[1:]
#         start_job(bot, chat_id, u, first, hls_tool)
#     if good:
#         qu = queues.setdefault(chat_id, [])
#         room = cap - len(qu)
#         if room <= 0:
#             await reply(T(lang, "qfull", n=cap))
#             return
#         add = good[:room]
#         qu.extend((uid, x) for x in add)
#         await reply(T(lang, "queued_n", n=len(add), pos=len(qu)))


# async def next_in_queue(bot, chat_id):
#     while True:
#         qu = queues.get(chat_id)
#         if not qu:
#             queues.pop(chat_id, None)
#             return
#         uid, url = qu.pop(0)
#         if not qu:
#             queues.pop(chat_id, None)
#         u = get_user(uid)
#         if not u or u["status"] != "active":
#             continue
#         lang = ulang(u)
#         err = try_start(bot, chat_id, u)
#         if err:
#             await bot.send_message(chat_id, err)
#             continue
#         left = len(queues.get(chat_id, []))
#         await bot.send_message(chat_id, T(lang, "next_q", left=left, url=url))
#         start_job(bot, chat_id, u, url)
#         return


# async def run_job(bot, chat_id, s, first_input):
#     lang = s.lang
#     env = dict(os.environ)
#     env["PYTHONIOENCODING"] = "utf-8"
#     env["PYTHONUTF8"] = "1"
#     # playlist / channel picker options for downloader.py
#     env["DL_CHANNEL_PROMPT"] = "1" if get_settings(s.uid)["more"] == "on" else "0"
#     env["DL_PLAYLIST_MAX"] = str(PLAYLIST_MAX)
#     if getattr(s, "hls_tool", ""):
#         env["DL_HLS_MODE"] = s.hls_tool
#     got = False

#     try:
#         notified = False
#         while not s.cancelled:
#             try:
#                 await asyncio.wait_for(JOB_SEM.acquire(), 1.5)
#                 got = True
#                 break
#             except asyncio.TimeoutError:
#                 if not notified:
#                     notified = True
#                     await bot.send_message(chat_id, T(lang, "waiting_slot"), reply_markup=CANCEL_KB)

#         if got and not s.cancelled:
#             s.proc = await asyncio.create_subprocess_exec(
#                 sys.executable, "-u", "-c",
#                 linkpanel.runner(first_input, env, RUNNER.format(base=str(BASE_DIR))),
#                 cwd=str(s.dir),
#                 env=env,
#                 stdin=asyncio.subprocess.PIPE,
#                 stdout=asyncio.subprocess.PIPE,
#                 stderr=asyncio.subprocess.STDOUT,
#             )

#             await feed(s, first_input)
#             await pump(bot, chat_id, s)
#             await s.proc.wait()
#             s.ask = None
#             s.markup = None

#             if not s.cancelled:
#                 files = sorted(
#                     f for f in s.dir.iterdir()
#                     if f.is_file() and not f.name.endswith(SKIP_SUFFIX)
#                 )
#                 if files:
#                     if s.bar:
#                         s.bar = bar_line(100.0, s.bar_size)
#                     await set_stage(bot, chat_id, s, T(lang, "preparing"))
#                 else:
#                     await update_status(bot, chat_id, s, force=True, done=True)

#                 if not files:
#                     await bot.send_message(chat_id, T(lang, "no_file"))
#                     add_history(s.uid, s.url, "-", 0, False)
#                 st = {**get_settings(s.uid), **linkpanel.overrides(s.url)}
#                 for f in files:
#                     if s.cancelled:
#                         break
#                     fsize = f.stat().st_size
#                     fname = f.name
#                     ok = await process_file(bot, chat_id, s, f, st)
#                     add_history(s.uid, s.url, fname, fsize, ok)
#                 if files and not s.cancelled:
#                     await set_stage(bot, chat_id, s, final_text(s), done=True)

#         if s.cancelled:
#             s.ask = None
#             await set_stage(bot, chat_id, s, T(lang, "cancelled"), done=True)
#     except Exception as e:
#         await bot.send_message(chat_id, T(lang, "bot_error", e=e))
#     finally:
#         if got:
#             JOB_SEM.release()
#         sessions.pop(chat_id, None)
#         # the temp job folder (with the downloaded video) is ALWAYS removed here
#         shutil.rmtree(s.dir, ignore_errors=True)
#         await next_in_queue(bot, chat_id)


# async def run_file_job(bot, chat_id, s, path, action):
#     lang = s.lang
#     try:
#         st = get_settings(s.uid)
#         await set_stage(bot, chat_id, s, T(lang, "preparing"))
#         delivered = await process_file(bot, chat_id, s, path, st, from_pc=True, action=action)
#         if s.cancelled:
#             await set_stage(bot, chat_id, s, T(lang, "cancelled"), done=True)
#         else:
#             await set_stage(bot, chat_id, s, final_text(s), done=True)
#         if not s.cancelled and delivered and st["autodel"] == "on":
#             # sent successfully -> remove the file from disk AND from the database
#             try:
#                 path.unlink()
#             except Exception:
#                 pass
#             remove_file_record(path)
#     except Exception as e:
#         await bot.send_message(chat_id, T(lang, "bot_error", e=e))
#     finally:
#         sessions.pop(chat_id, None)
#         shutil.rmtree(s.dir, ignore_errors=True)
#         await next_in_queue(bot, chat_id)


# def do_cancel(s):
#     s.cancelled = True
#     if s.fut is not None and not s.fut.done():
#         s.fut.set_result("cancel")
#     if s.alive():
#         kill_tree(s.proc)
#     if s.ff is not None:
#         kill_tree(s.ff)


# async def cleanup_loop():
#     while True:
#         try:
#             if KEEP_DAYS > 0:
#                 cutoff = int(time.time()) - KEEP_DAYS * 86400
#                 for d in list(FILES.find({"ts": {"$lt": cutoff}})):
#                     try:
#                         Path(d["path"]).unlink()
#                     except Exception:
#                         pass
#                     FILES.delete_one({"_id": d["_id"]})
#         except Exception:
#             pass
#         await asyncio.sleep(3600)


# # ---------------------------------------------------------------------
# # Views
# # ---------------------------------------------------------------------

# def settings_view(uid):
#     u = get_user(uid)
#     lang = ulang(u)
#     st = get_settings(uid)
#     rows_ = [
#         [InlineKeyboardButton(
#             f"{pick(TITLES[k], lang)}: {pick(VALUES[k][st[k]], lang)}",
#             callback_data=f"set:{k}",
#         )]
#         for k in DEFAULTS
#     ]
#     rows_.append([InlineKeyboardButton(T(lang, "b_channels"), callback_data="menu:channel")])
#     rows_.append([InlineKeyboardButton(T(lang, "close"), callback_data="close")])
#     return T(lang, "settings_text"), InlineKeyboardMarkup(rows_)


# def channels_view(u):
#     lang = ulang(u)
#     chs = user_channels(u["uid"])
#     rows_ = []
#     if chs:
#         items = "\n".join(f"{i + 1}. {'⭐' if c.get('default') else '☆'} {c['title']}" for i, c in enumerate(chs))
#         for c in chs:
#             cid = str(c["_id"])
#             rows_.append([
#                 InlineKeyboardButton(
#                     f"{'⭐' if c.get('default') else '☆'} {c['title']}"[:40],
#                     callback_data=f"ch:d:{cid}"),
#                 InlineKeyboardButton("🗑", callback_data=f"ch:x:{cid}"),
#             ])
#     else:
#         items = T(lang, "ch_empty")
#     rows_.append([InlineKeyboardButton(T(lang, "ch_add"), callback_data="ch:add")])
#     rows_.append([
#         InlineKeyboardButton(T(lang, "b_settings"), callback_data="menu:settings"),
#         InlineKeyboardButton(T(lang, "close"), callback_data="close"),
#     ])
#     return T(lang, "ch_head", n=len(chs), m=MAX_CHANNELS, items=items), InlineKeyboardMarkup(rows_)


# def files_view(chat_id, u, page=0):
#     lang = ulang(u)
#     files = list_user_files(u["uid"])
#     listings[chat_id] = files
#     if not files:
#         return T(lang, "no_files"), None

#     pages = (len(files) - 1) // PAGE + 1
#     page = max(0, min(page, pages - 1))
#     chunk = files[page * PAGE:(page + 1) * PAGE]
#     used = mb(sum(f["size"] for f in files))
#     lines = [T(lang, "files_head", p=page + 1, t=pages, u=used) + "\n"]
#     rows_ = []
#     for j, f in enumerate(chunk):
#         i = page * PAGE + j
#         lines.append(f"{i + 1}. {f['name']} ({mb(f['size'])})")
#         rows_.append([
#             InlineKeyboardButton(f"📤 {i + 1}", callback_data=f"f:p:{i}"),
#             InlineKeyboardButton(f"🗜 {i + 1}", callback_data=f"f:c:{i}"),
#             InlineKeyboardButton(f"✂️ {i + 1}", callback_data=f"f:s:{i}"),
#             InlineKeyboardButton(f"🎵 {i + 1}", callback_data=f"f:a:{i}"),
#             InlineKeyboardButton(f"🗑 {i + 1}", callback_data=f"f:d:{i}"),
#         ])
#     lines.append("\n" + T(lang, "files_legend"))
#     nav = []
#     if page > 0:
#         nav.append(InlineKeyboardButton("◀️", callback_data=f"fp:{page - 1}"))
#     if page < pages - 1:
#         nav.append(InlineKeyboardButton("▶️", callback_data=f"fp:{page + 1}"))
#     if nav:
#         rows_.append(nav)
#     rows_.append([
#         InlineKeyboardButton(T(lang, "del_all"), callback_data="f:da"),
#         InlineKeyboardButton(T(lang, "close"), callback_data="close"),
#     ])
#     return "\n".join(lines), InlineKeyboardMarkup(rows_)


# def history_view(u):
#     lang = ulang(u)
#     hist = list(HIST.find({"uid": u["uid"]}).sort("_id", -1).limit(8))
#     if not hist:
#         return T(lang, "hist_empty"), None
#     lines = [T(lang, "hist_head") + "\n"]
#     btns = []
#     for i, h in enumerate(hist, 1):
#         lines.append(f"{i}. {'✅' if h['ok'] else '⚠️'} {h['name']} ({mb(h['size'] or 0)}) • {fmt_time(h['ts'])}")
#         btns.append(InlineKeyboardButton(f"🔁 {i}", callback_data=f"h:r:{h['_id']}"))
#     rows_ = [btns[i:i + 4] for i in range(0, len(btns), 4)]
#     rows_.append([
#         InlineKeyboardButton(T(lang, "hist_clear"), callback_data="h:c"),
#         InlineKeyboardButton(T(lang, "close"), callback_data="close"),
#     ])
#     return "\n".join(lines), InlineKeyboardMarkup(rows_)


# def profile_view(u):
#     lang = ulang(u)
#     c, m = limits(u)
#     cnt, by = usage_today(u["uid"])
#     kept = dir_size(user_dir(u["uid"]))
#     used_mb = int(by / 1048576)
#     remain = "∞" if not m else max(0, m - used_mb)
#     nch = CHANNELS.count_documents({"uid": u["uid"]})
#     text = T(
#         lang, "profile",
#         uid=u["uid"], role=u["role"], status=u["status"], joined=fmt_time(u["joined"]),
#         cnt=cnt, lc=c or "∞", mbu=used_mb, remain=remain, lm=m or "∞",
#         jobs=u["jobs"], total=mb(u["bytes"]),
#         kept=mb(kept), kq=(f"{KEEP_QUOTA_MB} MB" if (KEEP_QUOTA_MB and u["role"] != "admin") else "∞"),
#         pin=T(lang, "on") if u["pin_hash"] else T(lang, "off"),
#         ch=nch,
#     )
#     rows_ = [[
#         InlineKeyboardButton(T(lang, "b_settings"), callback_data="menu:settings"),
#         InlineKeyboardButton(T(lang, "b_files"), callback_data="menu:files"),
#     ], [
#         InlineKeyboardButton(T(lang, "b_history"), callback_data="menu:history"),
#         InlineKeyboardButton(T(lang, "b_pin"), callback_data="menu:pin"),
#     ], [
#         InlineKeyboardButton(T(lang, "b_channels"), callback_data="menu:channel"),
#         InlineKeyboardButton(T(lang, "b_support"), callback_data="menu:support"),
#     ]]
#     return text, InlineKeyboardMarkup(rows_)


# def start_view(lang):
#     rows_ = [[
#         InlineKeyboardButton(T(lang, "b_yt"), callback_data="site:yt"),
#         InlineKeyboardButton(T(lang, "b_ig"), callback_data="site:ig"),
#         InlineKeyboardButton(T(lang, "b_tt"), callback_data="site:tt"),
#     ], [
#         InlineKeyboardButton(T(lang, "b_special"), callback_data="special:open"),
#     ], [
#         InlineKeyboardButton(T(lang, "b_adv"), callback_data="adv:open"),
#     ], [
#         InlineKeyboardButton(T(lang, "b_settings"), callback_data="menu:settings"),
#         InlineKeyboardButton(T(lang, "b_files"), callback_data="menu:files"),
#     ], [
#         InlineKeyboardButton(T(lang, "b_me"), callback_data="menu:me"),
#         InlineKeyboardButton(T(lang, "b_help"), callback_data="menu:help"),
#     ], [
#         InlineKeyboardButton(T(lang, "b_channels"), callback_data="menu:channel"),
#         InlineKeyboardButton(T(lang, "b_support"), callback_data="menu:support"),
#     ]]
#     return T(lang, "start"), InlineKeyboardMarkup(rows_)


# def special_view(lang):
#     return InlineKeyboardMarkup([[
#         InlineKeyboardButton(T(lang, "close"), callback_data="close"),
#     ]])


# async def open_special(bot, chat_id, context, u):
#     """Open the special area, or ask for the password if the user has no access yet."""
#     lang = ulang(u)
#     if has_adult(u):
#         await bot.send_message(chat_id, T(lang, "sp_head"), reply_markup=special_view(lang))
#         return
#     if not ADULT_PASSWORD:
#         await bot.send_message(chat_id, T(lang, "sp_nopw"))
#         return
#     now = int(time.time())
#     if u["adult_locked"] > now:
#         await bot.send_message(chat_id, T(lang, "sp_lock", m=(u["adult_locked"] - now) // 60 + 1))
#         return
#     context.user_data["mode"] = "adultpw"
#     await bot.send_message(chat_id, T(lang, "sp_ask"))


# ADMIN_HELP = (
#     "\n\n🛠 دستورهای مدیر:\n"
#     "/admin پنل مدیریت\n"
#     "/user شناسه — اطلاعات کاربر\n"
#     "/approve شناسه  •  /ban شناسه  •  /unban شناسه\n"
#     "/setlimit شناسه تعداد مگابایت  (یا reset)\n"
#     "/invite [تعداد استفاده] — ساخت کد دعوت\n"
#     "/broadcast متن — پیام به همه کاربران فعال\n"
#     "/adult شناسه  •  /unadult شناسه — دسترسی بخش ویژه"
# )

# # ---------------------------------------------------------------------
# # Admin panel
# # ---------------------------------------------------------------------

# def admin_view():
#     cnt = lambda s_: USERS.count_documents({"status": s_})
#     total = USERS.count_documents({})
#     agg = list(USAGE.aggregate([
#         {"$match": {"day": today()}},
#         {"$group": {"_id": None, "c": {"$sum": "$cnt"}, "b": {"$sum": "$bytes"}}},
#     ]))
#     r = agg[0] if agg else {"c": 0, "b": 0}
#     queued = sum(len(v) for v in queues.values())
#     maint = kv_get("maint") == "1"
#     text = (
#         "🛠 پنل مدیریت\n\n"
#         f"👥 کاربران: {total}  (فعال {cnt('active')} • در انتظار {cnt('pending')} • مسدود {cnt('banned')} • نیازمند کد {cnt('new')})\n"
#         f"📥 امروز: {r['c']} دانلود • {mb(r['b'])}\n"
#         f"⚙️ در حال اجرا: {len(sessions)}/{MAX_JOBS}+ • صف: {queued}\n"
#         f"💽 فضای فایل‌ها: {mb(dir_size(DOWNLOADS_DIR))}\n"
#         f"📝 حالت ثبت‌نام: {REGISTRATION}\n"
#         f"🔧 تعمیر: {'روشن' if maint else 'خاموش'}"
#     )
#     rows_ = [
#         [InlineKeyboardButton("👥 کاربران", callback_data="adm:users:0:all"),
#          InlineKeyboardButton(f"⏳ در انتظار ({cnt('pending')})", callback_data="adm:users:0:pending")],
#         [InlineKeyboardButton("🎟 ساخت کد دعوت", callback_data="adm:inv"),
#          InlineKeyboardButton("🔧 تعمیر روشن/خاموش", callback_data="adm:maint")],
#         [InlineKeyboardButton("🔄 رفرش", callback_data="adm:stats"),
#          InlineKeyboardButton("✖️ بستن", callback_data="close")],
#     ]
#     return text, InlineKeyboardMarkup(rows_)


# def users_view(page, flt):
#     where = {"status": "pending"} if flt == "pending" else {}
#     total = USERS.count_documents(where)
#     pages = max(1, (total - 1) // 8 + 1)
#     page = max(0, min(page, pages - 1))
#     us = [_norm(d) for d in USERS.find(where).sort("last_seen", -1).skip(page * 8).limit(8)]
#     text = f"👥 کاربران ({'در انتظار' if flt == 'pending' else 'همه'}) — صفحه {page + 1}/{pages}"
#     rows_ = []
#     icon = {"active": "🟢", "pending": "🟡", "banned": "🔴", "new": "⚪"}
#     for u in us:
#         label = f"{icon.get(u['status'], '•')} {u['name'] or u['uid']} [{u['role']}]"
#         rows_.append([InlineKeyboardButton(label[:60], callback_data=f"adm:u:{u['uid']}")])
#     nav = []
#     if page > 0:
#         nav.append(InlineKeyboardButton("◀️", callback_data=f"adm:users:{page - 1}:{flt}"))
#     if page < pages - 1:
#         nav.append(InlineKeyboardButton("▶️", callback_data=f"adm:users:{page + 1}:{flt}"))
#     if nav:
#         rows_.append(nav)
#     rows_.append([InlineKeyboardButton("⬅️ پنل", callback_data="adm:stats")])
#     return text, InlineKeyboardMarkup(rows_)


# def user_detail(uid):
#     u = get_user(uid)
#     if not u:
#         return "کاربر پیدا نشد.", InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ پنل", callback_data="adm:stats")]])
#     cnt, by = usage_today(uid)
#     c, m = limits(u)
#     text = (
#         f"👤 {u['name']} @{u['username'] or '-'}\n"
#         f"ID: {uid}\n"
#         f"نقش: {u['role']} • وضعیت: {u['status']}\n"
#         f"عضویت: {fmt_time(u['joined'])}\n"
#         f"آخرین فعالیت: {fmt_time(u['last_seen'])}\n"
#         f"امروز: {cnt}/{c or '∞'} دانلود • {int(by / 1048576)}/{m or '∞'} MB\n"
#         f"مجموع: {u['jobs']} دانلود • {mb(u['bytes'])}\n"
#         f"فایل‌های ذخیره‌شده: {mb(dir_size(user_dir(uid)))}\n"
#         f"کانال/گروه: {CHANNELS.count_documents({'uid': uid})}\n"
#         f"PIN: {'دارد' if u['pin_hash'] else 'ندارد'}\n"
#         f"🔐 بخش ویژه: {'✅' if has_adult(u) else '—'}"
#     )
#     rows_ = []
#     if u["status"] in ("pending", "new"):
#         rows_.append([InlineKeyboardButton("✅ تأیید", callback_data=f"adm:ok:{uid}")])
#     if uid not in ADMINS:
#         if u["status"] == "banned":
#             rows_.append([InlineKeyboardButton("♻️ رفع مسدودی", callback_data=f"adm:unban:{uid}")])
#         else:
#             rows_.append([InlineKeyboardButton("🚫 مسدود", callback_data=f"adm:ban:{uid}")])
#         rows_.append([InlineKeyboardButton(
#             "⭐ حذف VIP" if u["role"] == "vip" else "⭐ VIP کردن", callback_data=f"adm:vip:{uid}")])
#     if u["role"] not in ("admin", "vip"):
#         rows_.append([InlineKeyboardButton(
#             "🔐 لغو دسترسی ویژه" if u.get("adult") else "🔐 دسترسی ویژه",
#             callback_data=f"adm:adult:{uid}")])
#     rows_.append([
#         InlineKeyboardButton("🔄 ریست مصرف امروز", callback_data=f"adm:reset:{uid}"),
#         InlineKeyboardButton("🧹 حذف فایل‌ها", callback_data=f"adm:wipe:{uid}"),
#     ])
#     rows_.append([InlineKeyboardButton("⬅️ لیست", callback_data="adm:users:0:all")])
#     return text, InlineKeyboardMarkup(rows_)


# async def edit(q_, text, markup=None):
#     try:
#         await q_.edit_message_text(text, reply_markup=markup)
#     except Exception:
#         pass


# async def set_status(bot, uid, status, notify_key=None):
#     upd(uid, status=status)
#     u = get_user(uid)
#     if status == "banned":
#         for cid, s in list(sessions.items()):
#             if s.uid == uid:
#                 do_cancel(s)
#     if u and notify_key:
#         try:
#             await bot.send_message(uid, T(ulang(u), notify_key))
#         except Exception:
#             pass


# async def on_admin(q_, context, parts):
#     bot = context.bot
#     act = parts[1]

#     if act == "stats":
#         text, markup = admin_view()
#         await q_.answer()
#         await edit(q_, text, markup)
#         return
#     if act == "users":
#         text, markup = users_view(int(parts[2]), parts[3] if len(parts) > 3 else "all")
#         await q_.answer()
#         await edit(q_, text, markup)
#         return
#     if act == "maint":
#         kv_set("maint", "0" if kv_get("maint") == "1" else "1")
#         await q_.answer("OK")
#         text, markup = admin_view()
#         await edit(q_, text, markup)
#         return
#     if act == "inv":
#         code = secrets.token_hex(4).upper()
#         INVITES.insert_one({"_id": code, "uses": 1, "created_by": q_.from_user.id})
#         await q_.answer()
#         await bot.send_message(q_.message.chat_id, f"🎟 کد دعوت (یک‌بار مصرف):\n{code}")
#         return

#     uid = int(parts[2])
#     if act == "u":
#         text, markup = user_detail(uid)
#     elif act == "ok":
#         await set_status(bot, uid, "active", "approved")
#         text, markup = user_detail(uid)
#     elif act == "ban":
#         if uid in ADMINS:
#             await q_.answer("Admin!")
#             return
#         await set_status(bot, uid, "banned", "banned")
#         text, markup = user_detail(uid)
#     elif act == "unban":
#         await set_status(bot, uid, "active", "approved")
#         text, markup = user_detail(uid)
#     elif act == "vip":
#         u = get_user(uid)
#         if u and uid not in ADMINS:
#             upd(uid, role="user" if u["role"] == "vip" else "vip")
#         text, markup = user_detail(uid)
#     elif act == "adult":
#         u = get_user(uid)
#         if u:
#             upd(uid, adult=0 if u.get("adult") else 1)
#         text, markup = user_detail(uid)
#     elif act == "reset":
#         USAGE.delete_one({"_id": f"{uid}:{today()}"})
#         text, markup = user_detail(uid)
#     elif act == "wipe":
#         shutil.rmtree(user_dir(uid), ignore_errors=True)
#         FILES.delete_many({"uid": uid})
#         text, markup = user_detail(uid)
#     else:
#         await q_.answer()
#         return
#     await q_.answer("✔")
#     await edit(q_, text, markup)


# # ---------------------------------------------------------------------
# # Command handlers
# # ---------------------------------------------------------------------

# def is_admin(u):
#     return u is not None and u["role"] == "admin"


# def redeem(uid, code):
#     code = code.strip().upper()
#     row = INVITES.find_one_and_update({"_id": code, "uses": {"$gt": 0}}, {"$inc": {"uses": -1}})
#     if not row:
#         return False
#     USERS.update_one({"_id": uid, "status": {"$in": ["new", "pending"]}}, {"$set": {"status": "active"}})
#     return True


# async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     tu = update.effective_user
#     if not tu or update.effective_chat.type != "private":
#         return
#     u = ensure_user(tu)
#     if context.args and u["terms"] and u["status"] in ("new", "pending"):
#         if redeem(u["uid"], " ".join(context.args)):
#             await update.message.reply_text(T(ulang(u), "invite_ok"))
#     u = await gate(update, context)
#     if not u:
#         return
#     text, markup = start_view(ulang(u))
#     await update.message.reply_text(text, reply_markup=markup)


# async def cmd_redeem(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     tu = update.effective_user
#     if not tu or update.effective_chat.type != "private":
#         return
#     u = ensure_user(tu)
#     lang = ulang(u)
#     if u["status"] == "banned" or not u["terms"]:
#         await gate(update, context)
#         return
#     if not context.args:
#         await update.message.reply_text(T(lang, "invite_usage"))
#         return
#     if u["status"] == "active":
#         await update.message.reply_text(T(lang, "approved"))
#         return
#     if redeem(u["uid"], context.args[0]):
#         await update.message.reply_text(T(lang, "approved"))
#     else:
#         await update.message.reply_text(T(lang, "invite_bad"))


# async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     text = T(ulang(u), "help")
#     if is_admin(u):
#         text += ADMIN_HELP
#     await update.message.reply_text(text)


# async def cmd_me(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     text, markup = profile_view(u)
#     await update.message.reply_text(text, reply_markup=markup)


# async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     text, markup = settings_view(u["uid"])
#     await update.message.reply_text(text, reply_markup=markup)


# async def cmd_files(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     text, markup = files_view(update.effective_chat.id, u)
#     await update.message.reply_text(text, reply_markup=markup)


# async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     text, markup = history_view(u)
#     await update.message.reply_text(text, reply_markup=markup)


# async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     s = sessions.get(update.effective_chat.id)
#     if not s:
#         await update.message.reply_text(T(ulang(u), "nothing"))
#         return
#     do_cancel(s)


# async def cmd_queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     chat_id = update.effective_chat.id
#     qu = queues.get(chat_id, [])
#     running = "✅" if chat_id in sessions else "—"
#     if not qu:
#         await update.message.reply_text(f"▶️ {running}\n📋 0")
#         return
#     lines = [f"▶️ {running}\n📋 ({len(qu)}):"]
#     lines += [f"{i + 1}. {url}" for i, (_, url) in enumerate(qu)]
#     await update.message.reply_text("\n".join(lines)[:4000])


# async def cmd_clearqueue(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     n = len(queues.pop(update.effective_chat.id, []))
#     await update.message.reply_text(f"🗑 {n}")


# async def cmd_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     url = " ".join(context.args).strip()
#     if not URL_LINE.match(url):
#         await update.message.reply_text("Usage: /add <video link>")
#         return
#     await submit(context.bot, update.effective_chat.id, u, [url], update.message.reply_text)


# async def cmd_pin(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     context.user_data["mode"] = "setpin"
#     await update.message.reply_text(T(ulang(u), "setpin_ask"))


# async def cmd_removepin(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     lang = ulang(u)
#     if not u["pin_hash"]:
#         await update.message.reply_text(T(lang, "pin_none"))
#         return
#     upd(u["uid"], pin_hash=None, pin_salt=None, unlocked_until=0)
#     await update.message.reply_text(T(lang, "pin_removed"))


# async def cmd_lock(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     lang = ulang(u)
#     if not u["pin_hash"]:
#         await update.message.reply_text(T(lang, "pin_none"))
#         return
#     upd(u["uid"], unlocked_until=0)
#     await update.message.reply_text(T(lang, "locked_now"))


# async def cmd_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     lang = ulang(u)
#     if not SUPPORT_ID:
#         await update.message.reply_text(T(lang, "support_none"))
#         return
#     link = f"tg://user?id={SUPPORT_ID}"
#     await update.message.reply_text(T(lang, "support", link=link, sid=SUPPORT_ID))


# async def cmd_special(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     await open_special(context.bot, update.effective_chat.id, context, u)


# async def _adult_set(update, context, value):
#     if not await admin_gate(update, context):
#         return
#     uid = _target(context)
#     if uid is None or not get_user(uid):
#         await update.message.reply_text("استفاده: /adult شناسه  •  /unadult شناسه")
#         return
#     upd(uid, adult=value, adult_fails=0, adult_locked=0)
#     await update.message.reply_text("✅ دسترسی بخش ویژه فعال شد." if value else "🚫 دسترسی بخش ویژه لغو شد.")


# async def cmd_adult(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     await _adult_set(update, context, 1)


# async def cmd_unadult(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     await _adult_set(update, context, 0)


# async def cmd_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     """/channels            -> list / manage
#        /channels @name      -> add directly"""
#     u = await gate(update, context)
#     if not u:
#         return
#     lang = ulang(u)
#     if context.args:
#         arg = context.args[0]
#         if arg.lower() in ("off", "none", "disable"):
#             CHANNELS.delete_many({"uid": u["uid"]})
#         else:
#             key, title = await add_channel(context.bot, u, parse_chat_ref(arg))
#             kw = {"c": title, "n": MAX_CHANNELS}
#             await update.message.reply_text(T(lang, key, **kw))
#     text, markup = channels_view(u)
#     await update.message.reply_text(text, reply_markup=markup)


# # ---- admin commands --------------------------------------------------

# async def admin_gate(update, context):
#     u = await gate(update, context)
#     return u if is_admin(u) else None


# async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     if not await admin_gate(update, context):
#         return
#     text, markup = admin_view()
#     await update.message.reply_text(text, reply_markup=markup)


# def _target(context):
#     try:
#         return int(context.args[0])
#     except Exception:
#         return None


# async def cmd_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     if not await admin_gate(update, context):
#         return
#     uid = _target(context)
#     if uid is None:
#         await update.message.reply_text("استفاده: /user شناسه")
#         return
#     text, markup = user_detail(uid)
#     await update.message.reply_text(text, reply_markup=markup)


# async def cmd_approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     if not await admin_gate(update, context):
#         return
#     uid = _target(context)
#     if uid is None or not get_user(uid):
#         await update.message.reply_text("کاربر پیدا نشد. استفاده: /approve شناسه")
#         return
#     await set_status(context.bot, uid, "active", "approved")
#     await update.message.reply_text("✅ تأیید شد.")


# async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     if not await admin_gate(update, context):
#         return
#     uid = _target(context)
#     if uid is None or not get_user(uid) or uid in ADMINS:
#         await update.message.reply_text("کاربر پیدا نشد یا مدیر است. استفاده: /ban شناسه")
#         return
#     await set_status(context.bot, uid, "banned", "banned")
#     await update.message.reply_text("🚫 مسدود شد.")


# async def cmd_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     if not await admin_gate(update, context):
#         return
#     uid = _target(context)
#     if uid is None or not get_user(uid):
#         await update.message.reply_text("کاربر پیدا نشد. استفاده: /unban شناسه")
#         return
#     await set_status(context.bot, uid, "active", "approved")
#     await update.message.reply_text("♻️ رفع مسدودی شد.")


# async def cmd_setlimit(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     if not await admin_gate(update, context):
#         return
#     uid = _target(context)
#     if uid is None or not get_user(uid):
#         await update.message.reply_text("استفاده: /setlimit شناسه تعداد مگابایت  (یا: /setlimit شناسه reset)\n0 = نامحدود")
#         return
#     if len(context.args) >= 2 and context.args[1].lower() == "reset":
#         upd(uid, lim_count=None, lim_mb=None)
#         await update.message.reply_text("↩️ سقف‌ها به پیش‌فرض برگشت.")
#         return
#     try:
#         c, m = int(context.args[1]), int(context.args[2])
#     except Exception:
#         await update.message.reply_text("استفاده: /setlimit شناسه تعداد مگابایت")
#         return
#     upd(uid, lim_count=c, lim_mb=m)
#     await update.message.reply_text(f"✅ سقف روزانه: {c} دانلود / {m} MB")


# async def cmd_invite(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await admin_gate(update, context)
#     if not u:
#         return
#     try:
#         uses = max(1, int(context.args[0]))
#     except Exception:
#         uses = 1
#     code = secrets.token_hex(4).upper()
#     INVITES.insert_one({"_id": code, "uses": uses, "created_by": u["uid"]})
#     await update.message.reply_text(f"🎟 کد دعوت ({uses} بار مصرف):\n{code}")


# async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     if not await admin_gate(update, context):
#         return
#     text = " ".join(context.args).strip()
#     if not text:
#         await update.message.reply_text("استفاده: /broadcast متن پیام")
#         return
#     ok = 0
#     for r in list(USERS.find({"status": "active"}, {"_id": 1})):
#         try:
#             await context.bot.send_message(r["_id"], "📣 " + text)
#             ok += 1
#         except Exception:
#             pass
#         await asyncio.sleep(0.05)
#     await update.message.reply_text(f"📣 برای {ok} نفر ارسال شد.")


# # ---------------------------------------------------------------------
# # Text + buttons
# # ---------------------------------------------------------------------

# async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     u = await gate(update, context)
#     if not u:
#         return
#     lang = ulang(u)
#     chat_id = update.effective_chat.id
#     msg = update.message
#     text = (msg.text or msg.caption or "").strip()

#     # PIN setup mode
#     if context.user_data.get("mode") == "setpin":
#         context.user_data.pop("mode", None)
#         try:
#             await msg.delete()
#         except Exception:
#             pass
#         if not 4 <= len(text) <= 12:
#             await context.bot.send_message(chat_id, T(lang, "pin_len"))
#             return
#         salt = secrets.token_bytes(16)
#         upd(u["uid"], pin_salt=salt, pin_hash=hash_pin(text, salt),
#             unlocked_until=int(time.time()) + SESSION_HOURS * 3600)
#         await context.bot.send_message(chat_id, T(lang, "pin_set", h=SESSION_HOURS))
#         return

#     # Special-area password mode
#     if context.user_data.get("mode") == "adultpw":
#         if extract_urls(text):
#             context.user_data.pop("mode", None)      # a link, not a password: handle it normally
#         else:
#             context.user_data.pop("mode", None)
#             try:
#                 await msg.delete()
#             except Exception:
#                 pass
#             now = int(time.time())
#             if u["adult_locked"] > now:
#                 await context.bot.send_message(chat_id, T(lang, "sp_lock", m=(u["adult_locked"] - now) // 60 + 1))
#                 return
#             if ADULT_PASSWORD and hmac.compare_digest(text.encode("utf-8"), ADULT_PASSWORD.encode("utf-8")):
#                 upd(u["uid"], adult=1, adult_fails=0, adult_locked=0)
#                 await context.bot.send_message(chat_id, T(lang, "sp_ok"))
#                 await context.bot.send_message(chat_id, T(lang, "sp_head"), reply_markup=special_view(lang))
#             else:
#                 fails = u["adult_fails"] + 1
#                 if fails >= 5:
#                     upd(u["uid"], adult_fails=0, adult_locked=now + 900)
#                     await context.bot.send_message(chat_id, T(lang, "sp_lock", m=15))
#                 else:
#                     upd(u["uid"], adult_fails=fails)
#                     await context.bot.send_message(chat_id, T(lang, "sp_bad", n=5 - fails))
#             return

#     # Add channel / group mode
#     if context.user_data.get("mode") == "setchannel":
#         context.user_data.pop("mode", None)
#         ref = fwd_chat_id(msg)
#         if ref is None:
#             ref = parse_chat_ref(text)
#         key, title = await add_channel(context.bot, u, ref)
#         await context.bot.send_message(chat_id, T(lang, key, c=title, n=MAX_CHANNELS))
#         text2, markup = channels_view(u)
#         await context.bot.send_message(chat_id, text2, reply_markup=markup)
#         return

#     if await linkpanel.on_text(update, context, u, text):
#         return

#     urls = extract_urls(text)
#     s = sessions.get(chat_id)
#     if s:
#         if urls:
#             await submit(context.bot, chat_id, u, urls, msg.reply_text)
#             return
#         if s.alive():
#             if s.ask is None:
#                 return
#             note_answer(s, text)
#             if not await feed(s, text):
#                 await msg.reply_text("⚠️")
#                 return
#             await update_status(context.bot, chat_id, s, force=True)
#             return
#         await msg.reply_text(T(lang, "busy_wait"))
#         return

#     if not urls:
#         await msg.reply_text(T(lang, "send_link"))
#         return

#     hls_tool = ""
#     if chat_id in HLS_TOOL:
#         tool = HLS_TOOL.pop(chat_id)
#         hosts = [(urlparse(x).hostname or "") for x in urls]
#         if any(("youtube" in h or "youtu.be" in h) for h in hosts):
#             await msg.reply_text(T(lang, "adv_bad"))
#             return
#         hls_tool = tool

#     await submit(context.bot, chat_id, u, urls, msg.reply_text, hls_tool)


# async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
#     q_ = update.callback_query
#     chat = update.effective_chat
#     if not chat or chat.type != "private" or not q_.message:
#         await q_.answer()
#         return

#     data = q_.data or ""
#     chat_id = q_.message.chat_id
#     bot = context.bot

#     # ---- terms acceptance (before the normal gate) --------------------
#     if data == "terms:ok":
#         u = ensure_user(q_.from_user)
#         await q_.answer()
#         if u["status"] == "banned":
#             return
#         upd(u["uid"], terms=1)
#         try:
#             await q_.message.delete()
#         except Exception:
#             pass
#         u = get_user(u["uid"])
#         lang = ulang(u)
#         if u["status"] == "pending":
#             await bot.send_message(chat_id, T(lang, "pending"))
#             await notify_admins(
#                 bot,
#                 f"🆕 درخواست عضویت\n{u['name']} @{u['username'] or '-'}\nID: {u['uid']}",
#                 InlineKeyboardMarkup([[
#                     InlineKeyboardButton("✅ تأیید", callback_data=f"adm:ok:{u['uid']}"),
#                     InlineKeyboardButton("🚫 رد", callback_data=f"adm:ban:{u['uid']}"),
#                 ]]),
#             )
#         elif u["status"] == "new":
#             await bot.send_message(chat_id, T(lang, "need_invite"))
#         else:
#             text, markup = start_view(lang)
#             await bot.send_message(chat_id, text, reply_markup=markup)
#         return

#     u = await gate(update, context)
#     if not u:
#         await q_.answer()
#         return
#     uid = u["uid"]
#     lang = ulang(u)

#     if await linkpanel.on_button(update, context, u):
#         return

#     if data.startswith("site:"):
#         key = data[5:]
#         if key in ("ph", "bg") and not has_adult(u):
#             await q_.answer(T(lang, "adult_locked"), show_alert=True)
#             return
#         await q_.answer()
#         SITE_MODE[chat_id] = key
#         HLS_TOOL.pop(chat_id, None)
#         if ("site_" + key) in STR:
#             await bot.send_message(chat_id, T(lang, "site_" + key))
#         return

#     if data == "special:open":
#         await q_.answer()
#         await open_special(bot, chat_id, context, u)
#         return

#     if data == "adv:open":
#         await q_.answer()
#         rows_ = [
#             [InlineKeyboardButton(T(lang, "adv_m3u8"), callback_data="adv:t:m3u8"),
#              InlineKeyboardButton(T(lang, "adv_analyze"), callback_data="adv:t:analyze")],
#             [InlineKeyboardButton(T(lang, "adv_quality"), callback_data="adv:t:quality"),
#              InlineKeyboardButton(T(lang, "adv_media"), callback_data="adv:t:subs")],
#             [InlineKeyboardButton(T(lang, "adv_range"), callback_data="adv:t:range"),
#              InlineKeyboardButton(T(lang, "adv_inspect"), callback_data="adv:t:inspect")],
#             [InlineKeyboardButton(T(lang, "close"), callback_data="close")],
#         ]
#         await bot.send_message(chat_id, T(lang, "adv_head"), reply_markup=InlineKeyboardMarkup(rows_))
#         return

#     if data.startswith("adv:t:"):
#         tool = data[6:]
#         labels = {"m3u8": "adv_m3u8", "quality": "adv_quality", "analyze": "adv_analyze",
#                   "inspect": "adv_inspect", "subs": "adv_media", "range": "adv_range"}
#         HLS_TOOL[chat_id] = {"m3u8": "", "quality": "", "analyze": "analyze",
#                              "inspect": "analyze", "subs": "subs", "range": "range"}.get(tool, "")
#         await q_.answer()
#         SITE_MODE.pop(chat_id, None)
#         await bot.send_message(chat_id, T(lang, "adv_hint", t=T(lang, labels.get(tool, "adv_m3u8"))))
#         return

#     if data.startswith("adm:"):
#         if not is_admin(u):
#             await q_.answer()
#             return
#         await on_admin(q_, context, data.split(":"))
#         return

#     if data == "cancel":
#         s = sessions.get(chat_id)
#         if not s:
#             await q_.answer(T(lang, "nothing"))
#             return
#         do_cancel(s)
#         await q_.answer(T(lang, "cancelling"))
#         return

#     if data.startswith("pick:"):
#         s = sessions.get(chat_id)
#         if s and s.fut is not None and not s.fut.done():
#             s.fut.set_result(data[5:])
#             await q_.answer()
#         else:
#             await q_.answer(T(lang, "nothing"))
#         return

#     # ---- destination chooser (bot / channels) ------------------------
#     if data.startswith("dst:"):
#         s = sessions.get(chat_id)
#         if not s or s.fut is None or s.fut.done() or s.dest_sel is None:
#             await q_.answer(T(lang, "nothing"))
#             return
#         part = data[4:]
#         sel = s.dest_sel
#         if part == "go":
#             if not sel["bot"] and not sel["ch"]:
#                 await q_.answer(T(lang, "dest_none"), show_alert=True)
#                 return
#             s.fut.set_result("go")
#             await q_.answer()
#             return
#         if part == "b":
#             sel["bot"] = not sel["bot"]
#         elif part.startswith("c:"):
#             cid = part[2:]
#             if cid in sel["ch"]:
#                 sel["ch"].discard(cid)
#             else:
#                 sel["ch"].add(cid)
#         await q_.answer()
#         s.markup = dest_markup(s)
#         await update_status(bot, chat_id, s, force=True)
#         return

#     # ---- playlist / channel picker ------------------------------------
#     if data.startswith("sel:"):
#         s = sessions.get(chat_id)
#         if not s or not s.alive() or s.ask != "select":
#             await q_.answer(T(lang, "nothing"))
#             return
#         part = data[4:]

#         if part in ("go", "one"):
#             if part == "go":
#                 if not s.sel:
#                     await q_.answer(T(lang, "sel_empty"), show_alert=True)
#                     return
#                 answer = ",".join(str(i) for i in sorted(s.sel))
#             else:
#                 answer = "0"
#             await q_.answer()
#             note_answer(s, answer)
#             await feed(s, answer)
#             s.markup = None
#             await update_status(bot, chat_id, s, force=True)
#             return

#         if part == "all":
#             s.sel = {i for i, _, _ in s.items}
#         elif part == "none":
#             s.sel = set()
#         elif part.startswith("p:"):
#             try:
#                 s.sel_page = int(part[2:])
#             except ValueError:
#                 pass
#         elif part.startswith("t:"):
#             try:
#                 idx = int(part[2:])
#             except ValueError:
#                 idx = None
#             if idx is not None:
#                 if idx in s.sel:
#                     s.sel.discard(idx)
#                 else:
#                     s.sel.add(idx)

#         await q_.answer()
#         s.markup = select_markup(s)
#         await update_status(bot, chat_id, s, force=True)
#         return

#     # ---- channels management -----------------------------------------
#     if data.startswith("ch:"):
#         parts = data.split(":")
#         act = parts[1]
#         if act == "add":
#             context.user_data["mode"] = "setchannel"
#             await q_.answer()
#             await bot.send_message(chat_id, T(lang, "ch_ask"))
#             return
#         try:
#             doc = CHANNELS.find_one({"_id": ObjectId(parts[2]), "uid": uid})
#         except Exception:
#             doc = None
#         if not doc:
#             await q_.answer(T(lang, "outdated"))
#             return
#         if act == "d":
#             CHANNELS.update_one({"_id": doc["_id"]}, {"$set": {"default": not doc.get("default", False)}})
#             await q_.answer("✔")
#         elif act == "x":
#             CHANNELS.delete_one({"_id": doc["_id"]})
#             await q_.answer(T(lang, "ch_removed"))
#         text, markup = channels_view(u)
#         await edit(q_, text, markup)
#         return

#     if data.startswith("ans:"):
#         s = sessions.get(chat_id)
#         if not s or not s.alive() or s.ask is None:
#             await q_.answer(T(lang, "nothing"))
#             return
#         text = data[4:]
#         label = text
#         if text == "__auto__":
#             # empty answer = use the default filename (the video title)
#             label = s.name_default or "✔"
#             text = ""
#         elif text == "__skip__":
#             text = ""
#             label = "⏭"
#         elif q_.message.reply_markup:
#             for row in q_.message.reply_markup.inline_keyboard:
#                 for b in row:
#                     if b.callback_data == data:
#                         label = b.text
#         await q_.answer(label[:150])
#         note_answer(s, text, label)
#         await feed(s, text)
#         s.markup = None
#         await update_status(bot, chat_id, s, force=True)
#         return

#     if data.startswith("set:"):
#         key = data[4:]
#         if key not in CHOICES:
#             await q_.answer()
#             return
#         st = get_settings(uid)
#         vals = CHOICES[key]
#         save_setting(uid, key, vals[(vals.index(st[key]) + 1) % len(vals)])
#         text, markup = settings_view(uid)
#         await q_.answer()
#         await edit(q_, text, markup)
#         return

#     if data == "close":
#         await q_.answer()
#         try:
#             await q_.message.delete()
#         except Exception:
#             pass
#         return

#     if data.startswith("menu:"):
#         await q_.answer()
#         what = data[5:]
#         if what == "settings":
#             text, markup = settings_view(uid)
#         elif what == "files":
#             text, markup = files_view(chat_id, u)
#         elif what == "history":
#             text, markup = history_view(u)
#         elif what == "me":
#             text, markup = profile_view(u)
#         elif what == "pin":
#             context.user_data["mode"] = "setpin"
#             text, markup = T(lang, "setpin_ask"), None
#         elif what == "channel":
#             text, markup = channels_view(u)
#         elif what == "support":
#             if SUPPORT_ID:
#                 link = f"tg://user?id={SUPPORT_ID}"
#                 text, markup = T(lang, "support", link=link, sid=SUPPORT_ID), None
#             else:
#                 text, markup = T(lang, "support_none"), None
#         else:
#             text, markup = T(lang, "help") + (ADMIN_HELP if is_admin(u) else ""), None
#         await bot.send_message(chat_id, text, reply_markup=markup)
#         return

#     if data.startswith("h:"):
#         parts = data.split(":")
#         if parts[1] == "c":
#             HIST.delete_many({"uid": uid})
#             await q_.answer(T(lang, "hist_cleared"))
#             await edit(q_, T(lang, "hist_empty"), None)
#             return
#         if parts[1] == "r":
#             try:
#                 row = HIST.find_one({"_id": ObjectId(parts[2]), "uid": uid})
#             except Exception:
#                 row = None
#             if not row or not row.get("url"):
#                 await q_.answer(T(lang, "outdated"))
#                 return
#             await q_.answer()
#             await submit(bot, chat_id, u, [row["url"]],
#                          lambda t: bot.send_message(chat_id, t))
#             return

#     if data.startswith("fp:"):
#         text, markup = files_view(chat_id, u, int(data[3:]))
#         await q_.answer()
#         await edit(q_, text, markup)
#         return

#     if data == "f:da":
#         await q_.answer()
#         await edit(q_, T(lang, "del_all_sure"), InlineKeyboardMarkup([[
#             InlineKeyboardButton(T(lang, "yes_del"), callback_data="f:da2"),
#             InlineKeyboardButton(T(lang, "close"), callback_data="close"),
#         ]]))
#         return

#     if data == "f:da2":
#         for d in list_user_files(uid):
#             try:
#                 Path(d["path"]).unlink()
#             except Exception:
#                 pass
#         FILES.delete_many({"uid": uid})
#         await q_.answer(T(lang, "deleted"))
#         text, markup = files_view(chat_id, u)
#         await edit(q_, text, markup)
#         return

#     if data.startswith("f:"):
#         try:
#             _, act, idx = data.split(":")
#             idx = int(idx)
#             doc = listings.get(chat_id, [])[idx]
#             path = Path(doc["path"])
#         except Exception:
#             await q_.answer(T(lang, "outdated"))
#             return
#         if not path.exists():
#             FILES.delete_one({"_id": doc["_id"]})
#             await q_.answer(T(lang, "gone"))
#             return

#         if act == "d":
#             try:
#                 path.unlink()
#             except Exception as e:
#                 await q_.answer(str(e)[:150])
#                 return
#             FILES.delete_one({"_id": doc["_id"]})
#             await q_.answer(T(lang, "deleted"))
#             text, markup = files_view(chat_id, u, idx // PAGE)
#             await edit(q_, text, markup)
#             return

#         if chat_id in sessions:
#             await q_.answer(T(lang, "busy_job"))
#             return
#         await q_.answer(T(lang, "working"))
#         action = {"p": None, "c": "compress", "s": "split", "a": "audio"}.get(act)
#         start_file_job(bot, chat_id, u, path, action)
#         return

#     await q_.answer()


# async def on_error(update, context):
#     print("Error:", context.error)


# async def post_init(app: Application):
#     global JOB_SEM
#     JOB_SEM = asyncio.Semaphore(MAX_JOBS)
#     spawn(cleanup_loop())
#     fa = DEFAULT_LANG == "fa"
#     await app.bot.set_my_commands([
#         BotCommand("start", "شروع" if fa else "Start"),
#         BotCommand("me", "پروفایل و مصرف" if fa else "Profile and usage"),
#         BotCommand("settings", "تنظیمات" if fa else "Options"),
#         BotCommand("files", "فایل‌های ذخیره‌شده" if fa else "Saved files"),
#         BotCommand("history", "تاریخچه دانلود" if fa else "Download history"),
#         BotCommand("queue", "نمایش صف" if fa else "Show the queue"),
#         BotCommand("add", "افزودن لینک به صف" if fa else "Add a link to the queue"),
#         BotCommand("clearqueue", "خالی کردن صف" if fa else "Empty the queue"),
#         BotCommand("cancel", "لغو کار فعلی" if fa else "Cancel the current job"),
#         BotCommand("channels", "کانال‌ها و گروه‌ها" if fa else "Channels and groups"),
#         BotCommand("special", "بخش ویژه" if fa else "Special area"),
#         BotCommand("support", "پشتیبانی" if fa else "Support"),
#         BotCommand("pin", "تنظیم رمز PIN" if fa else "Set a PIN lock"),
#         BotCommand("lock", "قفل فوری" if fa else "Lock now"),
#         BotCommand("help", "راهنما" if fa else "Help"),
#     ])


# def main():
#     if not BOT_TOKEN:
#         print("Set the BOT_TOKEN environment variable first.")
#         return
#     if not ADMINS:
#         print("Set ADMIN_IDS (your numeric Telegram ID) first, otherwise nobody can manage the bot.")
#         return

#     try:
#         init_db()
#     except Exception as e:
#         print("Cannot connect to MongoDB:", e)
#         print("Check that MongoDB is running and MONGO_URI is correct:", MONGO_URI)
#         return

#     shutil.rmtree(JOBS_DIR, ignore_errors=True)
#     JOBS_DIR.mkdir(exist_ok=True)
#     DOWNLOADS_DIR.mkdir(exist_ok=True)
#     migrate_sqlite()
#     sync_files()
#     setup_ffmpeg()
#     linkpanel.init(sys.modules[__name__])
#     print("MongoDB:", MONGO_URI, "| db:", MONGO_DB)
#     print("ffmpeg:", FFMPEG or "NOT FOUND (compress/split/audio disabled)")
#     print("Downloads folder:", DOWNLOADS_DIR)
#     print("Admins:", sorted(ADMINS), "| registration:", REGISTRATION)

#     app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
#     for name, fn in [
#         ("start", cmd_start), ("help", cmd_help), ("me", cmd_me),
#         ("settings", cmd_settings), ("files", cmd_files), ("history", cmd_history),
#         ("queue", cmd_queue), ("clearqueue", cmd_clearqueue), ("add", cmd_add),
#         ("cancel", cmd_cancel), ("pin", cmd_pin), ("removepin", cmd_removepin),
#         ("lock", cmd_lock), ("redeem", cmd_redeem),
#         ("support", cmd_support), ("channels", cmd_channels), ("channel", cmd_channels),
#         ("admin", cmd_admin), ("user", cmd_user), ("approve", cmd_approve),
#         ("ban", cmd_ban), ("unban", cmd_unban), ("setlimit", cmd_setlimit),
#         ("invite", cmd_invite), ("broadcast", cmd_broadcast),
#         ("special", cmd_special), ("adult", cmd_adult), ("unadult", cmd_unadult),
#     ]:
#         app.add_handler(CommandHandler(name, fn))
#     app.add_handler(CallbackQueryHandler(on_button))
#     app.add_handler(MessageHandler((filters.TEXT | filters.FORWARDED) & ~filters.COMMAND, on_text))
#     app.add_error_handler(on_error)
#     app.run_polling()


# if __name__ == "__main__":
#     main()
























"""
Telegram bot wrapper for downloader.py  (v9 — YouTube • Instagram • special area)

The bot runs downloader.main() in a subprocess, relays ONLY what matters to
Telegram (video title, quality list with sizes, filename, progress bar, playlist
picker) and feeds the user's answers to its input() calls.

Supported sites: YouTube, Instagram and the special area (Pornhub, Beeg).

Environment variables
  BOT_TOKEN       (required)  token from @BotFather
  MONGO_URI       mongodb://localhost:27017   (default)
  MONGO_DB        dlbot                       (default)
  MIGRATE_SQLITE  1 = import the old bot.db into MongoDB once, then rename it
  ADMIN_IDS       comma separated Telegram numeric IDs of admins (owners)
                  (if empty, ALLOWED_USERS are used as admins)
  ALLOWED_USERS   old variable; these IDs are pre-approved
  REGISTRATION    open (default) | approval | invite
  DEFAULT_LANG    fa (default) | en
  DAILY_COUNT     downloads per user per day   (default 30, 0 = unlimited)
  DAILY_MB        traffic per user per day, MB (default 1536 = 1.5 GB, 0 = unlimited)
  KEEP_QUOTA_MB   saved-files quota per user   (default 4000, 0 = unlimited)
  KEEP_DAYS       auto-delete saved files after N days (default 7, 0 = never)
  MAX_JOBS        parallel downloads for the whole bot (default 2)
  MAX_QUEUE       queue length per user (default 10)
  MAX_CHANNELS    channels/groups per user (default 10)
  PLAYLIST_MAX    max videos read from a playlist (default 50)
  SESSION_HOURS   PIN auto-lock after N hours idle (default 12)
  SUPPORT_ID      Telegram numeric ID of the support person (shown to users)
  ADMIN_ONLY_DOMAINS  comma list, only admins may use them
  BLOCKED_DOMAINS     comma list nobody (except admins) may use
  BLOCK_PRIVATE       1 (default) = refuse localhost / LAN addresses
  ADULT_PASSWORD  password of the special area
  ADULT_DOMAINS   special-area sites (default pornhub,beeg)

Install:  pip install "python-telegram-bot>=20" imageio-ffmpeg pymongo
"""

import asyncio
import copy
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from bson import ObjectId
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
import linkpanel
import ytpro

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ---------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------


def _ids(name):
    out = set()
    for x in os.environ.get(name, "").replace(" ", "").split(","):
        if x.lstrip("-").isdigit():
            out.add(int(x))
    return out


def _int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _list(name, default=""):
    return [x.strip().lower() for x in os.environ.get(name, default).split(",") if x.strip()]


BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.environ.get("MONGO_DB", "dlbot")
LEGACY = _ids("ALLOWED_USERS")
ADMINS = _ids("ADMIN_IDS") or set(LEGACY)
REGISTRATION = os.environ.get("REGISTRATION", "open").lower()
if REGISTRATION not in ("open", "approval", "invite"):
    REGISTRATION = "open"
DEFAULT_LANG = os.environ.get("DEFAULT_LANG", "fa").lower()
if DEFAULT_LANG not in ("fa", "en"):
    DEFAULT_LANG = "fa"

DAILY_COUNT = _int("DAILY_COUNT", 30)
DAILY_MB = _int("DAILY_MB", 1536)          # 1.5 GB free tier
KEEP_QUOTA_MB = _int("KEEP_QUOTA_MB", 4000)
KEEP_DAYS = _int("KEEP_DAYS", 7)
MAX_JOBS = max(1, _int("MAX_JOBS", 2))
MAX_QUEUE = _int("MAX_QUEUE", 10)
MAX_CHANNELS = max(1, _int("MAX_CHANNELS", 10))
PLAYLIST_MAX = max(2, _int("PLAYLIST_MAX", 50))
SESSION_HOURS = max(1, _int("SESSION_HOURS", 12))
SUPPORT_ID = next(iter(_ids("SUPPORT_ID")), None) or (next(iter(ADMINS), None))
ADMIN_ONLY_DOMAINS = _list("ADMIN_ONLY_DOMAINS", "")
BLOCKED_DOMAINS = _list("BLOCKED_DOMAINS")
BLOCK_PRIVATE = os.environ.get("BLOCK_PRIVATE", "1") != "0"
# special area (adult sites): only admins, VIPs and users who were granted access / know the password
ADULT_PASSWORD = os.environ.get("ADULT_PASSWORD", "")
ADULT_DOMAINS = _list("ADULT_DOMAINS", "pornhub,beeg")

# the only sites the bot accepts (exact domain or any subdomain of it)
SUPPORTED_DOMAINS = (
    "youtube.com", "youtu.be",
    "instagram.com", "instagr.am",
    "pornhub.com", "pornhub.org", "pornhub.net",
    "beeg.com",
)

BASE_DIR = Path(__file__).resolve().parent
JOBS_DIR = BASE_DIR / "jobs"
DOWNLOADS_DIR = BASE_DIR / "downloads"
FFBIN_DIR = BASE_DIR / "ffmpeg_bin"

MAX_UPLOAD = 49 * 1024 * 1024      # Telegram bot upload limit is 50 MB
TARGET_SIZE = 46 * 1024 * 1024     # target when compressing "to fit"
IDLE_FLUSH = 0.8                   # seconds of silence = a prompt is waiting
PAGE = 6                           # items per page in lists
SEL_PAGE = 8                       # videos per page in the playlist picker

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PROGRESS = re.compile(
    r"\[download\]\s+(\d+(?:\.\d+)?)%\s+of\s+~?\s*([\d.]+\s*\w+)"
    r"(?:\s+at\s+(Unknown B/s|[\d.]+\s*\w+/s))?"
    r"(?:\s+ETA\s+([\d:]+|Unknown))?"
    r"(?:\s+\(frag\s+(\d+)/(\d+)\))?"
)
OPTION_RE = re.compile(r"^(\d+)\.\s+(\d+)p\b")
SIZE_RE = re.compile(r"~\s*(\d[\d.]*\s*[KMG]?B)\b")
VIDEO_LINE = re.compile(r"^Video:\s*(.+)$")
LIST_LINE = re.compile(r"^List:\s*(.*?)\s*\((\d+) items\)\s*$")
ITEM_LINE = re.compile(r"^(\d+)\)\s+(.*?)\s+\[([^\]]*)\]\s*$")
SELECT_PROMPT = re.compile(r"^select videos", re.I)
QUALITY_PROMPT = re.compile(r"(choose quality|شماره کیفیت)", re.I)
NAME_PROMPT = re.compile(r"(^filename\b.*:\s*$|نام فایل)", re.I)
NAME_DEFAULT = re.compile(r"\[(.*)\]\s*:\s*$")
YN_PROMPT = re.compile(r"\(y/N\)", re.I)
COOKIE_PROMPT = re.compile(r"firefox cookies", re.I)
HEADER_PROMPT = re.compile(r"^(Referer|Origin|User-Agent|Cookie):$", re.I)
URL_LINE = re.compile(r"^https?://\S+$", re.I)
CHAPTER_LINE = re.compile(r"^C\s+(\d+)\)\s+(.*?)\s+\[([0-9:]+)-([0-9:]+)\]\s*$")
AUDIO_LINE = re.compile(r"^A\s+(\d+)\)\s+(.*?)\s*$")
EST_LINE = re.compile(r"^Est:\s*(\d+)\.\s*(.*?)\s+~(\S+)\s*$")
NOTE_LINE = re.compile(r"^Note:\s*(.*?)\s*$")
CHAPTER_PROMPT = re.compile(r"(chapter number|شماره بخش)", re.I)
AUDIO_PROMPT = re.compile(r"(choose audio|انتخاب صدا)", re.I)
RANGE_PROMPT = re.compile(r"(time range|بازه زمانی)", re.I)

SKIP_SUFFIX = (".part", ".ytdl", ".temp", ".tmp")

RANGE_LEN = re.compile(r"^RangeLen:\s*([\d.]+)$")
FF_PROGRESS = re.compile(r"time=(\d+):(\d\d):(\d\d(?:\.\d+)?)(?:.*?speed=\s*([\d.]+)x)?")

RUNNER = (
    "import sys; sys.path.insert(0, {base!r}); "
    "import downloader; downloader.main()"
)


def bar_line(pct, size="", speed="", eta="", cur=None, tot=None):
    """Render a Telegram-friendly download progress bar."""
    n = 10
    f = max(0, min(n, int(round(pct / 100 * n))))
    line = f"📥 {pct:5.1f}% " + "🟩" * f + "⬜" * (n - f)
    if size:
        line += f" • 💾 {size.strip()}"
    if speed and "unknown" not in speed.lower():
        line += f" • ⚡ {speed.strip()}"
    if cur and tot:
        line += f" • 🧩 {cur}/{tot}"
    if eta and eta.lower() != "unknown":
        line += f" • ⏱ {eta}"
    return line


# ---------------------------------------------------------------------
# Texts  (fa, en)
# ---------------------------------------------------------------------

STR = {
    "start": ("👋 یک لینک ویدیو بفرستید تا شروع کنم.\nچند لینک (هر کدام در یک خط) = صف دانلود.",
              "👋 Send me a video link to start.\nSeveral links (one per line) are queued."),
    "terms": ("📜 شرایط استفاده\n\n• این ربات فقط برای افراد ۱۸ سال به بالا است.\n"
              "• مسئولیت محتوای دانلودشده، رعایت قوانین و حقوق کپی‌رایت با خود شماست.\n"
              "• دانلود محتوای غیرقانونی ممنوع است و باعث مسدود شدن حساب می‌شود.\n"
              "• برای امنیت و مدیریت، لینک‌ها و حجم مصرفی ثبت می‌شود.",
              "📜 Terms of use\n\n• This bot is for adults (18+) only.\n"
              "• You are responsible for the content you download and for obeying the law and copyright rules.\n"
              "• Illegal content is forbidden and leads to a ban.\n"
              "• Links and traffic are logged for management and security."),
    "accept": ("✅ ۱۸ سال به بالا هستم و می‌پذیرم", "✅ I'm 18+ and I accept"),
    "need_invite": ("🎟 برای استفاده از ربات به کد دعوت نیاز دارید.\nکد را اینطور بفرستید: /redeem کد",
                    "🎟 You need an invite code to use this bot.\nSend it like: /redeem CODE"),
    "invite_ok": ("✅ کد پذیرفته شد.", "✅ Code accepted."),
    "invite_bad": ("❌ کد نامعتبر یا استفاده‌شده است.", "❌ Invalid or used-up code."),
    "invite_usage": ("استفاده: /redeem کد", "Usage: /redeem CODE"),
    "pending": ("⏳ درخواست شما ثبت شد و منتظر تأیید مدیر است. بعد از تأیید خبرتان می‌کنم.",
                "⏳ Your request was sent and is waiting for admin approval. I'll tell you once approved."),
    "approved": ("✅ حساب شما فعال شد! یک لینک ویدیو بفرستید.", "✅ Your account is active! Send a video link."),
    "banned": ("🚫 دسترسی شما به ربات مسدود شده است.", "🚫 Your access to this bot has been blocked."),
    "maint": ("🛠 ربات موقتاً در حال تعمیر است. کمی بعد تلاش کنید.", "🛠 The bot is under maintenance. Try again later."),
    "locked": ("🔒 حساب شما قفل است. رمز (PIN) خود را بفرستید:", "🔒 Your account is locked. Send your PIN:"),
    "unlocked": ("🔓 قفل باز شد. حالا دستور یا لینک را بفرستید.", "🔓 Unlocked. Now send your command or link."),
    "badpin": ("❌ رمز اشتباه است. تلاش باقی‌مانده: {n}", "❌ Wrong PIN. Attempts left: {n}"),
    "pinlock": ("⛔ تلاش‌های زیاد. {m} دقیقه صبر کنید.", "⛔ Too many attempts. Wait {m} min."),
    "setpin_ask": ("🔐 رمز جدید (۴ تا ۱۲ کاراکتر) را بفرستید. پیام شما بلافاصله پاک می‌شود.",
                   "🔐 Send a new PIN (4-12 characters). Your message is deleted right away."),
    "pin_len": ("⚠️ رمز باید ۴ تا ۱۲ کاراکتر باشد. دوباره /pin بزنید.", "⚠️ PIN must be 4-12 characters. Use /pin again."),
    "pin_set": ("✅ رمز تنظیم شد. بعد از {h} ساعت عدم فعالیت ربات قفل می‌شود. /lock = قفل فوری.",
                "✅ PIN set. The bot locks after {h}h idle. /lock = lock now."),
    "pin_removed": ("✅ رمز حذف شد.", "✅ PIN removed."),
    "pin_none": ("شما رمزی تنظیم نکرده‌اید. /pin", "You have no PIN. Use /pin"),
    "locked_now": ("🔒 قفل شد.", "🔒 Locked."),
    "rate": ("🐢 آرام‌تر! پیام‌ها خیلی زیاد است.", "🐢 Slow down! Too many messages."),
    "q_count": ("📊 سهمیه امروز شما ({n} دانلود) تمام شده. فردا دوباره امتحان کنید.",
                "📊 Your daily quota ({n} downloads) is used up. Try again tomorrow."),
    "q_mb": ("📊 سقف رایگان روزانه ({n} MB) تمام شد.\n"
             "برای ادامه باید اشتراک تهیه کنید.\n"
             "از /support با پشتیبانی در ارتباط باشید.",
             "📊 Free daily limit ({n} MB) reached.\n"
             "You need a subscription to continue.\n"
             "Contact support via /support."),
    "badurl": ("❌ لینک معتبر نیست.", "❌ Invalid link."),
    "unsupported": ("❌ این سایت پشتیبانی نمی‌شود. فقط یوتیوب، اینستاگرام و بخش ویژه فعال هستند.",
                    "❌ This site is not supported. Only YouTube, Instagram and the special area are available."),
    "private": ("🛡 این آدرس مجاز نیست.", "🛡 This address is not allowed."),
    "restricted": ("🛡 این سایت فقط برای مدیر مجاز است.", "🛡 This site is restricted to the admin."),
    "blocked": ("🛡 این سایت مسدود است.", "🛡 This site is blocked."),
    "dup": ("🔁 این لینک همین الان در حال اجرا یا در صف است.", "🔁 This link is already running or queued."),
    "qfull": ("📋 صف پر است (حداکثر {n}).", "📋 Queue is full (max {n})."),
    "queued_n": ("➕ {n} لینک به صف اضافه شد (طول صف: {pos}).", "➕ {n} link(s) queued (queue length: {pos})."),
    "send_link": ("لینک ویدیو را بفرستید (با http شروع شود).", "Send a video link (starting with http)."),
    "busy_wait": ("⏳ فایل در حال پردازش است. صبر کنید (یا لغو کنید).", "⏳ Still processing the file. Wait (or cancel)."),
    "nothing": ("کاری در حال اجرا نیست.", "Nothing is running."),
    "cancelled": ("❌ لغو شد.", "❌ Cancelled."),
    "cancelling": ("در حال لغو…", "Cancelling…"),
    "waiting_slot": ("🕒 همه ظرفیت‌ها پر است؛ در انتظار نوبت…", "🕒 All download slots are busy; waiting for a turn…"),
    "next_q": ("▶️ نفر بعدی صف ({left} باقی‌مانده):\n{url}", "▶️ Next in queue ({left} left after this):\n{url}"),
    "no_file": ("⚠️ دانلود ناموفق بود. دوباره تلاش کنید.", "⚠️ Download failed. Please try again."),
    "ffmpeg_missing": ("⚠️ ffmpeg پیدا نشد. اجرا کنید: pip install imageio-ffmpeg", "⚠️ ffmpeg not found. Run: pip install imageio-ffmpeg"),
    "compressing": ("🗜 در حال فشرده‌سازی… {p}%", "🗜 Compressing… {p}%"),
    "splitting": ("✂️ در حال تقسیم به چند بخش…", "✂️ Splitting into parts…"),
    "extracting": ("🎵 در حال استخراج صدا…", "🎵 Extracting audio…"),
    "no_duration": ("⚠️ مدت ویدیو خوانده نشد.", "⚠️ Could not read video duration."),
    "too_long": ("⚠️ ویدیو برای ۵۰ مگابایت خیلی طولانی است.", "⚠️ Video is too long to fit into 50 MB."),
    "compress_fail": ("⚠️ فشرده‌سازی ناموفق بود:\n{e}", "⚠️ Compression failed:\n{e}"),
    "split_fail": ("⚠️ تقسیم ناموفق بود:\n{e}", "⚠️ Split failed:\n{e}"),
    "audio_fail": ("⚠️ استخراج صدا ناموفق بود:\n{e}", "⚠️ Audio extraction failed:\n{e}"),
    "upload_fail": ("⚠️ آپلود {n} ناموفق بود: {e}", "⚠️ Upload of {n} failed: {e}"),
    "too_big_upload": ("⚠️ {n} حجمش {s} است — برای آپلود زیادی بزرگ است.", "⚠️ {n} is {s} — too big to upload."),
    "parts": ("✂️ ارسال {n} بخش…", "✂️ Sending {n} parts…"),
    "part": ("✂️ بخش {l}", "✂️ Part {l}"),
    "saved_pc": ("💾 روی PC ذخیره شد:\n{p}", "💾 Saved on PC:\n{p}"),
    "save_fail": ("⚠️ ذخیره نسخه روی PC ناموفق بود: {e}", "⚠️ Could not save a copy: {e}"),
    "keep_quota": ("⚠️ سهمیه فضای ذخیره‌سازی شما پر است؛ فایل ذخیره نشد. از /files چیزی پاک کنید.",
                   "⚠️ Your storage quota is full; the file was not saved. Delete something in /files."),
    "not_uploaded": ("ℹ️ {n} ({s}) آپلود نشد (خیلی بزرگ).", "ℹ️ {n} ({s}) was not uploaded (too big)."),
    "ask_big": ("📦 فایل {s} است و از سقف تلگرام (۵۰MB) بزرگ‌تر است. چه کنم؟",
                "📦 The file is {s}, bigger than Telegram's 50 MB limit. What now?"),
    "btn_compress": ("🗜 فشرده‌سازی تا ۵۰MB", "🗜 Compress to fit 50MB"),
    "btn_split": ("✂️ تقسیم به چند بخش", "✂️ Split into parts"),
    "btn_keep": ("💾 فقط روی PC بماند", "💾 Keep on PC only"),
    "b_again": ("🔁 دانلود مجدد", "🔁 Download again"),
    "b_change": ("🎛 تغییر کیفیت", "🎛 Change quality"),
    "b_cancel_all": ("⏹ لغو کل صف", "⏹ Cancel the whole queue"),
    "bot_error": ("⚠️ خطای ربات: {e}", "⚠️ Bot error: {e}"),
    "outdated": ("لیست قدیمی است؛ دوباره /files بزنید.", "List is outdated, send /files again."),
    "gone": ("فایل دیگر وجود ندارد.", "File no longer exists."),
    "busy_job": ("کار دیگری در حال اجراست. صبر کنید یا لغو کنید.", "Busy with another job. Wait or cancel it first."),
    "working": ("در حال انجام…", "Working…"),
    "deleted": ("حذف شد.", "Deleted."),
    "no_files": ("📂 فایلی ذخیره نشده است.", "📂 No saved files."),
    "files_head": ("📂 فایل‌های ذخیره‌شده شما (صفحه {p}/{t}) — {u}", "📂 Your saved files (page {p}/{t}) — {u}"),
    "files_legend": ("📤 ارسال   🗜 فشرده و ارسال   ✂️ تقسیم و ارسال   🎵 صدا   🗑 حذف",
                     "📤 send   🗜 compress & send   ✂️ split & send   🎵 audio   🗑 delete"),
    "del_all": ("🗑 حذف همه", "🗑 Delete all"),
    "del_all_sure": ("⚠️ همه فایل‌ها حذف شود؟", "⚠️ Delete ALL saved files?"),
    "yes_del": ("✅ بله، حذف کن", "✅ Yes, delete"),
    "processing": ("⏳ در حال پردازش {n}", "⏳ Processing {n}"),
    "hist_empty": ("📜 تاریخچه خالی است.", "📜 History is empty."),
    "hist_head": ("📜 آخرین دانلودها (🔁 = دانلود دوباره)", "📜 Recent downloads (🔁 = download again)"),
    "hist_clear": ("🧹 پاک کردن تاریخچه", "🧹 Clear history"),
    "hist_cleared": ("تاریخچه پاک شد.", "History cleared."),
    "close": ("✖️ بستن", "✖️ Close"),
    "skip": ("⏭ رد کردن", "⏭ Skip"),
    "auto_name": ("📝 نام خودکار (عنوان ویدیو)", "📝 Auto (video title)"),
    "yes": ("✅ بله", "✅ Yes"),
    "no": ("🚫 نه", "🚫 No"),
    "b_settings": ("⚙️ تنظیمات", "⚙️ Settings"),
    "b_files": ("📂 فایل‌ها", "📂 Files"),
    "b_help": ("❓ راهنما", "❓ Help"),
    "b_history": ("📜 تاریخچه", "📜 History"),
    "b_pin": ("🔐 رمز PIN", "🔐 PIN"),
    "b_me": ("👤 پروفایل", "👤 Profile"),
    "b_channels": ("📡 کانال‌ها", "📡 Channels"),
    "b_support": ("🛎 پشتیبانی", "🛎 Support"),
    # ---- playlist picker ----------------------------------------
    "sel_head": ("📋 {t} — {n} ویدیو • انتخاب‌شده: {k}", "📋 {t} — {n} videos • selected: {k}"),
    "sel_all": ("☑️ همه", "☑️ All"),
    "sel_none": ("⬜ هیچ‌کدام", "⬜ None"),
    "sel_go": ("⬇️ دانلود ({n})", "⬇️ Download ({n})"),
    "sel_one": ("🔗 فقط همین لینک", "🔗 Only this link"),
    "sel_empty": ("حداقل یک ویدیو را انتخاب کنید.", "Select at least one video."),
    # ---- site shortcuts / special area ----------------------------
    "b_special": ("🔐 بخش ویژه", "🔐 Special area"),
    "b_yt": ("▶️ یوتیوب", "▶️ YouTube"),
    "b_ig": ("📸 اینستاگرام", "📸 Instagram"),
    "b_ph": ("Pornhub", "Pornhub"),
    "b_bg": ("Beeg", "Beeg"),
    "site_yt": ("▶️ یوتیوب\n\nلینک ویدیو، Shorts، پلی‌لیست یا کانال را بفرستید.\n"
                "• کیفیت‌ها با جزئیات کامل (FPS، کدک، HDR، بیت‌ریت، حجم) نمایش داده می‌شوند.\n"
                "• ویدیوی چندبخشی (Chapter): فقط همان بخش را دانلود کنید.\n"
                "• ویدیوی چندزبانه: ترک صوتی را قبل از دانلود انتخاب کنید.\n"
                "• بعد از لینک ویدیو می‌توانید ویدیوهای دیگر همان کانال را هم انتخاب کنید "
                "(تنظیمات ← «ویدیوهای کانال»).\n• چند لینک (هر کدام در یک خط) = صف.",
                "▶️ YouTube\n\nSend a video, Shorts, playlist or channel link.\n"
                "• Qualities are shown in full detail (FPS, codec, HDR, bitrate, size).\n"
                "• Chaptered videos: download just one chapter.\n"
                "• Multi-language videos: pick the audio track before downloading.\n"
                "• After a video link you can pick other videos of the same channel "
                "(Settings → \"Channel videos\").\n• Several links (one per line) = queue."),
    "site_ig": ("📸 اینستاگرام\n\nلینک پست، ریلز یا آلبوم را بفرستید.\n"
                "• آلبوم‌های چندتایی با هم دانلود می‌شوند.\n• محتوای خصوصی دانلود نمی‌شود.",
                "📸 Instagram\n\nSend a post, reel or album link.\n"
                "• Multi-item albums are downloaded together.\n• Private content cannot be downloaded."),
    "site_ph": ("Pornhub\n\nلینک ویدیو، پلی‌لیست یا صفحهٔ مدل/کانال را بفرستید.",
                "Pornhub\n\nSend a video, playlist or model/channel link."),
    "site_bg": ("Beeg\n\nلینک صفحهٔ ویدیو را بفرستید. پیدا کردن کیفیت‌ها چند ثانیه طول می‌کشد.",
                "Beeg\n\nSend the video page link. Finding the qualities takes a few seconds."),
    "sp_head": ("🔐 بخش ویژه\n\nلینک ویژه خود را بفرستید:", "🔐 Special area\n\nSend your special link:"),
    "sp_ask": ("🔐 این بخش قفل است.\nرمز دسترسی را بفرستید (پیام شما بلافاصله پاک می‌شود).\n"
               "فقط یک بار لازم است؛ بعد از آن دسترسی شما دائمی می‌شود.",
               "🔐 This area is locked.\nSend the access password (your message is deleted right away).\n"
               "You only need it once; after that your access is permanent."),
    "sp_nopw": ("🔐 این بخش فقط برای کاربران مجاز است. برای دسترسی با پشتیبانی تماس بگیرید: /support",
                "🔐 This area is for authorized users only. Contact support for access: /support"),
    "sp_ok": ("✅ دسترسی فعال شد. دیگر نیازی به رمز نیست.", "✅ Access granted. You won't need the password again."),
    "sp_bad": ("❌ رمز اشتباه است. تلاش باقی‌مانده: {n}", "❌ Wrong password. Attempts left: {n}"),
    "sp_lock": ("⛔ تلاش‌های زیاد. {m} دقیقه صبر کنید.", "⛔ Too many attempts. Wait {m} min."),
    "adult_locked": ("🔐 این سایت فقط برای کاربران مجاز است. از «بخش ویژه» (/special) وارد شوید.",
                     "🔐 This site is for authorized users only. Open the special area (/special)."),
    "settings_text": (
        "⚙️ تنظیمات (روی هر دکمه بزنید تا عوض شود)\n\n"
        "🎯 کیفیت: انتخاب خودکار به‌جای پرسیدن\n"
        "📝 نام فایل: خودکار = عنوان ویدیو\n"
        "📋 پیشنهاد ویدیوهای کانال: بعد از لینک یوتیوب بپرس ویدیوهای دیگر کانال هم لیست شود\n"
        "🗜 فشرده‌سازی: کم کردن حجم با ffmpeg\n"
        "📦 اگر بیشتر از ۵۰MB بود: بپرس / فشرده / تقسیم / فقط روی PC\n"
        "📤 ارسال به صورت: ویدیو، فایل یا فقط صدا (m4a)\n"
        "📡 مقصد ارسال: بپرس هر بار / فقط ربات / ربات + کانال‌های ⭐ / فقط کانال‌های ⭐ (داخل ربات نفرستد)\n"
        "💾 نگه‌داشتن نسخه روی PC\n"
        "🗑 حذف بعد از ارسال: فایل‌های /files بعد از ارسال موفق پاک شوند\n"
        "💬 کپشن: نام، حجم و مدت زیر ویدیو\n"
        "🙈 اسپویلر: تار کردن پیش‌نمایش ویدیو\n"
        "🛡 محافظت: جلوگیری از فوروارد و ذخیره\n"
        "🌐 زبان ربات\n\n"
        "برای مدیریت کانال‌ها و گروه‌ها: /channels",
        "⚙️ Settings (tap a button to change it)\n\n"
        "🎯 Quality: pick automatically instead of asking\n"
        "📝 Filename: auto = the video title\n"
        "📋 Suggest channel videos: after a YouTube link, offer the channel's other videos\n"
        "🗜 Compression: shrink videos with ffmpeg\n"
        "📦 If over 50MB: ask / compress / split / keep on PC\n"
        "📤 Send as: video, file or audio only (m4a)\n"
        "📡 Destination: ask each time / bot only / bot + ⭐ channels / ⭐ channels only (not in the bot)\n"
        "💾 Keep a copy on the PC\n"
        "🗑 Delete after send: remove /files items after a successful send\n"
        "💬 Caption: name, size and duration under the video\n"
        "🙈 Spoiler: blur the video preview\n"
        "🛡 Protect: block forwarding and saving\n"
        "🌐 Bot language\n\n"
        "Manage channels and groups: /channels"),
    "help": (
        "📖 راهنما\n\n"
        "• لینک ویدیو را بفرستید (یوتیوب، اینستاگرام یا بخش ویژه).\n"
        "• با دکمه‌ها به سؤال‌ها جواب بدهید (یا تایپ کنید). کنار هر کیفیت حجم تقریبی آن نوشته می‌شود.\n"
        "• لینک پلی‌لیست/کانال (یا ویدیوی یوتیوب + «ویدیوهای بیشتر») = لیست قابل انتخاب.\n"
        "• چند لینک (هر کدام در یک خط) یا /add لینک = صف.\n"
        "• ویدیوی بزرگ را فشرده یا تقسیم کنید (/settings).\n"
        "• چند کانال/گروه اضافه کنید (/channels) و برای هر ویدیو انتخاب کنید به کدام‌ها برود، "
        "و اینکه داخل ربات هم فرستاده شود یا نه.\n\n"
        "دستورها:\n"
        "/me پروفایل و مصرف امروز\n"
        "/settings تنظیمات\n"
        "/files فایل‌های ذخیره‌شده\n"
        "/history تاریخچه دانلود\n"
        "/queue نمایش صف  •  /clearqueue خالی کردن صف\n"
        "/cancel لغو کار فعلی\n"
        "/channels مدیریت کانال‌ها و گروه‌ها\n"
        "/support پشتیبانی\n"
        "/pin تنظیم رمز  •  /removepin حذف رمز  •  /lock قفل فوری\n"
        "/redeem کد دعوت",
        "📖 Help\n\n"
        "• Send a video link (YouTube, Instagram or the special area).\n"
        "• Answer the questions with the buttons (or type). Every quality shows its approximate size.\n"
        "• A playlist/channel link (or a YouTube video + \"more videos\") shows a selectable list.\n"
        "• Several links (one per line) or /add <link> = queue.\n"
        "• Compress or split big videos (/settings).\n"
        "• Add several channels/groups (/channels) and choose per video where it goes, "
        "and whether it is also sent inside the bot.\n\n"
        "Commands:\n"
        "/me profile and today's usage\n"
        "/settings options\n"
        "/files saved files\n"
        "/history download history\n"
        "/queue show queue  •  /clearqueue empty it\n"
        "/cancel stop the current job\n"
        "/channels manage channels and groups\n"
        "/support contact support\n"
        "/pin set PIN  •  /removepin remove it  •  /lock lock now\n"
        "/redeem invite code"),
    "profile": (
        "👤 پروفایل\n\nشناسه: {uid}\nنقش: {role}\nوضعیت: {status}\nعضویت: {joined}\n\n"
        "📊 امروز: {cnt}/{lc} دانلود\n"
        "💾 حجم امروز: {mbu} MB\n"
        "📉 باقی‌مانده امروز: {remain} MB\n"
        "📈 سقف مجاز روزانه: {lm} MB\n"
        "🧮 مجموع: {jobs} دانلود • {total}\n"
        "📂 فایل‌های ذخیره‌شده: {kept} / {kq}\n"
        "🔐 قفل PIN: {pin}\n"
        "📡 کانال/گروه: {ch}",
        "👤 Profile\n\nID: {uid}\nRole: {role}\nStatus: {status}\nJoined: {joined}\n\n"
        "📊 Today: {cnt}/{lc} downloads\n"
        "💾 Used today: {mbu} MB\n"
        "📉 Remaining today: {remain} MB\n"
        "📈 Daily limit: {lm} MB\n"
        "🧮 Total: {jobs} downloads • {total}\n"
        "📂 Saved files: {kept} / {kq}\n"
        "🔐 PIN lock: {pin}\n"
        "📡 Channels/groups: {ch}"),
    "support": (
        "🛎 پشتیبانی\n\n"
        "اگر مشکلی پیش آمد، اسکرین‌شات بگیرید و برای پشتیبانی بفرستید:\n"
        "👉 {link}\n\n"
        "یا مستقیم پیام بدهید (آیدی عددی: {sid}).",
        "🛎 Support\n\n"
        "If something goes wrong, take a screenshot and message support:\n"
        "👉 {link}\n\n"
        "Or message directly (numeric ID: {sid})."),
    "support_none": (
        "🛎 پشتیبانی هنوز تنظیم نشده است. بعداً دوباره امتحان کنید.",
        "🛎 Support is not configured yet. Try again later."),
    # ---- channels --------------------------------------------------
    "ch_head": (
        "📡 کانال‌ها و گروه‌های شما ({n}/{m})\n\n{items}\n\n"
        "⭐ = مقصد پیش‌فرض (در حالت «بپرس» از قبل انتخاب می‌شود، و در حالت‌های «ربات + کانال‌ها» و «فقط کانال‌ها» خودکار استفاده می‌شود)\n"
        "🗑 = حذف از لیست\n\n"
        "مقصد ارسال را در /settings → «مقصد ارسال» تنظیم کنید.",
        "📡 Your channels and groups ({n}/{m})\n\n{items}\n\n"
        "⭐ = default destination (pre-selected in \"Ask\" mode, and used automatically in \"Bot + channels\" and \"Channels only\" modes)\n"
        "🗑 = remove from the list\n\n"
        "Choose where videos go in /settings → \"Destination\"."),
    "ch_empty": ("هنوز کانال یا گروهی اضافه نکرده‌اید.", "You haven't added any channel or group yet."),
    "ch_add": ("➕ افزودن کانال/گروه", "➕ Add channel/group"),
    "ch_ask": (
        "📡 یکی از این‌ها را بفرستید:\n"
        "• @username کانال/گروه\n"
        "• لینک t.me/username\n"
        "• آیدی عددی مثل -1001234567890\n"
        "• یا یک پیام را از آن کانال/گروه برای من فوروارد کنید\n\n"
        "شرایط: ربات باید ادمین آن کانال/گروه باشد (با اجازهٔ ارسال پیام) و شما هم باید ادمین همان‌جا باشید.",
        "📡 Send one of these:\n"
        "• the @username of the channel/group\n"
        "• a t.me/username link\n"
        "• a numeric ID like -1001234567890\n"
        "• or forward any message from that channel/group to me\n\n"
        "Requirements: the bot must be an admin there (allowed to post) and you must be an admin of it too."),
    "ch_added": ("✅ «{c}» اضافه شد.", "✅ \"{c}\" added."),
    "ch_bad": ("❌ کانال/گروه پیدا نشد یا ربات به آن دسترسی ندارد.", "❌ Channel/group not found or the bot has no access."),
    "ch_notadmin_bot": ("❌ ربات در آن‌جا ادمین نیست (یا اجازهٔ ارسال پیام ندارد). ابتدا ربات را ادمین کنید.",
                        "❌ The bot is not an admin there (or can't post). Make the bot an admin first."),
    "ch_notadmin_user": ("❌ شما در آن کانال/گروه ادمین نیستید.", "❌ You are not an admin of that channel/group."),
    "ch_dup": ("این کانال/گروه قبلاً اضافه شده است.", "This channel/group is already in your list."),
    "ch_full": ("حداکثر {n} کانال/گروه می‌توانید داشته باشید.", "You can have at most {n} channels/groups."),
    "ch_removed": ("حذف شد.", "Removed."),
    "ch_send_fail": ("⚠️ ارسال به «{c}» ناموفق بود: {e}", "⚠️ Sending to \"{c}\" failed: {e}"),
    "ch_done": ("✅ ارسال شد به: {c}", "✅ Sent to: {c}"),
    "dest_ask": (
        "📡 این ویدیو به کجا ارسال شود؟\nروی هر گزینه بزنید تا روشن/خاموش شود، بعد «ارسال» را بزنید.\n"
        "اگر «همین ربات» را خاموش کنید، فایل داخل ربات فرستاده نمی‌شود.",
        "📡 Where should this video go?\nTap an option to toggle it, then press \"Send\".\n"
        "If you turn off \"This bot\", the file is not sent inside the bot."),
    "uploading": ("⬆️ در حال آپلود {n} …", "⬆️ Uploading {n} …"),
    "preparing": ("⚙️ در حال آماده‌سازی…", "⚙️ Preparing…"),
    "done": ("✅ انجام شد", "✅ Done"),
    "send_failed": ("⚠️ ارسال انجام نشد", "⚠️ Nothing was sent"),
    "dest_bot": ("🤖 همین ربات", "🤖 This bot"),
    "dest_go": ("🚀 ارسال", "🚀 Send"),
    "dest_none": ("حداقل یک مقصد را انتخاب کنید.", "Select at least one destination."),
    "on": ("روشن", "on"),
    "off": ("خاموش", "off"),
}


def T(lang, key, **kw):
    pair = STR[key]
    s = pair[0] if lang == "fa" else pair[1]
    return s.format(**kw) if kw else s


def pick(pair, lang):
    return pair[0] if lang == "fa" else pair[1]


# ---------------------------------------------------------------------
# Settings definitions
# ---------------------------------------------------------------------

DEFAULTS = {
    "quality": "ask",
    "name": "auto",
    "more": "on",
    "compress": "off",
    "toolarge": "ask",
    "send_as": "video",
    "dest": "ask",
    "keep": "off",
    "autodel": "on",
    "caption": "on",
    "spoiler": "off",
    "protect": "off",
    "lang": DEFAULT_LANG,
}

CHOICES = {
    "quality": ["ask", "best", "1080", "720", "480", "360", "lowest"],
    "name": ["ask", "auto"],
    "more": ["on", "off"],
    "compress": ["off", "auto", "720", "480", "360"],
    "toolarge": ["ask", "compress", "split", "pc"],
    "send_as": ["video", "file", "audio"],
    "dest": ["ask", "bot", "both", "channels"],
    "keep": ["off", "on"],
    "autodel": ["on", "off"],
    "caption": ["on", "off"],
    "spoiler": ["off", "on"],
    "protect": ["off", "on"],
    "lang": ["fa", "en"],
}

TITLES = {
    "quality": ("🎯 کیفیت", "🎯 Quality"),
    "name": ("📝 نام فایل", "📝 Filename"),
    "more": ("📋 ویدیوهای کانال", "📋 Channel videos"),
    "compress": ("🗜 فشرده‌سازی", "🗜 Compression"),
    "toolarge": ("📦 اگر >50MB", "📦 If >50MB"),
    "send_as": ("📤 ارسال به صورت", "📤 Send as"),
    "dest": ("📡 مقصد ارسال", "📡 Destination"),
    "keep": ("💾 نسخه روی PC", "💾 Keep copy on PC"),
    "autodel": ("🗑 حذف بعد از ارسال", "🗑 Delete after send"),
    "caption": ("💬 کپشن", "💬 Caption"),
    "spoiler": ("🙈 اسپویلر", "🙈 Spoiler"),
    "protect": ("🛡 محافظت", "🛡 Protect"),
    "lang": ("🌐 زبان", "🌐 Language"),
}

_ON = ("روشن", "On")
_OFF = ("خاموش", "Off")
VALUES = {
    "quality": {
        "ask": ("بپرس", "Ask me"), "best": ("بهترین", "Best"), "1080": ("1080p", "1080p"),
        "720": ("720p", "720p"), "480": ("480p", "480p"), "360": ("360p", "360p"),
        "lowest": ("کمترین", "Lowest"),
    },
    "name": {"ask": ("بپرس", "Ask me"), "auto": ("خودکار (عنوان)", "Auto (title)")},
    "more": {"on": _ON, "off": _OFF},
    "compress": {
        "off": _OFF, "auto": ("خودکار (تا ۵۰MB)", "Auto (fit 50MB)"),
        "720": ("همیشه 720p", "Always 720p"), "480": ("همیشه 480p", "Always 480p"),
        "360": ("همیشه 360p", "Always 360p"),
    },
    "toolarge": {
        "ask": ("بپرس", "Ask me"), "compress": ("فشرده کن", "Compress"),
        "split": ("تقسیم کن", "Split"), "pc": ("فقط روی PC", "PC only"),
    },
    "send_as": {"video": ("ویدیو", "Video"), "file": ("فایل", "File"), "audio": ("فقط صدا", "Audio only")},
    "dest": {
        "ask": ("هر بار بپرس", "Ask each time"),
        "bot": ("فقط ربات", "Bot only"),
        "both": ("ربات + کانال‌های ⭐", "Bot + ⭐ channels"),
        "channels": ("فقط کانال‌های ⭐ (نه ربات)", "⭐ channels only (not bot)"),
    },
    "keep": {"off": _OFF, "on": _ON},
    "autodel": {"on": _ON, "off": _OFF},
    "caption": {"on": _ON, "off": _OFF},
    "spoiler": {"off": _OFF, "on": _ON},
    "protect": {"off": _OFF, "on": _ON},
    "lang": {"fa": ("فارسی", "فارسی"), "en": ("English", "English")},
}

# ---------------------------------------------------------------------
# Database (MongoDB)
# ---------------------------------------------------------------------

MC = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
MDB = MC[MONGO_DB]
USERS = MDB["users"]        # _id = telegram uid
USAGE = MDB["usage"]        # _id = "uid:YYYY-MM-DD"
HIST = MDB["history"]
INVITES = MDB["invites"]    # _id = code
KV = MDB["kv"]              # _id = key
CHANNELS = MDB["channels"]  # one doc per (user, channel/group)
FILES = MDB["files"]        # metadata of files kept on disk (/files)

USER_DEFAULTS = {
    "username": "", "name": "", "role": "user", "status": "pending",
    "terms": 0, "joined": 0, "last_seen": 0, "settings": {},
    "lim_count": None, "lim_mb": None, "jobs": 0, "bytes": 0,
    "pin_salt": None, "pin_hash": None, "unlocked_until": 0,
    "fails": 0, "locked_until": 0,
    "adult": 0, "adult_fails": 0, "adult_locked": 0,
}


def init_db():
    MC.admin.command("ping")
    USAGE.create_index([("uid", 1), ("day", 1)])
    HIST.create_index([("uid", 1), ("_id", -1)])
    CHANNELS.create_index([("uid", 1), ("chat_id", 1)], unique=True)
    FILES.create_index([("uid", 1), ("ts", -1)])
    FILES.create_index("path")
    USERS.create_index("status")


def _norm(d):
    if d is None:
        return None
    out = dict(USER_DEFAULTS)
    out.update(d)
    out["uid"] = d["_id"]
    if not isinstance(out.get("settings"), dict):
        out["settings"] = {}
    return out


def kv_get(k, default=""):
    r = KV.find_one({"_id": k})
    return r["v"] if r else default


def kv_set(k, v):
    KV.update_one({"_id": k}, {"$set": {"v": v}}, upsert=True)


def get_user(uid):
    return _norm(USERS.find_one({"_id": uid}))


def upd(uid, **fields):
    USERS.update_one({"_id": uid}, {"$set": fields})


def ensure_user(tu):
    now = int(time.time())
    row = get_user(tu.id)
    uname = tu.username or ""
    name = tu.full_name or ""
    if row is None:
        if tu.id in ADMINS:
            role, status = "admin", "active"
        elif tu.id in LEGACY or REGISTRATION == "open":
            role, status = "user", "active"
        elif REGISTRATION == "invite":
            role, status = "user", "new"
        else:
            role, status = "user", "pending"
        doc = dict(USER_DEFAULTS)
        doc.update({
            "_id": tu.id, "username": uname, "name": name, "role": role,
            "status": status, "joined": now, "last_seen": now, "settings": {},
        })
        try:
            USERS.insert_one(doc)
        except DuplicateKeyError:
            pass
    else:
        upd(tu.id, username=uname, name=name, last_seen=now)
        if tu.id in ADMINS and (row["role"] != "admin" or row["status"] != "active"):
            upd(tu.id, role="admin", status="active")
    return get_user(tu.id)


def ulang(u):
    l = (u.get("settings") or {}).get("lang")
    return l if l in ("fa", "en") else DEFAULT_LANG


def get_settings(uid):
    st = dict(DEFAULTS)
    row = get_user(uid)
    if row:
        st.update(row["settings"])
    for k in DEFAULTS:
        if st.get(k) not in CHOICES[k]:
            st[k] = DEFAULTS[k]
    return st


def save_setting(uid, key, value):
    USERS.update_one({"_id": uid}, {"$set": {f"settings.{key}": value}})


def today():
    return time.strftime("%Y-%m-%d")


def usage_today(uid):
    r = USAGE.find_one({"_id": f"{uid}:{today()}"})
    return (r.get("cnt", 0), r.get("bytes", 0)) if r else (0, 0)


def add_usage(uid, cnt=0, nbytes=0):
    USAGE.update_one(
        {"_id": f"{uid}:{today()}"},
        {"$setOnInsert": {"uid": uid, "day": today()},
         "$inc": {"cnt": cnt, "bytes": nbytes}},
        upsert=True,
    )
    inc = {}
    if cnt:
        inc["jobs"] = cnt
    if nbytes:
        inc["bytes"] = nbytes
    if inc:
        USERS.update_one({"_id": uid}, {"$inc": inc})


def limits(u):
    """(daily_count, daily_mb) – 0 means unlimited."""
    if u["role"] == "admin":
        return 0, 0
    mult = 3 if u["role"] == "vip" else 1
    c = u["lim_count"] if u["lim_count"] is not None else DAILY_COUNT * mult
    m = u["lim_mb"] if u["lim_mb"] is not None else DAILY_MB * mult
    return c, m


def check_quota(u):
    lang = ulang(u)
    c, m = limits(u)
    cnt, by = usage_today(u["uid"])
    if c and cnt >= c:
        return T(lang, "q_count", n=c)
    if m and by >= m * 1048576:
        return T(lang, "q_mb", n=m)
    return None


def panel_spec(url):
    """Settings of a job that was started from the link panel (or None)."""
    key = urlparse(url).fragment
    return linkpanel.JOBS.get(key[4:]) if key.startswith("job=") else None


def redo_url(row):
    """The URL to submit so a history row runs again with the same settings."""
    if not row.get("spec"):
        return row["url"].split("#job=")[0]
    return linkpanel.new_job(copy.deepcopy(row["spec"]))


def again_markup(lang, hid, url):
    if hid is None:
        return None
    btns = [InlineKeyboardButton(T(lang, "b_again"), callback_data=f"h:r:{hid}")]
    if urlparse(url).hostname and ytpro.is_yt(url):
        btns.append(InlineKeyboardButton(T(lang, "b_change"), callback_data=f"h:p:{hid}"))
    return InlineKeyboardMarkup([btns])


def add_history(uid, url, name, size, ok):
    doc = {"uid": uid, "ts": int(time.time()), "url": url,
           "name": name, "size": size, "ok": 1 if ok else 0}
    spec = panel_spec(url)
    if spec:
        # settings are stored, so "download again" survives a restart
        doc["url"], doc["spec"] = spec["url"], spec
    hid = HIST.insert_one(doc).inserted_id
    old = list(HIST.find({"uid": uid}, {"_id": 1}).sort("_id", -1).skip(100))
    if old:
        HIST.delete_many({"_id": {"$in": [o["_id"] for o in old]}})
    return hid


# ---- channels -------------------------------------------------------

def user_channels(uid):
    return list(CHANNELS.find({"uid": uid}).sort("added", 1))


def chat_target(chat_id):
    s = str(chat_id)
    return int(s) if s.lstrip("-").isdigit() else s


def parse_chat_ref(text):
    """Turn what the user typed into something get_chat() accepts (or None)."""
    t = (text or "").strip()
    if not t:
        return None
    if t.lstrip("-").isdigit():
        return int(t)
    m = re.search(r"t(?:elegram)?\.me/c/(\d+)", t)
    if m:
        return int("-100" + m.group(1))
    m = re.search(r"t(?:elegram)?\.me/([A-Za-z][A-Za-z0-9_]{3,})", t)
    if m and m.group(1).lower() not in ("joinchat", "addlist"):
        return "@" + m.group(1)
    if t.startswith("@") and re.fullmatch(r"@[A-Za-z][A-Za-z0-9_]{3,}", t):
        return t
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,}", t):
        return "@" + t
    return None


def fwd_chat_id(msg):
    fc = getattr(msg, "forward_from_chat", None)
    if fc:
        return fc.id
    fo = getattr(msg, "forward_origin", None)
    c = getattr(fo, "chat", None) or getattr(fo, "sender_chat", None)
    return c.id if c else None


async def add_channel(bot, u, ref):
    """Validate and store a channel/group. Returns (message_key, title)."""
    uid = u["uid"]
    if ref is None:
        return "ch_bad", ""
    if CHANNELS.count_documents({"uid": uid}) >= MAX_CHANNELS:
        return "ch_full", ""
    try:
        chat = await bot.get_chat(ref)
    except Exception:
        return "ch_bad", ""
    try:
        me = await bot.get_chat_member(chat.id, bot.id)
        if me.status not in ("administrator", "creator"):
            return "ch_notadmin_bot", ""
        if getattr(me, "can_post_messages", True) is False:
            return "ch_notadmin_bot", ""
    except Exception:
        return "ch_notadmin_bot", ""
    if u["role"] != "admin":
        # a user may only add chats where HE is admin (nobody can spam other people's channels)
        try:
            um = await bot.get_chat_member(chat.id, uid)
            if um.status not in ("administrator", "creator"):
                return "ch_notadmin_user", ""
        except Exception:
            return "ch_notadmin_user", ""
    title = chat.title or (("@" + chat.username) if chat.username else str(chat.id))
    try:
        CHANNELS.insert_one({
            "uid": uid, "chat_id": str(chat.id), "title": title[:60],
            "default": False, "added": time.time(),
        })
    except DuplicateKeyError:
        return "ch_dup", title
    return "ch_added", title


# ---- saved files (metadata only; the video stays on disk) -----------

def user_dir(uid):
    d = DOWNLOADS_DIR / str(uid)
    d.mkdir(parents=True, exist_ok=True)
    return d


def register_file(uid, path):
    p = Path(path)
    try:
        FILES.insert_one({"uid": uid, "name": p.name, "path": str(p),
                          "size": p.stat().st_size, "ts": int(time.time())})
    except Exception:
        pass


def remove_file_record(path):
    FILES.delete_many({"path": str(path)})


def list_user_files(uid):
    out = []
    for d in FILES.find({"uid": uid}).sort("ts", -1):
        if Path(d["path"]).exists():
            out.append(d)
        else:
            FILES.delete_one({"_id": d["_id"]})   # stale record
    return out


def sync_files():
    """Register files that already exist in downloads/ but are not in MongoDB yet."""
    known = {d["path"] for d in FILES.find({}, {"path": 1})}
    owner = next(iter(sorted(ADMINS)), None)
    for p in DOWNLOADS_DIR.rglob("*"):
        if not p.is_file() or str(p) in known:
            continue
        if p.parent != DOWNLOADS_DIR and p.parent.name.isdigit():
            uid = int(p.parent.name)
        else:
            uid = owner
        if uid is None:
            continue
        st = p.stat()
        FILES.insert_one({"uid": uid, "name": p.name, "path": str(p),
                          "size": st.st_size, "ts": int(st.st_mtime)})


def migrate_sqlite():
    """One-time import of the old SQLite bot.db (set MIGRATE_SQLITE=1)."""
    old = BASE_DIR / "bot.db"
    if os.environ.get("MIGRATE_SQLITE") != "1" or not old.exists():
        return
    con = sqlite3.connect(str(old))
    con.row_factory = sqlite3.Row
    n = 0
    for r in con.execute("SELECT * FROM users"):
        d = dict(r)
        uid = d.pop("uid")
        if USERS.find_one({"_id": uid}):
            continue
        try:
            d["settings"] = json.loads(d.get("settings") or "{}")
        except Exception:
            d["settings"] = {}
        fwd = d["settings"].pop("forward", None)
        ch = (d.pop("channel", "") or "").strip()
        d["_id"] = uid
        USERS.insert_one(d)
        if ch:
            try:
                CHANNELS.insert_one({"uid": uid, "chat_id": ch, "title": ch,
                                     "default": True, "added": time.time()})
                if fwd == "on":
                    save_setting(uid, "dest", "both")
            except Exception:
                pass
        n += 1
    for r in con.execute("SELECT * FROM usage"):
        USAGE.update_one({"_id": f"{r['uid']}:{r['day']}"},
                         {"$set": {"uid": r["uid"], "day": r["day"],
                                   "cnt": r["cnt"], "bytes": r["bytes"]}}, upsert=True)
    for r in con.execute("SELECT * FROM invites"):
        INVITES.update_one({"_id": r["code"]},
                           {"$setOnInsert": {"uses": r["uses"], "created_by": r["created_by"]}},
                           upsert=True)
    for r in con.execute("SELECT * FROM history ORDER BY id"):
        HIST.insert_one({"uid": r["uid"], "ts": r["ts"], "url": r["url"],
                         "name": r["name"], "size": r["size"], "ok": r["ok"]})
    con.close()
    old.rename(BASE_DIR / "bot.db.migrated")
    print(f"SQLite -> MongoDB migration done ({n} users).")


# ---------------------------------------------------------------------
# PIN helpers
# ---------------------------------------------------------------------

def hash_pin(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 200_000)


def verify_pin(u, pin):
    if not u["pin_hash"] or not u["pin_salt"]:
        return False
    return hmac.compare_digest(hash_pin(pin, bytes(u["pin_salt"])), bytes(u["pin_hash"]))


# ---------------------------------------------------------------------
# State
# ---------------------------------------------------------------------

sessions = {}   # chat_id -> Session
queues = {}     # chat_id -> [(uid, url)]
listings = {}   # chat_id -> [file docs]  (for /files)
background = set()
RATE = {}       # uid -> [timestamps]
JOB_SEM = None
FFMPEG = None
SITE_MODE = {}   # chat_id -> "yt" | "ig" | "ph" | "bg"
SITE_HOSTS = {
    "yt": ("youtube.com", "youtu.be"),
    "ig": ("instagram.com", "instagr.am"),
    "ph": ("pornhub",),
    "bg": ("beeg",),
}


class Session:
    def __init__(self, job_dir, u, url):
        self.proc = None
        self.dir = job_dir
        self.uid = u["uid"]
        self.role = u["role"]
        self.lang = ulang(u)
        self.url = url
        self.cancelled = False
        self.ff = None
        self.fut = None
        # ---- what the user sees (one message, edited in place) ----
        self.log_msg = None
        self.last_log_edit = 0.0
        self.last_key = None
        self.quality_txt = None
        self.name_seen = False
        self.name_default = ""     # default filename offered by the downloader (video title)
        self.video_title = ""      # "Title [duration]" line
        self.bar = None
        self.bar_size = ""
        self.range_len = 0         # seconds, for time-range downloads
        # ---- question currently waiting for an answer ----
        self.ask = None
        self.ask_text = ""
        self.ask_handled = False
        self.markup = None
        self.options = []
        self.sizes = {}            # height -> "15.2 MB"
        self.seen_h = set()
        # ---- playlist picker ----
        self.items = []            # [(idx, title, duration)]
        self.sel = set()
        self.sel_page = 0
        self.list_title = ""
        # ---- destinations for the finished file ----
        self.stage = ""            # current step text shown in the ONE status message
        self.delivered = False
        self.dest = None           # {"bot": bool, "chs": [channel docs]}
        self.dest_sel = None       # live selection while the user chooses
        self.dest_chs = []
        # ---- chapters / audio tracks / notes ----
        self.chapters = []         # [(i, title, start, end)]  "C i) title [a-b]"
        self.audio_tracks = []     # [(i, label)]              "A i) lang • codec • kbps"
        self.notes = []            # "Note:" / "Est:" lines relayed to the user

    def alive(self):
        return self.proc is not None and self.proc.returncode is None


def spawn(coro):
    task = asyncio.create_task(coro)
    background.add(task)
    task.add_done_callback(background.discard)


def setup_ffmpeg():
    """Find ffmpeg (system or imageio-ffmpeg) and make it visible on PATH."""
    global FFMPEG
    found = shutil.which("ffmpeg")
    if found:
        FFMPEG = found
        return
    try:
        import imageio_ffmpeg

        src = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        FFMPEG = None
        return

    FFBIN_DIR.mkdir(exist_ok=True)
    target = FFBIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not target.exists():
        shutil.copy(src, target)
        if os.name != "nt":
            os.chmod(target, 0o755)
    FFMPEG = str(target)
    os.environ["PATH"] = str(FFBIN_DIR) + os.pathsep + os.environ.get("PATH", "")


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------

def kb(rows_, cancel=True):
    rows_ = list(rows_)
    if cancel:
        rows_.append([InlineKeyboardButton("❌ لغو | Cancel", callback_data="cancel")])
    return InlineKeyboardMarkup(rows_)


CANCEL_KB = kb([])


def mb(n):
    return f"{n / 1048576:.1f} MB"


def fmt_dur(sec):
    sec = int(sec)
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_time(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "-"


def unique_path(folder, name):
    p = folder / name
    i = 1
    while p.exists():
        p = folder / f"{Path(name).stem}_{i}{Path(name).suffix}"
        i += 1
    return p


def dir_size(d):
    total = 0
    try:
        for f in Path(d).rglob("*"):
            if f.is_file():
                total += f.stat().st_size
    except Exception:
        pass
    return total


def save_to_pc(f, uid, role):
    d = user_dir(uid)
    if role != "admin" and KEEP_QUOTA_MB:
        if dir_size(d) + f.stat().st_size > KEEP_QUOTA_MB * 1048576:
            raise ValueError("quota")
    dest = unique_path(d, f.name)
    shutil.move(str(f), str(dest))
    register_file(uid, dest)
    return dest


def kill_tree(proc):
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
            )
        elif os.getpgid(proc.pid) == proc.pid:
            os.killpg(proc.pid, signal.SIGKILL)     # downloader + its ffmpeg children
        else:
            proc.kill()
    except Exception:
        pass


def extract_urls(text):
    """Every link in the message, even when it comes with other text."""
    return ytpro.find_urls(text)


def pick_quality(options, pref):
    if not options or pref == "ask":
        return None
    if pref == "best":
        return max(options, key=lambda o: o[1])
    if pref == "lowest":
        return min(options, key=lambda o: o[1])
    target = int(pref)
    below = [o for o in options if o[1] <= target]
    if below:
        return max(below, key=lambda o: o[1])
    return min(options, key=lambda o: o[1])


async def feed(s, text):
    try:
        s.proc.stdin.write((text + "\n").encode("utf-8"))
        await s.proc.stdin.drain()
        return True
    except Exception:
        return False


async def is_private_host(host):
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.run_in_executor(None, socket.getaddrinfo, host, None)
    except Exception:
        return False
    for i in infos:
        try:
            ip = ipaddress.ip_address(i[4][0].split("%")[0])
        except ValueError:
            continue
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return True
    return False


def has_adult(u):
    """Special area (adult sites): admin, VIP, or a user who was granted access / unlocked it."""
    return u["role"] in ("admin", "vip") or bool(u.get("adult"))


def is_supported(host):
    return any(host == d or host.endswith("." + d) for d in SUPPORTED_DOMAINS)


async def check_url(u, url):
    """Returns an error key (see STR) or None."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return "badurl"
    host = p.hostname.lower()
    if not is_supported(host):
        return "unsupported"
    if u["role"] == "admin":
        return None
    if any(d in host for d in BLOCKED_DOMAINS):
        return "blocked"
    if any(d in host for d in ADMIN_ONLY_DOMAINS):
        return "restricted"
    if any(d in host for d in ADULT_DOMAINS) and not has_adult(u):
        return "adult_locked"
    if BLOCK_PRIVATE and await is_private_host(host):
        return "private"
    return None


async def notify_admins(bot, text, markup=None):
    for aid in list(ADMINS):
        try:
            await bot.send_message(aid, text, reply_markup=markup)
        except Exception:
            pass


# ---------------------------------------------------------------------
# Access gate (accounts, terms, lock, rate limit)
# ---------------------------------------------------------------------

def rate_ok(uid):
    now = time.time()
    lst = [t for t in RATE.get(uid, []) if now - t < 10]
    lst.append(now)
    RATE[uid] = lst
    return len(lst) <= 10


async def handle_locked(update, context, u):
    bot = context.bot
    cid = update.effective_chat.id
    lang = ulang(u)
    now = int(time.time())

    if u["locked_until"] > now:
        await bot.send_message(cid, T(lang, "pinlock", m=(u["locked_until"] - now) // 60 + 1))
        return None

    msg = update.message
    if (msg and msg.text and not msg.text.startswith("/")
            and context.user_data.get("await_pin")):
        try:
            await msg.delete()
        except Exception:
            pass
        if verify_pin(u, msg.text.strip()):
            upd(u["uid"], unlocked_until=now + SESSION_HOURS * 3600, fails=0)
            context.user_data.pop("await_pin", None)
            await bot.send_message(cid, T(lang, "unlocked"))
        else:
            fails = u["fails"] + 1
            if fails >= 5:
                upd(u["uid"], fails=0, locked_until=now + 300)
                await bot.send_message(cid, T(lang, "pinlock", m=5))
            else:
                upd(u["uid"], fails=fails)
                await bot.send_message(cid, T(lang, "badpin", n=5 - fails))
        return None

    context.user_data["await_pin"] = True
    await bot.send_message(cid, T(lang, "locked"))
    return None


async def gate(update, context):
    """Return the user row if the request may proceed, else None (already answered)."""
    tu = update.effective_user
    chat = update.effective_chat
    if not tu or tu.is_bot or not chat or chat.type != "private":
        return None
    bot = context.bot
    cid = chat.id
    u = ensure_user(tu)
    lang = ulang(u)

    if u["status"] == "banned":
        if update.message:
            await bot.send_message(cid, T(lang, "banned"))
        return None

    if not u["terms"]:
        await bot.send_message(
            cid, T(lang, "terms"),
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton(T(lang, "accept"), callback_data="terms:ok")]]
            ),
        )
        return None

    if u["status"] == "new":
        await bot.send_message(cid, T(lang, "need_invite"))
        return None
    if u["status"] == "pending":
        await bot.send_message(cid, T(lang, "pending"))
        return None

    if kv_get("maint") == "1" and u["role"] != "admin":
        await bot.send_message(cid, T(lang, "maint"))
        return None

    now = int(time.time())
    if u["pin_hash"]:
        if u["unlocked_until"] < now:
            return await handle_locked(update, context, u)
        upd(u["uid"], unlocked_until=now + SESSION_HOURS * 3600)

    if not rate_ok(tu.id):
        if update.message:
            await bot.send_message(cid, T(lang, "rate"))
        return None
    return u


# ---------------------------------------------------------------------
# ffmpeg tools
# ---------------------------------------------------------------------

async def probe(f):
    info = {"duration": None, "width": None, "height": None}
    if not FFMPEG:
        return info
    try:
        p = await asyncio.create_subprocess_exec(
            FFMPEG, "-hide_banner", "-i", str(f),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, err = await p.communicate()
        txt = err.decode("utf-8", "replace")
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
        if m:
            info["duration"] = (
                int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            )
        m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", txt)
        if m:
            info["width"], info["height"] = int(m.group(1)), int(m.group(2))
    except Exception:
        pass
    return info


async def make_thumb(f):
    out = JOBS_DIR / (uuid.uuid4().hex[:8] + ".jpg")
    try:
        p = await asyncio.create_subprocess_exec(
            FFMPEG, "-y", "-nostdin", "-ss", "1", "-i", str(f),
            "-frames:v", "1", "-vf", "scale=320:-2", str(out),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(p.wait(), timeout=30)
        if out.exists():
            return out.read_bytes()
    except Exception:
        pass
    finally:
        try:
            out.unlink()
        except Exception:
            pass
    return None


async def compress(bot, chat_id, s, f, fit=False, height=None):
    lang = s.lang
    if not FFMPEG:
        await bot.send_message(chat_id, T(lang, "ffmpeg_missing"))
        return None

    info = await probe(f)
    dur = info["duration"]
    out = s.dir / (f.stem + ".c.mp4")
    target_h = height
    cmd = [FFMPEG, "-y", "-nostdin", "-i", str(f)]

    if fit:
        if not dur:
            await bot.send_message(chat_id, T(lang, "no_duration"))
            return None
        v_bps = int(TARGET_SIZE * 8 / dur) - 96_000
        if v_bps < 120_000:
            await bot.send_message(chat_id, T(lang, "too_long"))
            return None
        target_h = (
            720 if v_bps > 1_500_000
            else 480 if v_bps > 700_000
            else 360 if v_bps > 300_000
            else 240
        )
        cmd += [
            "-c:v", "libx264", "-preset", "veryfast",
            "-b:v", str(v_bps), "-maxrate", str(int(v_bps * 1.2)),
            "-bufsize", str(v_bps * 2),
        ]
    else:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28"]

    if target_h and (not info["height"] or info["height"] > target_h):
        cmd += ["-vf", f"scale=-2:{target_h}"]

    cmd += [
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart", "-progress", "pipe:1", "-nostats",
        str(out),
    ]

    status = await stage_status(bot, chat_id, s, T(lang, "compressing", p=0))
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    s.ff = proc
    tail = []
    last_edit = 0.0

    try:
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            t = line.decode("utf-8", "replace").strip()
            if t.startswith(("out_time_us=", "out_time_ms=")):
                try:
                    sec = int(t.split("=", 1)[1]) / 1_000_000
                except ValueError:
                    continue
                if dur and time.time() - last_edit >= 4:
                    last_edit = time.time()
                    pct = min(99, int(sec / dur * 100))
                    try:
                        await status.edit_text(T(lang, "compressing", p=pct), reply_markup=CANCEL_KB)
                    except Exception:
                        pass
            else:
                tail.append(t)
                tail = tail[-6:]
        await proc.wait()
    finally:
        s.ff = None
        try:
            await status.delete()
        except Exception:
            pass

    if s.cancelled:
        return None
    if proc.returncode != 0 or not out.exists():
        await bot.send_message(chat_id, T(lang, "compress_fail", e="\n".join(tail[-4:])))
        return None
    return out


async def split_file(bot, chat_id, s, f):
    lang = s.lang
    if not FFMPEG:
        await bot.send_message(chat_id, T(lang, "ffmpeg_missing"))
        return []
    info = await probe(f)
    dur = info["duration"]
    if not dur:
        await bot.send_message(chat_id, T(lang, "no_duration"))
        return []

    size = f.stat().st_size
    seg = max(10, int(dur * (TARGET_SIZE / size) * 0.9))
    suffix = f.suffix or ".mp4"
    pattern = s.dir / (f.stem + "_part%03d" + suffix)

    status = await stage_status(bot, chat_id, s, T(lang, "splitting"))
    proc = await asyncio.create_subprocess_exec(
        FFMPEG, "-y", "-nostdin", "-i", str(f),
        "-map", "0:v?", "-map", "0:a?", "-c", "copy",
        "-f", "segment", "-segment_time", str(seg),
        "-reset_timestamps", "1", str(pattern),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    s.ff = proc
    try:
        _, err = await proc.communicate()
    finally:
        s.ff = None
        try:
            await status.delete()
        except Exception:
            pass

    if s.cancelled:
        return []
    parts = sorted(s.dir.glob(f.stem + "_part*" + suffix))
    if proc.returncode != 0 or not parts:
        tail = err.decode("utf-8", "replace").strip().splitlines()[-3:]
        await bot.send_message(chat_id, T(lang, "split_fail", e="\n".join(tail)))
        return []
    return parts


async def extract_audio(bot, chat_id, s, f):
    lang = s.lang
    if not FFMPEG:
        await bot.send_message(chat_id, T(lang, "ffmpeg_missing"))
        return None
    out = s.dir / (f.stem + ".m4a")
    status = await stage_status(bot, chat_id, s, T(lang, "extracting"))
    proc = await asyncio.create_subprocess_exec(
        FFMPEG, "-y", "-nostdin", "-i", str(f), "-vn",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    s.ff = proc
    try:
        _, err = await proc.communicate()
    finally:
        s.ff = None
        try:
            await status.delete()
        except Exception:
            pass
    if s.cancelled:
        return None
    if proc.returncode != 0 or not out.exists():
        tail = err.decode("utf-8", "replace").strip().splitlines()[-3:]
        await bot.send_message(chat_id, T(lang, "audio_fail", e="\n".join(tail)))
        return None
    return out


# ---------------------------------------------------------------------
# Destination chooser  (this bot / one or more channels & groups)
# ---------------------------------------------------------------------

def dest_markup(s):
    lang = s.lang
    sel = s.dest_sel
    rows_ = [[InlineKeyboardButton(
        ("✅ " if sel["bot"] else "⬜ ") + T(lang, "dest_bot"), callback_data="dst:b")]]
    for c in s.dest_chs:
        cid = str(c["_id"])
        rows_.append([InlineKeyboardButton(
            ("✅ " if cid in sel["ch"] else "⬜ ") + "📡 " + c["title"][:40],
            callback_data=f"dst:c:{cid}")])
    rows_.append([InlineKeyboardButton(T(lang, "dest_go"), callback_data="dst:go")])
    return kb(rows_)


async def ask_dest(bot, chat_id, s, chs):
    s.dest_chs = chs
    s.dest_sel = {"bot": True, "ch": {str(c["_id"]) for c in chs if c.get("default")}}
    fut = asyncio.get_running_loop().create_future()
    s.fut = fut
    await set_stage(bot, chat_id, s, T(s.lang, "dest_ask"), dest_markup(s))
    try:
        res = await asyncio.wait_for(fut, 600)
    except asyncio.TimeoutError:
        res = "go"
    finally:
        s.fut = None
        s.markup = None
    sel = s.dest_sel
    s.dest_sel = None
    if res == "cancel" or s.cancelled:
        return None
    use_bot = sel["bot"] or not sel["ch"]
    return {"bot": use_bot, "chs": [c for c in chs if str(c["_id"]) in sel["ch"]]}


async def resolve_dest(bot, chat_id, s, st):
    """Decide (once per job) where the finished file(s) go."""
    if s.dest is not None:
        return s.dest
    chs = user_channels(s.uid)
    mode = st["dest"]
    defaults = [c for c in chs if c.get("default")]
    if not chs or mode == "bot":
        s.dest = {"bot": True, "chs": []}
    elif mode == "both":
        s.dest = {"bot": True, "chs": defaults}
    elif mode == "channels":
        s.dest = {"bot": not defaults, "chs": defaults}
    else:
        s.dest = await ask_dest(bot, chat_id, s, chs)
    return s.dest


# ---------------------------------------------------------------------
# Sending files
# ---------------------------------------------------------------------

async def send_one(bot, chat_id, s, f, st, label="", kind=None):
    """Upload once, then re-use the Telegram file_id for every other destination."""
    lang = s.lang
    size = f.stat().st_size
    if size > MAX_UPLOAD:
        await bot.send_message(chat_id, T(lang, "too_big_upload", n=f.name, s=mb(size)))
        return False

    kind = kind or st["send_as"]
    if kind == "video" and f.suffix.lower() != ".mp4":
        kind = "file"
    if kind == "audio" and f.suffix.lower() not in (".m4a", ".mp3"):
        kind = "file"

    dest = s.dest or {"bot": True, "chs": []}
    targets = []
    if dest["bot"]:
        targets.append(("bot", chat_id))
    for c in dest["chs"]:
        targets.append((c["title"], chat_target(c["chat_id"])))
    if not targets:
        targets.append(("bot", chat_id))

    info = await probe(f)
    cap = None
    if st["caption"] == "on":
        cap = f"🎬 {f.name}\n💾 {mb(size)}"
        if info.get("duration"):
            cap += f" • ⏱ {fmt_dur(info['duration'])}"
        if info.get("height"):
            cap += f" • {info['height']}p"
        if label:
            cap += "\n" + T(lang, "part", l=label)

    common = dict(
        read_timeout=900, write_timeout=900, connect_timeout=60,
        protect_content=(st["protect"] == "on"),
    )
    dur = int(info["duration"]) if info.get("duration") else None
    await set_stage(bot, chat_id, s, T(lang, "uploading", n=f.name) + (f" ({label})" if label else ""))
    thumb = await make_thumb(f) if (kind == "video" and FFMPEG) else None

    async def _send(target, media, first):
        kw = dict(caption=cap, **common)
        if first:
            kw["filename"] = f.name
        if kind == "video":
            kw.update(duration=dur, width=info.get("width"), height=info.get("height"),
                      supports_streaming=True, has_spoiler=(st["spoiler"] == "on"))
            if first:
                kw["thumbnail"] = thumb
            m = await bot.send_video(target, media, **kw)
            return m.video.file_id
        if kind == "audio":
            kw.update(title=f.stem, duration=dur)
            m = await bot.send_audio(target, media, **kw)
            return m.audio.file_id
        m = await bot.send_document(target, media, **kw)
        return m.document.file_id

    file_id = None
    ok_names = []
    for name, target in targets:
        try:
            if file_id is None:
                with open(f, "rb") as fh:
                    file_id = await _send(target, fh, True)
                add_usage(s.uid, nbytes=size)      # counted once: only one real upload
            else:
                await _send(target, file_id, False)
            ok_names.append(name)
        except Exception as e:
            if name == "bot":
                await bot.send_message(chat_id, T(lang, "upload_fail", n=f.name, e=str(e)[:200]))
            else:
                await bot.send_message(chat_id, T(lang, "ch_send_fail", c=name, e=str(e)[:200]))

    if ok_names:
        s.delivered = True
    return bool(ok_names)


async def ask_choice(bot, chat_id, s, text, options):
    """options: list of (label, value). Returns the chosen value."""
    fut = asyncio.get_running_loop().create_future()
    s.fut = fut
    markup = kb([[InlineKeyboardButton(l, callback_data="pick:" + v)] for l, v in options])
    await set_stage(bot, chat_id, s, text, markup)
    try:
        return await asyncio.wait_for(fut, 600)
    except asyncio.TimeoutError:
        return "pc"
    finally:
        s.fut = None
        s.markup = None


async def process_file(bot, chat_id, s, f, st, from_pc=False, action=None):
    """Compress / split / send one file according to settings (or action).
    Returns True if something was delivered."""
    lang = s.lang
    size = f.stat().st_size
    delivered = False

    # ---- where should it go? (bot / channels) -----------------------
    dest = await resolve_dest(bot, chat_id, s, st)
    if dest is None or s.cancelled:
        return False

    ext = f.suffix.lower()
    if ext in (".srt", ".m4a") and size <= MAX_UPLOAD:
        return await send_one(bot, chat_id, s, f, st, kind="audio" if ext == ".m4a" else "file")

    # ---- audio only -------------------------------------------------
    if action == "audio" or (action is None and st["send_as"] == "audio"):
        a = await extract_audio(bot, chat_id, s, f)
        if s.cancelled:
            return False
        if a:
            delivered = await send_one(bot, chat_id, s, a, st, kind="audio")
        if not from_pc and st["keep"] == "on" and not s.cancelled:
            await keep_copy(bot, chat_id, s, f)
        return delivered

    # ---- optional compression --------------------------------------
    cmode = st["compress"]
    work = f
    if action == "compress":
        c = await compress(bot, chat_id, s, f, fit=size > MAX_UPLOAD)
        if c:
            work = c
    elif action == "split":
        pass
    elif cmode == "auto":
        if size > MAX_UPLOAD:
            c = await compress(bot, chat_id, s, f, fit=True)
            if c:
                work = c
    elif cmode in ("720", "480", "360"):
        c = await compress(bot, chat_id, s, f, height=int(cmode))
        if c:
            work = c
    if s.cancelled:
        return False

    # ---- deliver ------------------------------------------------------
    too_big_final = False
    if work.stat().st_size <= MAX_UPLOAD:
        delivered = await send_one(bot, chat_id, s, work, st)
    else:
        mode = "split" if action == "split" else st["toolarge"]
        if mode == "ask":
            mode = await ask_choice(
                bot, chat_id, s,
                T(lang, "ask_big", s=mb(work.stat().st_size)),
                [(T(lang, "btn_compress"), "compress"),
                 (T(lang, "btn_split"), "split"),
                 (T(lang, "btn_keep"), "pc")],
            )
            if s.cancelled or mode == "cancel":
                return False

        if mode == "compress":
            c = await compress(bot, chat_id, s, work, fit=True)
            if s.cancelled:
                return False
            if c:
                work = c
            if work.stat().st_size <= MAX_UPLOAD:
                delivered = await send_one(bot, chat_id, s, work, st)
                mode = None
            else:
                mode = "split"

        if mode == "split":
            parts = await split_file(bot, chat_id, s, work)
            if s.cancelled:
                return False
            if parts:
                await set_stage(bot, chat_id, s, T(lang, "parts", n=len(parts)))
                for i, p in enumerate(parts, 1):
                    if s.cancelled:
                        return delivered
                    if await send_one(bot, chat_id, s, p, st, label=f"{i}/{len(parts)}"):
                        delivered = True
            else:
                too_big_final = True
        elif mode is not None:
            too_big_final = True

    if too_big_final:
        await bot.send_message(chat_id, T(lang, "not_uploaded", n=f.name, s=mb(size)))

    if not from_pc and (st["keep"] == "on" or too_big_final):
        await keep_copy(bot, chat_id, s, f)
    return delivered


async def keep_copy(bot, chat_id, s, f):
    lang = s.lang
    try:
        saved = save_to_pc(f, s.uid, s.role)
        await bot.send_message(chat_id, T(lang, "saved_pc", p=saved))
    except ValueError:
        await bot.send_message(chat_id, T(lang, "keep_quota"))
    except Exception as e:
        await bot.send_message(chat_id, T(lang, "save_fail", e=e))


# ---------------------------------------------------------------------
# Output relay (subprocess stdout -> ONE Telegram status message)
# ---------------------------------------------------------------------

LOG_EDIT_GAP = 2.0     # minimum seconds between edits of the status message


def render_status(s):
    fa = s.lang == "fa"
    lines = []
    if s.video_title:
        lines.append("🎬 " + s.video_title)
    if s.ask == "select":
        lines.append(T(s.lang, "sel_head", t=s.list_title or "…", n=len(s.items), k=len(s.sel)))
    if s.quality_txt is not None:
        line = "🎛 " + ("کیفیت" if fa else "Quality") + ":"
        if s.quality_txt:
            line += " " + s.quality_txt
        lines.append(line)
    if s.name_seen:
        line = "✏️ " + ("نام فایل" if fa else "Filename")
        if s.name_default:
            line += ": " + s.name_default[:100]
        elif s.ask == "name":
            line += ":"
        lines.append(line)
    if s.ask in ("yn", "header", "range") and s.ask_text:
        lines.append(("❓ " if s.ask == "yn" else "✏️ ") + s.ask_text[:300])
    for n_ in s.notes[-6:]:
        lines.append("ℹ️ " + n_)
    if s.stage:
        lines.append(s.stage)
    elif s.bar:
        lines.append(s.bar)
    return "\n".join(lines)


async def update_status(bot, chat_id, s, force=False, done=False):
    """Create / edit the single status message. Skips identical edits."""
    text = render_status(s)
    if not text:
        return
    now = time.time()
    if not force and now - s.last_log_edit < LOG_EDIT_GAP:
        return
    markup = s.markup if done else (s.markup or CANCEL_KB)
    if not done and markup is CANCEL_KB and queues.get(chat_id):
        markup = InlineKeyboardMarkup(list(CANCEL_KB.inline_keyboard) + [[
            InlineKeyboardButton(T(s.lang, "b_cancel_all"), callback_data="cancelall")]])
    key = (text, json.dumps(markup.to_dict(), sort_keys=True) if markup else None)
    if key == s.last_key:
        return
    s.last_log_edit = now
    try:
        if s.log_msg is None:
            s.log_msg = await bot.send_message(chat_id, text, reply_markup=markup)
        else:
            await s.log_msg.edit_text(text, reply_markup=markup)
        s.last_key = key
    except Exception:
        pass


async def set_stage(bot, chat_id, s, text, markup=None, done=False):
    """Change the step shown in the single status message (download -> upload -> done)."""
    s.stage = text
    s.markup = markup
    await update_status(bot, chat_id, s, force=True, done=done)


class StageMsg:
    """Looks like a Telegram message but edits the single status message instead."""

    def __init__(self, bot, chat_id, s):
        self.bot, self.chat_id, self.s = bot, chat_id, s

    async def edit_text(self, text, reply_markup=None):
        await set_stage(self.bot, self.chat_id, self.s, text)

    async def delete(self):
        pass


async def stage_status(bot, chat_id, s, text):
    await set_stage(bot, chat_id, s, text)
    return StageMsg(bot, chat_id, s)


def final_text(s):
    lang = s.lang
    if not s.delivered:
        return T(lang, "send_failed")
    d = s.dest or {"bot": True, "chs": []}
    names = (["🤖"] if d["bot"] else []) + [c["title"] for c in d["chs"]]
    return T(lang, "done") + " → " + ", ".join(names)


def quality_label(s, h):
    sz = s.sizes.get(h)
    return f"{h}p • {sz}" if sz else f"{h}p"


def note_answer(s, text, label=None):
    """Remember what the user answered (button or typed)."""
    if s.ask == "quality":
        lab = label
        if not lab:
            t = text.strip()
            hit = next((h for i, h in s.options if str(i) == t), None)
            lab = quality_label(s, hit) if hit else t
        s.quality_txt = lab
        s.options = []
    elif s.ask == "name":
        t = text.strip()
        if t:
            s.name_default = t
    elif s.ask == "chapter":
        fa_ = s.lang == "fa"
        s.notes.append(("📑 بخش: " if fa_ else "📑 Chapter: ") + (label or text)[:80])
        s.chapters = []
    elif s.ask == "audio":
        fa_ = s.lang == "fa"
        s.notes.append(("🎚 صدا: " if fa_ else "🎚 Audio: ") + (label or text)[:80])
        s.audio_tracks = []
    s.ask = None
    s.markup = None


def select_markup(s):
    """Paged checklist of the videos found in a playlist / channel."""
    lang = s.lang
    n = len(s.items)
    pages = max(1, (n - 1) // SEL_PAGE + 1)
    s.sel_page = max(0, min(s.sel_page, pages - 1))
    chunk = s.items[s.sel_page * SEL_PAGE:(s.sel_page + 1) * SEL_PAGE]

    rows_ = []
    for idx, title, dur in chunk:
        mark = "✅" if idx in s.sel else "⬜"
        tail = f" [{dur}]" if dur and dur != "?" else ""
        label = f"{mark} {idx}. {title[:36]}{tail}"
        rows_.append([InlineKeyboardButton(label[:60], callback_data=f"sel:t:{idx}")])

    nav = []
    if s.sel_page > 0:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"sel:p:{s.sel_page - 1}"))
    nav.append(InlineKeyboardButton(f"{s.sel_page + 1}/{pages}", callback_data=f"sel:p:{s.sel_page}"))
    if s.sel_page < pages - 1:
        nav.append(InlineKeyboardButton("▶️", callback_data=f"sel:p:{s.sel_page + 1}"))
    rows_.append(nav)

    rows_.append([
        InlineKeyboardButton(T(lang, "sel_all"), callback_data="sel:all"),
        InlineKeyboardButton(T(lang, "sel_none"), callback_data="sel:none"),
    ])
    rows_.append([InlineKeyboardButton(T(lang, "sel_go", n=len(s.sel)), callback_data="sel:go")])
    rows_.append([InlineKeyboardButton(T(lang, "sel_one"), callback_data="sel:one")])
    return kb(rows_)


async def handle_ask(bot, chat_id, s):
    """A question is waiting: answer it automatically or show buttons."""
    lang = s.lang
    st = get_settings(s.uid)
    kind = s.ask
    s.ask_handled = True
    s.markup = None

    if kind == "quality":
        pk = pick_quality(s.options, st["quality"])
        if pk:
            s.quality_txt = quality_label(s, pk[1])
            s.options = []
            s.ask = None
            await feed(s, str(pk[0]))
        elif s.options:
            ordered = sorted(s.options, key=lambda o: o[1], reverse=True)
            rows_btns = []
            for idx, h in ordered:
                sz = s.sizes.get(h)
                label = f"{h}p  •  💾 {sz}" if sz else f"{h}p"
                rows_btns.append([InlineKeyboardButton(label, callback_data=f"ans:{idx}")])
            s.markup = kb(rows_btns)

    elif kind == "name":
        if st["name"] == "auto":
            # empty answer = the downloader uses its default (the video title)
            s.ask = None
            await feed(s, "")
        else:
            if s.name_default:
                lbl = "✅ " + s.name_default[:40]
            else:
                lbl = T(lang, "auto_name")
            s.markup = kb([[InlineKeyboardButton(lbl, callback_data="ans:__auto__")]])

    elif kind == "select":
        s.sel_page = 0
        s.markup = select_markup(s)

    elif kind == "yn":
        if COOKIE_PROMPT.search(s.ask_text) and s.role != "admin":
            # never hand the host PC's browser cookies to normal users
            s.ask = None
            await feed(s, "n")
        else:
            s.markup = kb([[
                InlineKeyboardButton(T(lang, "yes"), callback_data="ans:y"),
                InlineKeyboardButton(T(lang, "no"), callback_data="ans:n"),
            ]])

    elif kind == "header":
        s.markup = kb([[InlineKeyboardButton(T(lang, "skip"), callback_data="ans:__skip__")]])

    elif kind == "chapter":
        fa_ = s.lang == "fa"
        rows_btns = [
            [InlineKeyboardButton(f"{i}. {t[:30]} [{a}-{b}]"[:60], callback_data=f"ans:{i}")]
            for i, t, a, b in s.chapters[:12]
        ]
        rows_btns.append([InlineKeyboardButton(
            "🎬 کل ویدیو" if fa_ else "🎬 Whole video", callback_data="ans:0")])
        s.markup = kb(rows_btns)

    elif kind == "audio":
        rows_btns = [
            [InlineKeyboardButton(lbl[:60], callback_data=f"ans:{i}")]
            for i, lbl in s.audio_tracks[:12]
        ]
        rows_btns.append([InlineKeyboardButton(
            T(lang, "skip"), callback_data="ans:0")])
        s.markup = kb(rows_btns)

    elif kind == "range":
        s.markup = kb([[InlineKeyboardButton(
            T(lang, "skip"), callback_data="ans:__skip__")]])


async def process_parts(bot, chat_id, s, parts, idle):
    for part in parts:
        part = ANSI.sub("", part).strip()
        if not part:
            continue

        rl = RANGE_LEN.match(part)
        if rl:
            s.range_len = float(rl.group(1))
            continue

        # a time-range download is done by ffmpeg, which reports time= and speed=
        fm = FF_PROGRESS.search(part) if s.range_len else None
        if fm:
            sec = int(fm.group(1)) * 3600 + int(fm.group(2)) * 60 + float(fm.group(3))
            speed = fm.group(4)
            s.bar = bar_line(min(100.0, 100 * sec / s.range_len), speed=f"{speed}x" if speed else "")
            continue

        pm = PROGRESS.search(part)
        if pm:
            s.bar_size = pm.group(2) or ""
            s.bar = bar_line(
                float(pm.group(1)), s.bar_size,
                pm.group(3) or "", pm.group(4) or "",
                pm.group(5), pm.group(6),
            )
            continue

        # ---- info lines (must be checked BEFORE the prompts, titles can contain anything)
        vm = VIDEO_LINE.match(part)
        if vm:
            s.video_title = vm.group(1)[:160]
            s.bar = None
            s.quality_txt = None
            s.name_seen = False
            s.name_default = ""
            s.chapters = []
            s.audio_tracks = []
            s.notes = []
            continue

        lm = LIST_LINE.match(part)
        if lm:
            s.list_title = lm.group(1)[:80]
            s.items = []
            s.sel = set()
            continue

        im = ITEM_LINE.match(part)
        if im:
            s.items.append((int(im.group(1)), im.group(2), im.group(3)))
            continue

        cm = CHAPTER_LINE.match(part)
        if cm:
            s.chapters.append((int(cm.group(1)), cm.group(2), cm.group(3), cm.group(4)))
            continue

        am = AUDIO_LINE.match(part)
        if am:
            s.audio_tracks.append((int(am.group(1)), am.group(2)))
            continue

        em = EST_LINE.match(part)
        if em:
            s.notes.append(f"{em.group(2)[:50]} ~{em.group(3)}")
            continue

        nm = NOTE_LINE.match(part)
        if nm:
            s.notes.append(nm.group(1)[:120])
            continue

        m = OPTION_RE.match(part)
        if m:
            idx, h = int(m.group(1)), int(m.group(2))
            if idx == 1:
                s.options = []
                s.sizes = {}
                s.seen_h = set()
            if h not in s.seen_h:
                s.seen_h.add(h)
                s.options.append((idx, h))
                sm = SIZE_RE.search(part)
                if sm:
                    s.sizes[h] = sm.group(1).strip()
            continue

        if panel_spec(s.url):
            continue        # panel jobs never ask questions (titles must not look like prompts)

        if SELECT_PROMPT.match(part):
            s.ask = "select"
            s.ask_handled = False
        elif NAME_PROMPT.search(part):
            s.ask = "name"
            s.ask_handled = False
            s.name_seen = True
            nd = NAME_DEFAULT.search(part)
            s.name_default = nd.group(1).strip() if nd else ""
        elif YN_PROMPT.search(part):
            s.ask = "yn"
            s.ask_handled = False
            s.ask_text = part
        elif HEADER_PROMPT.match(part):
            s.ask = "header"
            s.ask_handled = False
            s.ask_text = part
        elif QUALITY_PROMPT.search(part):
            s.ask = "quality"
            s.ask_handled = False
            s.quality_txt = ""
        elif CHAPTER_PROMPT.search(part):
            s.ask = "chapter"
            s.ask_handled = False
            s.ask_text = part
        elif AUDIO_PROMPT.search(part):
            s.ask = "audio"
            s.ask_handled = False
            s.ask_text = part
        elif RANGE_PROMPT.search(part):
            s.ask = "range"
            s.ask_handled = False
            s.ask_text = part
        # anything else printed by the downloader is hidden on purpose

    if s.ask in ("yn", "header") and s.ask_text:
        s.ask_text = re.sub(r"\s*\(y/N\)\s*:?\s*$", "", s.ask_text, flags=re.I).strip()

    if idle and s.alive() and s.ask and not s.ask_handled:
        await handle_ask(bot, chat_id, s)

    await update_status(bot, chat_id, s, force=idle)


async def pump(bot, chat_id, s):
    buf = ""
    last_action = 0.0
    while True:
        try:
            data = await asyncio.wait_for(s.proc.stdout.read(1024), timeout=IDLE_FLUSH)
        except asyncio.TimeoutError:
            data = None

        if data == b"":
            break

        now = time.time()
        if s.ask is None and not s.bar and now - last_action > 4:
            last_action = now
            try:
                await bot.send_chat_action(chat_id, "typing")
            except Exception:
                pass

        idle = data is None
        if data:
            buf += data.decode("utf-8", "replace")

        parts = re.split(r"[\r\n]", buf)
        if idle:
            await process_parts(bot, chat_id, s, parts, True)
            buf = ""
        else:
            await process_parts(bot, chat_id, s, parts[:-1], False)
            buf = parts[-1]

    if buf:
        await process_parts(bot, chat_id, s, re.split(r"[\r\n]", buf), True)


# ---------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------

def start_job(bot, chat_id, u, url):
    job_dir = JOBS_DIR / uuid.uuid4().hex[:10]
    job_dir.mkdir(parents=True)
    s = Session(job_dir, u, url)
    sessions[chat_id] = s
    spawn(run_job(bot, chat_id, s, url))


def start_file_job(bot, chat_id, u, path, action):
    job_dir = JOBS_DIR / uuid.uuid4().hex[:10]
    job_dir.mkdir(parents=True)
    s = Session(job_dir, u, "")
    sessions[chat_id] = s
    spawn(run_file_job(bot, chat_id, s, path, action))


def try_start(bot, chat_id, u):
    """Quota check + usage count. Returns error text or None. (caller starts the job)"""
    err = check_quota(u)
    if err:
        return err
    add_usage(u["uid"], cnt=1)
    return None


async def submit(bot, chat_id, u, urls, reply):
    """Validate links, then start the first one or add to the queue."""
    lang = ulang(u)
    uid = u["uid"]

    seen = set()
    cur = sessions.get(chat_id)
    if cur and cur.url:
        seen.add(cur.url)
    for _, x in queues.get(chat_id, []):
        seen.add(x)

    good = []
    for url in urls:
        if url in seen:
            await reply(T(lang, "dup"))
            continue
        err = await check_url(u, url)
        if err:
            await reply(T(lang, err) + "\n" + url[:120])
        else:
            seen.add(url)
            good.append(url)
    if not good:
        return
    if u["role"] == "admin":
        cap = max(50, PLAYLIST_MAX)
    elif u["role"] == "vip":
        cap = max(MAX_QUEUE, PLAYLIST_MAX)      # whole playlists must fit
    else:
        cap = MAX_QUEUE

    if chat_id not in sessions:
        err = try_start(bot, chat_id, u)
        if err:
            await reply(err)
            return
        first, good = good[0], good[1:]
        start_job(bot, chat_id, u, first)
    if good:
        qu = queues.setdefault(chat_id, [])
        room = cap - len(qu)
        if room <= 0:
            await reply(T(lang, "qfull", n=cap))
            return
        add = good[:room]
        qu.extend((uid, x) for x in add)
        await reply(T(lang, "queued_n", n=len(add), pos=len(qu)))


async def next_in_queue(bot, chat_id):
    while True:
        qu = queues.get(chat_id)
        if not qu:
            queues.pop(chat_id, None)
            return
        uid, url = qu.pop(0)
        if not qu:
            queues.pop(chat_id, None)
        u = get_user(uid)
        if not u or u["status"] != "active":
            continue
        lang = ulang(u)
        err = try_start(bot, chat_id, u)
        if err:
            await bot.send_message(chat_id, err)
            continue
        left = len(queues.get(chat_id, []))
        await bot.send_message(chat_id, T(lang, "next_q", left=left, url=url.split("#job=")[0]))
        start_job(bot, chat_id, u, url)
        return


async def run_job(bot, chat_id, s, first_input):
    lang = s.lang
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    # playlist / channel picker options for downloader.py
    env["DL_CHANNEL_PROMPT"] = "1" if get_settings(s.uid)["more"] == "on" else "0"
    env["DL_PLAYLIST_MAX"] = str(PLAYLIST_MAX)
    got = False

    try:
        notified = False
        while not s.cancelled:
            try:
                await asyncio.wait_for(JOB_SEM.acquire(), 1.5)
                got = True
                break
            except asyncio.TimeoutError:
                if not notified:
                    notified = True
                    await bot.send_message(chat_id, T(lang, "waiting_slot"), reply_markup=CANCEL_KB)

        if got and not s.cancelled:
            s.proc = await asyncio.create_subprocess_exec(
                sys.executable, "-u", "-c",
                linkpanel.runner(first_input, env, RUNNER.format(base=str(BASE_DIR))),
                cwd=str(s.dir),
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=(os.name != "nt"),
            )

            await feed(s, first_input)
            await pump(bot, chat_id, s)
            await s.proc.wait()
            s.ask = None
            s.markup = None

            if not s.cancelled:
                files = sorted(
                    f for f in s.dir.iterdir()
                    if f.is_file() and not f.name.endswith(SKIP_SUFFIX)
                )
                if files:
                    if s.bar:
                        s.bar = bar_line(100.0, s.bar_size)
                    await set_stage(bot, chat_id, s, T(lang, "preparing"))
                else:
                    await update_status(bot, chat_id, s, force=True, done=True)

                hid = None
                if not files:
                    hid = add_history(s.uid, s.url, "-", 0, False)
                    await bot.send_message(chat_id, T(lang, "no_file"),
                                           reply_markup=again_markup(lang, hid, s.url))
                st = {**get_settings(s.uid), **linkpanel.overrides(s.url)}
                for f in files:
                    if s.cancelled:
                        break
                    fsize = f.stat().st_size
                    fname = f.name
                    ok = await process_file(bot, chat_id, s, f, st)
                    new_id = add_history(s.uid, s.url, fname, fsize, ok)
                    if f.suffix.lower() not in (".srt", ".vtt") or hid is None:
                        hid = new_id
                if files and not s.cancelled:
                    row = HIST.find_one({"_id": hid}) if hid else None
                    await set_stage(bot, chat_id, s, final_text(s), done=True,
                                    markup=again_markup(lang, hid, row["url"]) if row else None)

        if s.cancelled:
            s.ask = None
            await set_stage(bot, chat_id, s, T(lang, "cancelled"), done=True)
    except Exception as e:
        print("job failed:", s.url, repr(e))
        await bot.send_message(chat_id, T(lang, "bot_error", e=ytpro.friendly_error(e)))
    finally:
        if got:
            JOB_SEM.release()
        sessions.pop(chat_id, None)
        # the temp job folder (with the downloaded video) is ALWAYS removed here
        shutil.rmtree(s.dir, ignore_errors=True)
        await next_in_queue(bot, chat_id)


async def run_file_job(bot, chat_id, s, path, action):
    lang = s.lang
    try:
        st = get_settings(s.uid)
        await set_stage(bot, chat_id, s, T(lang, "preparing"))
        delivered = await process_file(bot, chat_id, s, path, st, from_pc=True, action=action)
        if s.cancelled:
            await set_stage(bot, chat_id, s, T(lang, "cancelled"), done=True)
        else:
            await set_stage(bot, chat_id, s, final_text(s), done=True)
        if not s.cancelled and delivered and st["autodel"] == "on":
            # sent successfully -> remove the file from disk AND from the database
            try:
                path.unlink()
            except Exception:
                pass
            remove_file_record(path)
    except Exception as e:
        await bot.send_message(chat_id, T(lang, "bot_error", e=e))
    finally:
        sessions.pop(chat_id, None)
        shutil.rmtree(s.dir, ignore_errors=True)
        await next_in_queue(bot, chat_id)


def do_cancel(s):
    s.cancelled = True
    if s.fut is not None and not s.fut.done():
        s.fut.set_result("cancel")
    if s.alive():
        kill_tree(s.proc)
    if s.ff is not None:
        kill_tree(s.ff)


async def cleanup_loop():
    while True:
        try:
            if KEEP_DAYS > 0:
                cutoff = int(time.time()) - KEEP_DAYS * 86400
                for d in list(FILES.find({"ts": {"$lt": cutoff}})):
                    try:
                        Path(d["path"]).unlink()
                    except Exception:
                        pass
                    FILES.delete_one({"_id": d["_id"]})
        except Exception:
            pass
        await asyncio.sleep(3600)


# ---------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------

def settings_view(uid):
    u = get_user(uid)
    lang = ulang(u)
    st = get_settings(uid)
    rows_ = [
        [InlineKeyboardButton(
            f"{pick(TITLES[k], lang)}: {pick(VALUES[k][st[k]], lang)}",
            callback_data=f"set:{k}",
        )]
        for k in DEFAULTS
    ]
    rows_.append([InlineKeyboardButton(T(lang, "b_channels"), callback_data="menu:channel")])
    rows_.append([InlineKeyboardButton(T(lang, "close"), callback_data="close")])
    return T(lang, "settings_text"), InlineKeyboardMarkup(rows_)


def channels_view(u):
    lang = ulang(u)
    chs = user_channels(u["uid"])
    rows_ = []
    if chs:
        items = "\n".join(f"{i + 1}. {'⭐' if c.get('default') else '☆'} {c['title']}" for i, c in enumerate(chs))
        for c in chs:
            cid = str(c["_id"])
            rows_.append([
                InlineKeyboardButton(
                    f"{'⭐' if c.get('default') else '☆'} {c['title']}"[:40],
                    callback_data=f"ch:d:{cid}"),
                InlineKeyboardButton("🗑", callback_data=f"ch:x:{cid}"),
            ])
    else:
        items = T(lang, "ch_empty")
    rows_.append([InlineKeyboardButton(T(lang, "ch_add"), callback_data="ch:add")])
    rows_.append([
        InlineKeyboardButton(T(lang, "b_settings"), callback_data="menu:settings"),
        InlineKeyboardButton(T(lang, "close"), callback_data="close"),
    ])
    return T(lang, "ch_head", n=len(chs), m=MAX_CHANNELS, items=items), InlineKeyboardMarkup(rows_)


def files_view(chat_id, u, page=0):
    lang = ulang(u)
    files = list_user_files(u["uid"])
    listings[chat_id] = files
    if not files:
        return T(lang, "no_files"), None

    pages = (len(files) - 1) // PAGE + 1
    page = max(0, min(page, pages - 1))
    chunk = files[page * PAGE:(page + 1) * PAGE]
    used = mb(sum(f["size"] for f in files))
    lines = [T(lang, "files_head", p=page + 1, t=pages, u=used) + "\n"]
    rows_ = []
    for j, f in enumerate(chunk):
        i = page * PAGE + j
        lines.append(f"{i + 1}. {f['name']} ({mb(f['size'])})")
        rows_.append([
            InlineKeyboardButton(f"📤 {i + 1}", callback_data=f"f:p:{i}"),
            InlineKeyboardButton(f"🗜 {i + 1}", callback_data=f"f:c:{i}"),
            InlineKeyboardButton(f"✂️ {i + 1}", callback_data=f"f:s:{i}"),
            InlineKeyboardButton(f"🎵 {i + 1}", callback_data=f"f:a:{i}"),
            InlineKeyboardButton(f"🗑 {i + 1}", callback_data=f"f:d:{i}"),
        ])
    lines.append("\n" + T(lang, "files_legend"))
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"fp:{page - 1}"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton("▶️", callback_data=f"fp:{page + 1}"))
    if nav:
        rows_.append(nav)
    rows_.append([
        InlineKeyboardButton(T(lang, "del_all"), callback_data="f:da"),
        InlineKeyboardButton(T(lang, "close"), callback_data="close"),
    ])
    return "\n".join(lines), InlineKeyboardMarkup(rows_)


def history_view(u):
    lang = ulang(u)
    hist = list(HIST.find({"uid": u["uid"]}).sort("_id", -1).limit(8))
    if not hist:
        return T(lang, "hist_empty"), None
    lines = [T(lang, "hist_head") + "\n"]
    btns = []
    for i, h in enumerate(hist, 1):
        spec = h.get("spec") or {}
        name = h["name"] if h["name"] != "-" else spec.get("title") or h["url"][:60]
        extra = "".join(f" • {x}" for x in (spec.get("fmt"), spec.get("h") and f"{spec['h']}p",
                                             spec.get("range")) if x)
        lines.append(f"{i}. {'✅' if h['ok'] else '⚠️'} {name} ({mb(h['size'] or 0)}){extra} • {fmt_time(h['ts'])}")
        btns.append(InlineKeyboardButton(f"🔁 {i}", callback_data=f"h:r:{h['_id']}"))
    rows_ = [btns[i:i + 4] for i in range(0, len(btns), 4)]
    rows_.append([
        InlineKeyboardButton(T(lang, "hist_clear"), callback_data="h:c"),
        InlineKeyboardButton(T(lang, "close"), callback_data="close"),
    ])
    return "\n".join(lines), InlineKeyboardMarkup(rows_)


def profile_view(u):
    lang = ulang(u)
    c, m = limits(u)
    cnt, by = usage_today(u["uid"])
    kept = dir_size(user_dir(u["uid"]))
    used_mb = int(by / 1048576)
    remain = "∞" if not m else max(0, m - used_mb)
    nch = CHANNELS.count_documents({"uid": u["uid"]})
    text = T(
        lang, "profile",
        uid=u["uid"], role=u["role"], status=u["status"], joined=fmt_time(u["joined"]),
        cnt=cnt, lc=c or "∞", mbu=used_mb, remain=remain, lm=m or "∞",
        jobs=u["jobs"], total=mb(u["bytes"]),
        kept=mb(kept), kq=(f"{KEEP_QUOTA_MB} MB" if (KEEP_QUOTA_MB and u["role"] != "admin") else "∞"),
        pin=T(lang, "on") if u["pin_hash"] else T(lang, "off"),
        ch=nch,
    )
    rows_ = [[
        InlineKeyboardButton(T(lang, "b_settings"), callback_data="menu:settings"),
        InlineKeyboardButton(T(lang, "b_files"), callback_data="menu:files"),
    ], [
        InlineKeyboardButton(T(lang, "b_history"), callback_data="menu:history"),
        InlineKeyboardButton(T(lang, "b_pin"), callback_data="menu:pin"),
    ], [
        InlineKeyboardButton(T(lang, "b_channels"), callback_data="menu:channel"),
        InlineKeyboardButton(T(lang, "b_support"), callback_data="menu:support"),
    ]]
    return text, InlineKeyboardMarkup(rows_)


def start_view(lang):
    rows_ = [[
        InlineKeyboardButton(T(lang, "b_yt"), callback_data="site:yt"),
        InlineKeyboardButton(T(lang, "b_ig"), callback_data="site:ig"),
    ], [
        InlineKeyboardButton(T(lang, "b_special"), callback_data="special:open"),
    ], [
        InlineKeyboardButton(T(lang, "b_settings"), callback_data="menu:settings"),
        InlineKeyboardButton(T(lang, "b_files"), callback_data="menu:files"),
    ], [
        InlineKeyboardButton(T(lang, "b_me"), callback_data="menu:me"),
        InlineKeyboardButton(T(lang, "b_help"), callback_data="menu:help"),
    ], [
        InlineKeyboardButton(T(lang, "b_channels"), callback_data="menu:channel"),
        InlineKeyboardButton(T(lang, "b_support"), callback_data="menu:support"),
    ]]
    return T(lang, "start"), InlineKeyboardMarkup(rows_)


def special_view(lang):
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(T(lang, "close"), callback_data="close"),
    ]])


async def open_special(bot, chat_id, context, u):
    """Open the special area, or ask for the password if the user has no access yet."""
    lang = ulang(u)
    if has_adult(u):
        await bot.send_message(chat_id, T(lang, "sp_head"), reply_markup=special_view(lang))
        return
    if not ADULT_PASSWORD:
        await bot.send_message(chat_id, T(lang, "sp_nopw"))
        return
    now = int(time.time())
    if u["adult_locked"] > now:
        await bot.send_message(chat_id, T(lang, "sp_lock", m=(u["adult_locked"] - now) // 60 + 1))
        return
    context.user_data["mode"] = "adultpw"
    await bot.send_message(chat_id, T(lang, "sp_ask"))


ADMIN_HELP = (
    "\n\n🛠 دستورهای مدیر:\n"
    "/admin پنل مدیریت\n"
    "/user شناسه — اطلاعات کاربر\n"
    "/approve شناسه  •  /ban شناسه  •  /unban شناسه\n"
    "/setlimit شناسه تعداد مگابایت  (یا reset)\n"
    "/invite [تعداد استفاده] — ساخت کد دعوت\n"
    "/broadcast متن — پیام به همه کاربران فعال\n"
    "/adult شناسه  •  /unadult شناسه — دسترسی بخش ویژه"
)

# ---------------------------------------------------------------------
# Admin panel
# ---------------------------------------------------------------------

def admin_view():
    cnt = lambda s_: USERS.count_documents({"status": s_})
    total = USERS.count_documents({})
    agg = list(USAGE.aggregate([
        {"$match": {"day": today()}},
        {"$group": {"_id": None, "c": {"$sum": "$cnt"}, "b": {"$sum": "$bytes"}}},
    ]))
    r = agg[0] if agg else {"c": 0, "b": 0}
    queued = sum(len(v) for v in queues.values())
    maint = kv_get("maint") == "1"
    text = (
        "🛠 پنل مدیریت\n\n"
        f"👥 کاربران: {total}  (فعال {cnt('active')} • در انتظار {cnt('pending')} • مسدود {cnt('banned')} • نیازمند کد {cnt('new')})\n"
        f"📥 امروز: {r['c']} دانلود • {mb(r['b'])}\n"
        f"⚙️ در حال اجرا: {len(sessions)}/{MAX_JOBS}+ • صف: {queued}\n"
        f"💽 فضای فایل‌ها: {mb(dir_size(DOWNLOADS_DIR))}\n"
        f"📝 حالت ثبت‌نام: {REGISTRATION}\n"
        f"🔧 تعمیر: {'روشن' if maint else 'خاموش'}"
    )
    rows_ = [
        [InlineKeyboardButton("👥 کاربران", callback_data="adm:users:0:all"),
         InlineKeyboardButton(f"⏳ در انتظار ({cnt('pending')})", callback_data="adm:users:0:pending")],
        [InlineKeyboardButton("🎟 ساخت کد دعوت", callback_data="adm:inv"),
         InlineKeyboardButton("🔧 تعمیر روشن/خاموش", callback_data="adm:maint")],
        [InlineKeyboardButton("🔄 رفرش", callback_data="adm:stats"),
         InlineKeyboardButton("✖️ بستن", callback_data="close")],
    ]
    return text, InlineKeyboardMarkup(rows_)


def users_view(page, flt):
    where = {"status": "pending"} if flt == "pending" else {}
    total = USERS.count_documents(where)
    pages = max(1, (total - 1) // 8 + 1)
    page = max(0, min(page, pages - 1))
    us = [_norm(d) for d in USERS.find(where).sort("last_seen", -1).skip(page * 8).limit(8)]
    text = f"👥 کاربران ({'در انتظار' if flt == 'pending' else 'همه'}) — صفحه {page + 1}/{pages}"
    rows_ = []
    icon = {"active": "🟢", "pending": "🟡", "banned": "🔴", "new": "⚪"}
    for u in us:
        label = f"{icon.get(u['status'], '•')} {u['name'] or u['uid']} [{u['role']}]"
        rows_.append([InlineKeyboardButton(label[:60], callback_data=f"adm:u:{u['uid']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"adm:users:{page - 1}:{flt}"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton("▶️", callback_data=f"adm:users:{page + 1}:{flt}"))
    if nav:
        rows_.append(nav)
    rows_.append([InlineKeyboardButton("⬅️ پنل", callback_data="adm:stats")])
    return text, InlineKeyboardMarkup(rows_)


def user_detail(uid):
    u = get_user(uid)
    if not u:
        return "کاربر پیدا نشد.", InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ پنل", callback_data="adm:stats")]])
    cnt, by = usage_today(uid)
    c, m = limits(u)
    text = (
        f"👤 {u['name']} @{u['username'] or '-'}\n"
        f"ID: {uid}\n"
        f"نقش: {u['role']} • وضعیت: {u['status']}\n"
        f"عضویت: {fmt_time(u['joined'])}\n"
        f"آخرین فعالیت: {fmt_time(u['last_seen'])}\n"
        f"امروز: {cnt}/{c or '∞'} دانلود • {int(by / 1048576)}/{m or '∞'} MB\n"
        f"مجموع: {u['jobs']} دانلود • {mb(u['bytes'])}\n"
        f"فایل‌های ذخیره‌شده: {mb(dir_size(user_dir(uid)))}\n"
        f"کانال/گروه: {CHANNELS.count_documents({'uid': uid})}\n"
        f"PIN: {'دارد' if u['pin_hash'] else 'ندارد'}\n"
        f"🔐 بخش ویژه: {'✅' if has_adult(u) else '—'}"
    )
    rows_ = []
    if u["status"] in ("pending", "new"):
        rows_.append([InlineKeyboardButton("✅ تأیید", callback_data=f"adm:ok:{uid}")])
    if uid not in ADMINS:
        if u["status"] == "banned":
            rows_.append([InlineKeyboardButton("♻️ رفع مسدودی", callback_data=f"adm:unban:{uid}")])
        else:
            rows_.append([InlineKeyboardButton("🚫 مسدود", callback_data=f"adm:ban:{uid}")])
        rows_.append([InlineKeyboardButton(
            "⭐ حذف VIP" if u["role"] == "vip" else "⭐ VIP کردن", callback_data=f"adm:vip:{uid}")])
    if u["role"] not in ("admin", "vip"):
        rows_.append([InlineKeyboardButton(
            "🔐 لغو دسترسی ویژه" if u.get("adult") else "🔐 دسترسی ویژه",
            callback_data=f"adm:adult:{uid}")])
    rows_.append([
        InlineKeyboardButton("🔄 ریست مصرف امروز", callback_data=f"adm:reset:{uid}"),
        InlineKeyboardButton("🧹 حذف فایل‌ها", callback_data=f"adm:wipe:{uid}"),
    ])
    rows_.append([InlineKeyboardButton("⬅️ لیست", callback_data="adm:users:0:all")])
    return text, InlineKeyboardMarkup(rows_)


async def edit(q_, text, markup=None):
    try:
        await q_.edit_message_text(text, reply_markup=markup)
    except Exception:
        pass


async def set_status(bot, uid, status, notify_key=None):
    upd(uid, status=status)
    u = get_user(uid)
    if status == "banned":
        for cid, s in list(sessions.items()):
            if s.uid == uid:
                do_cancel(s)
    if u and notify_key:
        try:
            await bot.send_message(uid, T(ulang(u), notify_key))
        except Exception:
            pass


async def on_admin(q_, context, parts):
    bot = context.bot
    act = parts[1]

    if act == "stats":
        text, markup = admin_view()
        await q_.answer()
        await edit(q_, text, markup)
        return
    if act == "users":
        text, markup = users_view(int(parts[2]), parts[3] if len(parts) > 3 else "all")
        await q_.answer()
        await edit(q_, text, markup)
        return
    if act == "maint":
        kv_set("maint", "0" if kv_get("maint") == "1" else "1")
        await q_.answer("OK")
        text, markup = admin_view()
        await edit(q_, text, markup)
        return
    if act == "inv":
        code = secrets.token_hex(4).upper()
        INVITES.insert_one({"_id": code, "uses": 1, "created_by": q_.from_user.id})
        await q_.answer()
        await bot.send_message(q_.message.chat_id, f"🎟 کد دعوت (یک‌بار مصرف):\n{code}")
        return

    uid = int(parts[2])
    if act == "u":
        text, markup = user_detail(uid)
    elif act == "ok":
        await set_status(bot, uid, "active", "approved")
        text, markup = user_detail(uid)
    elif act == "ban":
        if uid in ADMINS:
            await q_.answer("Admin!")
            return
        await set_status(bot, uid, "banned", "banned")
        text, markup = user_detail(uid)
    elif act == "unban":
        await set_status(bot, uid, "active", "approved")
        text, markup = user_detail(uid)
    elif act == "vip":
        u = get_user(uid)
        if u and uid not in ADMINS:
            upd(uid, role="user" if u["role"] == "vip" else "vip")
        text, markup = user_detail(uid)
    elif act == "adult":
        u = get_user(uid)
        if u:
            upd(uid, adult=0 if u.get("adult") else 1)
        text, markup = user_detail(uid)
    elif act == "reset":
        USAGE.delete_one({"_id": f"{uid}:{today()}"})
        text, markup = user_detail(uid)
    elif act == "wipe":
        shutil.rmtree(user_dir(uid), ignore_errors=True)
        FILES.delete_many({"uid": uid})
        text, markup = user_detail(uid)
    else:
        await q_.answer()
        return
    await q_.answer("✔")
    await edit(q_, text, markup)


# ---------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------

def is_admin(u):
    return u is not None and u["role"] == "admin"


def redeem(uid, code):
    code = code.strip().upper()
    row = INVITES.find_one_and_update({"_id": code, "uses": {"$gt": 0}}, {"$inc": {"uses": -1}})
    if not row:
        return False
    USERS.update_one({"_id": uid, "status": {"$in": ["new", "pending"]}}, {"$set": {"status": "active"}})
    return True


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tu = update.effective_user
    if not tu or update.effective_chat.type != "private":
        return
    u = ensure_user(tu)
    if context.args and u["terms"] and u["status"] in ("new", "pending"):
        if redeem(u["uid"], " ".join(context.args)):
            await update.message.reply_text(T(ulang(u), "invite_ok"))
    u = await gate(update, context)
    if not u:
        return
    SITE_MODE.pop(update.effective_chat.id, None)
    text, markup = start_view(ulang(u))
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_redeem(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tu = update.effective_user
    if not tu or update.effective_chat.type != "private":
        return
    u = ensure_user(tu)
    lang = ulang(u)
    if u["status"] == "banned" or not u["terms"]:
        await gate(update, context)
        return
    if not context.args:
        await update.message.reply_text(T(lang, "invite_usage"))
        return
    if u["status"] == "active":
        await update.message.reply_text(T(lang, "approved"))
        return
    if redeem(u["uid"], context.args[0]):
        await update.message.reply_text(T(lang, "approved"))
    else:
        await update.message.reply_text(T(lang, "invite_bad"))


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    text = T(ulang(u), "help")
    if is_admin(u):
        text += ADMIN_HELP
    await update.message.reply_text(text)


async def cmd_me(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    text, markup = profile_view(u)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    text, markup = settings_view(u["uid"])
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_files(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    text, markup = files_view(update.effective_chat.id, u)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    text, markup = history_view(u)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    s = sessions.get(update.effective_chat.id)
    if not s:
        await update.message.reply_text(T(ulang(u), "nothing"))
        return
    do_cancel(s)


async def cmd_queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    chat_id = update.effective_chat.id
    qu = queues.get(chat_id, [])
    running = "✅" if chat_id in sessions else "—"
    if not qu:
        await update.message.reply_text(f"▶️ {running}\n📋 0")
        return
    lines = [f"▶️ {running}\n📋 ({len(qu)}):"]
    lines += [f"{i + 1}. {url}" for i, (_, url) in enumerate(qu)]
    await update.message.reply_text("\n".join(lines)[:4000])


async def cmd_clearqueue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    n = len(queues.pop(update.effective_chat.id, []))
    await update.message.reply_text(f"🗑 {n}")


async def cmd_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    url = " ".join(context.args).strip()
    if not URL_LINE.match(url):
        await update.message.reply_text("Usage: /add <video link>")
        return
    await submit(context.bot, update.effective_chat.id, u, [url], update.message.reply_text)


async def cmd_pin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    context.user_data["mode"] = "setpin"
    await update.message.reply_text(T(ulang(u), "setpin_ask"))


async def cmd_removepin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    lang = ulang(u)
    if not u["pin_hash"]:
        await update.message.reply_text(T(lang, "pin_none"))
        return
    upd(u["uid"], pin_hash=None, pin_salt=None, unlocked_until=0)
    await update.message.reply_text(T(lang, "pin_removed"))


async def cmd_lock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    lang = ulang(u)
    if not u["pin_hash"]:
        await update.message.reply_text(T(lang, "pin_none"))
        return
    upd(u["uid"], unlocked_until=0)
    await update.message.reply_text(T(lang, "locked_now"))


async def cmd_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    lang = ulang(u)
    if not SUPPORT_ID:
        await update.message.reply_text(T(lang, "support_none"))
        return
    link = f"tg://user?id={SUPPORT_ID}"
    await update.message.reply_text(T(lang, "support", link=link, sid=SUPPORT_ID))


async def cmd_special(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    await open_special(context.bot, update.effective_chat.id, context, u)


async def _adult_set(update, context, value):
    if not await admin_gate(update, context):
        return
    uid = _target(context)
    if uid is None or not get_user(uid):
        await update.message.reply_text("استفاده: /adult شناسه  •  /unadult شناسه")
        return
    upd(uid, adult=value, adult_fails=0, adult_locked=0)
    await update.message.reply_text("✅ دسترسی بخش ویژه فعال شد." if value else "🚫 دسترسی بخش ویژه لغو شد.")


async def cmd_adult(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _adult_set(update, context, 1)


async def cmd_unadult(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _adult_set(update, context, 0)


async def cmd_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/channels            -> list / manage
       /channels @name      -> add directly"""
    u = await gate(update, context)
    if not u:
        return
    lang = ulang(u)
    if context.args:
        arg = context.args[0]
        if arg.lower() in ("off", "none", "disable"):
            CHANNELS.delete_many({"uid": u["uid"]})
        else:
            key, title = await add_channel(context.bot, u, parse_chat_ref(arg))
            kw = {"c": title, "n": MAX_CHANNELS}
            await update.message.reply_text(T(lang, key, **kw))
    text, markup = channels_view(u)
    await update.message.reply_text(text, reply_markup=markup)


# ---- admin commands --------------------------------------------------

async def admin_gate(update, context):
    u = await gate(update, context)
    return u if is_admin(u) else None


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_gate(update, context):
        return
    text, markup = admin_view()
    await update.message.reply_text(text, reply_markup=markup)


def _target(context):
    try:
        return int(context.args[0])
    except Exception:
        return None


async def cmd_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_gate(update, context):
        return
    uid = _target(context)
    if uid is None:
        await update.message.reply_text("استفاده: /user شناسه")
        return
    text, markup = user_detail(uid)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_gate(update, context):
        return
    uid = _target(context)
    if uid is None or not get_user(uid):
        await update.message.reply_text("کاربر پیدا نشد. استفاده: /approve شناسه")
        return
    await set_status(context.bot, uid, "active", "approved")
    await update.message.reply_text("✅ تأیید شد.")


async def cmd_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_gate(update, context):
        return
    uid = _target(context)
    if uid is None or not get_user(uid) or uid in ADMINS:
        await update.message.reply_text("کاربر پیدا نشد یا مدیر است. استفاده: /ban شناسه")
        return
    await set_status(context.bot, uid, "banned", "banned")
    await update.message.reply_text("🚫 مسدود شد.")


async def cmd_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_gate(update, context):
        return
    uid = _target(context)
    if uid is None or not get_user(uid):
        await update.message.reply_text("کاربر پیدا نشد. استفاده: /unban شناسه")
        return
    await set_status(context.bot, uid, "active", "approved")
    await update.message.reply_text("♻️ رفع مسدودی شد.")


async def cmd_setlimit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_gate(update, context):
        return
    uid = _target(context)
    if uid is None or not get_user(uid):
        await update.message.reply_text("استفاده: /setlimit شناسه تعداد مگابایت  (یا: /setlimit شناسه reset)\n0 = نامحدود")
        return
    if len(context.args) >= 2 and context.args[1].lower() == "reset":
        upd(uid, lim_count=None, lim_mb=None)
        await update.message.reply_text("↩️ سقف‌ها به پیش‌فرض برگشت.")
        return
    try:
        c, m = int(context.args[1]), int(context.args[2])
    except Exception:
        await update.message.reply_text("استفاده: /setlimit شناسه تعداد مگابایت")
        return
    upd(uid, lim_count=c, lim_mb=m)
    await update.message.reply_text(f"✅ سقف روزانه: {c} دانلود / {m} MB")


async def cmd_invite(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await admin_gate(update, context)
    if not u:
        return
    try:
        uses = max(1, int(context.args[0]))
    except Exception:
        uses = 1
    code = secrets.token_hex(4).upper()
    INVITES.insert_one({"_id": code, "uses": uses, "created_by": u["uid"]})
    await update.message.reply_text(f"🎟 کد دعوت ({uses} بار مصرف):\n{code}")


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_gate(update, context):
        return
    text = " ".join(context.args).strip()
    if not text:
        await update.message.reply_text("استفاده: /broadcast متن پیام")
        return
    ok = 0
    for r in list(USERS.find({"status": "active"}, {"_id": 1})):
        try:
            await context.bot.send_message(r["_id"], "📣 " + text)
            ok += 1
        except Exception:
            pass
        await asyncio.sleep(0.05)
    await update.message.reply_text(f"📣 برای {ok} نفر ارسال شد.")


# ---------------------------------------------------------------------
# Text + buttons
# ---------------------------------------------------------------------

async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = await gate(update, context)
    if not u:
        return
    lang = ulang(u)
    chat_id = update.effective_chat.id
    msg = update.message
    text = (msg.text or msg.caption or "").strip()

    # PIN setup mode
    if context.user_data.get("mode") == "setpin":
        context.user_data.pop("mode", None)
        try:
            await msg.delete()
        except Exception:
            pass
        if not 4 <= len(text) <= 12:
            await context.bot.send_message(chat_id, T(lang, "pin_len"))
            return
        salt = secrets.token_bytes(16)
        upd(u["uid"], pin_salt=salt, pin_hash=hash_pin(text, salt),
            unlocked_until=int(time.time()) + SESSION_HOURS * 3600)
        await context.bot.send_message(chat_id, T(lang, "pin_set", h=SESSION_HOURS))
        return

    # Special-area password mode
    if context.user_data.get("mode") == "adultpw":
        if extract_urls(text):
            context.user_data.pop("mode", None)      # a link, not a password: handle it normally
        else:
            context.user_data.pop("mode", None)
            try:
                await msg.delete()
            except Exception:
                pass
            now = int(time.time())
            if u["adult_locked"] > now:
                await context.bot.send_message(chat_id, T(lang, "sp_lock", m=(u["adult_locked"] - now) // 60 + 1))
                return
            if ADULT_PASSWORD and hmac.compare_digest(text.encode("utf-8"), ADULT_PASSWORD.encode("utf-8")):
                upd(u["uid"], adult=1, adult_fails=0, adult_locked=0)
                await context.bot.send_message(chat_id, T(lang, "sp_ok"))
                await context.bot.send_message(chat_id, T(lang, "sp_head"), reply_markup=special_view(lang))
            else:
                fails = u["adult_fails"] + 1
                if fails >= 5:
                    upd(u["uid"], adult_fails=0, adult_locked=now + 900)
                    await context.bot.send_message(chat_id, T(lang, "sp_lock", m=15))
                else:
                    upd(u["uid"], adult_fails=fails)
                    await context.bot.send_message(chat_id, T(lang, "sp_bad", n=5 - fails))
            return

    # Add channel / group mode
    if context.user_data.get("mode") == "setchannel":
        context.user_data.pop("mode", None)
        ref = fwd_chat_id(msg)
        if ref is None:
            ref = parse_chat_ref(text)
        key, title = await add_channel(context.bot, u, ref)
        await context.bot.send_message(chat_id, T(lang, key, c=title, n=MAX_CHANNELS))
        text2, markup = channels_view(u)
        await context.bot.send_message(chat_id, text2, reply_markup=markup)
        return

    if await linkpanel.on_text(update, context, u, text):
        return

    urls = extract_urls(text)
    s = sessions.get(chat_id)
    if s:
        if urls:
            await submit(context.bot, chat_id, u, urls, msg.reply_text)
            return
        if s.alive():
            if s.ask is None:
                return
            note_answer(s, text)
            if not await feed(s, text):
                await msg.reply_text("⚠️")
                return
            await update_status(context.bot, chat_id, s, force=True)
            return
        await msg.reply_text(T(lang, "busy_wait"))
        return

    if not urls:
        await msg.reply_text(T(lang, "send_link"))
        return

    await submit(context.bot, chat_id, u, urls, msg.reply_text)


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q_ = update.callback_query
    chat = update.effective_chat
    if not chat or chat.type != "private" or not q_.message:
        await q_.answer()
        return

    data = q_.data or ""
    chat_id = q_.message.chat_id
    bot = context.bot

    # ---- terms acceptance (before the normal gate) --------------------
    if data == "terms:ok":
        u = ensure_user(q_.from_user)
        await q_.answer()
        if u["status"] == "banned":
            return
        upd(u["uid"], terms=1)
        try:
            await q_.message.delete()
        except Exception:
            pass
        u = get_user(u["uid"])
        lang = ulang(u)
        if u["status"] == "pending":
            await bot.send_message(chat_id, T(lang, "pending"))
            await notify_admins(
                bot,
                f"🆕 درخواست عضویت\n{u['name']} @{u['username'] or '-'}\nID: {u['uid']}",
                InlineKeyboardMarkup([[
                    InlineKeyboardButton("✅ تأیید", callback_data=f"adm:ok:{u['uid']}"),
                    InlineKeyboardButton("🚫 رد", callback_data=f"adm:ban:{u['uid']}"),
                ]]),
            )
        elif u["status"] == "new":
            await bot.send_message(chat_id, T(lang, "need_invite"))
        else:
            text, markup = start_view(lang)
            await bot.send_message(chat_id, text, reply_markup=markup)
        return

    u = await gate(update, context)
    if not u:
        await q_.answer()
        return
    uid = u["uid"]
    lang = ulang(u)

    if await linkpanel.on_button(update, context, u):
        return

    if data.startswith("site:"):
        key = data[5:]
        if key in ("ph", "bg") and not has_adult(u):
            await q_.answer(T(lang, "adult_locked"), show_alert=True)
            return
        await q_.answer()
        SITE_MODE[chat_id] = key
        if ("site_" + key) in STR:
            await bot.send_message(chat_id, T(lang, "site_" + key))
        return

    if data == "special:open":
        await q_.answer()
        await open_special(bot, chat_id, context, u)
        return

    if data.startswith("adm:"):
        if not is_admin(u):
            await q_.answer()
            return
        await on_admin(q_, context, data.split(":"))
        return

    if data in ("cancel", "cancelall"):
        if data == "cancelall":
            queues.pop(chat_id, None)
        s = sessions.get(chat_id)
        if not s:
            await q_.answer(T(lang, "nothing"))
            return
        do_cancel(s)
        await q_.answer(T(lang, "cancelling"))
        return

    if data.startswith("pick:"):
        s = sessions.get(chat_id)
        if s and s.fut is not None and not s.fut.done():
            s.fut.set_result(data[5:])
            await q_.answer()
        else:
            await q_.answer(T(lang, "nothing"))
        return

    # ---- destination chooser (bot / channels) ------------------------
    if data.startswith("dst:"):
        s = sessions.get(chat_id)
        if not s or s.fut is None or s.fut.done() or s.dest_sel is None:
            await q_.answer(T(lang, "nothing"))
            return
        part = data[4:]
        sel = s.dest_sel
        if part == "go":
            if not sel["bot"] and not sel["ch"]:
                await q_.answer(T(lang, "dest_none"), show_alert=True)
                return
            s.fut.set_result("go")
            await q_.answer()
            return
        if part == "b":
            sel["bot"] = not sel["bot"]
        elif part.startswith("c:"):
            cid = part[2:]
            if cid in sel["ch"]:
                sel["ch"].discard(cid)
            else:
                sel["ch"].add(cid)
        await q_.answer()
        s.markup = dest_markup(s)
        await update_status(bot, chat_id, s, force=True)
        return

    # ---- playlist / channel picker ------------------------------------
    if data.startswith("sel:"):
        s = sessions.get(chat_id)
        if not s or not s.alive() or s.ask != "select":
            await q_.answer(T(lang, "nothing"))
            return
        part = data[4:]

        if part in ("go", "one"):
            if part == "go":
                if not s.sel:
                    await q_.answer(T(lang, "sel_empty"), show_alert=True)
                    return
                answer = ",".join(str(i) for i in sorted(s.sel))
            else:
                answer = "0"
            await q_.answer()
            note_answer(s, answer)
            await feed(s, answer)
            s.markup = None
            await update_status(bot, chat_id, s, force=True)
            return

        if part == "all":
            s.sel = {i for i, _, _ in s.items}
        elif part == "none":
            s.sel = set()
        elif part.startswith("p:"):
            try:
                s.sel_page = int(part[2:])
            except ValueError:
                pass
        elif part.startswith("t:"):
            try:
                idx = int(part[2:])
            except ValueError:
                idx = None
            if idx is not None:
                if idx in s.sel:
                    s.sel.discard(idx)
                else:
                    s.sel.add(idx)

        await q_.answer()
        s.markup = select_markup(s)
        await update_status(bot, chat_id, s, force=True)
        return

    # ---- channels management -----------------------------------------
    if data.startswith("ch:"):
        parts = data.split(":")
        act = parts[1]
        if act == "add":
            context.user_data["mode"] = "setchannel"
            await q_.answer()
            await bot.send_message(chat_id, T(lang, "ch_ask"))
            return
        try:
            doc = CHANNELS.find_one({"_id": ObjectId(parts[2]), "uid": uid})
        except Exception:
            doc = None
        if not doc:
            await q_.answer(T(lang, "outdated"))
            return
        if act == "d":
            CHANNELS.update_one({"_id": doc["_id"]}, {"$set": {"default": not doc.get("default", False)}})
            await q_.answer("✔")
        elif act == "x":
            CHANNELS.delete_one({"_id": doc["_id"]})
            await q_.answer(T(lang, "ch_removed"))
        text, markup = channels_view(u)
        await edit(q_, text, markup)
        return

    if data.startswith("ans:"):
        s = sessions.get(chat_id)
        if not s or not s.alive() or s.ask is None:
            await q_.answer(T(lang, "nothing"))
            return
        text = data[4:]
        label = text
        if text == "__auto__":
            # empty answer = use the default filename (the video title)
            label = s.name_default or "✔"
            text = ""
        elif text == "__skip__":
            text = ""
            label = "⏭"
        elif q_.message.reply_markup:
            for row in q_.message.reply_markup.inline_keyboard:
                for b in row:
                    if b.callback_data == data:
                        label = b.text
        await q_.answer(label[:150])
        note_answer(s, text, label)
        await feed(s, text)
        s.markup = None
        await update_status(bot, chat_id, s, force=True)
        return

    if data.startswith("set:"):
        key = data[4:]
        if key not in CHOICES:
            await q_.answer()
            return
        st = get_settings(uid)
        vals = CHOICES[key]
        save_setting(uid, key, vals[(vals.index(st[key]) + 1) % len(vals)])
        text, markup = settings_view(uid)
        await q_.answer()
        await edit(q_, text, markup)
        return

    if data == "close":
        await q_.answer()
        try:
            await q_.message.delete()
        except Exception:
            pass
        return

    if data.startswith("menu:"):
        await q_.answer()
        what = data[5:]
        if what == "settings":
            text, markup = settings_view(uid)
        elif what == "files":
            text, markup = files_view(chat_id, u)
        elif what == "history":
            text, markup = history_view(u)
        elif what == "me":
            text, markup = profile_view(u)
        elif what == "pin":
            context.user_data["mode"] = "setpin"
            text, markup = T(lang, "setpin_ask"), None
        elif what == "channel":
            text, markup = channels_view(u)
        elif what == "support":
            if SUPPORT_ID:
                link = f"tg://user?id={SUPPORT_ID}"
                text, markup = T(lang, "support", link=link, sid=SUPPORT_ID), None
            else:
                text, markup = T(lang, "support_none"), None
        else:
            text, markup = T(lang, "help") + (ADMIN_HELP if is_admin(u) else ""), None
        await bot.send_message(chat_id, text, reply_markup=markup)
        return

    if data.startswith("h:"):
        parts = data.split(":")
        if parts[1] == "c":
            HIST.delete_many({"uid": uid})
            await q_.answer(T(lang, "hist_cleared"))
            await edit(q_, T(lang, "hist_empty"), None)
            return
        if parts[1] in ("r", "p"):
            try:
                row = HIST.find_one({"_id": ObjectId(parts[2]), "uid": uid})
            except Exception:
                row = None
            if not row or not row.get("url"):
                await q_.answer(T(lang, "outdated"))
                return
            await q_.answer()
            if parts[1] == "p":             # open the panel again to change quality
                url = row["url"].split("#")[0]
                if not await check_url(u, url):
                    spawn(linkpanel.open_link(bot, linkpanel.new_panel(chat_id, uid, url)))
                return
            await submit(bot, chat_id, u, [redo_url(row)],
                         lambda t: bot.send_message(chat_id, t))
            return

    if data.startswith("fp:"):
        text, markup = files_view(chat_id, u, int(data[3:]))
        await q_.answer()
        await edit(q_, text, markup)
        return

    if data == "f:da":
        await q_.answer()
        await edit(q_, T(lang, "del_all_sure"), InlineKeyboardMarkup([[
            InlineKeyboardButton(T(lang, "yes_del"), callback_data="f:da2"),
            InlineKeyboardButton(T(lang, "close"), callback_data="close"),
        ]]))
        return

    if data == "f:da2":
        for d in list_user_files(uid):
            try:
                Path(d["path"]).unlink()
            except Exception:
                pass
        FILES.delete_many({"uid": uid})
        await q_.answer(T(lang, "deleted"))
        text, markup = files_view(chat_id, u)
        await edit(q_, text, markup)
        return

    if data.startswith("f:"):
        try:
            _, act, idx = data.split(":")
            idx = int(idx)
            doc = listings.get(chat_id, [])[idx]
            path = Path(doc["path"])
        except Exception:
            await q_.answer(T(lang, "outdated"))
            return
        if not path.exists():
            FILES.delete_one({"_id": doc["_id"]})
            await q_.answer(T(lang, "gone"))
            return

        if act == "d":
            try:
                path.unlink()
            except Exception as e:
                await q_.answer(str(e)[:150])
                return
            FILES.delete_one({"_id": doc["_id"]})
            await q_.answer(T(lang, "deleted"))
            text, markup = files_view(chat_id, u, idx // PAGE)
            await edit(q_, text, markup)
            return

        if chat_id in sessions:
            await q_.answer(T(lang, "busy_job"))
            return
        await q_.answer(T(lang, "working"))
        action = {"p": None, "c": "compress", "s": "split", "a": "audio"}.get(act)
        start_file_job(bot, chat_id, u, path, action)
        return

    await q_.answer()


async def on_error(update, context):
    print("Error:", context.error)


async def post_init(app: Application):
    global JOB_SEM
    JOB_SEM = asyncio.Semaphore(MAX_JOBS)
    spawn(cleanup_loop())
    fa = DEFAULT_LANG == "fa"
    await app.bot.set_my_commands([
        BotCommand("start", "شروع" if fa else "Start"),
        BotCommand("me", "پروفایل و مصرف" if fa else "Profile and usage"),
        BotCommand("settings", "تنظیمات" if fa else "Options"),
        BotCommand("files", "فایل‌های ذخیره‌شده" if fa else "Saved files"),
        BotCommand("history", "تاریخچه دانلود" if fa else "Download history"),
        BotCommand("queue", "نمایش صف" if fa else "Show the queue"),
        BotCommand("add", "افزودن لینک به صف" if fa else "Add a link to the queue"),
        BotCommand("clearqueue", "خالی کردن صف" if fa else "Empty the queue"),
        BotCommand("cancel", "لغو کار فعلی" if fa else "Cancel the current job"),
        BotCommand("channels", "کانال‌ها و گروه‌ها" if fa else "Channels and groups"),
        BotCommand("special", "بخش ویژه" if fa else "Special area"),
        BotCommand("support", "پشتیبانی" if fa else "Support"),
        BotCommand("pin", "تنظیم رمز PIN" if fa else "Set a PIN lock"),
        BotCommand("lock", "قفل فوری" if fa else "Lock now"),
        BotCommand("help", "راهنما" if fa else "Help"),
    ])


def main():
    if not BOT_TOKEN:
        print("Set the BOT_TOKEN environment variable first.")
        return
    if not ADMINS:
        print("Set ADMIN_IDS (your numeric Telegram ID) first, otherwise nobody can manage the bot.")
        return

    try:
        init_db()
    except Exception as e:
        print("Cannot connect to MongoDB:", e)
        print("Check that MongoDB is running and MONGO_URI is correct:", MONGO_URI)
        return

    shutil.rmtree(JOBS_DIR, ignore_errors=True)
    JOBS_DIR.mkdir(exist_ok=True)
    DOWNLOADS_DIR.mkdir(exist_ok=True)
    migrate_sqlite()
    sync_files()
    setup_ffmpeg()
    linkpanel.init(sys.modules[__name__])
    linkpanel.init(sys.modules[__name__])
    import ytplan                          
    ytplan.init(sys.modules[__name__])
    import insta, vip
    insta.init(sys.modules[__name__])
    vip.init(sys.modules[__name__])
    import extras
    extras.init(sys.modules[__name__])
    import guard
    guard.init(sys.modules[__name__])
    print("MongoDB:", MONGO_URI, "| db:", MONGO_DB)
    print("ffmpeg:", FFMPEG or "NOT FOUND (compress/split/audio disabled)")
    print("Downloads folder:", DOWNLOADS_DIR)
    print("Admins:", sorted(ADMINS), "| registration:", REGISTRATION)

    builder = (
        Application.builder().token(BOT_TOKEN).post_init(post_init)
        .connect_timeout(30).read_timeout(30)
        .get_updates_connect_timeout(30).get_updates_read_timeout(30)
    )
    proxy = os.environ.get("TG_PROXY", "")
    if proxy:
        builder = builder.proxy(proxy).get_updates_proxy(proxy)
    app = builder.build()
    for name, fn in [
        ("start", cmd_start), ("help", cmd_help), ("me", cmd_me),
        ("settings", cmd_settings), ("files", cmd_files), ("history", cmd_history),
        ("queue", cmd_queue), ("clearqueue", cmd_clearqueue), ("add", cmd_add),
        ("cancel", cmd_cancel), ("pin", cmd_pin), ("removepin", cmd_removepin),
        ("lock", cmd_lock), ("redeem", cmd_redeem),
        ("support", cmd_support), ("channels", cmd_channels), ("channel", cmd_channels),
        ("admin", cmd_admin), ("user", cmd_user), ("approve", cmd_approve),
        ("ban", cmd_ban), ("unban", cmd_unban), ("setlimit", cmd_setlimit),
        ("invite", cmd_invite), ("broadcast", cmd_broadcast),
        ("special", cmd_special), ("adult", cmd_adult), ("unadult", cmd_unadult),
    ]:
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler((filters.TEXT | filters.FORWARDED) & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    vip.register(app)
    extras.register(app)
    app.run_polling(bootstrap_retries=-1)


if __name__ == "__main__":
    main()
