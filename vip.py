"""vip.py — اشتراک VIP: سهمیه رایگان یوتیوب، پلن‌ها، پرداخت، انقضا و یادآوری.
متغیرها: YT_FREE_DAILY=2  YT_FREE_MB=500  VIP_PLANS=30:150,90:400 (روز:ستاره)
VIP_CARD (شماره کارت و نام)  VIP_CARD_PRICES (متن قیمت تومانی)"""
import asyncio
import os
import time

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup, LabeledPrice
from telegram.ext import (ApplicationHandlerStop, CallbackQueryHandler, CommandHandler,
                          MessageHandler, PreCheckoutQueryHandler, filters)

import ytplan

B = None
_orig = {}
FREE_MB = int(os.environ.get("YT_FREE_MB", "500"))
PLANS = {int(d): int(s) for d, s in
         (x.split(":") for x in os.environ.get("VIP_PLANS", "30:150,90:400").split(","))}
CARD = os.environ.get("VIP_CARD", "")
CARD_PRICES = os.environ.get("VIP_CARD_PRICES", "")


def pays():
    return B.MDB["vip_pay"]


def day_fmt(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def used_bytes(uid):
    return int(B.kv_get(f"yt_bytes:{uid}:{B.today()}", 0))


def upsell():
    return Markup([[Btn("⭐ خرید VIP", callback_data="vip:menu")]])


# ------------------------------ عضویت ------------------------------

def get_user(uid):
    u = _orig["get_user"](uid)
    if u and u["role"] == "vip" and u.get("vip_until") and u["vip_until"] < time.time():
        B.USERS.update_one({"_id": uid}, {"$set": {"role": "user"}, "$unset": {"vip_until": ""}})
        u["role"] = "user"
    return u


def grant(uid, days):
    u = B.get_user(uid)
    if u["role"] == "admin":
        return time.time()
    until = int(max(time.time(), u.get("vip_until") or 0) + days * 86400)
    B.upd(uid, role="vip", vip_until=until, vip_warned=0)
    return until


def view(u):
    free = (f"🆓 رایگان: روزی {ytplan.FREE_DAILY} ویدیوی یوتیوب، تا {FREE_MB}MB، "
            f"کیفیت {ytplan.FREE_HEIGHT}p")
    perks = ("⭐ VIP: همه‌ی کیفیت‌ها، MP3 و سایر فرمت‌ها، برش، زیرنویس، پلی‌لیست، "
             "چند لینک و سقف ۳ برابر")
    if u["role"] in ("vip", "admin"):
        state = "✅ اشتراک فعال" + (f" تا {day_fmt(u['vip_until'])}" if u.get("vip_until") else " (دائمی)")
    else:
        left = max(0, ytplan.FREE_DAILY - ytplan.used("dl", u["uid"]))
        mb = max(0, FREE_MB - used_bytes(u["uid"]) // 1048576)
        state = f"باقی‌مانده امروز: {left} ویدیو، {mb}MB"
    rows = [[Btn(f"⭐ {d} روز — {s} Stars", callback_data=f"vip:stars:{d}")] for d, s in PLANS.items()]
    if CARD:
        rows.append([Btn("💳 کارت به کارت", callback_data="vip:card")])
    return f"{free}\n\n{perks}\n\n{state}", Markup(rows)


# ------------------------------ دکمه‌ی منو ------------------------------

def with_button(markup, lang):
    label = "⭐ خرید اشتراک VIP" if lang == "fa" else "⭐ Get VIP"
    return Markup([[Btn(label, callback_data="vip:menu")], *markup.inline_keyboard])


def start_view(lang):
    text, markup = _orig["start_view"](lang)
    return text, with_button(markup, lang)


def profile_view(u):
    text, markup = _orig["profile_view"](u)
    return text, with_button(markup, B.ulang(u))


# ------------------------------ سهمیه ------------------------------

async def submit(bot, chat_id, u, urls, reply):
    if (not ytplan.is_vip(u["uid"]) and any(ytplan.is_yt(x) for x in urls)
            and (used_bytes(u["uid"]) >= FREE_MB * 1048576
                 or ytplan.used("dl", u["uid"]) >= ytplan.FREE_DAILY)):
        await bot.send_message(chat_id, "📊 سهمیه رایگان یوتیوب امروز تمام شد.\nبا VIP ادامه بده 👇",
                               reply_markup=upsell())
        return
    return await _orig["submit"](bot, chat_id, u, urls, reply)


async def process_file(bot, chat_id, s, f, st, **kw):
    free = s.url and ytplan.is_yt(s.url) and not ytplan.is_vip(s.uid)
    if not free:
        return await _orig["process_file"](bot, chat_id, s, f, st, **kw)
    size = f.stat().st_size
    if used_bytes(s.uid) + size > FREE_MB * 1048576:
        await bot.send_message(chat_id, f"📦 حجم این فایل ({size // 1048576}MB) از سهمیه رایگان امروزت بیشتره.",
                               reply_markup=upsell())
        return False
    ok = await _orig["process_file"](bot, chat_id, s, f, st, **kw)
    if ok:
        B.kv_set(f"yt_bytes:{s.uid}:{B.today()}", used_bytes(s.uid) + size)
    return ok


# ------------------------------ دکمه‌ها و پرداخت ------------------------------

async def cmd_vip(update, context):
    u = await B.gate(update, context)
    if u:
        text, markup = view(u)
        await update.message.reply_text(text, reply_markup=markup)


async def on_button(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    bot, uid = context.bot, q.from_user.id
    u = B.ensure_user(q.from_user)
    if u["status"] != "active" or not u["terms"]:
        await q.answer()
        raise ApplicationHandlerStop
    act = parts[1]
    if act in ("ok", "no"):
        if u["role"] != "admin":
            await q.answer()
            raise ApplicationHandlerStop
        from bson import ObjectId
        row = pays().find_one_and_update({"_id": ObjectId(parts[2]), "status": "pending"},
                                         {"$set": {"status": act, "by": uid}})
        await q.answer("✔" if row else "قبلاً بررسی شده")
        if row:
            if act == "ok":
                msg = f"✅ VIP فعال شد تا {day_fmt(grant(row['uid'], row['days']))}"
            else:
                msg = "❌ رسید تأیید نشد. برای پیگیری: /support"
            await bot.send_message(row["uid"], msg)
            await q.edit_message_caption(caption=(q.message.caption or "") + f"\n— {act}")
    elif act == "menu":
        await q.answer()
        text, markup = view(u)
        await bot.send_message(uid, text, reply_markup=markup)
    elif act == "stars" and int(parts[2]) in PLANS:
        await q.answer()
        days = int(parts[2])
        await bot.send_invoice(uid, title=f"VIP {days} روزه", description="اشتراک VIP ربات",
                               payload=f"vip:{days}", currency="XTR", provider_token="",
                               prices=[LabeledPrice(f"VIP {days}d", PLANS[days])])
    elif act == "card" and CARD:
        await q.answer()
        rows = [[Btn(f"{d} روز", callback_data=f"vip:receipt:{d}")] for d in PLANS]
        await bot.send_message(uid, f"💳 {CARD}\n{CARD_PRICES}\n\nبعد از واریز، مدت را انتخاب کن و عکس رسید را بفرست.",
                               reply_markup=Markup(rows))
    elif act == "receipt" and int(parts[2]) in PLANS:
        await q.answer()
        context.user_data["vip_receipt"] = int(parts[2])
        await bot.send_message(uid, "📸 عکس رسید را بفرست.")
    else:
        await q.answer()
    raise ApplicationHandlerStop


async def on_photo(update, context):
    days = context.user_data.pop("vip_receipt", None)
    if not days or not await B.gate(update, context):
        return
    tu = update.effective_user
    if pays().count_documents({"uid": tu.id, "status": "pending"}):
        await update.message.reply_text("⏳ یک رسید در حال بررسی داری.")
        raise ApplicationHandlerStop
    pid = pays().insert_one({"uid": tu.id, "days": days, "status": "pending", "ts": int(time.time())}).inserted_id
    markup = Markup([[Btn("✅ تأیید", callback_data=f"vip:ok:{pid}"),
                      Btn("❌ رد", callback_data=f"vip:no:{pid}")]])
    for admin in B.ADMINS:
        try:
            await context.bot.send_photo(admin, update.message.photo[-1].file_id,
                                         caption=f"💳 {tu.full_name} ({tu.id}) — {days} روز", reply_markup=markup)
        except Exception as e:
            print("receipt:", e)
    await update.message.reply_text("✅ رسید ثبت شد و بعد از بررسی خبرت می‌کنم.")
    raise ApplicationHandlerStop


def valid(payload, amount):
    try:
        return PLANS[int(payload.split(":")[1])] == amount
    except (IndexError, KeyError, ValueError):
        return False


async def precheckout(update, context):
    q = update.pre_checkout_query
    ok = valid(q.invoice_payload, q.total_amount)
    await q.answer(ok=ok, error_message=None if ok else "پلن تغییر کرده؛ دوباره /vip را بزن.")


async def paid(update, context):
    p = update.message.successful_payment
    uid, days = update.effective_user.id, int(p.invoice_payload.split(":")[1])
    charge = p.telegram_payment_charge_id
    if pays().find_one({"_id": charge}):
        return
    until = grant(uid, days)
    pays().insert_one({"_id": charge, "uid": uid, "days": days, "stars": p.total_amount,
                       "status": "ok", "ts": int(time.time())})
    await update.message.reply_text(f"🎉 VIP فعال شد تا {day_fmt(until)}")


# ------------------------------ مدیر ------------------------------

async def cmd_admin(update, context):
    """/setvip ID DAYS  |  /revoke ID  |  /vips"""
    u = await B.gate(update, context)
    if not u or u["role"] != "admin":
        return
    cmd = update.message.text.split()[0][1:].split("@")[0].lower()
    if cmd == "vips":
        lines = [f"{d['_id']} {d.get('name', '')} — " +
                 (day_fmt(d["vip_until"]) if d.get("vip_until") else "دائمی")
                 for d in B.USERS.find({"role": "vip"}).limit(50)]
        text = "\n".join(lines) or "کاربر VIP نداریم."
    else:
        try:
            uid = int(context.args[0])
            target = B.get_user(uid)
            if not target or target["role"] == "admin":
                raise ValueError
            if cmd == "setvip":
                text = f"✅ VIP تا {day_fmt(grant(uid, int(context.args[1])))}"
            else:
                B.USERS.update_one({"_id": uid}, {"$set": {"role": "user"}, "$unset": {"vip_until": ""}})
                text = "✅ لغو شد."
        except (IndexError, ValueError):
            text = "استفاده: /setvip شناسه روز  •  /revoke شناسه"
    await update.message.reply_text(text)


async def reminders(bot):
    while True:
        try:
            soon = time.time() + 3 * 86400
            for d in list(B.USERS.find({"role": "vip", "vip_until": {"$lt": soon}, "vip_warned": {"$ne": 1}})):
                if d["vip_until"] > time.time():
                    B.upd(d["_id"], vip_warned=1)
                    try:
                        await bot.send_message(d["_id"], f"⏰ اشتراک VIP تا {day_fmt(d['vip_until'])} اعتبار دارد.",
                                               reply_markup=upsell())
                    except Exception:
                        pass
        except Exception as e:
            print("vip reminders:", e)
        await asyncio.sleep(3600)


# ------------------------------ اتصال ------------------------------

def init(bot_module):
    global B
    B = bot_module
    ytplan.FREE_DAILY = int(os.environ.get("YT_FREE_DAILY", "2"))
    ytplan.VIP_MSG = "🔒 مخصوص کاربران VIP است. برای خرید: /vip"
    for name in ("get_user", "submit", "process_file", "start_view", "profile_view"):
        _orig[name] = getattr(B, name)
        setattr(B, name, globals()[name])


def register(app):
    """قبل از app.run_polling صدا زده شود. گروه -1 یعنی قبل از هندلرهای اصلی."""
    app.add_handler(CommandHandler("vip", cmd_vip), group=-1)
    app.add_handler(CommandHandler("paysupport", B.cmd_support), group=-1)
    app.add_handler(CommandHandler(["setvip", "revoke", "vips"], cmd_admin), group=-1)
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^vip:"), group=-1)
    app.add_handler(PreCheckoutQueryHandler(precheckout), group=-1)
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, paid), group=-1)
    app.add_handler(MessageHandler(filters.PHOTO & filters.ChatType.PRIVATE, on_photo), group=-1)
    old = app.post_init

    async def post_init(a):
        await old(a)
        B.spawn(reminders(a.bot))

    app.post_init = post_init
