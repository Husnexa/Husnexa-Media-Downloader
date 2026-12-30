import os
import sys
import re
import copy
import json
import time
import shutil
import hashlib
import tempfile
import threading
import ctypes
from datetime import datetime
from urllib.parse import urlparse, parse_qs
import imageio_ffmpeg
import yt_dlp
import husnexa_extractors
import transcript

# Generic URL regex matching any web video / audio link
URL_REGEX = re.compile(r'https?://[^\s<>"]+')

# (platform label, hostnames matched exactly or as a parent domain)
PLATFORM_HOSTS = (
    ('YouTube', ('youtube.com', 'youtu.be')),
    ('X (Twitter)', ('twitter.com', 'x.com')),
    ('Facebook', ('facebook.com', 'fb.watch', 'fb.com')),
    ('Instagram', ('instagram.com',)),
    ('TikTok', ('tiktok.com',)),
    ('Snapchat', ('snapchat.com',)),
    ('Threads', ('threads.com', 'threads.net')),
    ('Reddit', ('reddit.com', 'redd.it')),
    ('Twitch', ('twitch.tv',)),
    ('SoundCloud', ('soundcloud.com',)),
    ('Vimeo', ('vimeo.com',)),
    ('Pinterest', ('pinterest.com', 'pin.it')),
    ('Dailymotion', ('dailymotion.com',)),
)

COOKIE_BROWSERS = ('chrome', 'edge', 'brave', 'firefox', 'opera', 'chromium', 'vivaldi')

# Error kinds that a signed-in session can fix
COOKIE_KINDS = ('bot', 'age', 'members', 'private', 'login')

TRIED_COOKIES_HINT = (
    "The app tried your saved sign-ins and they didn't work. "
    "Sign in to the site in Firefox and try again, or import a cookies.txt file."
)

# (kind, message for the user, lowercase text that identifies it), checked in order
ERROR_RULES = (
    ('cookies', "Couldn't read that browser's cookies. Close the browser and try again, or import a cookies.txt file.",
     ('could not copy chrome cookie', 'failed to decrypt', 'cookies database', 'failed to load cookies')),
    ('bot', "This site wants to confirm you're not a bot. Sign in to it in your browser and try again.",
     ('not a bot',)),
    ('age', "This video is age-restricted. Sign in to an adult account in your browser and try again.",
     ('confirm your age', 'age-restricted', 'age restricted', 'inappropriate for some users')),
    ('members', "This video is only for channel members or subscribers.",
     ('members-only', 'members only', 'join this channel', 'subscriber-only', 'subscribers only')),
    ('private', "This video is private. You need to be signed in to an account that can see it.",
     ('private video', 'video is private', 'content is private', 'account is private')),
    ('geo', "This video isn't available in your country.",
     ('available in your country', 'not available from your location', 'geo restriction', 'geo-restrict',
      'blocked it in your country')),
    ('rate', "This site is limiting requests right now. Wait a few minutes and try again.",
     ('too many requests', 'http error 429')),
    ('login', "This site needs you to be signed in. Sign in to it in your browser and try again.",
     ('sign in to', 'log in to', 'login required', 'you must log in', 'please log in', 'requires authentication',
      'use --cookies')),
    ('unavailable', "This video is unavailable. It may have been removed.",
     ('video unavailable', 'video is unavailable', 'has been removed', 'no longer available', 'does not exist', 'http error 404')),
    ('unsupported', "This link isn't supported. Check that it points to a video or audio page.",
     ('unsupported url',)),
    ('format', "That quality isn't available for this video. Choose another one.",
     ('requested format is not available',)),
    ('disk', "There isn't enough disk space. Free some space or choose another folder.",
     ('no space left', 'not enough space', 'errno 28')),
    ('network', "Couldn't reach the site. Check your internet connection and try again.",
     ('getaddrinfo', 'timed out', 'connection reset', 'connection was reset', 'recv failure', 'connection aborted',
      'network is unreachable', 'unable to download webpage', 'failed to resolve')),
)

# Cookie source that last worked for each site, kept until the app closes
_working_cookie_sources = {}
_signin_hosts = {}   # host -> when it last needed the extension's sign-in
SIGNIN_SECONDS = 30 * 60

class FriendlyDownloadError(Exception):
    """A failed download or lookup whose message is ready to show to the user."""

def detect_platform(url):
    """Identify the source platform of a given URL for visual badging."""
    host = (urlparse(url.strip()).hostname or '').lower()
    for name, domains in PLATFORM_HOSTS:
        if any(host == d or host.endswith('.' + d) for d in domains):
            return name
    return 'Online Video'

def get_ffmpeg_path():
    """Locate ffmpeg executable from PyInstaller bundle, imageio-ffmpeg or system path."""
    if getattr(sys, 'frozen', False):
        exe_dir = os.path.dirname(sys.executable)
        bundle_dir = getattr(sys, '_MEIPASS', exe_dir)
        for check_path in [
            bundle_dir,
            exe_dir,
            os.path.join(bundle_dir, 'imageio_ffmpeg', 'binaries'),
            os.path.join(exe_dir, 'imageio_ffmpeg', 'binaries'),
        ]:
            if os.path.isdir(check_path):
                for fname in os.listdir(check_path):
                    if fname.startswith('ffmpeg') and fname.endswith('.exe'):
                        return os.path.join(check_path, fname)
            f = os.path.join(check_path, 'ffmpeg.exe')
            if os.path.exists(f):
                return f

    try:
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    return "ffmpeg"

def get_cookie_file():
    """Check if cookies.txt exists in appdata, app dir, or current dir."""
    candidates = []
    try:
        import updater
        candidates.append(os.path.join(updater.get_local_appdata_dir(), 'cookies.txt'))
    except Exception:
        pass
    if getattr(sys, 'frozen', False):
        exe_dir = os.path.dirname(sys.executable)
        candidates.append(os.path.join(exe_dir, 'cookies.txt'))
    if '__file__' in globals():
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cookies.txt'))
        
    for path in candidates:
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
    return None

def get_cookie_opts(cookie_source=None):
    """Returns yt-dlp cookie options for a browser name or 'file'; anything else uses no cookies."""
    source = str(cookie_source or '').lower()
    if source in COOKIE_BROWSERS:
        return {'cookiesfrombrowser': (source,)}
    if source == 'file':
        cookie_path = get_cookie_file()
        if cookie_path:
            return {'cookiefile': cookie_path}
    return {}

