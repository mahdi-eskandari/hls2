
# import asyncio
# import re
# import yt_dlp
# import os

# from urllib.parse import urljoin, urlparse, parse_qs
# from playwright.async_api import async_playwright


# # =====================================================================
# # Beeg  (کد اصلی؛ فقط PAGE_URL از بیرون به‌عنوان آرگومان می‌آید)
# # =====================================================================

# captured = {}


# def _cookie_opts(site):
#     """اگر <site>_cookies.txt کنار فایل بود از آن استفاده می‌کند، وگرنه از Firefox."""
#     here = os.path.dirname(os.path.abspath(__file__))
#     path = os.path.join(here, f"{site}_cookies.txt")

#     if os.path.exists(path):
#         return {"cookiefile": path}

#     return {"cookiesfrombrowser": ("firefox",)}


# # =====================================================================
# # ابزارهای مشترک: حجم، مدت، نام فایل، پلی‌لیست  (بخش جدید)
# # =====================================================================

# def _fmt_size(n):
#     if not n:
#         return "?"
#     n = float(n)
#     for unit in ("B", "KB", "MB", "GB"):
#         if n < 1024 or unit == "GB":
#             return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
#         n /= 1024


# def _fmt_dur(sec):
#     if not sec:
#         return "?"
#     sec = int(sec)
#     h, r = divmod(sec, 3600)
#     m, s = divmod(r, 60)
#     return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# def _one_line(text):
#     return re.sub(r"\s+", " ", str(text or "")).strip()


# def _safe_name(text, default="video"):
#     text = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", text or "")
#     text = re.sub(r"\s+", " ", text).strip(" .")
#     return text[:100] or default


# def _ask_filename(info, fallback="video"):
#     """اسم پیش‌فرض = عنوان ویدیو. با Enter همان قبول می‌شود."""
#     default = _safe_name((info or {}).get("title"), fallback)
#     typed = input(f"Filename [{default}]: ").strip()
#     return _safe_name(typed, default) if typed else default


# def _size_by_height(info):
#     """برآورد حجم کل (ویدیو + صدا) برای هر کیفیت."""
#     fmts = info.get("formats") or []
#     duration = info.get("duration")

#     audio = max(
#         (
#             f.get("filesize") or f.get("filesize_approx") or 0
#             for f in fmts
#             if f.get("vcodec") == "none" and f.get("acodec") != "none"
#         ),
#         default=0,
#     )

#     result = {}
#     for f in fmts:
#         h = f.get("height")
#         if not h or f.get("vcodec") == "none":
#             continue

#         size = f.get("filesize") or f.get("filesize_approx")
#         if not size and f.get("tbr") and duration:
#             size = f["tbr"] * 1000 / 8 * duration
#         if not size:
#             continue

#         if f.get("acodec") == "none":
#             size += audio

#         result[h] = max(result.get(h, 0), size)

#     return result


# def _print_qualities(info, heights):
#     title = _one_line(info.get("title"))
#     print(f"\nVideo: {title}  [{_fmt_dur(info.get('duration'))}]")
#     print("\nAvailable qualities:\n")

#     sizes = _size_by_height(info)
#     for i, h in enumerate(heights, 1):
#         print(f"{i}. {h}p  ~{_fmt_size(sizes.get(h))}")


# def _hls_size(url, headers, bandwidth):
#     """برای Beeg: مدت را از پلی‌لیست کیفیت جمع می‌زند و در BANDWIDTH ضرب می‌کند."""
#     import urllib.request

#     try:
#         req = urllib.request.Request(url, headers=headers)
#         with urllib.request.urlopen(req, timeout=15) as resp:
#             txt = resp.read().decode("utf-8", "ignore")
#         dur = sum(float(x) for x in re.findall(r"#EXTINF:([\d.]+)", txt))
#         return dur * bandwidth / 8 if dur and bandwidth else None
#     except Exception:
#         return None


# def _cookie_file_only(site):
#     """فقط اگر فایل کوکی بود (بدون رفتن سراغ Firefox)."""
#     here = os.path.dirname(os.path.abspath(__file__))
#     path = os.path.join(here, f"{site}_cookies.txt")
#     return {"cookiefile": path} if os.path.exists(path) else {}


# def _parse_selection(text, n):
#     text = text.strip().lower()
#     if text in ("all", "a"):
#         return list(range(n))

#     idx = []
#     for part in text.replace(" ", "").split(","):
#         if "-" in part:
#             a, b = part.split("-", 1)
#             idx.extend(range(int(a) - 1, int(b)))
#         elif part:
#             idx.append(int(part) - 1)

#     return [i for i in dict.fromkeys(idx) if 0 <= i < n]


# def _expand_playlist(url):
#     """اگر لینک پلی‌لیست/کانال بود (یا ویدیوی یوتیوب)، لیست را نشان می‌دهد
#     و لینک‌های انتخاب‌شده را برمی‌گرداند. در غیر این صورت [url]."""
#     try:
#         limit = int(os.environ.get("DL_PLAYLIST_MAX", "50"))
#     except ValueError:
#         limit = 50

#     # DL_CHANNEL_PROMPT=0 → برای ویدیوی تکی یوتیوب سؤال «ویدیوهای کانال» پرسیده نشود
#     channel_prompt = os.environ.get("DL_CHANNEL_PROMPT", "1") != "0"

#     p = urlparse(url)
#     host = (p.hostname or "").lower()
#     path = p.path.lower()

#     is_yt = "youtube" in host or "youtu.be" in host
#     is_ph = "pornhub" in host
#     is_tt = "tiktok" in host

#     site = "youtube" if is_yt else "pornhub" if is_ph else "tiktok" if is_tt else None
#     if not site:
#         return [url]

#     target = None

#     if is_yt:
#         qs = parse_qs(p.query)
#         lst = (qs.get("list") or [""])[0]
#         has_v = "v" in qs or host.endswith("youtu.be")

#         if lst and not (lst.startswith(("RD", "UL")) and has_v) and (channel_prompt or not has_v):
#             # پلی‌لیست واقعی (میکس‌های خودکار یوتیوب نادیده گرفته می‌شوند)
#             target = "https://www.youtube.com/playlist?list=" + lst

#         elif path.startswith(("/@", "/channel/", "/c/", "/user/")):
#             # لینک مستقیم کانال
#             base = url.split("?")[0].rstrip("/")
#             base = re.sub(
#                 r"/(videos|shorts|streams|playlists|featured|about|community)$", "", base
#             )
#             target = base + "/videos"

#         elif channel_prompt and (has_v or path.startswith("/shorts/")):
#             # ویدیوی تکی: کانالش را پیدا کن و بپرس
#             try:
#                 opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
#                         **_cookie_file_only("youtube")}
#                 with yt_dlp.YoutubeDL(opts) as ydl:
#                     info = ydl.extract_info(url, download=False)

#                 channel = info.get("channel_url") or info.get("uploader_url")
#                 name = _one_line(info.get("channel") or info.get("uploader") or "channel")

#                 if channel:
#                     ans = input(f"More videos from {name[:60]}? (y/N): ").strip().lower()
#                     if ans == "y":
#                         target = channel.rstrip("/") + "/videos"
#             except Exception:
#                 pass

#     elif is_ph:
#         if any(k in path for k in ("/playlist", "/users/", "/model/", "/channels/", "/pornstar/")):
#             target = url

