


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

# def _print_quality_table(info, heights):
#     """Quality Inspector: resolution, fps, codec, HDR, bitrate, estimated size."""
#     title = _one_line(info.get("title"))
#     print(f"\nVideo: {title}  [{_fmt_dur(info.get('duration'))}]")
#     print("\nAvailable qualities:\n")

#     sizes = _size_by_height(info)
#     by_h = {}
#     for f in info.get("formats") or []:
#         h = f.get("height")
#         if not h or f.get("vcodec") == "none":
#             continue
#         fps = f.get("fps") or 0
#         hdr = 1 if (f.get("dynamic_range") or "").lower().startswith("hdr") else 0
#         score = (fps, hdr, f.get("tbr") or 0)
#         if h not in by_h or score > by_h[h][0]:
#             by_h[h] = (score, f)

#     for i, h in enumerate(heights, 1):
#         f = by_h.get(h, (None, {}))[1]
#         detail = []
#         if f.get("fps"):
#             detail.append(f"{int(f['fps'])}fps")
#         detail.append((f.get("vcodec") or "?").split(".")[0])
#         if (f.get("dynamic_range") or "").lower().startswith("hdr"):
#             detail.append("HDR")
#         if f.get("tbr"):
#             detail.append(f"{f['tbr'] / 1000:.1f}Mbps")
#         print(f"{i}. {h}p  ~{_fmt_size(sizes.get(h))} | " + " | ".join(detail))


# def _pick_audio_track(info):
#     """Audio Track Selector for multi-language videos. Returns a format fragment or None."""
#     fmts = info.get("formats") or []
#     auds = [f for f in fmts
#             if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
#     tracks = {}
#     for f in auds:
#         lang = (f.get("language") or "und").lower()
#         br = f.get("abr") or f.get("tbr") or 0
#         if lang not in tracks or br > tracks[lang][1]:
#             tracks[lang] = (f, br)
#     if len(tracks) < 2:
#         return None
#     print("\nAudio tracks:")
#     for i, (lang, (f, br)) in enumerate(tracks.items(), 1):
#         print(f"A {i}) {lang} • {(f.get('acodec') or '?').split('.')[0]} • "
#               f"{int(br) if br else '?'}kbps")
#     ans = input("\nChoose audio (0 = default): ").strip()
#     if not ans or ans == "0":
#         return None
#     try:
#         lang = list(tracks)[int(ans) - 1]
#         return f"bestaudio[language={lang}]"
#     except Exception:
#         return None


# def _pick_chapter(info):
#     """Smart Chapter Downloader: returns (start, end) seconds or None for whole video."""
#     chapters = info.get("chapters") or []
#     if len(chapters) < 2 or not info.get("duration"):
#         return None
#     if os.environ.get("DL_CHAPTERS", "1") == "0":
#         return None
#     print("\nChapters:")
#     for i, ch in enumerate(chapters, 1):
#         s_ = _fmt_dur(ch.get("start_time"))
#         e_ = _fmt_dur(ch.get("end_time"))
#         print(f"C {i}) {_one_line(ch.get('title'))[:64]} [{s_}-{e_}]")
#     ans = input("\nChapter number (0 = whole video): ").strip()
#     if not ans or ans == "0":
#         return None
#     try:
#         ch = chapters[int(ans) - 1]
#         return (float(ch["start_time"]), float(ch["end_time"]))
#     except Exception:
#         return None


# def _parse_time_range(text):
#     """'0:30-5:00' -> (30.0, 300.0)"""

#     def _sec(t):
#         sec = 0.0
#         for x in t.strip().split(":"):
#             sec = sec * 60 + float(x)
#         return sec

#     a, _, b = text.partition("-")
#     if not a.strip() or not b.strip():
#         raise ValueError("range")
#     return (_sec(a), _sec(b))


# def _download_direct(url, headers, fallback="video"):
#     """Download a stream URL directly with yt-dlp (used by the HLS tools)."""
#     default = _safe_name(fallback, "video")
#     typed = input(f"Filename [{default}]: ").strip()
#     name = _safe_name(typed, default) if typed else default
#     opts = {
#         "format": "best",
#         "outtmpl": name + ".%(ext)s",
#         "http_headers": headers or {},
#         "noplaylist": True,
#         "retries": 5,
#         "concurrent_fragment_downloads": 4,
#         "fragment_retries": 10,
#     }
#     if not _locate_ffmpeg(opts):
#         return
#     print("\nDownloading...")
#     try:
#         with yt_dlp.YoutubeDL(opts) as ydl:
#             ydl.download([url])
#         print("\nDownload finished!")
#     except Exception as e:
#         print("\nError:", e)


# def _hls_inspect(url, headers):
#     """HLS Analyzer / Stream Inspector: variants, codecs, bandwidth, segments."""
#     import urllib.request

#     print("\nInspecting stream ...")
#     req_headers = dict(headers or {})
#     req_headers.setdefault("User-Agent", "Mozilla/5.0")
#     try:
#         req = urllib.request.Request(url, headers=req_headers)
#         with urllib.request.urlopen(req, timeout=20) as resp:
#             body = resp.read().decode("utf-8", "ignore")
#             base = resp.geturl()
#     except Exception as e:
#         print("Could not fetch playlist:", e)
#         return

#     lines = body.splitlines()
#     variants = []
#     for i, line in enumerate(lines):
#         if line.startswith("#EXT-X-STREAM-INF:"):
#             bw = re.search(r"BANDWIDTH=(\d+)", line)
#             res = re.search(r"RESOLUTION=(\d+)x(\d+)", line)
#             codecs_ = re.search(r'CODECS="([^"]*)"', line)
#             j = i + 1
#             while j < len(lines) and (not lines[j].strip() or lines[j].startswith("#")):
#                 j += 1
#             vurl = urljoin(base, lines[j].strip()) if j < len(lines) else ""
#             variants.append({
#                 "bw": int(bw.group(1)) if bw else 0,
#                 "h": int(res.group(2)) if res else 0,
#                 "codecs": codecs_.group(1) if codecs_ else "?",
#                 "url": vurl,
#             })
#         elif line.startswith("#EXT-X-MEDIA:"):
#             t = re.search(r"TYPE=(AUDIO|SUBTITLES)", line)
#             if t:
#                 name = re.search(r'NAME="([^"]*)"', line)
#                 lang = re.search(r'LANGUAGE="([^"]*)"', line)
#                 print(f"Note: {t.group(1)}: {name.group(1) if name else '?'} "
#                       f"({lang.group(1) if lang else 'und'})")