def find_installed_browsers():
    """Returns the supported browsers that have a profile folder on this PC, in the order to try them."""
    local = os.environ.get('LOCALAPPDATA', '')
    roaming = os.environ.get('APPDATA', '')
    profile_dirs = (
        ('firefox', (roaming, 'Mozilla', 'Firefox', 'Profiles')),
        ('chrome', (local, 'Google', 'Chrome', 'User Data')),
        ('edge', (local, 'Microsoft', 'Edge', 'User Data')),
        ('brave', (local, 'BraveSoftware', 'Brave-Browser', 'User Data')),
        ('opera', (roaming, 'Opera Software', 'Opera Stable')),
        ('vivaldi', (local, 'Vivaldi', 'User Data')),
        ('chromium', (local, 'Chromium', 'User Data')),
    )
    return [name for name, parts in profile_dirs if parts[0] and os.path.isdir(os.path.join(*parts))]

def netscape_cookies(cookies, url):
    """Returns cookies.txt text for the cookies that belong to url's site."""
    host = (urlparse(url).hostname or '').lower()
    lines = ['# Netscape HTTP Cookie File']
    for cookie in cookies:
        domain = str(cookie.get('domain') or '').lower()
        bare = domain.lstrip('.')
        fields = [str(cookie.get(key) or '') for key in ('path', 'name', 'value')]
        if '.' not in bare or not (host == bare or host.endswith('.' + bare)):
            continue
        if not fields[1] or any(c in field for field in fields for c in '\t\r\n'):
            continue
        lines.append('\t'.join((
            domain, 'TRUE' if domain.startswith('.') else 'FALSE', fields[0] or '/',
            'TRUE' if cookie.get('secure') else 'FALSE', str(int(cookie.get('expirationDate') or 0)),
            fields[1], fields[2],
        )))
    return '\n'.join(lines) + '\n' if len(lines) > 1 else None

def cookie_attempts(chosen=None, auto=True, remembered=None, extension=False):
    """
    Lists the cookie sources to try in order. None means no cookies, 'file' means cookies.txt,
    and 'extension' means cookies supplied by the browser extension.
    """
    chosen = str(chosen or '').lower()
    preferred = chosen if chosen in COOKIE_BROWSERS or chosen == 'file' else None
    if not auto:
        return [preferred]
    # Firefox comes before cookies.txt and Chromium browsers because it has no cookie encryption.
    installed = find_installed_browsers()
    firefox = [b for b in installed if b == 'firefox']
    others = [b for b in installed if b != 'firefox']
    cookie_file = ['file'] if get_cookie_file() else []
    order = [remembered] if remembered else []
    order.append(None)
    if extension:
        order.append('extension')
    order += ([preferred] if preferred else []) + firefox + cookie_file + others
    return list(dict.fromkeys(order))

def classify_error(error):
    """Sorts a yt-dlp error into a kind from ERROR_RULES, or 'other'."""
    text = str(error).lower()
    if type(error).__name__ == 'CookieLoadError':
        return 'cookies'
    for kind, _, fragments in ERROR_RULES:
        if any(fragment in text for fragment in fragments):
            return kind
    return 'other'

def friendly_error(error, tried_cookies=False):
    """Turns a yt-dlp error into a message for the user."""
    kind = classify_error(error)
    for rule_kind, message, _ in ERROR_RULES:
        if rule_kind == kind:
            if tried_cookies and kind in COOKIE_KINDS:
                return f"{message.split('. ')[0].rstrip('.')}. {TRIED_COOKIES_HINT}"
            return message
    text = re.sub(r'^(ERROR:\s*)?(\[Snapchat\]\s*)?', '', str(error).strip())
    if not text:
        return "The download failed. Please try again."
    return text[:297] + '...' if len(text) > 300 else text

def cookie_source_label(source):
    labels = {'file': 'cookies.txt', 'extension': 'browser extension'}
    return labels.get(source, str(source).capitalize())

def with_cookie_fallback(url, action, chosen=None, auto=True, on_retry=None, extension=False):
    """
    Runs action(cookie_source), moving to the next source when a site asks for a sign-in.
    Errors that cookies cannot help with stop straight away. Raises FriendlyDownloadError.
    """
    host = (urlparse(url).hostname or '').lower()
    attempts = cookie_attempts(chosen, auto, _working_cookie_sources.get(host), extension)
    # A site that asked for a sign-in a moment ago: start with the extension's cookies for this job.
    if 'extension' in attempts and time.time() - _signin_hosts.get(host, 0) < SIGNIN_SECONDS:
        attempts.insert(0, attempts.pop(attempts.index('extension')))
    failure = None
    tried_cookies = False
    for index, source in enumerate(attempts):
        if index and on_retry:
            on_retry(source)
        tried_cookies = tried_cookies or bool(source)
        try:
            result = action(source)
        except Exception as e:
            log_error(f"{host} [{source or 'no cookies'}] {e}")
            kind = classify_error(e)
            if kind != 'cookies' or failure is None:
                failure = e
            if kind != 'cookies' and kind not in COOKIE_KINDS:
                break
            continue
        if source == 'extension':
            _signin_hosts[host] = time.time()   # only the site: the cookies themselves stay with the job
        elif source:
            _working_cookie_sources[host] = source
        elif _working_cookie_sources.get(host):
            del _working_cookie_sources[host]
        return result
    raise FriendlyDownloadError(friendly_error(failure, tried_cookies)) from failure

def get_impersonate_args():
    """
    Returns options to impersonate a real Chrome browser TLS fingerprint
    if curl_cffi is available, bypassing Cloudflare anti-bot challenges (e.g. on Pixabay).
    """
    opts = {
        'extractor_args': {
            'generic': {
                'impersonate': ['chrome']
            }
        }
    }
    try:
        from yt_dlp.networking.impersonate import ImpersonateTarget
        opts['impersonate'] = ImpersonateTarget('chrome')
    except Exception:
        pass
    return opts