#     elif is_tt:
#         if path.startswith("/@") and "/video/" not in path:
#             target = url

#     if not target:
#         return [url]

#     try:
#         print("\nGetting list...")
#         opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist",
#                 "playlistend": limit, **_cookie_file_only(site)}
#         with yt_dlp.YoutubeDL(opts) as ydl:
#             info = ydl.extract_info(target, download=False)
#     except Exception as e:
#         print("Could not read the list:", e)
#         return [url]

#     entries = [e for e in (info.get("entries") or []) if e]
#     if not entries:
#         return [url]

#     print(f"\nList: {_one_line(info.get('title') or 'Playlist')[:80]} ({len(entries)} items)\n")

#     for i, e in enumerate(entries, 1):
#         t = _one_line(e.get("title") or e.get("id") or "?")
#         print(f"{i}) {t}  [{_fmt_dur(e.get('duration'))}]")

#     print("\nExamples:  3   |   1,4,7   |   2-5   |   all   |   0 = only the first link")
#     sel = input("Select videos: ").strip()

#     if sel in ("", "0"):
#         return [url]

#     try:
#         picked = _parse_selection(sel, len(entries))
#     except ValueError:
#         print("Invalid input.")
#         return []

#     if not picked:
#         print("Nothing selected.")
#         return []

#     urls = []
#     for i in picked:
#         e = entries[i]
#         u = e.get("webpage_url") or e.get("url")
#         if u and not u.startswith("http") and is_yt:
#             u = "https://www.youtube.com/watch?v=" + (e.get("id") or u)
#         if u:
#             urls.append(u)

#     return urls


# async def beeg_main(PAGE_URL):
#     captured.clear()

#     async with async_playwright() as p:
#         browser = await p.firefox.launch(headless=True)
#         context = await browser.new_context()
#         page = await context.new_page()

#         async def capture(response):
#             if ".m3u8" not in response.url.lower():
#                 return

#             if response.status != 200:
#                 return

#             try:
#                 body = await response.text()
#                 if "#EXTM3U" not in body:
#                     return

#                 headers = await response.request.all_headers()

#                 # Prefer master playlist over a single-quality playlist
#                 if (
#                     "master" not in captured
#                     or "#EXT-X-STREAM-INF" in body
#                 ):
#                     captured["master"] = response.url
#                     captured["body"] = body
#                     captured["headers"] = headers

#             except Exception:
#                 pass

#         page.on(
#             "response",
#             lambda response: asyncio.create_task(capture(response))
#         )

#         print("Opening page...")
#         await page.goto(PAGE_URL, wait_until="domcontentloaded")

#         print("\nویدئو را در Firefox پخش کن...")
#         print("در حال پیدا کردن Playlist...")

#         for _ in range(120):
#             await page.wait_for_timeout(1000)

#             if (
#                 captured.get("body")
#                 and "#EXT-X-STREAM-INF" in captured["body"]
#             ):
#                 break

#         if not captured:
#             print("هیچ Playlist پیدا نشد.")
#             await browser.close()
#             return

#         master_url = captured["master"]
#         body = captured["body"]
#         request_headers = captured["headers"]
#         page_title = await page.title()

#         await browser.close()

#     # Extract available qualities
#     formats = []
#     lines = body.splitlines()

#     for i, line in enumerate(lines):
#         if line.startswith("#EXT-X-STREAM-INF:"):
#             resolution = re.search(
#                 r"RESOLUTION=(\d+)x(\d+)",
#                 line
#             )

#             if not resolution:
#                 continue

#             width = int(resolution.group(1))
#             height = int(resolution.group(2))
#             bw = re.search(r"BANDWIDTH=(\d+)", line)

#             j = i + 1
#             while j < len(lines) and (
#                 not lines[j].strip()
#                 or lines[j].startswith("#")
#             ):
#                 j += 1

#             if j < len(lines):
#                 variant_url = urljoin(
#                     master_url,
#                     lines[j].strip()
#                 )

#                 formats.append({
#                     "height": height,
#                     "width": width,
#                     "url": variant_url,
#                     "bandwidth": int(bw.group(1)) if bw else 0,
#                 })

#     if not formats:
#         print("کیفیت‌های جداگانه در Playlist پیدا نشد.")
#         return

#     formats.sort(key=lambda x: x["height"])

#     print("\nکیفیت‌های موجود:\n")

#     size_headers = {
#         k: v for k, v in request_headers.items()
#         if k in ("user-agent", "referer", "origin", "cookie")
#     }

#     for i, fmt in enumerate(formats):
#         size = _hls_size(fmt["url"], size_headers, fmt["bandwidth"])
#         print(
#             f"{i + 1}. {fmt['height']}p "
#             f"({fmt['width']}x{fmt['height']})  ~{_fmt_size(size)}"
#         )

#     try:
#         choice = int(input("\nشماره کیفیت را انتخاب کن: "))
#         selected = formats[choice - 1]
#     except (ValueError, IndexError):
#         print("انتخاب نامعتبر است.")
#         return

#     # Forward only relevant browser headers
#     headers = {}

#     for key in ("user-agent", "referer", "origin", "cookie"):
#         if key in request_headers:
#             headers[key] = request_headers[key]

#     print(f"\nDownloading {selected['height']}p ...")

#     default_name = _safe_name(page_title, "beeg_video")
#     typed = input(f"نام فایل [{default_name}]: ").strip()
#     output_name = _safe_name(typed, default_name) if typed else default_name

#     ydl_opts = {
#         "format": "best",
#         "outtmpl": output_name + ".%(ext)s",
#         "http_headers": headers,
#         "noplaylist": True,
#         "concurrent_fragment_downloads": 4,
#         "retries": 5,
#     }

#     try:
#         with yt_dlp.YoutubeDL(ydl_opts) as ydl:
#             ydl.download([selected["url"]])

#         print("\nDownload finished!")

#     except Exception as e:
#         print("\nDownload error:", e)


# # =====================================================================
# # Pornhub  (کد اصلی؛ فقط url از بیرون به‌عنوان آرگومان می‌آید)
# # =====================================================================

# def pornhub_main(url):
#     if not url:
#         print("URL is empty!")
#         return

#     browser_opts = {
#         "quiet": True,
#         "no_warnings": True,
#         "noplaylist": True,
#         **_cookie_opts("pornhub"),
#     }

#     try:
#         print("\nGetting video information...")

#         with yt_dlp.YoutubeDL(browser_opts) as ydl:
#             info = ydl.extract_info(url, download=False)

#         formats = info.get("formats", [])

#         qualities = {}

#         for f in formats:
#             height = f.get("height")

#             if not height or f.get("vcodec") == "none":
#                 continue

#             if height not in qualities:
#                 qualities[height] = f["format_id"]

#         heights = sorted(qualities)

#         if not heights:
#             print("No video qualities found.")
#             return

#         _print_qualities(info, heights)

#         choice = int(input("\nChoose quality: "))

#         if choice < 1 or choice > len(heights):
#             print("Invalid choice.")
#             return

#         height = heights[choice - 1]

#         filename = _ask_filename(info, "video")

#         download_opts = {
#             "format": f"bestvideo[height={height}]+bestaudio/best[height={height}]",
#             "outtmpl": filename + ".%(ext)s",
#             **_cookie_opts("pornhub"),
#             "noplaylist": True,
#             "merge_output_format": "mp4",
#             "retries": 5,
#         }

