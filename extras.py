"""extras.py — عضویت اجباری، منوی تک‌پیامی، تنظیمات خلوت.
کنار bot.py قرار بگیرد. بعد از vip.init صدا زده شود (راهنما پایین گفت‌وگو)."""
import time
from urllib.parse import parse_qs, urlparse

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup
from telegram.ext import (ApplicationHandlerStop, CallbackQueryHandler, CommandHandler,
                          MessageHandler, filters)

B = None
_orig = {}
SCREEN = {}        # chat_id -> message_id منوی فعلی
JOINED = {}        # uid -> زمان آخرین تأیید عضویت
WARNED = {}        # chat_id کانال -> زمان آخرین هشدار به مدیر
CACHE = 300        # ثانیه
VISIBLE = ("quality", "send_as", "dest", "lang")   # تنظیماتی که می‌مانند

SETTINGS_TEXT = (
    "⚙️ تنظیمات (روی هر دکمه بزنید تا عوض شود)\n\n"
    "🎯 کیفیت: انتخاب خودکار به‌جای پرسیدن\n"
    "📤 ارسال به صورت: ویدیو، فایل یا صدا\n"
    "📡 مقصد ارسال: ربات یا کانال‌های شما\n"
    "🌐 زبان ربات",
    "⚙️ Settings (tap to change)\n\n"
    "🎯 Quality\n📤 Send as\n📡 Destination\n🌐 Language",
)


# ------------------------------ تک‌پیام ------------------------------

async def drop(bot, chat_id):
    mid = SCREEN.pop(chat_id, None)
    if mid:
        try:
            await bot.delete_message(chat_id, mid)
        except Exception:
            pass


async def show(bot, chat_id, text, markup=None, msg=None):
    """اگر از دکمه آمده، همان پیام ویرایش می‌شود؛ وگرنه منوی قبلی پاک می‌شود."""
    if msg is not None and msg.text:
        try:
            await msg.edit_text(text, reply_markup=markup)
            SCREEN[chat_id] = msg.message_id
            return
        except Exception as e:
            if "not modified" in str(e).lower():
                return
    if msg is not None:
        try:
            await msg.delete()
        except Exception:
            pass
    await drop(bot, chat_id)
    sent = await bot.send_message(chat_id, text, reply_markup=markup)
    SCREEN[chat_id] = sent.message_id


def with_back(markup):
    rows = list(markup.inline_keyboard) if markup else []
    rows.append([Btn("⬅️ منوی اصلی", callback_data="nav:home")])
    return Markup(rows)


def settings_view(uid):
    lang = B.ulang(B.get_user(uid))
    st = B.get_settings(uid)
    rows = [[Btn(f"{B.pick(B.TITLES[k], lang)}: {B.pick(B.VALUES[k][st[k]], lang)}",
                 callback_data=f"set:{k}")] for k in VISIBLE]
    rows.append([Btn(B.T(lang, "b_channels"), callback_data="menu:channel")])
    return B.pick(SETTINGS_TEXT, lang), with_back(Markup(rows))


def get_settings(uid):
    st = _orig["get_settings"](uid)
    for k in B.DEFAULTS:
        if k not in VISIBLE:
            st[k] = B.DEFAULTS[k]      # مقدار قدیمیِ گزینه‌های حذف‌شده اثر ندارد
    return st


def channels_view(u):
    text, markup = _orig["channels_view"](u)
    return text, with_back(markup)


def files_view(chat_id, u, page=0):
    text, markup = _orig["files_view"](chat_id, u, page)
    return text, with_back(markup)


def history_view(u):
    text, markup = _orig["history_view"](u)
    return text, with_back(markup)


def profile_view(u):
    text, markup = _orig["profile_view"](u)
    return text, with_back(markup)


def view_of(what, chat_id, u):
    lang = B.ulang(u)
    if what == "settings":
        return B.settings_view(u["uid"])
    if what == "files":
        return B.files_view(chat_id, u)
    if what == "history":
        return B.history_view(u)
    if what == "me":
        return B.profile_view(u)
    if what == "channel":
        return B.channels_view(u)
    if what == "pin":
        return B.T(lang, "setpin_ask"), with_back(None)
    if what == "support":
        if not B.SUPPORT_ID:
            return B.T(lang, "support_none"), with_back(None)
        return B.T(lang, "support", link=f"tg://user?id={B.SUPPORT_ID}",
                   sid=B.SUPPORT_ID), with_back(None)
    return B.T(lang, "help") + (B.ADMIN_HELP if B.is_admin(u) else ""), with_back(None)