def find_js_runtimes():
    """Locates JavaScript runtimes for yt-dlp's YouTube solver: bundled deno, then installed ones."""
    runtimes = {}
    if getattr(sys, 'frozen', False):
        bundled = os.path.join(sys._MEIPASS, 'deno', 'bin', 'deno.exe')
        if os.path.isfile(bundled):
            runtimes['deno'] = {'path': bundled}
    if 'deno' not in runtimes:
        try:
            import deno
            runtimes['deno'] = {'path': deno.find_deno_bin()}
        except Exception:
            pass
    for name in ('deno', 'node', 'bun'):
        path = shutil.which(name)
        if path and name not in runtimes:
            runtimes[name] = {'path': path}
    return runtimes

def get_js_runtime_opts():
    """Returns yt-dlp options enabling every JavaScript runtime found on this machine."""
    runtimes = find_js_runtimes()
    return {'js_runtimes': runtimes} if runtimes else {}

def get_single_item_opts(url):
    """Keeps a link to one video on that video when it also carries a list=... parameter."""
    return {'noplaylist': True} if 'list' in parse_qs(urlparse(url).query) else {}

def format_bytes(num_bytes):
    """Formats raw byte count into clean human readable string (~XX MB or ~X.X GB)."""
    if not num_bytes or num_bytes <= 0:
        return None
    mb = num_bytes / (1024 * 1024)
    if mb < 1.0:
        return f"~{int(round(num_bytes / 1024))} KB"
    elif mb < 1024.0:
        return f"~{int(round(mb))} MB" if mb >= 10 else f"~{mb:.1f} MB"
    else:
        return f"~{mb / 1024.0:.2f} GB"

def format_duration(seconds):
    if not seconds:
        return "Unknown"
    try:
        seconds = int(seconds)
        mins, secs = divmod(seconds, 60)
        hours, mins = divmod(mins, 60)
        if hours > 0:
            return f"{hours}:{mins:02d}:{secs:02d}"
        return f"{mins}:{secs:02d}"
    except Exception:
        return "Unknown"

def parse_time_to_seconds(t_str):
    """Converts MM:SS, HH:MM:SS, or seconds string into float seconds."""
    if not t_str:
        return None
    s = str(t_str).strip()
    if not s:
        return None
    try:
        parts = s.split(":")
        if len(parts) == 1:
            return float(parts[0])
        elif len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        elif len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except Exception:
        return None
    return None

CLIP_TIME_MESSAGE = "Clip times must look like 90, 1:30 or 1:02:30, and the end must be after the start."

def parse_clip_range(clip_start, clip_end):
    """Returns (start, end) seconds, or None when no clip was asked for. Raises ValueError on bad input."""
    values = []
    for raw in (clip_start, clip_end):
        if not str(raw or '').strip():
            values.append(None)
            continue
        seconds = parse_time_to_seconds(raw)
        if seconds is None or seconds < 0:
            raise ValueError(CLIP_TIME_MESSAGE)
        values.append(seconds)
    start, end = values
    if start is None and end is None:
        return None
    start = start or 0
    end = float('inf') if end is None else end
    if end <= start:
        raise ValueError(CLIP_TIME_MESSAGE)
    return start, end

def log_error(message):
    """Appends a diagnostic line to app.log in the app data folder (never raises)."""
    try:
        import updater
        appdata = updater.get_local_appdata_dir()
        os.makedirs(appdata, exist_ok=True)
        with open(os.path.join(appdata, "app.log"), "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {message}\n")
    except Exception:
        pass

def save_history(history):
    """Atomically writes history.json (up to 50 items) so a crash never corrupts it."""
    import updater
    appdata = updater.get_local_appdata_dir()
    os.makedirs(appdata, exist_ok=True)
    hfile = os.path.join(appdata, "history.json")
    tmp = hfile + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(history[:50], f, indent=2)
    os.replace(tmp, hfile)

def append_to_history(title, platform, media_type, quality, file_path, url=None, duration=None):
    """Appends completed download entry to history.json (up to 50 items)."""
    if not file_path or not os.path.isfile(file_path):
        return
    try:
        import updater
        appdata = updater.get_local_appdata_dir()
        os.makedirs(appdata, exist_ok=True)
        hfile = os.path.join(appdata, "history.json")
        history = []
        if os.path.isfile(hfile):
            try:
                with open(hfile, "r", encoding="utf-8") as f:
                    history = json.load(f)
            except Exception as e:
                log_error(f"history.json unreadable, starting fresh: {e}")
                history = []

        fsize = format_bytes(os.path.getsize(file_path)) if os.path.isfile(file_path) else ""
        if media_type == 'transcript':
            style, _, language = str(quality).partition(":")
            fmt_label = "SRT subtitles" if style.upper() == 'SRT' else "Transcript"
            if language:
                fmt_label = f"{fmt_label} ({language})"
        elif media_type == 'audio':
            fmt_label = str(quality)
        else:
            file_type = os.path.splitext(file_path)[1].lstrip(".").upper() or "MP4"
            fmt_label = f"{quality}p {file_type}" if str(quality).isdigit() else f"Best {file_type}"
        item = {
            "id": str(int(time.time() * 1000)),
            "title": title or os.path.basename(file_path),
            "platform": platform or "Video",
            "url": url or "",
            "file_path": file_path,
            "format": fmt_label,
            "duration": duration or "--",
            "thumbnail": "",
            "size": fsize or "",
            "timestamp": datetime.now().strftime("%d %b, %I:%M %p")
        }
        # Deduplicate existing records by file_path
        history = [h for h in history if h.get("file_path") != file_path]
        history.insert(0, item)
        save_history(history)
    except Exception as e:
        log_error(f"append_to_history failed: {e}")

def is_playlist_url(url):
    """Check if URL points to a playlist or contains a playlist parameter."""
    # A Snapchat profile link holds all of that user's public story/highlight videos.
    if husnexa_extractors.is_snapchat_profile(url):
        return True
    parsed = urlparse(url)
    path = parsed.path.lower()
    if "/playlist" in path or "/sets/" in path:
        return True
    # A watch?v=... link with a list param is a single video; only bare list links are playlists.
    query = parse_qs(parsed.query)
    return "list" in query and "v" not in query

def short_side(fmt):
    """The number people call the quality: 1080 for both 1920x1080 and a vertical 1080x1920."""
    width, height = fmt.get('width'), fmt.get('height')
    return min(width, height) if width and height else height