#         print(f"\nDownloading {height}p...")

#         with yt_dlp.YoutubeDL(download_opts) as ydl:
#             ydl.download([url])

#         print("\nDownload finished!")

#     except ValueError:
#         print("Invalid input.")

#     except Exception as e:
#         print("\nError:", e)


# # =====================================================================
# # HLS عمومی (m3u8 و هر لینک دیگری که yt-dlp پشتیبانی کند)
# # =====================================================================

# def _find_youtube_profile():
#     """پروفایل فایرفاکسی که توش به یوتیوب لاگین هستی را خودکار پیدا می‌کند."""
#     import glob
#     import os
#     import shutil
#     import sqlite3
#     import tempfile

#     base = os.path.join(os.environ.get("APPDATA", ""), "Mozilla", "Firefox", "Profiles")
#     found = []

#     for db in glob.glob(os.path.join(base, "*", "cookies.sqlite")):
#         tmp = tempfile.mkdtemp()
#         try:
#             copy = os.path.join(tmp, "cookies.sqlite")
#             shutil.copy(db, copy)
#             if os.path.exists(db + "-wal"):
#                 shutil.copy(db + "-wal", copy + "-wal")

#             con = sqlite3.connect(copy)
#             row = con.execute(
#                 "SELECT COUNT(*) FROM moz_cookies "
#                 "WHERE name IN ('SAPISID', '__Secure-3PAPISID') "
#                 "AND (host LIKE '%youtube.com' OR host LIKE '%google.com')"
#             ).fetchone()
#             con.close()

#             if row and row[0]:
#                 found.append(os.path.dirname(db))
#         except Exception:
#             pass
#         finally:
#             shutil.rmtree(tmp, ignore_errors=True)

#     return found


# def hls_main(url):
#     headers = {}

#     host = (urlparse(url).hostname or "").lower()
#     is_youtube = "youtube" in host or "youtu.be" in host
#     use_cookies = is_youtube
#     cookie_opt = ("firefox",)

#     if is_youtube:
#         profiles = _find_youtube_profile()

#         if profiles:
#             cookie_opt = ("firefox", profiles[0])
#             print("\nYouTube link: using Firefox profile:", profiles[0])
#         else:
#             print(
#                 "\nWARNING: No Firefox profile is logged in to YouTube.\n"
#                 "Open Firefox, log in at youtube.com, then run this again."
#             )
#     else:
#         if input("\nUse Firefox cookies? (y/N): ").strip().lower() == "y":
#             use_cookies = True

#         if input("Add custom headers (Referer, Cookie, ...)? (y/N): ").strip().lower() == "y":
#             for name in ("Referer", "Origin", "User-Agent", "Cookie"):
#                 value = input(f"{name}: ").strip()
#                 if value:
#                     headers[name] = value

#     info_opts = {
#         "quiet": True,
#         "no_warnings": True,
#         "noplaylist": True,
#         "http_headers": headers,
#     }

#     if use_cookies:
#         info_opts.update(_cookie_opts("youtube" if is_youtube else "hls"))

#     # برای یوتیوب اگر روش پیش‌فرض رد شد، کلاینت‌های دیگر امتحان می‌شوند
#     attempts = [None]
#     if is_youtube:
#         attempts.append({"youtube": {"player_client": ["web", "mweb"]}})

#     try:
#         print("\nGetting playlist information...")

#         info = None
#         last_error = None
#         extractor_args = None

#         for extractor_args in attempts:
#             if extractor_args:
#                 info_opts["extractor_args"] = extractor_args
#             try:
#                 with yt_dlp.YoutubeDL(info_opts) as ydl:
#                     info = ydl.extract_info(url, download=False)
#                 break
#             except Exception as e:
#                 last_error = e

#         if info is None:
#             raise last_error

#         heights = sorted({
#             f["height"]
#             for f in info.get("formats", [])
#             if f.get("height") and f.get("vcodec") != "none"
#         })

#         height = None

#         if heights:
#             _print_qualities(info, heights)

#             choice = int(input("\nChoose quality: "))

#             if choice < 1 or choice > len(heights):
#                 print("Invalid choice.")
#                 return

#             height = heights[choice - 1]
#         else:
#             print("No separate qualities found. Best quality will be downloaded.")

#         filename = _ask_filename(info, "video")

#         if height:
#             fmt = f"best[height={height}]/bestvideo[height={height}]+bestaudio"
#         else:
#             fmt = "best"

#         download_opts = {
#             "format": fmt,
#             "outtmpl": filename + ".%(ext)s",
#             "http_headers": headers,
#             "noplaylist": True,
#             "merge_output_format": "mp4",
#             "concurrent_fragment_downloads": 4,
#             "retries": 5,
#             "fragment_retries": 10,
#         }

#         if use_cookies:
#             download_opts.update(_cookie_opts("youtube" if is_youtube else "hls"))

#         if extractor_args:
#             download_opts["extractor_args"] = extractor_args

#         if not _locate_ffmpeg(download_opts):
#             return

#         print("\nDownloading...")

#         with yt_dlp.YoutubeDL(download_opts) as ydl:
#             ydl.download([url])

#         print("\nDownload finished!")

#     except ValueError:
#         print("Invalid input.")

#     except Exception as e:
#         print("\nError:", e)


# # =====================================================================
# # Instagram & TikTok  (بخش جدید)
# # =====================================================================

# def _locate_ffmpeg(opts):
#     """ffmpeg را کنار فایل یا در C:\\ffmpeg\\bin پیدا می‌کند و به opts اضافه می‌کند."""
#     import shutil

#     here = os.path.dirname(os.path.abspath(__file__))

#     for folder in (here, r"C:\ffmpeg\bin"):
#         if os.path.exists(os.path.join(folder, "ffmpeg.exe")):
#             opts["ffmpeg_location"] = folder
#             return True

#     if shutil.which("ffmpeg"):
#         return True

#     try:
#         import imageio_ffmpeg

#         exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
#         target = os.path.join(here, exe_name)
#         shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), target)
#         if os.name != "nt":
#             os.chmod(target, 0o755)

#         opts["ffmpeg_location"] = here
#         return True
#     except Exception:
#         print("WARNING: ffmpeg not found.")
#         print("Run this once, then start the program again:")
#         print("python -m pip install imageio-ffmpeg")
#         return False


# def _social_download(url, site, cookies_default):
#     """منطق مشترک دانلود برای اینستاگرام و تیک‌تاک."""
#     use_cookies = cookies_default

#     base_opts = {
#         "quiet": True,
#         "no_warnings": True,
#         "retries": 5,
#     }

#     if site == "tiktok":
#         base_opts["noplaylist"] = True

#     def with_cookies(opts):
#         opts = dict(opts)
#         if use_cookies:
#             opts.update(_cookie_opts(site))
#         return opts

#     try:
#         print(f"\nGetting {site} video information...")

#         cookies_on = use_cookies

#         try:
#             with yt_dlp.YoutubeDL(with_cookies(base_opts)) as ydl:
#                 info = ydl.extract_info(url, download=False)
#         except Exception as e:
#             # اگر مشکل از خواندن کوکی بود، بدون کوکی دوباره امتحان کن
#             if use_cookies and "cookie" in str(e).lower():
#                 print("Could not read cookies, retrying without them...")
#                 cookies_on = False
#                 with yt_dlp.YoutubeDL(base_opts) as ydl:
#                     info = ydl.extract_info(url, download=False)
#             else:
#                 raise