def command(what):
    async def run(update, context):
        if what == "channel" and context.args:      # /channels @name مثل قبل
            return await _orig["cmd_channels"](update, context)
        u = await B.gate(update, context)
        if not u:
            return
        chat_id = update.effective_chat.id
        try:
            await update.message.delete()
        except Exception:
            pass
        await show(context.bot, chat_id, *view_of(what, chat_id, u))
    return run


async def cmd_start(update, context):
    tu, chat = update.effective_user, update.effective_chat
    if not tu or chat.type != "private":
        return
    u = B.ensure_user(tu)
    if context.args and u["terms"] and u["status"] in ("new", "pending"):
        B.redeem(u["uid"], " ".join(context.args))
    u = await B.gate(update, context)
    if not u:
        return
    B.SITE_MODE.pop(chat.id, None)
    context.user_data.pop("mode", None)
    context.user_data.pop("fj_add", None)
    await show(context.bot, chat.id, *B.start_view(B.ulang(u)))


# ------------------------------ عضویت اجباری ------------------------------

def channels():
    return B.kv_get("fj_channels", []) or []


async def missing(bot, uid, fresh=False):
    chs = channels()
    if not chs or (not fresh and time.time() - JOINED.get(uid, 0) < CACHE):
        return []
    out = []
    for c in chs:
        try:
            m = await bot.get_chat_member(c["chat_id"], uid)
            inside = m.status in ("creator", "administrator", "member") or (
                m.status == "restricted" and getattr(m, "is_member", False))
            if not inside:
                out.append(c)
        except Exception as e:
            # اگر ربات نتواند بررسی کند، کاربران قفل نشوند؛ مدیر خبردار شود
            print("force join:", c["title"], e)
            if time.time() - WARNED.get(c["chat_id"], 0) > 3600:
                WARNED[c["chat_id"]] = time.time()
                await B.notify_admins(bot, f"⚠️ بررسی عضویت «{c['title']}» ممکن نیست. "
                                           "ربات هنوز ادمین آن کانال است؟")
    if not out:
        JOINED[uid] = time.time()
    else:
        JOINED.pop(uid, None)
    return out


def join_view(chs):
    rows = [[Btn("📢 " + c["title"], url=c["url"])] for c in chs]
    rows.append([Btn("✅ عضو شدم", callback_data="fj:check")])
    return "برای استفاده از ربات باید در کانال‌های زیر عضو شوید:", Markup(rows)


async def gate(update, context):
    u = await _orig["gate"](update, context)
    if not u or u["role"] == "admin":
        return u
    chs = await missing(context.bot, u["uid"])
    if chs:
        q = update.callback_query
        await show(context.bot, update.effective_chat.id, *join_view(chs),
                   msg=q.message if q else None)
        return None
    return u


def admin_panel():
    chs = channels()
    text = (f"📢 عضویت اجباری ({len(chs)} کانال/گروه)\n\nربات باید ادمین باشد. "
            "ادمین‌های ربات از عضویت معافند؛ با اکانت دیگری تست کنید.\n"
            "برای گروه: داخل همان گروه /join بزنید.")
    rows = [[Btn("🗑 " + c["title"], callback_data=f"fj:del:{c['chat_id']}")] for c in chs]
    rows.append([Btn("➕ افزودن کانال/گروه", callback_data="fj:add")])
    rows.append([Btn("🔍 تست", callback_data="fj:test"),
                 Btn("👀 دید کاربر", callback_data="fj:preview")])
    rows.append([Btn("⬅️ پنل مدیریت", callback_data="adm:stats")])
    return text, Markup(rows)


def admin_view():
    text, markup = _orig["admin_view"]()
    rows = list(markup.inline_keyboard)
    rows.insert(-1, [Btn("📢 عضویت اجباری", callback_data="fj:admin")])
    return text, Markup(rows)