# What Analyze read is kept for a while, so Download does not have to read the page again.
# Reading a YouTube page takes 5 seconds on a good connection and close to a minute on a bad one.
INFO_CACHE_SECONDS = 3600  # video links expire after a few hours
INFO_CACHE_SIZE = 50
_info_cache = {}

def remember_info(url, info):
    for key in {url, info.get('webpage_url') or url}:
        _info_cache.pop(key, None)
        _info_cache[key] = (time.time(), info)
    while len(_info_cache) > INFO_CACHE_SIZE:
        del _info_cache[next(iter(_info_cache))]

def recall_info(url):
    saved = _info_cache.get(url)
    if saved and time.time() - saved[0] < INFO_CACHE_SECONDS:
        return copy.deepcopy(saved[1])
    _info_cache.pop(url, None)
    return None

def forget_info(url):
    _info_cache.pop(url, None)

# ---- reading a YouTube link quickly
#
# The full way solves YouTube's player puzzle in JavaScript. Without a JavaScript runtime yt-dlp
# uses a client that needs no puzzle and offers the same qualities, so that is tried first;
# anything refused or incomplete is read again the full way. YouTube's visitor id is kept while
# the app runs, so later links need one request instead of several.
_quick = threading.local()
_visitor = [None]


def _prepare_quick_reads():
    from yt_dlp.extractor.youtube import YoutubeIE
    if getattr(YoutubeIE, '_hx_quick', False):
        return
    read_visitor = YoutubeIE._extract_visitor_data
    read_players = YoutubeIE._extract_player_responses

    def visitor(self, *args):
        value = read_visitor(self, *args)
        if value and getattr(_quick, 'on', False):
            _quick.visitor = value
        return value

    def players(self, *args, **kwargs):
        answer = read_players(self, *args, **kwargs)
        # Without the web page yt-dlp doesn't fill in the channel's name, but it is in here.
        if getattr(_quick, 'on', False):
            try:
                _quick.author = next((p['videoDetails']['author'] for p in answer[0]
                                      if (p.get('videoDetails') or {}).get('author')), None)
                _quick.visitor = _quick.visitor or next(
                    (p['responseContext']['visitorData'] for p in answer[0]
                     if (p.get('responseContext') or {}).get('visitorData')), None)
            except (TypeError, KeyError, AttributeError, IndexError):
                pass
        return answer

    YoutubeIE._extract_visitor_data = visitor
    YoutubeIE._extract_player_responses = players
    YoutubeIE._hx_quick = True


def _quick_read(url, ydl_opts):
    """(info, ydl) of a YouTube video read in one or two requests, or None for the full way."""
    if detect_platform(url) != 'YouTube' or not ydl_opts.get('js_runtimes') or is_playlist_url(url) \
            or 'cookiefile' in ydl_opts or 'cookiesfrombrowser' in ydl_opts:
        return None
    try:
        _prepare_quick_reads()
    except Exception as e:   # a newer yt-dlp may name these parts differently
        log_error(f"Quick reading is not available: {type(e).__name__}")
        return None
    ways = [{'skip': ['hls', 'dash']}]
    if _visitor[0]:
        ways.insert(0, {'skip': ['hls', 'dash'], 'visitor_data': [_visitor[0]],
                        'player_skip': ['webpage', 'configs', 'js', 'initial_data']})
    for way in ways:
        _quick.on, _quick.visitor, _quick.author = True, None, None
        opts = {**ydl_opts, 'js_runtimes': {},
                'extractor_args': {**(ydl_opts.get('extractor_args') or {}), 'youtube': way}}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                heights = {f.get('height') for f in (info or {}).get('formats') or []
                           if f.get('height') and f.get('vcodec') != 'none' and f.get('acodec') == 'none'}
                if len(heights) >= 2 and not info.get('is_live'):
                    _visitor[0] = _quick.visitor or _visitor[0]
                    if _quick.author and not info.get('channel'):
                        info['channel'] = info['uploader'] = _quick.author
                    return ydl.sanitize_info(info, True)
        except Exception as e:
            log_error(f"Quick reading didn't work, trying another way: {e}")
            # A sign-in demand on the last quick way: the full way is refused too, so don't wait for it.
            if way is ways[-1] and classify_error(e) == 'bot':
                raise
        finally:
            _quick.on = False
        _visitor[0] = None
    return None


# ---- X's ready-made MP4
#
# X offers each quality as one finished file too. Taking it is quicker than fetching picture and
# sound separately and joining them.
def _file_size(fmt):
    try:
        import urllib.request
        request = urllib.request.Request(fmt['url'], method='HEAD', headers=fmt.get('http_headers') or {})
        with urllib.request.urlopen(request, timeout=4) as answer:
            return int(answer.headers.get('Content-Length') or 0)
    except Exception:
        return 0


def ready_file_is_bigger(info, quality_option):
    """True when X's ready file is much bigger than its separate picture and sound."""
    formats = [f for f in (info or {}).get('formats') or [] if f.get('height') and f.get('vcodec') != 'none']
    if str(quality_option).isdigit():
        formats = [f for f in formats if short_side(f) <= int(quality_option)]
    top = max((f['height'] for f in formats), default=0)
    ready = [f for f in formats if f['height'] == top and f.get('protocol') == 'https']
    estimate = max((f.get('filesize_approx') or 0 for f in formats
                    if f['height'] == top and str(f.get('protocol')).startswith('m3u8')), default=0)
    if not ready or not estimate:
        return False
    return _file_size(ready[-1]) > estimate * 1.4 + 2 * 1024 * 1024


def fetch_and_download(ydl, url, use_cache=True):
    """Downloads from what Analyze already read; reads the page again only if that no longer works."""
    cached = (recall_info(url) or _quick_read(url, ydl.params)) if use_cache else None
    if cached:
        try:
            return ydl.process_ie_result(cached, download=True)
        except yt_dlp.utils.DownloadCancelled:
            raise
        except Exception as e:
            log_error(f"Saved page details no longer work, reading the page again: {e}")
            forget_info(url)
            _visitor[0] = None
    return husnexa_extractors.extract(ydl, url, download=True)