#         entries = info.get("entries")
#         is_multi = bool(entries)

#         if is_multi:
#             entries = [e for e in entries if e]
#             print(f"\nFound {len(entries)} items in this post.")
#             source_formats = []
#         else:
#             source_formats = info.get("formats", []) or []

#         heights = sorted({
#             f["height"]
#             for f in source_formats
#             if f.get("height") and f.get("vcodec") != "none"
#         })

#         height = None

#         if heights:
#             _print_qualities(info, heights)

#             choice = int(input("\nChoose quality: "))

#             if choice < 1 or choice > len(heights):
#                 print("Invalid choice.")
#                 return

#             height = heights[choice - 1]
#         else:
#             print("Best quality will be downloaded.")

#         filename = _ask_filename(info, f"{site}_video")

#         if height:
#             # در تیک‌تاک فرمت "download" واترمارک‌دار است؛ اولویت با بقیه
#             fmt = (
#                 f"best[height={height}][format_id!=download]"
#                 f"/bestvideo[height={height}]+bestaudio"
#                 f"/best[height={height}]"
#             )
#         else:
#             fmt = "bestvideo*+bestaudio/best"

#         outtmpl = (
#             filename + "_%(playlist_index)s.%(ext)s"
#             if is_multi
#             else filename + ".%(ext)s"
#         )

#         download_opts = {
#             "format": fmt,
#             "outtmpl": outtmpl,
#             "merge_output_format": "mp4",
#             "retries": 5,
#             "fragment_retries": 10,
#             "concurrent_fragment_downloads": 4,
#             "ignoreerrors": is_multi,   # اگر یک آیتم آلبوم خطا داد بقیه ادامه پیدا کنند
#         }

#         if site == "tiktok":
#             download_opts["noplaylist"] = True

#         if cookies_on:
#             download_opts.update(_cookie_opts(site))

#         if not _locate_ffmpeg(download_opts):
#             return

#         print("\nDownloading...")

#         with yt_dlp.YoutubeDL(download_opts) as ydl:
#             ydl.download([url])

#         print("\nDownload finished!")

#     except ValueError:
#         print("Invalid input.")

#     except Exception as e:
#         msg = str(e)
#         print("\nError:", msg)

#         low = msg.lower()
#         if site == "instagram" and any(
#             k in low for k in ("login", "private", "rate-limit", "empty media")
#         ):
#             print(
#                 "Tip: put a fresh instagram_cookies.txt next to this file "
#                 "(or log in to instagram.com in Firefox)."
#             )
#         elif "unable to extract" in low or "unsupported url" in low:
#             print("Tip: update yt-dlp:  python -m pip install -U yt-dlp")


# def instagram_main(url):
#     if not url:
#         print("URL is empty!")
#         return

#     # اینستاگرام تقریباً همیشه کوکی لاگین می‌خواهد → پیش‌فرض: بله
#     _social_download(url, "instagram", cookies_default=True)


# def tiktok_main(url):
#     if not url:
#         print("URL is empty!")
#         return

#     # تیک‌تاک معمولاً بدون کوکی هم کار می‌کند → پیش‌فرض: خیر
#     _social_download(url, "tiktok", cookies_default=False)


# # =====================================================================
# # انتخاب خودکار بر اساس لینک
# # =====================================================================

# def _dispatch(url):
#     host = (urlparse(url).hostname or "").lower()

#     if "beeg" in host:
#         asyncio.run(beeg_main(url))
#     elif "pornhub" in host:
#         pornhub_main(url)
#     elif "instagram.com" in host or "instagr.am" in host:
#         instagram_main(url)
#     elif "tiktok" in host:          # tiktok.com, vm.tiktok.com, vt.tiktok.com
#         tiktok_main(url)
#     else:
#         hls_main(url)


# def main():
#     url = input("Video URL (Beeg, Pornhub, Instagram, TikTok or HLS): ").strip()

#     if not url:
#         print("URL is empty!")
#         return

#     urls = _expand_playlist(url)

#     for n, u in enumerate(urls, 1):
#         if len(urls) > 1:
#             print(f"\n===== Video {n}/{len(urls)} =====")
#         _dispatch(u)


# if __name__ == "__main__":
#     main()


























import asyncio
import re
import yt_dlp
import os

from urllib.parse import urljoin, urlparse, parse_qs
from playwright.async_api import async_playwright


# =====================================================================
# Beeg  (کد اصلی؛ فقط PAGE_URL از بیرون به‌عنوان آرگومان می‌آید)
# =====================================================================

captured = {}