async def on_fj(update, context):
    q = update.callback_query
    bot, chat_id = context.bot, q.message.chat_id
    u = B.ensure_user(q.from_user)
    if u["status"] != "active" or not u["terms"]:
        await q.answer()
        raise ApplicationHandlerStop
    act = q.data.split(":")[1]
    if act == "check":
        chs = await missing(bot, u["uid"], fresh=True)
        if chs:
            await q.answer("هنوز در همه‌ی کانال‌ها عضو نشده‌اید.", show_alert=True)
            await show(bot, chat_id, *join_view(chs), msg=q.message)
        else:
            await q.answer("✅")
            await show(bot, chat_id, *B.start_view(B.ulang(u)), msg=q.message)
    elif u["role"] == "admin":
        await q.answer()
        back = Markup([[Btn("⬅️ برگشت", callback_data="fj:admin")]])
        if act == "test":
            await show(bot, chat_id, await diagnose(bot), back, msg=q.message)
        elif act == "preview":
            text, markup = join_view(channels())
            rows = list(markup.inline_keyboard)[:-1] + list(back.inline_keyboard)
            await show(bot, chat_id, text, Markup(rows), msg=q.message)
        elif act == "add":
            context.user_data["fj_add"] = True
            await show(bot, chat_id, "یوزرنیم کانال (@name) یا آیدی آن را بفرستید، "
                       "یا یک پست از کانال فوروارد کنید.",
                       Markup([[Btn("⬅️ برگشت", callback_data="fj:admin")]]), msg=q.message)
        else:
            context.user_data.pop("fj_add", None)
            if act == "del":
                cid = int(q.data.split(":")[2])
                B.kv_set("fj_channels", [c for c in channels() if c["chat_id"] != cid])
                JOINED.clear()
            await show(bot, chat_id, *admin_panel(), msg=q.message)
    else:
        await q.answer()
    raise ApplicationHandlerStop


async def add_channel(bot, ref):
    """متن نتیجه را برمی‌گرداند."""
    try:
        chat = await bot.get_chat(ref)
        me = await bot.get_chat_member(chat.id, bot.id)
        if me.status not in ("administrator", "creator"):
            return "❌ اول ربات را ادمین کانال کنید."
        if chat.username:
            url = "https://t.me/" + chat.username
        else:
            url = (await bot.create_chat_invite_link(chat.id)).invite_link
    except Exception as e:
        return f"❌ اضافه نشد: {str(e)[:150]}"
    rest = [c for c in channels() if c["chat_id"] != chat.id]
    B.kv_set("fj_channels", rest + [{"chat_id": chat.id, "title": chat.title[:40], "url": url}])
    JOINED.clear()
    return f"✅ «{chat.title}» اضافه شد."


async def on_add_text(update, context):
    if not context.user_data.get("fj_add"):
        return                                   # پیام عادی؛ مسیر قبلی ادامه دارد
    u = await B.gate(update, context)
    if not u or u["role"] != "admin":
        return
    context.user_data.pop("fj_add", None)
    msg = update.message
    ref = B.fwd_chat_id(msg)
    if ref is None:
        ref = B.parse_chat_ref(msg.text or "")
    result = await add_channel(context.bot, ref) if ref is not None else "❌ کانال شناخته نشد."
    try:
        await msg.delete()
    except Exception:
        pass
    text, markup = admin_panel()
    await show(context.bot, msg.chat_id, result + "\n\n" + text, markup)
    raise ApplicationHandlerStop


async def diagnose(bot):
    if not channels():
        return "هیچ کانالی ثبت نشده؛ برای همین به کاربر چیزی نشان داده نمی‌شود."
    lines = []
    for c in channels():
        try:
            me = await bot.get_chat_member(c["chat_id"], bot.id)
            ok = me.status in ("administrator", "creator")
            lines.append(("✅ " if ok else "❌ ربات ادمین نیست: ") + c["title"])
        except Exception as e:
            lines.append(f"❌ {c['title']}: {str(e)[:100]}")
    return "\n".join(lines)


async def cmd_join(update, context):
    chat = update.effective_chat
    if chat.type in ("group", "supergroup"):     # افزودن همین گروه
        if update.effective_user.id in B.ADMINS:
            result = await add_channel(context.bot, chat.id)
            await context.bot.send_message(update.effective_user.id, result)
        raise ApplicationHandlerStop
    u = await B.gate(update, context)
    if u and u["role"] == "admin":
        await show(context.bot, update.effective_chat.id, *admin_panel())


# ------------------------------ دکمه‌ها و پیام‌ها ------------------------------

async def on_vip_menu(update, context):
    import vip
    q = update.callback_query
    u = await B.gate(update, context)
    await q.answer()
    if u:
        text, markup = vip.view(u)
        msg = q.message if q.message.text else None
        if msg is None:                          # دکمه زیر پنل عکس‌دار: پنل بماند
            await context.bot.send_message(q.message.chat_id, text, reply_markup=with_back(markup))
        else:
            await show(context.bot, q.message.chat_id, text, with_back(markup), msg=msg)
    raise ApplicationHandlerStop