def extract_video_info(url, cookie_browser=None):
    """
    Extracts video details and sorted list of available resolutions
    from YouTube, X/Twitter, Facebook, Instagram, TikTok, Reddit, etc.
    """
    platform = detect_platform(url)
    
    ydl_opts = {
        'skip_download': True,
        'quiet': True,
        'no_warnings': True,
        'extract_flat': False,
        'socket_timeout': 15,
    }
    ydl_opts.update(get_impersonate_args())
    ydl_opts.update(get_cookie_opts(cookie_browser))
    ydl_opts.update(get_js_runtime_opts())
    ydl_opts.update(get_single_item_opts(url))

    quick = _quick_read(url, ydl_opts)
    with husnexa_extractors.register(yt_dlp.YoutubeDL(ydl_opts)) as ydl:
        info = quick or husnexa_extractors.extract(ydl, url, download=False)
        
        if 'entries' in info:
            entries = list(info.get('entries', []))
            if not entries:
                raise ValueError("No video entries found in the provided URL.")
            info = entries[0]
        else:
            remember_info(url, ydl.sanitize_info(info, True))

        formats = info.get('formats', [])
        resolution_map = {}
        duration = info.get('duration') or 0

        # Calculate best audio stream size to add to video-only DASH streams
        best_audio_size = 0
        for f in formats:
            if f.get('vcodec') == 'none' and f.get('acodec') != 'none':
                asize = f.get('filesize') or f.get('filesize_approx') or 0
                if asize > best_audio_size:
                    best_audio_size = asize

        for f in formats:
            height = short_side(f)
            vcodec = f.get('vcodec', 'none')
            # Ensure it has video
            if height and vcodec != 'none':
                fps = f.get('fps') or 30
                
                if height >= 4320:
                    prefix = "8K • "
                elif height >= 2160:
                    prefix = "4K • "
                elif height >= 1440:
                    prefix = "2K • "
                elif height >= 1080:
                    prefix = "FHD • "
                elif height >= 720:
                    prefix = "HD • "
                else:
                    prefix = ""
                
                label = f"{prefix}{height}p"
                if fps and fps >= 50:
                    label += f" ({int(fps)}fps)"

                # Compute estimated file size
                fsize = f.get('filesize') or f.get('filesize_approx')
                if not fsize and duration and (f.get('tbr') or f.get('vbr')):
                    bitrate = f.get('tbr') or (f.get('vbr', 0) + (f.get('abr') or 128))
                    fsize = int((bitrate * 1000 / 8) * duration)
                elif fsize and f.get('acodec') == 'none' and best_audio_size > 0:
                    fsize += best_audio_size

                fsize_str = format_bytes(fsize) if fsize else None
                
                if height not in resolution_map or (fps and fps > resolution_map[height]['fps']):
                    resolution_map[height] = {
                        'height': height,
                        'fps': fps,
                        'label': label,
                        'format_id': f.get('format_id'),
                        'filesize_str': fsize_str
                    }
        
        # Fallback if formats list lacked individual heights but main info has height
        if not resolution_map and info.get('height'):
            h = short_side(info)
            fsize = info.get('filesize') or info.get('filesize_approx')
            if not fsize and info.get('url'):
                try:
                    import requests
                    head_res = requests.head(
                        info['url'],
                        timeout=(1.5, 2.0),
                        allow_redirects=True,
                        headers={'User-Agent': 'Mozilla/5.0'}
                    )
                    if head_res.status_code == 200 and head_res.headers.get('content-length'):
                        fsize = int(head_res.headers['content-length'])
                except Exception:
                    pass
            resolution_map[h] = {
                'height': h,
                'fps': 30,
                'label': f"{h}p (Source)",
                'format_id': 'best',
                'filesize_str': format_bytes(fsize) if fsize else None
            }

        sorted_heights = sorted(resolution_map.keys(), reverse=True)
        resolutions = [resolution_map[h] for h in sorted_heights]

        # Estimated audio sizes based on duration
        audio_mp3_size = format_bytes(int(40000 * duration)) if duration else None
        audio_m4a_size = format_bytes(int(16000 * duration)) if duration else None
        audio_wav_size = format_bytes(int(176400 * duration)) if duration else None

        return {
            'id': info.get('id'),
            'platform': platform,
            'title': info.get('title') or f"{platform} Video",
            'channel': info.get('uploader') or info.get('channel') or info.get('creator') or platform,
            'duration': format_duration(info.get('duration')),
            'thumbnail': info.get('thumbnail'),
            'resolutions': resolutions,
            'audio_mp3_size': audio_mp3_size,
            'audio_m4a_size': audio_m4a_size,
            'audio_wav_size': audio_wav_size,
            'transcript_languages': transcript.languages(info),
            'webpage_url': info.get('webpage_url', url)
        }

def extract_bulk_or_playlist_info(raw_text, cookie_browser=None):
    """
    Analyzes raw text containing a playlist link or multiple URLs across all supported platforms.
    """
    found_urls = URL_REGEX.findall(raw_text)
    if not found_urls:
        raise ValueError("No valid URLs found. Please check your links.")

    cookie_opts = get_cookie_opts(cookie_browser)

    # Check if single playlist URL
    if len(found_urls) == 1 and is_playlist_url(found_urls[0]):
        url = found_urls[0]
        platform = detect_platform(url)
        ydl_opts = {
            'extract_flat': 'in_playlist',
            'socket_timeout': 15,
            'quiet': True,
            'no_warnings': True,
            'skip_download': True,
        }
        ydl_opts.update(get_impersonate_args())
        ydl_opts.update(cookie_opts)

        with husnexa_extractors.register(yt_dlp.YoutubeDL(ydl_opts)) as ydl:
            info = husnexa_extractors.extract(ydl, url, download=False)
            raw_entries = list(info.get('entries', []))
            if not raw_entries:
                raise ValueError("Playlist / Set is empty or unavailable.")

            items = []
            for i, e in enumerate(raw_entries):
                if not e:
                    continue
                v_id = e.get('id')
                v_url = e.get('url') or e.get('webpage_url')
                if not (v_url and v_url.startswith('http')):
                    if platform == 'YouTube' and (v_id or v_url):
                        v_url = f"https://www.youtube.com/watch?v={v_id or v_url}"
                    else:
                        v_url = e.get('webpage_url') or None
                
                if v_url:
                    items.append({
                        'title': e.get('title') or f"{platform} Item {len(items)+1}",
                        'url': v_url,
                        'duration': format_duration(e.get('duration')),
                        'platform': platform
                    })

            return {
                'type': 'playlist',
                'platform': platform,
                'title': info.get('title') or f"{platform} Playlist",
                'count': len(items),
                'items': items
            }

    # Multi-URL bulk list across any platform
    items = []
    seen = set()
    for u in found_urls:
        clean_u = u.split('&list=')[0] if 'watch?v=' in u and '&list=' in u else u
        clean_u = clean_u.rstrip('.,;)')
        if clean_u not in seen:
            seen.add(clean_u)
            plat = detect_platform(clean_u)
            items.append({
                'title': f"Item {len(items) + 1} ({plat})",
                'url': clean_u,
                'duration': "Unknown",
                'platform': plat
            })

    return {
        'type': 'bulk',
        'platform': 'Multi-Platform',
        'title': f"Bulk Queue ({len(items)} items)",
        'count': len(items),
        'items': items
    }