def _cookie_opts(site):
    """اگر <site>_cookies.txt کنار فایل بود از آن استفاده می‌کند، وگرنه از Firefox."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, f"{site}_cookies.txt")

    if os.path.exists(path):
        return {"cookiefile": path}

    return {"cookiesfrombrowser": ("firefox",)}


# =====================================================================
# ابزارهای مشترک: حجم، مدت، نام فایل، پلی‌لیست  (بخش جدید)
# =====================================================================

def _fmt_size(n):
    if not n:
        return "?"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def _fmt_dur(sec):
    if not sec:
        return "?"
    sec = int(sec)
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _one_line(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _safe_name(text, default="video"):
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", text or "")
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:100] or default


def _ask_filename(info, fallback="video"):
    """اسم پیش‌فرض = عنوان ویدیو. با Enter همان قبول می‌شود."""
    default = _safe_name((info or {}).get("title"), fallback)
    typed = input(f"Filename [{default}]: ").strip()
    return _safe_name(typed, default) if typed else default


def _size_by_height(info):
    """برآورد حجم کل (ویدیو + صدا) برای هر کیفیت."""
    fmts = info.get("formats") or []
    duration = info.get("duration")

    audio = max(
        (
            f.get("filesize") or f.get("filesize_approx") or 0
            for f in fmts
            if f.get("vcodec") == "none" and f.get("acodec") != "none"
        ),
        default=0,
    )

    result = {}
    for f in fmts:
        h = f.get("height")
        if not h or f.get("vcodec") == "none":
            continue

        size = f.get("filesize") or f.get("filesize_approx")
        if not size and f.get("tbr") and duration:
            size = f["tbr"] * 1000 / 8 * duration
        if not size:
            continue

        if f.get("acodec") == "none":
            size += audio

        result[h] = max(result.get(h, 0), size)

    return result


def _print_qualities(info, heights):
    title = _one_line(info.get("title"))
    print(f"\nVideo: {title}  [{_fmt_dur(info.get('duration'))}]")
    print("\nAvailable qualities:\n")

    sizes = _size_by_height(info)
    for i, h in enumerate(heights, 1):
        print(f"{i}. {h}p  ~{_fmt_size(sizes.get(h))}")

def _print_quality_table(info, heights):
    """Quality Inspector: resolution, fps, codec, HDR, bitrate, estimated size."""
    title = _one_line(info.get("title"))
    print(f"\nVideo: {title}  [{_fmt_dur(info.get('duration'))}]")
    print("\nAvailable qualities:\n")

    sizes = _size_by_height(info)
    by_h = {}
    for f in info.get("formats") or []:
        h = f.get("height")
        if not h or f.get("vcodec") == "none":
            continue
        fps = f.get("fps") or 0
        hdr = 1 if (f.get("dynamic_range") or "").lower().startswith("hdr") else 0
        score = (fps, hdr, f.get("tbr") or 0)
        if h not in by_h or score > by_h[h][0]:
            by_h[h] = (score, f)

    for i, h in enumerate(heights, 1):
        f = by_h.get(h, (None, {}))[1]
        detail = []
        if f.get("fps"):
            detail.append(f"{int(f['fps'])}fps")
        detail.append((f.get("vcodec") or "?").split(".")[0])
        if (f.get("dynamic_range") or "").lower().startswith("hdr"):
            detail.append("HDR")
        if f.get("tbr"):
            detail.append(f"{f['tbr'] / 1000:.1f}Mbps")
        print(f"{i}. {h}p  ~{_fmt_size(sizes.get(h))} | " + " | ".join(detail))


def _pick_audio_track(info):
    """Audio Track Selector for multi-language videos. Returns a format fragment or None."""
    fmts = info.get("formats") or []
    auds = [f for f in fmts
            if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    tracks = {}
    for f in auds:
        lang = (f.get("language") or "und").lower()
        br = f.get("abr") or f.get("tbr") or 0
        if lang not in tracks or br > tracks[lang][1]:
            tracks[lang] = (f, br)
    if len(tracks) < 2:
        return None
    print("\nAudio tracks:")
    for i, (lang, (f, br)) in enumerate(tracks.items(), 1):
        print(f"A {i}) {lang} • {(f.get('acodec') or '?').split('.')[0]} • "
              f"{int(br) if br else '?'}kbps")
    ans = input("\nChoose audio (0 = default): ").strip()
    if not ans or ans == "0":
        return None
    try:
        lang = list(tracks)[int(ans) - 1]
        return f"bestaudio[language={lang}]"
    except Exception:
        return None


def _pick_chapter(info):
    """Smart Chapter Downloader: returns (start, end) seconds or None for whole video."""
    chapters = info.get("chapters") or []
    if len(chapters) < 2 or not info.get("duration"):
        return None
    if os.environ.get("DL_CHAPTERS", "1") == "0":
        return None
    print("\nChapters:")
    for i, ch in enumerate(chapters, 1):
        s_ = _fmt_dur(ch.get("start_time"))
        e_ = _fmt_dur(ch.get("end_time"))
        print(f"C {i}) {_one_line(ch.get('title'))[:64]} [{s_}-{e_}]")
    ans = input("\nChapter number (0 = whole video): ").strip()
    if not ans or ans == "0":
        return None
    try:
        ch = chapters[int(ans) - 1]
        return (float(ch["start_time"]), float(ch["end_time"]))
    except Exception:
        return None


def _parse_time_range(text):
    """'0:30-5:00' -> (30.0, 300.0)"""

    def _sec(t):
        sec = 0.0
        for x in t.strip().split(":"):
            sec = sec * 60 + float(x)
        return sec

    a, _, b = text.partition("-")
    if not a.strip() or not b.strip():
        raise ValueError("range")
    return (_sec(a), _sec(b))


def _download_direct(url, headers, fallback="video"):
    """Download a stream URL directly with yt-dlp (used by the HLS tools)."""
    default = _safe_name(fallback, "video")
    typed = input(f"Filename [{default}]: ").strip()
    name = _safe_name(typed, default) if typed else default
    opts = {
        "format": "best",
        "outtmpl": name + ".%(ext)s",
        "http_headers": headers or {},
        "noplaylist": True,
        "retries": 5,
        "concurrent_fragment_downloads": 4,
        "fragment_retries": 10,
    }
    if not _locate_ffmpeg(opts):
        return
    print("\nDownloading...")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        print("\nDownload finished!")
    except Exception as e:
        print("\nError:", e)


def _hls_inspect(url, headers):
    """HLS Analyzer / Stream Inspector: variants, codecs, bandwidth, segments."""
    import urllib.request

    print("\nInspecting stream ...")
    req_headers = dict(headers or {})
    req_headers.setdefault("User-Agent", "Mozilla/5.0")
    try:
        req = urllib.request.Request(url, headers=req_headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", "ignore")
            base = resp.geturl()
    except Exception as e:
        print("Could not fetch playlist:", e)
        return

    lines = body.splitlines()
    variants = []
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF:"):
            bw = re.search(r"BANDWIDTH=(\d+)", line)
            res = re.search(r"RESOLUTION=(\d+)x(\d+)", line)
            codecs_ = re.search(r'CODECS="([^"]*)"', line)
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or lines[j].startswith("#")):
                j += 1
            vurl = urljoin(base, lines[j].strip()) if j < len(lines) else ""
            variants.append({
                "bw": int(bw.group(1)) if bw else 0,
                "h": int(res.group(2)) if res else 0,
                "codecs": codecs_.group(1) if codecs_ else "?",
                "url": vurl,
            })
        elif line.startswith("#EXT-X-MEDIA:"):
            t = re.search(r"TYPE=(AUDIO|SUBTITLES)", line)
            if t:
                name = re.search(r'NAME="([^"]*)"', line)
                lang = re.search(r'LANGUAGE="([^"]*)"', line)
                print(f"Note: {t.group(1)}: {name.group(1) if name else '?'} "
                      f"({lang.group(1) if lang else 'und'})")

    if not variants:
        segs = re.findall(r"#EXTINF:([\d.]+)", body)
        dur = sum(float(x) for x in segs)
        print(f"Note: media playlist • {len(segs)} segments • total {_fmt_dur(dur)}")
        ans = input("\nDownload this stream? (y/N): ").strip().lower()
        if ans == "y":
            _download_direct(url, headers, "hls_stream")
        return

    print(f"Note: {len(variants)} variants found in master playlist")
    variants.sort(key=lambda v: v["h"], reverse=True)
    for i, v in enumerate(variants, 1):
        print(f"{i}. {v['h']}p  ~? | {v['codecs']} | {v['bw'] / 1e6:.2f} Mbps")
    ans = input("\nDownload a variant? (number or blank = exit): ").strip()
    if not ans:
        return
    try:
        v = variants[int(ans) - 1]
    except Exception:
        print("Invalid choice.")
        return
    if v["url"]:
        _download_direct(v["url"], headers,
                         f"hls_{v['h']}p" if v["h"] else "hls_stream")


def _hls_size(url, headers, bandwidth):
    """برای Beeg: مدت را از پلی‌لیست کیفیت جمع می‌زند و در BANDWIDTH ضرب می‌کند."""
    import urllib.request

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            txt = resp.read().decode("utf-8", "ignore")
        dur = sum(float(x) for x in re.findall(r"#EXTINF:([\d.]+)", txt))
        return dur * bandwidth / 8 if dur and bandwidth else None
    except Exception:
        return None


def _cookie_file_only(site):
    """فقط اگر فایل کوکی بود (بدون رفتن سراغ Firefox)."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, f"{site}_cookies.txt")
    return {"cookiefile": path} if os.path.exists(path) else {}


def _parse_selection(text, n):
    text = text.strip().lower()
    if text in ("all", "a"):
        return list(range(n))

    idx = []
    for part in text.replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            idx.extend(range(int(a) - 1, int(b)))
        elif part:
            idx.append(int(part) - 1)

    return [i for i in dict.fromkeys(idx) if 0 <= i < n]