async def on_button(update, context):
    q = update.callback_query
    data = q.data or ""
    if not q.message or update.effective_chat.type != "private":
        return await _orig["on_button"](update, context)
    chat_id, bot = q.message.chat_id, context.bot

    if data == "terms:ok":
        u = B.ensure_user(q.from_user)
        if u["status"] == "active":
            B.upd(u["uid"], terms=1)
            await q.answer()
            chs = [] if u["role"] == "admin" else await missing(bot, u["uid"], fresh=True)
            view = join_view(chs) if chs else B.start_view(B.ulang(u))
            await show(bot, chat_id, *view, msg=q.message)
            return
        return await _orig["on_button"](update, context)

    if data == "nav:home" or data.startswith(("menu:", "site:")) or data == "special:open":
        u = await B.gate(update, context)
        if not u:
            await q.answer()
            return
        lang = B.ulang(u)
        context.user_data.pop("mode", None)
        if data == "nav:home":
            B.SITE_MODE.pop(chat_id, None)
            view = B.start_view(lang)
        elif data.startswith("menu:"):
            what = data[5:]
            if what == "pin":
                context.user_data["mode"] = "setpin"
            view = view_of(what, chat_id, u)
        elif data.startswith("site:"):
            key = data[5:]
            if key in ("ph", "bg") and not B.has_adult(u):
                await q.answer(B.T(lang, "adult_locked"), show_alert=True)
                return
            B.SITE_MODE[chat_id] = key
            view = B.T(lang, "site_" + key), with_back(None)
        elif B.has_adult(u):
            view = B.T(lang, "sp_head"), with_back(None)
        else:
            now = int(time.time())
            if not B.ADULT_PASSWORD:
                view = B.T(lang, "sp_nopw"), with_back(None)
            elif u["adult_locked"] > now:
                view = B.T(lang, "sp_lock", m=(u["adult_locked"] - now) // 60 + 1), with_back(None)
            else:
                context.user_data["mode"] = "adultpw"
                view = B.T(lang, "sp_ask"), with_back(None)
        await q.answer()
        await show(bot, chat_id, *view, msg=q.message)
        return

    was_busy = chat_id in B.sessions
    await _orig["on_button"](update, context)
    # بعد از «شروع دانلود» پنل پاک می‌شود و فقط پیام وضعیت می‌ماند
    if data.startswith("lp:") and data.endswith(":go") and not was_busy and chat_id in B.sessions:
        try:
            await q.message.delete()
        except Exception:
            pass


async def on_text(update, context):
    msg = update.message
    if msg and B.extract_urls(msg.text or msg.caption or ""):
        await drop(context.bot, msg.chat_id)     # منوی قبلی جمع شود
    await _orig["on_text"](update, context)


async def on_admin(q, context, parts):
    if parts[1] == "vip":
        # رفع باگ: تاریخ انقضای قدیمی، VIP دستی را فوراً لغو می‌کرد
        B.USERS.update_one({"_id": int(parts[2])}, {"$unset": {"vip_until": ""}})
    await _orig["on_admin"](q, context, parts)


# ------------------------------ امنیت ------------------------------

async def check_url(u, url):
    """ربات با کوکی صاحبش کار می‌کند؛ لیست‌های شخصی او نباید باز شود."""
    if u["role"] != "admin":
        p = urlparse(url)
        lst = (parse_qs(p.query).get("list") or [""])[0].upper()
        if lst in ("WL", "LL", "LM", "HL") or lst.startswith("VLWL") or p.path.startswith("/feed"):
            return "blocked"
    return await _orig["check_url"](u, url)


# ------------------------------ اتصال ------------------------------

def init(bot_module):
    global B
    B = bot_module
    for name in ("gate", "get_settings", "channels_view", "files_view", "history_view",
                 "profile_view", "admin_view", "on_button", "on_text", "on_admin",
                 "cmd_channels", "check_url"):
        _orig[name] = getattr(B, name)
        if name != "cmd_channels":
            setattr(B, name, globals()[name])
    B.settings_view = settings_view
    B.cmd_start = cmd_start
    for name, what in (("cmd_help", "help"), ("cmd_me", "me"), ("cmd_settings", "settings"),
                       ("cmd_files", "files"), ("cmd_history", "history"),
                       ("cmd_channels", "channel")):
        setattr(B, name, command(what))


def register(app):
    app.add_handler(CommandHandler("join", cmd_join), group=-2)
    app.add_handler(CallbackQueryHandler(on_fj, pattern=r"^fj:"), group=-2)
    app.add_handler(CallbackQueryHandler(on_vip_menu, pattern=r"^vip:menu$"), group=-2)
    app.add_handler(MessageHandler((filters.TEXT | filters.FORWARDED) & ~filters.COMMAND,
                                   on_add_text), group=-2)
