"""
Run once next to bot.py:   python patch_bot.py
Makes a backup (bot.py.bak) and applies the remaining changes:
  1. fixes the broken `continue` in process_parts (removes debug print)
  2. /start clears the site lock and any pending options menu
  3. on_text rejects links that do not match the selected site (YouTube / Instagram / TikTok ...)
  4. submit() shows the per-link options menu (normal / audio only / time range / subtitles)
  5. on_button handles the opt:* buttons
"""
import re
import shutil
import sys
from pathlib import Path

path = Path(__file__).resolve().parent / "bot.py"
if not path.exists():
    sys.exit("bot.py not found next to this script.")

src = path.read_text(encoding="utf-8")
if 'data.startswith("opt:")' in src:
    sys.exit("Already patched.")

shutil.copy(path, str(path) + ".bak")


def must_replace(text, old, new, label):
    if old not in text:
        sys.exit(f"[FAILED] could not find the place for: {label}")
    return text.replace(old, new, 1)


# 1. broken debug print / commented continue ---------------------------------
src, n = re.subn(
    r'if not part:\n\s*print\("\[DL\]", part\)[^\n]*\n\s*# continue',
    "if not part:\n            continue",
    src,
    count=1,
)
if n == 0 and "if not part:\n            continue" not in src:
    sys.exit("[FAILED] process_parts block not recognised")

# 2. /start resets --------------------------------------------------------------
src = must_replace(
    src,
    "    text, markup = start_view(ulang(u))\n    await update.message.reply_text(text, reply_markup=markup)",
    "    SITE_MODE.pop(update.effective_chat.id, None)\n"
    "    PENDING.pop(update.effective_chat.id, None)\n"
    "    text, markup = start_view(ulang(u))\n"
    "    await update.message.reply_text(text, reply_markup=markup)",
    "cmd_start",
)

# 3. site lock in on_text ---------------------------------------------------------
src = must_replace(
    src,
    "    urls = extract_urls(text)\n    s = sessions.get(chat_id)\n",
    '''    urls = extract_urls(text)
    mode_ = SITE_MODE.get(chat_id)
    if urls and mode_ and chat_id not in HLS_TOOL:
        bad = [x for x in urls
               if not any(h in (urlparse(x).hostname or "").lower() for h in SITE_HOSTS[mode_])]
        if bad:
            await msg.reply_text(T(lang, "site_wrong", s=mode_.upper()))
            return
    s = sessions.get(chat_id)
''',
    "on_text site lock",
)

# 4. options menu in submit ---------------------------------------------------------
src = must_replace(
    src,
    "    if chat_id not in sessions:\n"
    "        err = try_start(bot, chat_id, u)\n"
    "        if err:\n"
    "            await reply(err)\n"
    "            return\n"
    "        first, good = good[0], good[1:]\n",
    '''    if chat_id not in sessions:
        host_ = (urlparse(good[0]).hostname or "").lower()
        generic_ = not any(k in host_ for k in ("instagram", "instagr.am", "tiktok", "pornhub", "beeg"))
        if generic_ and not hls_tool and len(good) == 1:
            PENDING[chat_id] = (uid, good[0])
            await bot.send_message(
                chat_id,
                T(lang, "opt_head") + "\\n" + good[0][:200],
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton(T(lang, "opt_normal"), callback_data="opt:normal")],
                    [InlineKeyboardButton(T(lang, "opt_audio"), callback_data="opt:audio")],
                    [InlineKeyboardButton(T(lang, "opt_range"), callback_data="opt:range")],
                    [InlineKeyboardButton(T(lang, "opt_subs"), callback_data="opt:subs")],
                    [InlineKeyboardButton(T(lang, "close"), callback_data="opt:x")],
                ]),
            )
            return
        err = try_start(bot, chat_id, u)
        if err:
            await reply(err)
            return
        first, good = good[0], good[1:]
''',
    "submit menu",
)

# 5. opt:* buttons -------------------------------------------------------------------
src = must_replace(
    src,
    '    if data == "cancel":\n',
    '''    if data.startswith("opt:"):
        p_ = PENDING.pop(chat_id, None)
        try:
            await q_.message.delete()
        except Exception:
            pass
        mode_ = data[4:]
        if mode_ == "x":
            await q_.answer()
            return
        if not p_ or chat_id in sessions:
            await q_.answer(T(lang, "outdated"))
            return
        await q_.answer()
        err = try_start(bot, chat_id, u)
        if err:
            await bot.send_message(chat_id, err)
            return
        start_job(bot, chat_id, u, p_[1], "" if mode_ == "normal" else mode_)
        return

    if data == "cancel":
''',
    "on_button opt",
)

path.write_text(src, encoding="utf-8")
print("Done. Backup saved as bot.py.bak - restart the bot.")