def _expand_playlist(url):
    """اگر لینک پلی‌لیست/کانال بود (یا ویدیوی یوتیوب)، لیست را نشان می‌دهد
    و لینک‌های انتخاب‌شده را برمی‌گرداند. در غیر این صورت [url]."""
    try:
        limit = int(os.environ.get("DL_PLAYLIST_MAX", "50"))
    except ValueError:
        limit = 50

    # DL_CHANNEL_PROMPT=0 → برای ویدیوی تکی یوتیوب سؤال «ویدیوهای کانال» پرسیده نشود
    channel_prompt = os.environ.get("DL_CHANNEL_PROMPT", "1") != "0"

    p = urlparse(url)
    host = (p.hostname or "").lower()
    path = p.path.lower()

    is_yt = "youtube" in host or "youtu.be" in host
    is_ph = "pornhub" in host
    is_tt = "tiktok" in host

    site = "youtube" if is_yt else "pornhub" if is_ph else "tiktok" if is_tt else None
    if not site:
        return [url]

    target = None

    if is_yt:
        qs = parse_qs(p.query)
        lst = (qs.get("list") or [""])[0]
        has_v = "v" in qs or host.endswith("youtu.be")

        if lst and not (lst.startswith(("RD", "UL")) and has_v) and (channel_prompt or not has_v):
            # پلی‌لیست واقعی (میکس‌های خودکار یوتیوب نادیده گرفته می‌شوند)
            target = "https://www.youtube.com/playlist?list=" + lst

        elif path.startswith(("/@", "/channel/", "/c/", "/user/")):
            # لینک مستقیم کانال
            base = url.split("?")[0].rstrip("/")
            base = re.sub(
                r"/(videos|shorts|streams|playlists|featured|about|community)$", "", base
            )
            target = base + "/videos"

        elif channel_prompt and (has_v or path.startswith("/shorts/")):
            # ویدیوی تکی: کانالش را پیدا کن و بپرس
            try:
                opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
                        **_cookie_file_only("youtube")}
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=False)

                channel = info.get("channel_url") or info.get("uploader_url")
                name = _one_line(info.get("channel") or info.get("uploader") or "channel")

                if channel:
                    ans = input(f"More videos from {name[:60]}? (y/N): ").strip().lower()
                    if ans == "y":
                        target = channel.rstrip("/") + "/videos"
            except Exception:
                pass

    elif is_ph:
        if any(k in path for k in ("/playlist", "/users/", "/model/", "/channels/", "/pornstar/")):
            target = url

    elif is_tt:
        if path.startswith("/@") and "/video/" not in path:
            target = url

    if not target:
        return [url]

    try:
        print("\nGetting list...")
        opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist",
                "playlistend": limit, **_cookie_file_only(site)}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target, download=False)
    except Exception as e:
        print("Could not read the list:", e)
        return [url]

    entries = [e for e in (info.get("entries") or []) if e]
    if not entries:
        return [url]

    print(f"\nList: {_one_line(info.get('title') or 'Playlist')[:80]} ({len(entries)} items)\n")

    for i, e in enumerate(entries, 1):
        t = _one_line(e.get("title") or e.get("id") or "?")
        sz = e.get("filesize") or e.get("filesize_approx")
        extra = f" • ~{_fmt_size(sz)}" if sz else ""
        print(f"{i}) {t}  [{_fmt_dur(e.get('duration'))}{extra}]")

    print("\nExamples:  3   |   1,4,7   |   2-5   |   all   |   0 = only the first link")
    sel = input("Select videos: ").strip()

    if sel in ("", "0"):
        return [url]

    try:
        picked = _parse_selection(sel, len(entries))
    except ValueError:
        print("Invalid input.")
        return []

    if not picked:
        print("Nothing selected.")
        return []

    urls = []
    for i in picked:
        e = entries[i]
        u = e.get("webpage_url") or e.get("url")
        if u and not u.startswith("http") and is_yt:
            u = "https://www.youtube.com/watch?v=" + (e.get("id") or u)
        if u:
            urls.append(u)

    if urls and site:
        print("\nEstimating sizes for the selected videos...")
        for i, u2 in enumerate(urls, 1):
            try:
                opts2 = {"quiet": True, "no_warnings": True, "noplaylist": True,
                         **_cookie_file_only(site)}
                with yt_dlp.YoutubeDL(opts2) as ydl:
                    vi = ydl.extract_info(u2, download=False)
                sz = _size_by_height(vi or {})
                best = max(sz.values()) if sz else (vi or {}).get("filesize") or 0
                t = _one_line((vi or {}).get("title") or "?")
                print(f"Est: {i}. {t[:64]} ~{_fmt_size(best)}")
            except Exception:
                pass

    return urls