#     if not variants:
#         segs = re.findall(r"#EXTINF:([\d.]+)", body)
#         dur = sum(float(x) for x in segs)
#         print(f"Note: media playlist • {len(segs)} segments • total {_fmt_dur(dur)}")
#         ans = input("\nDownload this stream? (y/N): ").strip().lower()
#         if ans == "y":
#             _download_direct(url, headers, "hls_stream")
#         return

#     print(f"Note: {len(variants)} variants found in master playlist")
#     variants.sort(key=lambda v: v["h"], reverse=True)
#     for i, v in enumerate(variants, 1):
#         print(f"{i}. {v['h']}p  ~? | {v['codecs']} | {v['bw'] / 1e6:.2f} Mbps")
#     ans = input("\nDownload a variant? (number or blank = exit): ").strip()
#     if not ans:
#         return
#     try:
#         v = variants[int(ans) - 1]
#     except Exception:
#         print("Invalid choice.")
#         return
#     if v["url"]:
#         _download_direct(v["url"], headers,
#                          f"hls_{v['h']}p" if v["h"] else "hls_stream")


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
#         sz = e.get("filesize") or e.get("filesize_approx")
#         extra = f" • ~{_fmt_size(sz)}" if sz else ""
#         print(f"{i}) {t}  [{_fmt_dur(e.get('duration'))}{extra}]")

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

#     if urls and site:
#         print("\nEstimating sizes for the selected videos...")
#         for i, u2 in enumerate(urls, 1):
#             try:
#                 opts2 = {"quiet": True, "no_warnings": True, "noplaylist": True,
#                          **_cookie_file_only(site)}
#                 with yt_dlp.YoutubeDL(opts2) as ydl:
#                     vi = ydl.extract_info(u2, download=False)
#                 sz = _size_by_height(vi or {})
#                 best = max(sz.values()) if sz else (vi or {}).get("filesize") or 0
#                 t = _one_line((vi or {}).get("title") or "?")
#                 print(f"Est: {i}. {t[:64]} ~{_fmt_size(best)}")
#             except Exception:
#                 pass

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

#     mode = os.environ.get("DL_HLS_MODE", "").strip()   # advanced stream tools
#     want_range = mode == "range"
#     want_subs = mode == "subs"
#     want_audio = mode == "audio"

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

#         if mode == "analyze":
#             _hls_inspect(url, headers)
#             return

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
#         attempts.append({"youtube": {"player_client": ["tv", "web_safari"]}})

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
#         audio_fmt = None
#         chapter_range = None

#         if want_audio:
#             heights = []

#         if heights:
#             if is_youtube:
#                 _print_quality_table(info, heights)   # Quality Inspector
#                 audio_fmt = _pick_audio_track(info)   # Audio Track Selector
#                 chapter_range = _pick_chapter(info)   # Smart Chapter Downloader
#             else:
#                 _print_qualities(info, heights)

#             choice = int(input("\nChoose quality: "))

#             if choice < 1 or choice > len(heights):
#                 print("Invalid choice.")
#                 return

#             height = heights[choice - 1]
#         else:
#             if want_audio:
#                 print("Audio only download.")
#             else:
#                 print("No separate qualities found. Best quality will be downloaded.")

#         filename = _ask_filename(info, "video")

#         dl_range = None
#         if want_range:
#             rt = input("\nTime range like 0:30-5:00 (blank = whole): ").strip()
#             if rt:
#                 try:
#                     dl_range = _parse_time_range(rt)
#                 except Exception:
#                     print("Invalid range, the whole stream will be downloaded.")

#         if height:
#             bv = f"bestvideo[height<={height}]"
#             if audio_fmt:
#                 fmt = f"{bv}+{audio_fmt}/{bv}+bestaudio/best[height<={height}]"
#             else:
#                 fmt = f"{bv}+bestaudio/best[height<={height}]"
#         elif want_audio:
#             fmt = "bestaudio/best"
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

#         if dl_range:
#             download_opts["download_ranges"] = lambda _i, _y: [{"start_time": dl_range[0], "end_time": dl_range[1]}]
#         if chapter_range:
#             download_opts["download_ranges"] = lambda _i, _y: [{"start_time": chapter_range[0], "end_time": chapter_range[1]}]
#         if want_subs:
#             download_opts["writesubtitles"] = True
#             download_opts["allsubtitles"] = True
#         if want_audio:
#             download_opts["format"] = "bestaudio/best"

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
import sys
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
# HLS PRO  —  بخش کاملاً مستقل برای لینک‌های m3u8
# Analyzer • Time Range • Multi-Track • Smart Segments • Diff • Health
# (به بخش‌های Beeg / Pornhub / YouTube / Instagram / TikTok دست نمی‌زند)
# =====================================================================

class HlsError(Exception):
    pass


_HLS_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:130.0) Gecko/20100101 Firefox/130.0"


def _env_int(name, default, low, high):
    try:
        return max(low, min(high, int(os.environ.get(name, default))))
    except ValueError:
        return default


class HlsClient:
    """درخواست‌های HTTP با هدر، کوکی، Byte-Range و Retry هوشمند."""

    def __init__(self, headers=None, use_cookies=False, retries=None):
        import http.cookiejar
        import urllib.request

        self.headers = {"User-Agent": _HLS_UA, **(headers or {})}
        self.retries = retries if retries is not None else _env_int("DL_HLS_RETRIES", 5, 0, 20)
        jar = http.cookiejar.CookieJar()
        if use_cookies:
            try:
                with yt_dlp.YoutubeDL({"quiet": True, **_cookie_opts("hls")}) as ydl:
                    for c in ydl.cookiejar:
                        jar.set_cookie(c)
            except Exception as e:
                print("Could not read cookies:", e)
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def get(self, url, byterange=None, limit=None, retries=None, stop=None):
        """برمی‌گرداند (data, final_url). byterange = (طول, شروع)"""
        import http.client
        import time
        import urllib.error
        import urllib.request

        if os.path.isfile(url):                      # فایل محلی (برای Diff)
            with open(url, "rb") as fh:
                return fh.read(), url

        retries = self.retries if retries is None else retries
        headers = dict(self.headers)
        if byterange:
            length, start = byterange
            headers["Range"] = f"bytes={start}-{start + length - 1}"
        elif limit:
            headers["Range"] = f"bytes=0-{limit - 1}"

        for attempt in range(retries + 1):
            if stop is not None and stop.is_set():
                raise HlsError("cancelled")
            wait = min(2 ** attempt * 0.5, 15)
            try:
                req = urllib.request.Request(url, headers=headers)
                with self.opener.open(req, timeout=25) as resp:
                    data = resp.read(limit) if limit else resp.read()
                    expected = resp.headers.get("Content-Length")
                    if not limit and expected and len(data) != int(expected):
                        raise HlsError(f"incomplete ({len(data)}/{expected} bytes)")
                    if byterange:
                        length, start = byterange
                        if resp.status == 200:       # سرور Range را نادیده گرفته
                            data = data[start:start + length]
                        if len(data) != length:
                            raise HlsError("wrong byte-range length")
                    return data, resp.geturl()
            except urllib.error.HTTPError as e:
                error = f"HTTP {e.code}"
                if e.code in (401, 403, 404, 410):   # تکرار فایده‌ای ندارد
                    raise HlsError(error + (" (link expired or headers/cookies needed)"
                                            if e.code in (401, 403) else ""))
                retry_after = e.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    wait = min(int(retry_after), 60)
            except (urllib.error.URLError, http.client.HTTPException,
                    TimeoutError, ConnectionError, OSError, HlsError) as e:
                error = str(e)
            if attempt < retries:
                time.sleep(wait)
        raise HlsError(error)