def video_format_opts(quality_option, video_container):
    """
    Picks the resolution first and the file type second, so asking for 4K gives 4K even when
    the site has no 4K MP4 stream. At the same resolution MP4 mode still prefers MP4 streams.
    """
    quality = str(quality_option)
    sort = [f'res:{int(quality)}' if quality.isdigit() else 'res', 'fps']
    if video_container == 'mp4':
        sort.append('ext:mp4:m4a')
    return {'format': 'bv*+ba/b', 'format_sort': sort, 'merge_output_format': video_container}

def _save_transcript(ydl_opts, url, style, output_path, site_folders, clip_range, use_cache, cancel_event):
    """Saves the captions as a text or subtitle file. No video or audio is downloaded."""
    ydl_opts = {**ydl_opts, 'postprocessors': [], 'writethumbnail': False, 'skip_download': True}
    try:
        with husnexa_extractors.register(yt_dlp.YoutubeDL(ydl_opts)) as ydl:
            info = recall_info(url) if use_cache else None
            if not info:
                info = husnexa_extractors.extract(ydl, url, download=False)
            if info and 'entries' in info:
                info = next((e for e in (info.get('entries') or []) if e), info)
            if cancel_event and cancel_event.is_set():
                return {"cancelled": True}
            path = transcript.save(ydl, info, style, output_path, site_folders, clip_range)
    except transcript.NoCaptions as e:
        raise FriendlyDownloadError(str(e)) from e
    return {"success": True, "file_path": os.path.abspath(path), "file_size": os.path.getsize(path),
            "title": info.get('title')}

# ---- cutting a clip
#
# yt-dlp hands a clip to FFmpeg, and that part of it doesn't look at the 'ffmpeg_location'
# option, so on a PC without its own FFmpeg every clip failed. It also reported no progress
# and ignored Cancel; the FFmpeg it starts is watched here for both.
CLIP_STALL_SECONDS = 90
_clip = threading.local()


def _watch_clip(proc, job):
    seen, idle, before = 0, 0.0, time.monotonic()
    try:
        while proc.poll() is None:
            time.sleep(0.25)
            if job['cancel'] and job['cancel'].is_set():
                proc.kill()
                return
            position = 0
            try:
                with open(job['file'], 'r', encoding='utf-8', errors='replace') as f:
                    found = re.findall(r'out_time_us=(\d+)', f.read())
                position = int(found[-1]) if found else 0
            except OSError:
                pass
            now = time.monotonic()
            step, before = min(now - before, 1.0), now   # a sleeping PC doesn't count as stuck
            if position != seen:
                seen, idle = position, 0.0
                if job['hook'] and job['seconds']:
                    job['hook']({'status': 'cutting', 'percent': min(99.0, seen / 1e4 / job['seconds'])})
            else:
                idle += step
            if idle > CLIP_STALL_SECONDS:
                proc.kill()
                return
    except OSError:
        pass   # it ended in the meantime


def _prepare_clip(ydl_opts, ffmpeg_exe, seconds, hook, cancel_event):
    """Lets yt-dlp find FFmpeg for a clip, and has that FFmpeg watched while it runs."""
    from yt_dlp.downloader import external
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
    FFmpegPostProcessor._ffmpeg_location.set(ffmpeg_exe)
    if not getattr(external.Popen, '_hx_clip', False):
        class WatchedPopen(external.Popen):
            _hx_clip = True

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                job = getattr(_clip, 'job', None)
                if job:
                    threading.Thread(target=_watch_clip, args=(self, job), daemon=True).start()

        external.Popen = WatchedPopen
    path = os.path.join(tempfile.gettempdir(), f'husnexa-clip-{os.getpid()}-{threading.get_ident()}.progress')
    ydl_opts['external_downloader_args'] = {'ffmpeg_o': ['-progress', path]}
    _clip.job = {'file': path, 'seconds': seconds, 'hook': hook, 'cancel': cancel_event}


def _finish_clip():
    job, _clip.job = getattr(_clip, 'job', None), None
    if job:
        try:
            os.remove(job['file'])
        except OSError:
            pass