async def beeg_main(PAGE_URL):
    captured.clear()

    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        async def capture(response):
            if ".m3u8" not in response.url.lower():
                return

            if response.status != 200:
                return

            try:
                body = await response.text()
                if "#EXTM3U" not in body:
                    return

                headers = await response.request.all_headers()

                # Prefer master playlist over a single-quality playlist
                if (
                    "master" not in captured
                    or "#EXT-X-STREAM-INF" in body
                ):
                    captured["master"] = response.url
                    captured["body"] = body
                    captured["headers"] = headers

            except Exception:
                pass

        page.on(
            "response",
            lambda response: asyncio.create_task(capture(response))
        )

        print("Opening page...")
        await page.goto(PAGE_URL, wait_until="domcontentloaded")

        print("\nویدئو را در Firefox پخش کن...")
        print("در حال پیدا کردن Playlist...")

        for _ in range(120):
            await page.wait_for_timeout(1000)

            if (
                captured.get("body")
                and "#EXT-X-STREAM-INF" in captured["body"]
            ):
                break

        if not captured:
            print("هیچ Playlist پیدا نشد.")
            await browser.close()
            return

        master_url = captured["master"]
        body = captured["body"]
        request_headers = captured["headers"]
        page_title = await page.title()

        await browser.close()

    # Extract available qualities
    formats = []
    lines = body.splitlines()

    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF:"):
            resolution = re.search(
                r"RESOLUTION=(\d+)x(\d+)",
                line
            )

            if not resolution:
                continue

            width = int(resolution.group(1))
            height = int(resolution.group(2))
            bw = re.search(r"BANDWIDTH=(\d+)", line)

            j = i + 1
            while j < len(lines) and (
                not lines[j].strip()
                or lines[j].startswith("#")
            ):
                j += 1

            if j < len(lines):
                variant_url = urljoin(
                    master_url,
                    lines[j].strip()
                )

                formats.append({
                    "height": height,
                    "width": width,
                    "url": variant_url,
                    "bandwidth": int(bw.group(1)) if bw else 0,
                })

    if not formats:
        print("کیفیت‌های جداگانه در Playlist پیدا نشد.")
        return

    formats.sort(key=lambda x: x["height"])

    print("\nکیفیت‌های موجود:\n")

    size_headers = {
        k: v for k, v in request_headers.items()
        if k in ("user-agent", "referer", "origin", "cookie")
    }

    for i, fmt in enumerate(formats):
        size = _hls_size(fmt["url"], size_headers, fmt["bandwidth"])
        print(
            f"{i + 1}. {fmt['height']}p "
            f"({fmt['width']}x{fmt['height']})  ~{_fmt_size(size)}"
        )

    try:
        choice = int(input("\nشماره کیفیت را انتخاب کن: "))
        selected = formats[choice - 1]
    except (ValueError, IndexError):
        print("انتخاب نامعتبر است.")
        return

    # Forward only relevant browser headers
    headers = {}

    for key in ("user-agent", "referer", "origin", "cookie"):
        if key in request_headers:
            headers[key] = request_headers[key]

    print(f"\nDownloading {selected['height']}p ...")

    default_name = _safe_name(page_title, "beeg_video")
    typed = input(f"نام فایل [{default_name}]: ").strip()
    output_name = _safe_name(typed, default_name) if typed else default_name

    ydl_opts = {
        "format": "best",
        "outtmpl": output_name + ".%(ext)s",
        "http_headers": headers,
        "noplaylist": True,
        "concurrent_fragment_downloads": 4,
        "retries": 5,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([selected["url"]])

        print("\nDownload finished!")

    except Exception as e:
        print("\nDownload error:", e)


# =====================================================================
# Pornhub  (کد اصلی؛ فقط url از بیرون به‌عنوان آرگومان می‌آید)
# =====================================================================

def pornhub_main(url):
    if not url:
        print("URL is empty!")
        return

    browser_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        **_cookie_opts("pornhub"),
    }

    try:
        print("\nGetting video information...")

        with yt_dlp.YoutubeDL(browser_opts) as ydl:
            info = ydl.extract_info(url, download=False)

        formats = info.get("formats", [])

        qualities = {}

        for f in formats:
            height = f.get("height")

            if not height or f.get("vcodec") == "none":
                continue

            if height not in qualities:
                qualities[height] = f["format_id"]

        heights = sorted(qualities)

        if not heights:
            print("No video qualities found.")
            return

        _print_qualities(info, heights)

        choice = int(input("\nChoose quality: "))

        if choice < 1 or choice > len(heights):
            print("Invalid choice.")
            return

        height = heights[choice - 1]

        filename = _ask_filename(info, "video")

        download_opts = {
            "format": f"bestvideo[height={height}]+bestaudio/best[height={height}]",
            "outtmpl": filename + ".%(ext)s",
            **_cookie_opts("pornhub"),
            "noplaylist": True,
            "merge_output_format": "mp4",
            "retries": 5,
        }

        print(f"\nDownloading {height}p...")

        with yt_dlp.YoutubeDL(download_opts) as ydl:
            ydl.download([url])

        print("\nDownload finished!")

    except ValueError:
        print("Invalid input.")

    except Exception as e:
        print("\nError:", e)


# =====================================================================
# HLS عمومی (m3u8 و هر لینک دیگری که yt-dlp پشتیبانی کند)
# =====================================================================

def _find_youtube_profile():
    """پروفایل فایرفاکسی که توش به یوتیوب لاگین هستی را خودکار پیدا می‌کند."""
    import glob
    import os
    import shutil
    import sqlite3
    import tempfile

    base = os.path.join(os.environ.get("APPDATA", ""), "Mozilla", "Firefox", "Profiles")
    found = []

    for db in glob.glob(os.path.join(base, "*", "cookies.sqlite")):
        tmp = tempfile.mkdtemp()
        try:
            copy = os.path.join(tmp, "cookies.sqlite")
            shutil.copy(db, copy)
            if os.path.exists(db + "-wal"):
                shutil.copy(db + "-wal", copy + "-wal")

            con = sqlite3.connect(copy)
            row = con.execute(
                "SELECT COUNT(*) FROM moz_cookies "
                "WHERE name IN ('SAPISID', '__Secure-3PAPISID') "
                "AND (host LIKE '%youtube.com' OR host LIKE '%google.com')"
            ).fetchone()
            con.close()

            if row and row[0]:
                found.append(os.path.dirname(db))
        except Exception:
            pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    return found


def hls_main(url):
    headers = {}

    mode = os.environ.get("DL_HLS_MODE", "").strip()   # advanced stream tools
    want_range = mode == "range"
    want_subs = mode == "subs"
    want_audio = mode == "audio"

    host = (urlparse(url).hostname or "").lower()
    is_youtube = "youtube" in host or "youtu.be" in host
    use_cookies = is_youtube
    cookie_opt = ("firefox",)

    if is_youtube:
        profiles = _find_youtube_profile()

        if profiles:
            cookie_opt = ("firefox", profiles[0])
            print("\nYouTube link: using Firefox profile:", profiles[0])
        else:
            print(
                "\nWARNING: No Firefox profile is logged in to YouTube.\n"
                "Open Firefox, log in at youtube.com, then run this again."
            )
    else:
        if input("\nUse Firefox cookies? (y/N): ").strip().lower() == "y":
            use_cookies = True

        if input("Add custom headers (Referer, Cookie, ...)? (y/N): ").strip().lower() == "y":
            for name in ("Referer", "Origin", "User-Agent", "Cookie"):
                value = input(f"{name}: ").strip()
                if value:
                    headers[name] = value

        if mode == "analyze":
            _hls_inspect(url, headers)
            return

    info_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "http_headers": headers,
    }

    if use_cookies:
        info_opts.update(_cookie_opts("youtube" if is_youtube else "hls"))

    # برای یوتیوب اگر روش پیش‌فرض رد شد، کلاینت‌های دیگر امتحان می‌شوند
    attempts = [None]
    if is_youtube:
        attempts.append({"youtube": {"player_client": ["tv", "web_safari"]}})

    try:
        print("\nGetting playlist information...")

        info = None
        last_error = None
        extractor_args = None

        for extractor_args in attempts:
            if extractor_args:
                info_opts["extractor_args"] = extractor_args
            try:
                with yt_dlp.YoutubeDL(info_opts) as ydl:
                    info = ydl.extract_info(url, download=False)
                break
            except Exception as e:
                last_error = e

        if info is None:
            raise last_error

        heights = sorted({
            f["height"]
            for f in info.get("formats", [])
            if f.get("height") and f.get("vcodec") != "none"
        })

        height = None
        audio_fmt = None
        chapter_range = None

        if want_audio:
            heights = []

        if heights:
            if is_youtube:
                _print_quality_table(info, heights)   # Quality Inspector
                audio_fmt = _pick_audio_track(info)   # Audio Track Selector
                chapter_range = _pick_chapter(info)   # Smart Chapter Downloader
            else:
                _print_qualities(info, heights)

            choice = int(input("\nChoose quality: "))

            if choice < 1 or choice > len(heights):
                print("Invalid choice.")
                return

            height = heights[choice - 1]
        else:
            if want_audio:
                print("Audio only download.")
            else:
                print("No separate qualities found. Best quality will be downloaded.")

        filename = _ask_filename(info, "video")

        dl_range = None
        if want_range:
            rt = input("\nTime range like 0:30-5:00 (blank = whole): ").strip()
            if rt:
                try:
                    dl_range = _parse_time_range(rt)
                except Exception:
                    print("Invalid range, the whole stream will be downloaded.")

        if height:
            bv = f"bestvideo[height<={height}]"
            if audio_fmt:
                fmt = f"{bv}+{audio_fmt}/{bv}+bestaudio/best[height<={height}]"
            else:
                fmt = f"{bv}+bestaudio/best[height<={height}]"
        elif want_audio:
            fmt = "bestaudio/best"
        else:
            fmt = "best"

        download_opts = {
            "format": fmt,
            "outtmpl": filename + ".%(ext)s",
            "http_headers": headers,
            "noplaylist": True,
            "merge_output_format": "mp4",
            "concurrent_fragment_downloads": 4,
            "retries": 5,
            "fragment_retries": 10,
        }

        if dl_range:
            download_opts["download_ranges"] = lambda _i, _y: [{"start_time": dl_range[0], "end_time": dl_range[1]}]
        if chapter_range:
            download_opts["download_ranges"] = lambda _i, _y: [{"start_time": chapter_range[0], "end_time": chapter_range[1]}]
        if want_subs:
            download_opts["writesubtitles"] = True
            download_opts["allsubtitles"] = True
        if want_audio:
            download_opts["format"] = "bestaudio/best"

        if use_cookies:
            download_opts.update(_cookie_opts("youtube" if is_youtube else "hls"))

        if extractor_args:
            download_opts["extractor_args"] = extractor_args

        if not _locate_ffmpeg(download_opts):
            return

        print("\nDownloading...")

        with yt_dlp.YoutubeDL(download_opts) as ydl:
            ydl.download([url])

        print("\nDownload finished!")

    except ValueError:
        print("Invalid input.")

    except Exception as e:
        print("\nError:", e)