# ---------------------------- Parser ---------------------------------

def _hls_attrs(text):
    return {k: v.strip('"') for k, v in
            re.findall(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)', text)}


def _hls_range(text, previous_end):
    length, _, start = text.partition("@")
    return (int(length), int(start) if start else previous_end)


def _hls_parse(text, base):
    text = text.lstrip("\ufeff")
    if not text.lstrip().startswith("#EXTM3U"):
        raise HlsError("این فایل یک Playlist معتبر HLS نیست (#EXTM3U ندارد).")

    join = (lambda u: urljoin(base, u)) if "://" in base else (
        lambda u: u if "://" in u else os.path.join(os.path.dirname(base), u))

    pl = {"url": base, "master": False, "variants": [], "media": [], "iframes": 0,
          "segments": [], "seq": 0, "target": 0.0, "type": None,
          "endlist": False, "discontinuities": 0}

    stream = key = init = byterange = None
    duration = None
    discontinuity = False
    ends = {}

    for line in (l.strip() for l in text.splitlines()):
        if not line:
            continue
        tag, _, value = line.partition(":")

        if tag == "#EXT-X-STREAM-INF":
            stream = _hls_attrs(value)
            pl["master"] = True
        elif tag == "#EXT-X-I-FRAME-STREAM-INF":
            pl["iframes"] += 1
        elif tag == "#EXT-X-MEDIA":
            a = _hls_attrs(value)
            pl["master"] = True
            pl["media"].append({
                "type": a.get("TYPE", ""), "group": a.get("GROUP-ID", ""),
                "name": a.get("NAME", "?"), "lang": a.get("LANGUAGE", "und"),
                "default": a.get("DEFAULT") == "YES", "forced": a.get("FORCED") == "YES",
                "channels": a.get("CHANNELS", ""),
                "url": join(a["URI"]) if a.get("URI") else None,
            })
        elif tag == "#EXT-X-TARGETDURATION":
            pl["target"] = float(value)
        elif tag == "#EXT-X-MEDIA-SEQUENCE":
            pl["seq"] = int(value)
        elif tag == "#EXT-X-PLAYLIST-TYPE":
            pl["type"] = value.strip().upper()
        elif tag == "#EXT-X-ENDLIST":
            pl["endlist"] = True
        elif tag == "#EXT-X-DISCONTINUITY":
            discontinuity = True
            pl["discontinuities"] += 1
        elif tag == "#EXT-X-KEY":
            a = _hls_attrs(value)
            method = a.get("METHOD", "NONE")
            key = None if method == "NONE" else {
                "method": method, "url": join(a.get("URI", "")),
                "iv": a.get("IV"), "format": a.get("KEYFORMAT", "identity")}
        elif tag == "#EXT-X-MAP":
            a = _hls_attrs(value)
            init = {"url": join(a["URI"]),
                    "range": _hls_range(a["BYTERANGE"], 0) if "BYTERANGE" in a else None,
                    "key": key}
        elif tag == "#EXTINF":
            duration = float(value.split(",")[0])
        elif tag == "#EXT-X-BYTERANGE":
            byterange = value
        elif line.startswith("#"):
            continue
        elif stream is not None:
            w, _, h = stream.get("RESOLUTION", "0x0").partition("x")
            pl["variants"].append({
                "url": join(line), "w": int(w or 0), "h": int(h or 0),
                "bw": int(stream.get("BANDWIDTH", 0)),
                "avg": int(stream.get("AVERAGE-BANDWIDTH", 0)),
                "codecs": stream.get("CODECS", ""), "fps": stream.get("FRAME-RATE", ""),
                "vrange": stream.get("VIDEO-RANGE", ""),
                "audio": stream.get("AUDIO", ""), "subs": stream.get("SUBTITLES", "")})
            stream = None
        elif duration is not None:
            url = join(line)
            rng = None
            if byterange:
                rng = _hls_range(byterange, ends.get(url, 0))
                ends[url] = rng[0] + rng[1]
            start = (pl["segments"][-1]["start"] + pl["segments"][-1]["dur"]
                     if pl["segments"] else 0.0)
            pl["segments"].append({
                "url": url, "dur": duration, "start": start, "range": rng,
                "seq": pl["seq"] + len(pl["segments"]), "key": key, "init": init,
                "disc": discontinuity})
            duration = byterange = None
            discontinuity = False

    pl["variants"].sort(key=lambda v: (v["h"], v["bw"]), reverse=True)
    return pl


def _hls_load(client, url):
    data, final = client.get(url)
    return _hls_parse(data.decode("utf-8", "replace"), final)


def _hls_kind(pl):
    if pl["master"]:
        return "Master"
    if pl["endlist"] or pl["type"] == "VOD":
        return "VOD (Media)"
    return "EVENT (Live)" if pl["type"] == "EVENT" else "LIVE (Media)"


def _hls_duration(pl):
    return sum(s["dur"] for s in pl["segments"])


def _hls_encryption(pl):
    """(توضیح, قابل‌دانلود؟)"""
    keys = [s["key"] for s in pl["segments"] if s["key"]]
    if not keys:
        return "none", True
    methods = sorted({k["method"] for k in keys})
    ok = all(k["method"] == "AES-128" and k["format"] == "identity" for k in keys)
    return "+".join(methods) + ("" if ok else " (DRM — پشتیبانی نمی‌شود)"), ok


def _hls_codecs(text):
    names = {"avc1": "H.264", "avc3": "H.264", "hvc1": "H.265", "hev1": "H.265",
             "av01": "AV1", "vp09": "VP9", "mp4a": "AAC", "ac-3": "Dolby AC-3",
             "ec-3": "Dolby E-AC-3", "opus": "Opus", "stpp": "TTML", "wvtt": "WebVTT",
             "dvh1": "Dolby Vision"}
    out = [f"{names.get(c.strip().split('.')[0], '?')} ({c.strip()})"
           for c in text.split(",") if c.strip()]
    return ", ".join(out) or "?"


def _hls_vlabel(v):
    res = f"{v['w']}x{v['h']}" if v["h"] else "audio/unknown"
    return f"{res}  {(v['avg'] or v['bw']) / 1e6:.2f} Mbps"


def _hls_save_report(data, default):
    import json

    if input("\nSave report as JSON? (y/N): ").strip().lower() == "y":
        name = _safe_name(default, "hls_report") + ".json"
        with open(name, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        print("Saved:", os.path.abspath(name))


# --------------------------- 1) Analyzer ------------------------------

def _hls_analyze(client, master):
    print("\n========== HLS PLAYLIST ANALYZER ==========")
    print("Playlist type :", _hls_kind(master))
    report = {"url": master["url"], "type": _hls_kind(master),
              "variants": [], "media": master["media"]}

    variants = master["variants"] or [None]
    if master["master"]:
        print("Variants      :", len(master["variants"]))
        print("I-Frame lists :", master["iframes"])

    for i, v in enumerate(variants, 1):
        try:
            media = _hls_load(client, v["url"]) if v else master
        except HlsError as e:
            print(f"\n#{i} {_hls_vlabel(v)}  -> NOT READABLE: {e}")
            continue
        dur = _hls_duration(media)
        enc, _ = _hls_encryption(media)
        fmp4 = any(s["init"] for s in media["segments"])
        item = {"kind": _hls_kind(media), "segments": len(media["segments"]),
                "duration": round(dur, 2), "target": media["target"],
                "encryption": enc, "container": "fMP4" if fmp4 else "TS/other",
                "discontinuities": media["discontinuities"],
                "byterange": any(s["range"] for s in media["segments"])}
        if v:
            item.update(v)
            print(f"\n#{i}  {_hls_vlabel(v)}")
            print(f"    Bandwidth : peak {v['bw']:,} / avg {v['avg'] or '?'} bps")
            print(f"    Codec     : {_hls_codecs(v['codecs'])}")
            print(f"    FPS/Range : {v['fps'] or '?'} / {v['vrange'] or 'SDR?'}")
            print(f"    Audio grp : {v['audio'] or '-'}   Subtitle grp: {v['subs'] or '-'}")
            print(f"    Est. size : ~{_fmt_size(dur * (v['avg'] or v['bw']) / 8)}")
        print(f"    Type      : {item['kind']} | {item['container']} | enc: {enc}")
        print(f"    Segments  : {item['segments']} | {_fmt_dur(dur)} | target "
              f"{media['target']}s | discontinuity {media['discontinuities']}"
              f"{' | byte-range' if item['byterange'] else ''}")
        report["variants"].append(item)

    for kind in ("AUDIO", "SUBTITLES", "CLOSED-CAPTIONS"):
        tracks = [m for m in master["media"] if m["type"] == kind]
        if tracks:
            print(f"\n{kind} ({len(tracks)}):")
            for m in tracks:
                flags = " [default]" * m["default"] + " [forced]" * m["forced"]
                print(f"  - [{m['group']}] {m['name']} ({m['lang']}) "
                      f"{m['channels'] and m['channels'] + 'ch'}{flags}"
                      f"{'' if m['url'] else ' (inside video)'}")
    _hls_save_report(report, "hls_report")


# ------------------------- 2) Health Check ----------------------------

def _hls_health(client, media, sample=40):
    """True اگر دانلود منطقی است. sample=0 یعنی همه‌ی سگمنت‌ها."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    segs = media["segments"]
    if not segs:
        print("Health: هیچ سگمنتی در Playlist نیست.")
        return False

    enc, ok = _hls_encryption(media)
    if not ok:
        print("Health: رمزنگاری", enc)
        return False

    if sample and len(segs) > sample:
        step = (len(segs) - 1) / (sample - 1)
        chosen = [segs[round(i * step)] for i in range(sample)]
    else:
        chosen = segs

    problems = []
    for item_url in {s["key"]["url"] for s in chosen if s["key"]}:
        try:
            if len(client.get(item_url, retries=1)[0]) != 16:
                problems.append("key length is not 16 bytes")
        except HlsError as e:
            problems.append(f"key: {e}")
    if any(s["key"] for s in segs) and not _hls_aes():
        problems.append("AES library missing: python -m pip install pycryptodomex")
    for url, rng in {(s["init"]["url"], s["init"]["range"]) for s in chosen if s["init"]}:
        try:
            client.get(url, byterange=rng, limit=None if rng else 1024, retries=1)
        except HlsError as e:
            problems.append(f"init segment: {e}")

    def probe(seg):
        t = time.time()
        try:
            data, _ = client.get(seg["url"], limit=1024, retries=1) if not seg["range"] \
                else client.get(seg["url"], byterange=seg["range"], retries=1)
            if not data or data.lstrip()[:1] == b"<":
                return seg, "empty/HTML response", 0
            return seg, None, time.time() - t
        except HlsError as e:
            return seg, str(e), 0

    print(f"\nHealth check: testing {len(chosen)}/{len(segs)} segments...")
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(probe, chosen))

    bad = [(s, err) for s, err, _ in results if err]
    times = [t for _, err, t in results if not err]
    risk = 100 * len(bad) / len(chosen)

    print(f"  Reachable : {len(chosen) - len(bad)}/{len(chosen)}")
    if times:
        print(f"  Latency   : {1000 * sum(times) / len(times):.0f} ms avg")
    for s, err in bad[:5]:
        print(f"  BAD seq {s['seq']}: {err}")
    for p in problems:
        print("  PROBLEM   :", p)
    if not media["endlist"]:
        print("  NOTE      : استریم زنده است؛ سگمنت‌های قدیمی ممکن است حذف شوند.")
    verdict = "FAIL" if problems or risk > 30 else "WARNING" if bad else "GOOD"
    print(f"  Incomplete-output risk: {100 if problems else risk:.0f}%  ->  {verdict}"
          f"{'  (sample based)' if len(chosen) < len(segs) else ''}")
    return verdict != "FAIL"


# ----------------------- 3) Smart Downloader --------------------------

def _hls_aes():
    """تابع رمزگشایی AES-128-CBC از هر کتابخانه‌ای که نصب باشد."""
    for module in ("Cryptodome.Cipher.AES", "Crypto.Cipher.AES"):
        try:
            aes = __import__(module, fromlist=["new"])
            return lambda key, iv, d: aes.new(key, aes.MODE_CBC, iv).decrypt(d)
        except ImportError:
            pass
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        def dec(key, iv, d):
            c = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
            return c.update(d) + c.finalize()
        return dec
    except ImportError:
        return None


def _hls_sniff(data):
    """پسوند درست را از محتوا تشخیص می‌دهد."""
    if data[:1] == b"G":
        return "ts"
    if data[4:8] in (b"styp", b"moof", b"sidx", b"ftyp", b"moov", b"emsg", b"prft", b"free"):
        return "m4s"
    if data.lstrip(b"\xef\xbb\xbf")[:6] == b"WEBVTT":
        return "vtt"
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xF0 == 0xF0):
        return "aac"
    if data[:2] == b"\x0b\x77":
        return "ac3"
    return None


def _hls_validate(data, url):
    """سگمنت خراب را تشخیص می‌دهد."""
    if not data:
        raise HlsError("empty segment")
    if data.lstrip()[:1] == b"<":
        raise HlsError("server returned HTML instead of media")
    path = urlparse(url).path.lower()
    kind = _hls_sniff(data)
    if path.endswith(".ts") and kind not in ("ts", "aac", "ac3"):
        raise HlsError("corrupt TS segment (no sync byte)")
    if kind == "ts" and len(data) > 376 and not (data[188:189] == data[376:377] == b"G"):
        raise HlsError("corrupt TS segment (lost sync)")
    if path.endswith(".m4s") and kind != "m4s":
        raise HlsError("corrupt fMP4 segment")


class HlsDownloader:
    """دانلود موازی، Retry، تشخیص خرابی و ادامه‌ی دانلود (Resume)."""

    def __init__(self, client, workdir, threads):
        import json
        import threading

        self.client, self.dir, self.threads = client, workdir, threads
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.keys = {}
        os.makedirs(workdir, exist_ok=True)
        self.state_path = os.path.join(workdir, "state.json")
        try:
            with open(self.state_path, encoding="utf-8") as fh:
                self.state = json.load(fh)
        except (OSError, ValueError):
            self.state = {}

    def save_state(self):
        import json

        with self.lock:
            with open(self.state_path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(self.state, fh)
            os.replace(self.state_path + ".tmp", self.state_path)

    def _decrypt(self, data, key, seq):
        if not key:
            return data
        with self.lock:
            raw = self.keys.get(key["url"])
        if raw is None:
            raw = self.client.get(key["url"])[0]
            if len(raw) != 16:
                raise HlsError("bad AES key")
            with self.lock:
                self.keys[key["url"]] = raw
        aes = _hls_aes()
        if not aes:
            raise HlsError("run: python -m pip install pycryptodomex")
        iv = (int(key["iv"], 16) if key["iv"] else seq).to_bytes(16, "big")
        if not data or len(data) % 16:
            raise HlsError("corrupt encrypted segment")
        out = aes(raw, iv, data)
        pad = out[-1]
        if not 1 <= pad <= 16 or out[-pad:] != bytes([pad]) * pad:
            raise HlsError("decrypt failed (wrong key/IV or damaged data)")
        return out[:-pad]

    def _one(self, tag, seg, is_init=False, retries=None):
        """یک سگمنت را می‌گیرد و اسم فایل محلی را برمی‌گرداند."""
        import hashlib
        import time

        # توکن‌های Query با هر بار لینک گرفتن عوض می‌شوند، پس در شناسه نیستند
        ident = f"{urlparse(seg['url']).path}|{seg.get('range')}|{seg.get('seq')}"
        sid = f"{tag}_init_{hashlib.md5(ident.encode()).hexdigest()[:10]}" if is_init \
            else f"{tag}_{seg['seq']}"

        old = self.state.get(sid)
        if old and old["id"] == ident:
            try:
                with open(os.path.join(self.dir, old["file"]), "rb") as fh:
                    if hashlib.sha1(fh.read()).hexdigest() == old["sha1"]:
                        return old["file"]
            except OSError:
                pass

        retries = self.client.retries if retries is None else retries
        for attempt in range(retries + 1):
            try:
                data, _ = self.client.get(seg["url"], byterange=seg.get("range"),
                                          stop=self.stop)
                data = self._decrypt(data, seg.get("key"), seg.get("seq") or 0)
                if not is_init:
                    _hls_validate(data, seg["url"])
                break
            except HlsError as e:
                # خطاهای دائمی را دوباره امتحان نکن
                if attempt >= retries or self.stop.is_set() or "HTTP 4" in str(e):
                    raise
                time.sleep(min(attempt + 1, 5))

        name = f"{sid}." + ("mp4" if is_init else _hls_sniff(data) or "ts")
        path = os.path.join(self.dir, name)
        with open(path + ".part", "wb") as fh:
            fh.write(data)
        os.replace(path + ".part", path)
        with self.lock:
            self.state[sid] = {"id": ident, "file": name, "size": len(data),
                               "sha1": hashlib.sha1(data).hexdigest()}
        return name

    def fetch(self, tag, segs, quiet=False):
        """برمی‌گرداند (files={seq: (file, init_file)}, failed=[seg])"""
        import time
        from concurrent.futures import ThreadPoolExecutor, as_completed

        inits, files, failed = {}, {}, []
        for s in segs:
            if s["init"]:
                k = (s["init"]["url"], s["init"]["range"])
                if k not in inits:
                    inits[k] = self._one(tag, {**s["init"], "seq": s["seq"]}, is_init=True)

        def done(s, name):
            init = inits[(s["init"]["url"], s["init"]["range"])] if s["init"] else None
            files[s["seq"]] = (name, init)

        pool = ThreadPoolExecutor(self.threads)
        jobs = {pool.submit(self._one, tag, s): s for s in segs}
        started, count, size = time.time(), 0, 0
        try:
            for job in as_completed(jobs):
                s = jobs[job]
                try:
                    name = job.result()
                    done(s, name)
                    size += os.path.getsize(os.path.join(self.dir, name))
                except HlsError:
                    failed.append(s)
                count += 1
                if count % 20 == 0:
                    self.save_state()
                if not quiet:
                    speed = size / max(time.time() - started, 0.1)
                    print(f"\r[{tag}] {count}/{len(segs)}  {_fmt_size(size)}  "
                          f"{_fmt_size(speed)}/s  failed: {len(failed)}   ", end="", flush=True)
        except KeyboardInterrupt:
            self.stop.set()
            pool.shutdown(wait=False, cancel_futures=True)
            self.save_state()
            raise
        pool.shutdown()

        if failed:          # دور دوم: تک‌کانکشن و آرام
            print(f"\nRetrying {len(failed)} failed segments one by one...")
            still = []
            for s in sorted(failed, key=lambda x: x["seq"]):
                try:
                    time.sleep(1)
                    done(s, self._one(tag, s, retries=2))
                except HlsError as e:
                    print(f"  seq {s['seq']}: {e}")
                    still.append(s)
            failed = still
        if not quiet:
            print()
        self.save_state()
        return files, failed

    def local_playlist(self, tag, segs, files):
        """Playlist محلی می‌سازد تا ffmpeg با زمان‌بندی درست آن را بخواند."""
        lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-PLAYLIST-TYPE:VOD",
                 f"#EXT-X-TARGETDURATION:{int(max(s['dur'] for s in segs)) + 1}"]
        current_init, previous = None, None
        for s in segs:
            if s["seq"] not in files:
                previous = None
                continue
            name, init = files[s["seq"]]
            gap = previous is not None and s["seq"] != previous + 1
            if s["disc"] or gap:
                lines.append("#EXT-X-DISCONTINUITY")
            if init and init != current_init:
                lines.append(f'#EXT-X-MAP:URI="{init}"')
                current_init = init
            lines += [f"#EXTINF:{s['dur']:.6f},", name]
            previous = s["seq"]
        lines.append("#EXT-X-ENDLIST")
        path = os.path.join(self.dir, f"{tag}.m3u8")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        return path

    def record_live(self, tracks, minutes):
        """tracks = {tag: media_url}. سگمنت‌های تازه را تا پایان زمان می‌گیرد."""
        import time

        got = {t: ([], {}) for t in tracks}
        failed, last = [], {}
        end = time.time() + minutes * 60
        print(f"\nRecording live for {minutes} min  (Ctrl+C = stop and save)")
        try:
            while True:
                wait, ended = 4.0, True
                for tag, url in tracks.items():
                    pl = _hls_load(self.client, url)
                    new = [s for s in pl["segments"] if s["seq"] > last.get(tag, -1)]
                    if new:
                        if tag in last and new[0]["seq"] > last[tag] + 1:
                            print(f"\n[{tag}] WARNING: missed {new[0]['seq'] - last[tag] - 1} segments")
                        files, bad = self.fetch(tag, new, quiet=True)
                        got[tag][0].extend(new)
                        got[tag][1].update(files)
                        failed += bad
                        last[tag] = new[-1]["seq"]
                    wait = max(1.0, (pl["target"] or 6) / 2)
                    ended = ended and pl["endlist"]
                total = sum(s["dur"] for s in next(iter(got.values()))[0])
                print(f"\rRecorded: {_fmt_dur(total)}   ", end="", flush=True)
                if ended or time.time() >= end:
                    break
                time.sleep(wait)
        except (KeyboardInterrupt, HlsError) as e:
            print("\nRecording stopped.", e)
            self.stop.clear()
        print()
        return got, failed


# ------------------------------ Subtitles -----------------------------

def _hls_vtt_time(text):
    sec = 0.0
    for part in text.replace(",", ".").split(":"):
        sec = sec * 60 + float(part)
    return sec


def _hls_srt_time(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _hls_subtitles(workdir, segs, files, rng, out_path):
    """سگمنت‌های WebVTT را به یک SRT تمیز تبدیل می‌کند."""
    cues, first_mpegts = set(), None
    for s in segs:
        if s["seq"] not in files:
            continue
        with open(os.path.join(workdir, files[s["seq"]][0]), encoding="utf-8-sig",
                  errors="replace") as fh:
            text = fh.read().replace("\r", "")
        offset = 0.0
        m = re.search(r"X-TIMESTAMP-MAP=(.*)", text)
        if m:
            ts = re.search(r"MPEGTS:(\d+)", m.group(1))
            local = re.search(r"LOCAL:([\d:.]+)", m.group(1))
            if ts and local:
                first_mpegts = int(ts.group(1)) if first_mpegts is None else first_mpegts
                offset = (int(ts.group(1)) - first_mpegts) / 90000 - _hls_vtt_time(local.group(1))
        for block in re.split(r"\n\s*\n", text):
            t = re.search(r"([\d:.]+)\s*-->\s*([\d:.]+)[^\n]*\n(.*)", block, re.S)
            if t:
                body = re.sub(r"</?[cv][^>]*>", "", t.group(3)).strip()
                cues.add((round(_hls_vtt_time(t.group(1)) + offset, 3),
                          round(_hls_vtt_time(t.group(2)) + offset, 3), body))
    out, n = [], 0
    for start, end, body in sorted(cues):
        if rng:
            if end <= rng[0] or start >= rng[1]:
                continue
            start, end = max(start, rng[0]) - rng[0], min(end, rng[1]) - rng[0]
        n += 1
        out.append(f"{n}\n{_hls_srt_time(start)} --> {_hls_srt_time(end)}\n{body}\n")
    if not n:
        return None
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out))
    return out_path


# ------------------------------- Output -------------------------------

def _hls_ffmpeg(args):
    import shutil
    import subprocess

    opts = {}
    if not _locate_ffmpeg(opts):
        raise HlsError("ffmpeg not found")
    folder = opts.get("ffmpeg_location")
    exe = os.path.join(folder, "ffmpeg.exe" if os.name == "nt" else "ffmpeg") \
        if folder else shutil.which("ffmpeg")
    done = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", *args],
                          capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise HlsError("ffmpeg: " + done.stderr.strip()[-600:])


def _hls_unique(name, ext):
    path, i = f"{name}.{ext}", 1
    while os.path.exists(path):
        path, i = f"{name} ({i}).{ext}", i + 1
    return path


def _hls_input(path, offset):
    return (["-ss", f"{offset:.3f}"] if offset > 0.01 else []) + \
        ["-allowed_extensions", "ALL", "-protocol_whitelist", "file,crypto", "-i", path]


# ------------------------------ Download ------------------------------

def _hls_ask_tracks(master, variant, kind):
    group = variant["audio" if kind == "AUDIO" else "subs"] if variant else ""
    tracks = [m for m in master["media"] if m["type"] == kind and m["url"]
              and (not group or m["group"] == group)]
    if not tracks:
        return []
    print(f"\n{kind} tracks:")
    default = 0
    for i, m in enumerate(tracks, 1):
        print(f"{i}) {m['name']} ({m['lang']}){' [default]' if m['default'] else ''}")
        default = i if m["default"] else default
    if kind == "AUDIO":
        default = default or 1
    text = input(f"Select (e.g. 1,3 | all | 0 = none) [{default}]: ").strip() or str(default)
    try:
        return [tracks[i] for i in _parse_selection(text, len(tracks))]
    except ValueError:
        print("Invalid selection, skipped.")
        return []


def _hls_download(client, master, action):
    """action: full | range | audio | subs | tracks"""
    import hashlib
    import shutil

    variant, video_url = None, None
    if master["master"]:
        if not master["variants"]:
            raise HlsError("Master playlist has no variants.")
        print("\nAvailable qualities:\n")
        for i, v in enumerate(master["variants"], 1):
            print(f"{i}. {_hls_vlabel(v)} | {_hls_codecs(v['codecs'])}")
        pick = input("\nChoose quality [1 = best]: ").strip() or "1"
        if not pick.isdigit() or not 1 <= int(pick) <= len(master["variants"]):
            print("Invalid choice.")
            return
        variant = master["variants"][int(pick) - 1]
        video_url = variant["url"]
    else:
        video_url = master["url"]

    audios = _hls_ask_tracks(master, variant, "AUDIO") if action != "subs" else []
    subs = _hls_ask_tracks(master, variant, "SUBTITLES") if action != "audio" else []

    separate = False
    if action == "tracks":
        separate = input("\n1) One MP4 with all tracks  2) Separate files [1]: ").strip() == "2"
    if action == "subs" and not subs:
        print("No separate subtitle tracks in this stream.")
        return

    # کدام Playlistها لازم است؟  tag -> (url, نوع, اطلاعات)
    tracks = {}
    need_video = action in ("full", "range", "tracks") or (action == "audio" and not audios)
    if need_video:
        tracks["video"] = (video_url, "video", None)
    for i, m in enumerate(audios, 1):
        tracks[f"audio{i}"] = (m["url"], "audio", m)
    for i, m in enumerate(subs, 1):
        tracks[f"sub{i}"] = (m["url"], "sub", m)

    media = {tag: _hls_load(client, t[0]) for tag, t in tracks.items()}
    main_pl = next(iter(media.values()))
    for pl in media.values():
        enc, ok = _hls_encryption(pl)
        if not ok:
            print("\nاین استریم", enc, "است و دانلود نمی‌شود.")
            return

    live = not main_pl["endlist"]
    rng, minutes = None, 0
    if live:
        text = input("\nLive stream. Record how many minutes? [0 = current window]: ").strip()
        minutes = float(text or 0)
    if action == "range" or (not minutes and action != "full" and
                             input("\nOnly a time range? (y/N): ").strip().lower() == "y"):
        total = _hls_duration(main_pl)
        text = input(f"Time range like 0:30-5:00 (length {_fmt_dur(total)}): ").strip()
        a, b = _parse_time_range(text)
        if minutes or not 0 <= a < b or a >= total:
            print("Invalid range.")
            return
        rng = (a, min(b, total))

    precise = bool(rng) and input(
        "Frame-accurate cut? Re-encodes, slower (y/N): ").strip().lower() == "y"

    if not minutes and not _hls_health(client, main_pl, sample=8):
        if input("\nHealth check failed. Continue anyway? (y/N): ").strip().lower() != "y":
            return

    name = _ask_filename({}, "hls_video")
    text = input(f"Connections 1-16 [{_env_int('DL_HLS_THREADS', 4, 1, 16)}]: ").strip()
    threads = max(1, min(16, int(text))) if text.isdigit() else _env_int("DL_HLS_THREADS", 4, 1, 16)

    # پوشه‌ی کار از روی مسیر Playlist ساخته می‌شود تا Resume کار کند
    uid = hashlib.md5("|".join(urlparse(t[0]).path for t in tracks.values())
                      .encode()).hexdigest()[:12]
    if minutes:
        uid += "_live_" + str(main_pl["seq"])
    workdir = os.path.abspath(os.path.join("hls_work", uid))
    dl = HlsDownloader(client, workdir, threads)

    plan, failed = {}, []
    try:
        if minutes:
            plan, failed = dl.record_live({t: v[0] for t, v in tracks.items()}, minutes)
        else:
            for tag, pl in media.items():
                segs = [s for s in pl["segments"]
                        if not rng or (s["start"] < rng[1] and s["start"] + s["dur"] > rng[0])]
                files, bad = dl.fetch(tag, segs)
                plan[tag] = (segs, files)
                failed += bad
    except KeyboardInterrupt:
        print("\nStopped. Run the same link again to resume.")
        return

    if failed:
        print(f"\n{len(failed)} segments could not be downloaded.")
        if input("Build output with gaps? (y/N): ").strip().lower() != "y":
            print("Kept in", workdir, "- run again to resume.")
            return

    print("\nBuilding output...")
    inputs, outputs = {}, []
    for tag, (segs, files) in plan.items():
        _, kind, info = tracks[tag]
        if not segs or not files:
            print(f"[{tag}] nothing downloaded, skipped.")
            continue
        if kind == "sub":
            path = os.path.join(workdir, tag + ".srt")
            if _hls_subtitles(workdir, segs, files, rng, path):
                inputs[tag] = (path, kind, info, 0)
            else:
                print(f"[{tag}] no WebVTT cues found (unsupported subtitle format?)")
        else:
            offset = max(0.0, rng[0] - segs[0]["start"]) if rng else 0
            inputs[tag] = (dl.local_playlist(tag, segs, files), kind, info, offset)

    length = ["-t", f"{rng[1] - rng[0]:.3f}"] if rng else []
    vcodec = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"] if precise else ["-c:v", "copy"]
    acodec = ["-c:a", "aac", "-b:a", "192k"] if precise else ["-c:a", "copy"]

    def lang(info):
        return re.sub(r"[^A-Za-z-]", "", info["lang"]) or "und"

    try:
        if separate or action in ("audio", "subs"):
            for tag, (path, kind, info, offset) in inputs.items():
                if kind == "sub":
                    out = _hls_unique(f"{name}.{lang(info)}", "srt")
                    shutil.copy(path, out)
                elif kind == "video" and action != "audio":
                    out = _hls_unique(name, "mp4")
                    keep = [] if audios else ["-map", "0:a?"]
                    _hls_ffmpeg([*_hls_input(path, offset), *length, "-map", "0:v:0?",
                                 *keep, *vcodec, *acodec, out])
                else:
                    label = f"{name}.{lang(info)}" if info else name
                    args = [*_hls_input(path, offset), *length, "-map", "0:a", *acodec]
                    out = _hls_unique(label, "m4a")
                    try:
                        _hls_ffmpeg([*args, out])
                    except HlsError:          # مثلاً AC-3 که در m4a جا نمی‌شود
                        if os.path.exists(out):
                            os.remove(out)
                        out = _hls_unique(label, "mka")
                        _hls_ffmpeg([*args, out])
                outputs.append(out)
        else:
            args, maps, meta, counts = [], [], [], {"a": 0, "s": 0}
            for index, (tag, (path, kind, info, offset)) in enumerate(inputs.items()):
                args += ["-i", path] if kind == "sub" else _hls_input(path, offset)
                if kind == "video":
                    maps += ["-map", f"{index}:v:0?"]
                    if not any(v[1] == "audio" for v in inputs.values()):
                        maps += ["-map", f"{index}:a?"]
                else:
                    t = kind[0]
                    maps += ["-map", f"{index}:{t}"]
                    meta += [f"-metadata:s:{t}:{counts[t]}", f"language={lang(info)}",
                             f"-metadata:s:{t}:{counts[t]}", f"title={info['name']}"]
                    counts[t] += 1
            if not inputs:
                raise HlsError("nothing to build")
            out = _hls_unique(name, "mp4")
            _hls_ffmpeg([*args, *maps, *vcodec, *acodec, "-c:s", "mov_text", *meta,
                         *length, "-movflags", "+faststart", out])
            outputs.append(out)
    except HlsError as e:
        print("\nError:", e)
        print("Segments are kept in", workdir)
        return

    if not outputs:
        print("No output was created. Segments are kept in", workdir)
        return
    for out in outputs:
        print(f"Saved: {os.path.abspath(out)}  ({_fmt_size(os.path.getsize(out))})")
    if failed or os.environ.get("DL_HLS_KEEP") == "1":
        print("Segments kept in", workdir)
    else:
        shutil.rmtree(workdir, ignore_errors=True)
    print("\nDownload finished!")


# --------------------------- 4) Playlist Diff -------------------------

def _hls_diff(client, first):
    other = input("\nSecond playlist (URL or local .m3u8 file): ").strip().strip('"')
    if not other:
        return
    second = _hls_load(client, other)
    result = {}

    def compare(title, a, b):
        added, removed = sorted(set(b) - set(a)), sorted(set(a) - set(b))
        changed = sorted(k for k in set(a) & set(b) if a[k] != b[k])
        result[title] = {"added": added, "removed": removed,
                         "changed": {k: [a[k], b[k]] for k in changed}}
        print(f"\n{title}: +{len(added)}  -{len(removed)}  ~{len(changed)}")
        for mark, items in (("+", added), ("-", removed)):
            for k in items[:10]:
                print(f"  {mark} {k}")
        for k in changed[:10]:
            print(f"  ~ {k}: {a[k]} -> {b[k]}")

    local = os.path.isfile(other)     # فایل محلی مسیر کامل ندارد → فقط اسم فایل

    def segments(pl):
        key = (lambda u: os.path.basename(urlparse(u).path)) if local \
            else (lambda u: urlparse(u).path)
        return {key(s["url"]) + (f"@{s['range']}" if s["range"] else ""):
                round(s["dur"], 3) for s in pl["segments"]}

    print("\nTypes:", _hls_kind(first), "  vs  ", _hls_kind(second))
    if first["master"] != second["master"]:
        print("یکی Master و دیگری Media است؛ دو Playlist هم‌نوع بده.")
        return

    if first["master"]:
        def variants(pl):
            return {f"{v['w']}x{v['h']} {v['codecs']}": v["bw"] for v in pl["variants"]}

        def tracks(pl):
            return {f"{m['type']} {m['lang']} {m['name']} [{m['group']}]":
                    [m["default"], m["channels"]] for m in pl["media"]}

        compare("Qualities (bandwidth)", variants(first), variants(second))
        compare("Audio/Subtitle tracks", tracks(first), tracks(second))
        if first["variants"] and second["variants"]:
            a = _hls_load(client, first["variants"][0]["url"])
            b = _hls_load(client, second["variants"][0]["url"])
            compare("Segments of best quality", segments(a), segments(b))
    else:
        compare("Segments", segments(first), segments(second))
        print(f"\nMedia sequence: {first['seq']} -> {second['seq']}")
        print(f"Duration: {_fmt_dur(_hls_duration(first))} -> {_fmt_dur(_hls_duration(second))}")
    _hls_save_report(result, "hls_diff")


# ------------------------------ HLS Menu ------------------------------

def hls_pro_main(url):
    print("\n========== HLS PRO ==========")
    headers, use_cookies = {}, False
    if input("Use Firefox cookies / hls_cookies.txt? (y/N): ").strip().lower() == "y":
        use_cookies = True
    if input("Add custom headers (Referer, Cookie, ...)? (y/N): ").strip().lower() == "y":
        for key in ("Referer", "Origin", "User-Agent", "Cookie"):
            value = input(f"{key}: ").strip()
            if value:
                headers[key] = value

    actions = {"1": "analyze", "2": "health", "3": "full", "4": "range",
               "5": "tracks", "6": "audio", "7": "subs", "8": "diff"}

    try:
        client = HlsClient(headers, use_cookies)
        master = _hls_load(client, url)
        mode = os.environ.get("DL_HLS_MODE", "").strip()   # سازگار با حالت‌های قبلی

        while True:
            action = mode
            if action not in actions.values():
                print(f"\n[{_hls_kind(master)}]")
                print("1) Analyze playlist      5) Multi-track extractor")
                print("2) Stream health check   6) Audio only")
                print("3) Smart download        7) Subtitles only")
                print("4) Time range download   8) Playlist diff")
                choice = input("Choose (0 = exit): ").strip()
                if choice in ("", "0"):
                    return
                action = actions.get(choice)

            if action == "analyze":
                _hls_analyze(client, master)
            elif action == "health":
                target = master
                if master["master"]:
                    if not master["variants"]:
                        raise HlsError("No variants.")
                    target = _hls_load(client, master["variants"][0]["url"])
                full = input("Test ALL segments? (y/N): ").strip().lower() == "y"
                _hls_health(client, target, 0 if full else 40)
            elif action == "diff":
                _hls_diff(client, master)
            elif action:
                _hls_download(client, master, action)
            else:
                print("Invalid choice.")

            if mode in actions.values():
                return
    except (HlsError, ValueError) as e:
        print("\nHLS error:", e)
    except KeyboardInterrupt:
        print("\nCancelled.")


def _is_hls_link(url):
    """فقط لینک‌های m3u8 (به‌جز YouTube) به HLS PRO می‌روند."""
    host = (urlparse(url).hostname or "").lower()
    if "youtube" in host or "youtu.be" in host:
        return False
    return ".m3u8" in url.lower()


# =====================================================================
# انتخاب خودکار بر اساس لینک
# =====================================================================

def _dispatch(url):
    # HLS PRO: لینک m3u8 یا پیشوند "hls:" (برای لینک‌های بدون پسوند)
    if url.lower().startswith("hls:"):
        hls_pro_main(url[4:].strip())
        return
    if _is_hls_link(url) and sys.stdin.isatty():
        hls_pro_main(url)
        return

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