def download_media(url, media_type, quality_option, output_path, progress_hook=None,
                   turbo_threads=8, cancel_event=None, pause_event=None,
                   clip_start=None, clip_end=None, embed_subtitles=False,
                   embed_metadata=False, cookie_browser=None, cookie_file=None,
                   video_container='mp4', site_folders=False):
    """
    Downloads media across any supported site:
    - media_type: 'video', 'audio' or 'transcript'
    - quality_option: height int (e.g. 1080), 'best', or 'MP3'/'M4A'/'WAV' for audio,
      or 'TXT'/'TIMED'/'SRT' for a transcript
    - turbo_threads: number of parallel fragment download threads (default 8x)
    - cancel_event: threading.Event to abort download
    - pause_event: threading.Event to pause/resume download
    - clip_start / clip_end: optional trim points (seconds or 'MM:SS')
    - embed_subtitles: embed subtitles (CC) if available
    - embed_metadata: embed metadata & thumbnail artwork
    - cookie_browser: browser name to extract cookies from
    - cookie_file: path to a cookies.txt to use for this download
    - video_container: 'mp4' (default) or 'mkv' for video downloads
    - site_folders: save into one sub-folder per site (YouTube, TikTok, ...)
    """
    ffmpeg_exe = get_ffmpeg_path()
    video_container = 'mkv' if str(video_container).lower() == 'mkv' else 'mp4'
    clip_range = parse_clip_range(clip_start, clip_end)

    # Each download is built in its own working folder and moved out when finished, so it can
    # never be mistaken for (or overwrite) an earlier file with the same title. The folder name
    # depends only on the request, so a retry resumes the partial files.
    request_key = json.dumps([url, media_type, str(quality_option), video_container, clip_range,
                              bool(embed_subtitles), bool(embed_metadata)])
    staging = os.path.join(output_path, '.hx-' + hashlib.sha1(request_key.encode('utf-8')).hexdigest()[:10])
    template_root = staging.replace('%', '%%')
    if site_folders:
        outtmpl = os.path.join(template_root, '%(extractor_key|Other)s', '%(title).150B.%(ext)s')
    else:
        outtmpl = os.path.join(template_root, '%(title).150B.%(ext)s')
    
    ydl_opts = {
        'outtmpl': outtmpl,
        'ffmpeg_location': ffmpeg_exe,
        'quiet': True,
        'no_warnings': True,
        'restrictfilenames': False,
        'windowsfilenames': True,
    }
    ydl_opts.update(get_impersonate_args())
    ydl_opts.update(get_cookie_opts(cookie_browser))
    if cookie_file:
        ydl_opts['cookiefile'] = cookie_file
    ydl_opts.update(get_js_runtime_opts())
    ydl_opts.update(get_single_item_opts(url))

    # Multi-threaded turbo speed acceleration
    if turbo_threads and turbo_threads > 1:
        ydl_opts.update({
            'concurrent_fragment_downloads': turbo_threads,
            'http_chunk_size': 10485760,  # 10 MB chunk size to prevent throttling
            'buffersize': 16384,          # 16 KB socket buffer
        })

    # Optional clip trimmer
    if clip_range:
        ydl_opts['download_ranges'] = yt_dlp.utils.download_range_func(None, [clip_range])
        ydl_opts['force_keyframes_at_cuts'] = True
        start, end = clip_range
        _prepare_clip(ydl_opts, ffmpeg_exe, end - start if end != float('inf') else 0,
                      progress_hook, cancel_event)

    # Subtitles (Closed Captions)
    if embed_subtitles and media_type == 'video':
        ydl_opts['writesubtitles'] = True
        ydl_opts['subtitleslangs'] = ['en', 'orig']
        ydl_opts.setdefault('postprocessors', []).append({
            'key': 'FFmpegEmbedSubtitle',
            'already_have_subtitle': False,
        })

    # Embed Metadata & Thumbnail
    if embed_metadata:
        ydl_opts.setdefault('postprocessors', []).append(
            {'key': 'FFmpegMetadata', 'add_chapters': True, 'add_infojson': 'if_exists'})
        # WAV files cannot hold cover art; asking for it made the whole download fail.
        if not (media_type == 'audio' and str(quality_option).upper() == 'WAV'):
            ydl_opts['postprocessors'].append({'key': 'EmbedThumbnail', 'already_have_thumbnail': False})
            ydl_opts['writethumbnail'] = True

    downloaded_files = []
    postprocessed_files = []

    def internal_hook(d):
        if d.get('status') == 'finished':
            fn = d.get('filename')
            if fn and fn not in downloaded_files:
                downloaded_files.append(fn)
        if cancel_event and cancel_event.is_set():
            raise yt_dlp.utils.DownloadCancelled("Download cancelled by user")
        if pause_event:
            while not pause_event.is_set():
                if cancel_event and cancel_event.is_set():
                    raise yt_dlp.utils.DownloadCancelled("Download cancelled by user")
                time.sleep(0.15)
        if progress_hook:
            progress_hook(d)

    def pp_hook(d):
        if d.get('status') == 'finished':
            info_dict = d.get('info_dict', {})
            fp = info_dict.get('filepath') or d.get('filepath')
            if fp and fp not in postprocessed_files:
                postprocessed_files.append(fp)

    ydl_opts['progress_hooks'] = [internal_hook]
    ydl_opts['postprocessor_hooks'] = [pp_hook]

    q_upper = str(quality_option).upper()
    if media_type == 'audio':
        if q_upper == 'WAV':
            ydl_opts['format'] = 'bestaudio/best'
            audio_pp = {'key': 'FFmpegExtractAudio', 'preferredcodec': 'wav'}
        elif q_upper == 'M4A':
            ydl_opts['format'] = 'bestaudio[ext=m4a]/bestaudio/best'
            audio_pp = {'key': 'FFmpegExtractAudio', 'preferredcodec': 'm4a'}
        else:  # Default MP3 320 kbps
            ydl_opts['format'] = 'bestaudio/best'
            audio_pp = {'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '320'}
        # Audio extraction must run before metadata/thumbnail embedding.
        ydl_opts['postprocessors'] = [audio_pp] + ydl_opts.get('postprocessors', [])
    else:
        ydl_opts.update(video_format_opts(quality_option, video_container))

    final_file = None

    if media_type == 'transcript':
        return _save_transcript(ydl_opts, url, str(quality_option), output_path, site_folders, clip_range,
                                use_cache=not cookie_file, cancel_event=cancel_event)

    _make_hidden_folder(staging)
    try:
        # Single-pass extract_info with download=True completely eliminates duplicate network requests
        with husnexa_extractors.register(yt_dlp.YoutubeDL(ydl_opts)) as ydl:
            # Subtitles are only complete when the page is read the full way.
            use_cache = not cookie_file and not (embed_subtitles and media_type == 'video')
            if media_type == 'video' and detect_platform(url) == 'X (Twitter)' \
                    and not ready_file_is_bigger(recall_info(url), quality_option):
                ydl.params['format_sort'] = ydl.params['format_sort'] + ['proto']
            info = fetch_and_download(ydl, url, use_cache=use_cache)
            if info and 'entries' in info:
                entries = [e for e in (info.get('entries') or []) if e]
                info = entries[0] if entries else info

            # yt-dlp records the true post-processed path here.
            for dl in reversed((info or {}).get('requested_downloads') or []):
                fp = dl.get('filepath')
                if fp and os.path.isfile(fp):
                    final_file = fp
                    break

        # Fallback to hook-tracked files
        if not final_file:
            for fp in reversed(postprocessed_files + downloaded_files):
                if os.path.isfile(fp):
                    final_file = fp
                    break

        final_file = move_finished_files(staging, output_path, final_file)
        if not final_file:
            raise RuntimeError("Nothing was saved. The site may not offer a downloadable file for this link.")

        file_size = None
        try:
            file_size = os.path.getsize(final_file)
        except OSError:
            pass
        return {
            "success": True,
            "file_path": os.path.abspath(final_file),
            "file_size": file_size,
            "title": (info or {}).get('title')
        }
    except yt_dlp.utils.DownloadCancelled:
        shutil.rmtree(staging, ignore_errors=True)
        return {"cancelled": True}
    except Exception:
        if cancel_event and cancel_event.is_set():
            shutil.rmtree(staging, ignore_errors=True)
            return {"cancelled": True}
        _remove_if_empty(staging)  # partial files stay, so a retry can resume them
        raise
    finally:
        _finish_clip()

# yt-dlp stream files waiting to be merged, e.g. "Title.f401.mp4", "Title.f251-drc.webm", "Title.fhls-720p.mp4"
_FORMAT_PART_RE = re.compile(r"\.f(\d[\w-]*|hls-[\w-]+|dash-[\w-]+)\.[A-Za-z0-9]+$")


def _make_hidden_folder(path):
    """Creates the working folder, hidden so a half-finished download does not clutter the save folder."""
    os.makedirs(path, exist_ok=True)
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetFileAttributesW(path, 0x2)  # FILE_ATTRIBUTE_HIDDEN


def _is_leftover(name):
    return name.endswith(('.part', '.ytdl')) or '-Frag' in name or bool(_FORMAT_PART_RE.search(name))


def _move_without_overwrite(source, target):
    """Renames source to target, or to 'name (2).ext' and so on. Returns the path used."""
    stem, ext = os.path.splitext(target)
    candidate, number = target, 1
    while True:
        if not os.path.exists(candidate):
            try:
                os.rename(source, candidate)
                return candidate
            except FileExistsError:
                pass
        number += 1
        candidate = f"{stem} ({number}){ext}"


def _remove_if_empty(folder):
    for root, _, _ in sorted(os.walk(folder), reverse=True):
        try:
            os.rmdir(root)
        except OSError:
            pass


def move_finished_files(staging, output_path, primary):
    """
    Moves the finished files out of the working folder without ever replacing an existing file,
    then removes the folder. Returns the new path of the main file, or None if there is none.
    """
    if not os.path.isdir(staging):
        return None
    files = [os.path.join(root, name) for root, _, names in os.walk(staging) for name in names]
    primary = os.path.normcase(os.path.abspath(primary)) if primary else None
    main = next((f for f in files if os.path.normcase(os.path.abspath(f)) == primary), None)
    others = [f for f in files if f != main and not _is_leftover(os.path.basename(f))]
    if main is None:
        if not others:
            return None
        main = max(others, key=os.path.getsize)
        others.remove(main)

    def destination(path):
        target = os.path.join(output_path, os.path.relpath(path, staging))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        return target

    old_stem = os.path.splitext(main)[0]
    saved = _move_without_overwrite(main, destination(main))
    new_stem = os.path.splitext(saved)[0]
    for path in others:
        # Side files such as subtitles keep following the name of the main file.
        target = new_stem + path[len(old_stem):] if path.startswith(old_stem + '.') else destination(path)
        _move_without_overwrite(path, target)
    shutil.rmtree(staging, ignore_errors=True)
    return saved

def download_bulk_queue(items, media_type, quality_option, output_path,
                        overall_hook=None, item_hook=None, cancel_event=None,
                        pause_event=None, turbo_threads=8, cookie_browser=None,
                        embed_subtitles=False, embed_metadata=False,
                        auto_cookies=True, on_cookie_retry=None,
                        video_container='mp4', site_folders=False):
    """
    Sequentially downloads a batch of items from any mix of platforms with optional Turbo acceleration.
    """
    total = len(items)
    successful = 0
    failed = []

    for idx, item in enumerate(items):
        if cancel_event and cancel_event.is_set():
            if overall_hook:
                overall_hook(idx, total, "Download Cancelled by User", "cancelled", item.get('_origIdx', idx))
            break

        title = item.get('title', f"Video {idx+1}")
        url = item.get('url')
        row = item.get('_origIdx', idx)   # the row on screen, which differs when items are unticked

        if overall_hook:
            overall_hook(idx + 1, total, title, "downloading", row)

        try:
            res = with_cookie_fallback(
                url,
                lambda source: download_media(
                    url=url,
                    media_type=media_type,
                    quality_option=quality_option,
                    output_path=output_path,
                    progress_hook=item_hook,
                    turbo_threads=turbo_threads,
                    cancel_event=cancel_event,
                    pause_event=pause_event,
                    embed_subtitles=embed_subtitles,
                    embed_metadata=embed_metadata,
                    cookie_browser=source,
                    video_container=video_container,
                    site_folders=site_folders,
                ),
                cookie_browser, auto_cookies, on_cookie_retry
            )
            if res and res.get('cancelled'):
                if overall_hook:
                    overall_hook(idx, total, "Download Cancelled by User", "cancelled", row)
                break
            successful += 1
            if overall_hook:
                overall_hook(idx + 1, total, title, "finished", row)

            # Append completed bulk download to history.json
            fp = res.get('file_path') if res else None
            if fp:
                append_to_history(
                    title=title,
                    platform=item.get('platform', 'Video'),
                    media_type=media_type,
                    quality=quality_option,
                    file_path=fp,
                    url=url,
                    duration=item.get('duration')
                )
        except Exception as e:
            if cancel_event and cancel_event.is_set():
                if overall_hook:
                    overall_hook(idx, total, "Download Cancelled by User", "cancelled", row)
                break
            failed.append((title, str(e)))
            if overall_hook:
                overall_hook(idx + 1, total, title, "error", row, str(e))

    if overall_hook and not (cancel_event and cancel_event.is_set()):
        overall_hook(total, total, f"Completed: {successful}/{total} successful", "summary")

    return {
        'total': total,
        'successful': successful,
        'failed': failed,
        'cancelled': bool(cancel_event and cancel_event.is_set())
    }