# =====================================================================
# Instagram & TikTok  (بخش جدید)
# =====================================================================

def _locate_ffmpeg(opts):
    """ffmpeg را کنار فایل یا در C:\\ffmpeg\\bin پیدا می‌کند و به opts اضافه می‌کند."""
    import shutil

    here = os.path.dirname(os.path.abspath(__file__))

    for folder in (here, r"C:\ffmpeg\bin"):
        if os.path.exists(os.path.join(folder, "ffmpeg.exe")):
            opts["ffmpeg_location"] = folder
            return True

    if shutil.which("ffmpeg"):
        return True

    try:
        import imageio_ffmpeg

        exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        target = os.path.join(here, exe_name)
        shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), target)
        if os.name != "nt":
            os.chmod(target, 0o755)

        opts["ffmpeg_location"] = here
        return True
    except Exception:
        print("WARNING: ffmpeg not found.")
        print("Run this once, then start the program again:")
        print("python -m pip install imageio-ffmpeg")
        return False


def _social_download(url, site, cookies_default):
    """منطق مشترک دانلود برای اینستاگرام و تیک‌تاک."""
    use_cookies = cookies_default

    base_opts = {
        "quiet": True,
        "no_warnings": True,
        "retries": 5,
    }

    if site == "tiktok":
        base_opts["noplaylist"] = True

    def with_cookies(opts):
        opts = dict(opts)
        if use_cookies:
            opts.update(_cookie_opts(site))
        return opts

    try:
        print(f"\nGetting {site} video information...")

        cookies_on = use_cookies

        try:
            with yt_dlp.YoutubeDL(with_cookies(base_opts)) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as e:
            # اگر مشکل از خواندن کوکی بود، بدون کوکی دوباره امتحان کن
            if use_cookies and "cookie" in str(e).lower():
                print("Could not read cookies, retrying without them...")
                cookies_on = False
                with yt_dlp.YoutubeDL(base_opts) as ydl:
                    info = ydl.extract_info(url, download=False)
            else:
                raise

        entries = info.get("entries")
        is_multi = bool(entries)

        if is_multi:
            entries = [e for e in entries if e]
            print(f"\nFound {len(entries)} items in this post.")
            source_formats = []
        else:
            source_formats = info.get("formats", []) or []

        heights = sorted({
            f["height"]
            for f in source_formats
            if f.get("height") and f.get("vcodec") != "none"
        })

        height = None

        if heights:
            _print_qualities(info, heights)

            choice = int(input("\nChoose quality: "))

            if choice < 1 or choice > len(heights):
                print("Invalid choice.")
                return

            height = heights[choice - 1]
        else:
            print("Best quality will be downloaded.")

        filename = _ask_filename(info, f"{site}_video")

        if height:
            # در تیک‌تاک فرمت "download" واترمارک‌دار است؛ اولویت با بقیه
            fmt = (
                f"best[height={height}][format_id!=download]"
                f"/bestvideo[height={height}]+bestaudio"
                f"/best[height={height}]"
            )
        else:
            fmt = "bestvideo*+bestaudio/best"

        outtmpl = (
            filename + "_%(playlist_index)s.%(ext)s"
            if is_multi
            else filename + ".%(ext)s"
        )

        download_opts = {
            "format": fmt,
            "outtmpl": outtmpl,
            "merge_output_format": "mp4",
            "retries": 5,
            "fragment_retries": 10,
            "concurrent_fragment_downloads": 4,
            "ignoreerrors": is_multi,   # اگر یک آیتم آلبوم خطا داد بقیه ادامه پیدا کنند
        }

        if site == "tiktok":
            download_opts["noplaylist"] = True

        if cookies_on:
            download_opts.update(_cookie_opts(site))

        if not _locate_ffmpeg(download_opts):
            return

        print("\nDownloading...")

        with yt_dlp.YoutubeDL(download_opts) as ydl:
            ydl.download([url])

        print("\nDownload finished!")

    except ValueError:
        print("Invalid input.")

    except Exception as e:
        msg = str(e)
        print("\nError:", msg)

        low = msg.lower()
        if site == "instagram" and any(
            k in low for k in ("login", "private", "rate-limit", "empty media")
        ):
            print(
                "Tip: put a fresh instagram_cookies.txt next to this file "
                "(or log in to instagram.com in Firefox)."
            )
        elif "unable to extract" in low or "unsupported url" in low:
            print("Tip: update yt-dlp:  python -m pip install -U yt-dlp")


def instagram_main(url):
    if not url:
        print("URL is empty!")
        return

    # اینستاگرام تقریباً همیشه کوکی لاگین می‌خواهد → پیش‌فرض: بله
    _social_download(url, "instagram", cookies_default=True)


def tiktok_main(url):
    if not url:
        print("URL is empty!")
        return

    # تیک‌تاک معمولاً بدون کوکی هم کار می‌کند → پیش‌فرض: خیر
    _social_download(url, "tiktok", cookies_default=False)


# =====================================================================
# انتخاب خودکار بر اساس لینک
# =====================================================================

def _dispatch(url):
    host = (urlparse(url).hostname or "").lower()

    if "beeg" in host:
        asyncio.run(beeg_main(url))
    elif "pornhub" in host:
        pornhub_main(url)
    elif "instagram.com" in host or "instagr.am" in host:
        instagram_main(url)
    elif "tiktok" in host:          # tiktok.com, vm.tiktok.com, vt.tiktok.com
        tiktok_main(url)
    else:
        hls_main(url)


def main():
    url = input("Video URL (Beeg, Pornhub, Instagram, TikTok or HLS): ").strip()

    if not url:
        print("URL is empty!")
        return

    urls = _expand_playlist(url)

    for n, u in enumerate(urls, 1):
        if len(urls) > 1:
            print(f"\n===== Video {n}/{len(urls)} =====")
        _dispatch(u)


if __name__ == "__main__":
    main()













































































































    