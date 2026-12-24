"""Downloads from a web server on this PC, so nothing leaves the machine."""
import functools
import http.server
import json
import os
import pathlib
import subprocess
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import download_queue
import downloader
import updater


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def site(tmp_path):
    """Two different tones published under the same file name, as two sites with one title would."""
    ffmpeg = downloader.get_ffmpeg_path()
    for folder, frequency, seconds in (("one", 440, 6), ("two", 880, 3)):
        (tmp_path / "web" / folder).mkdir(parents=True)
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={frequency}:duration={seconds}",
                        str(tmp_path / "web" / folder / "clip.mp3")], check=True)
    handler = functools.partial(QuietHandler, directory=str(tmp_path / "web"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def fetch(url, folder, quality="MP3", **options):
    return downloader.download_media(url, "audio", quality, str(folder), turbo_threads=1, **options)


def test_same_title_never_returns_or_replaces_the_earlier_file(site, tmp_path):
    out = tmp_path / "out 100%"
    out.mkdir()
    first = fetch(f"{site}/one/clip.mp3", out)
    original = open(first["file_path"], "rb").read()
    second = fetch(f"{site}/two/clip.mp3", out)

    assert sorted(os.listdir(out)) == ["clip (2).mp3", "clip.mp3"]
    assert second["file_path"].endswith("clip (2).mp3")
    assert open(first["file_path"], "rb").read() == original
    assert open(second["file_path"], "rb").read() != original


def test_site_folders_and_wav_with_metadata(site, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    result = fetch(f"{site}/one/clip.mp3", out, "WAV", embed_metadata=True, site_folders=True)

    assert result["file_path"].endswith(os.path.join("Generic", "clip.wav"))
    assert os.listdir(out) == ["Generic"]


@pytest.mark.parametrize("start,end", [("abc", ""), ("", "1:xx"), ("10", "5")])
def test_bad_clip_times_are_refused(start, end):
    with pytest.raises(ValueError, match="Clip times"):
        downloader.parse_clip_range(start, end)


def test_clip_range_defaults():
    assert downloader.parse_clip_range("", " ") is None
    assert downloader.parse_clip_range("1:30", "") == (90.0, float("inf"))


def stream(format_id, ext, width, height, vcodec, acodec="none"):
    return {"format_id": format_id, "ext": ext, "width": width, "height": height, "vcodec": vcodec,
            "acodec": acodec, "url": "https://example.invalid/" + format_id, "protocol": "https"}


LANDSCAPE = [
    stream("a", "m4a", None, None, "none", "mp4a.40.2"),
    stream("mp4-1080", "mp4", 1920, 1080, "avc1.640028"),
    stream("webm-1080", "webm", 1920, 1080, "vp9"),
    stream("webm-2160", "webm", 3840, 2160, "vp9"),
]
VERTICAL = [
    stream("a", "m4a", None, None, "none", "mp4a.40.2"),
    stream("v720", "mp4", 720, 1280, "avc1.64001f"),
    stream("v1080", "mp4", 1080, 1920, "avc1.640028"),
]


def chosen_video(formats, quality, container):
    options = dict(downloader.video_format_opts(quality, container), quiet=True, simulate=True)
    with downloader.yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.process_ie_result(
            {"id": "x", "title": "x", "extractor": "test", "extractor_key": "Test",
             "webpage_url": "https://example.invalid/x", "formats": [dict(f) for f in formats]},
            download=False,
        )
    return info["format_id"].split("+")[0]


@pytest.mark.parametrize("formats,quality,container,expected", [
    (LANDSCAPE, "2160", "mp4", "webm-2160"),  # 4K asked, only available as WebM
    (LANDSCAPE, "best", "mp4", "webm-2160"),
    (LANDSCAPE, "1080", "mp4", "mp4-1080"),   # same resolution: MP4 stream preferred
    (LANDSCAPE, "2160", "mkv", "webm-2160"),
    (VERTICAL, "1080", "mp4", "v1080"),       # quality means the short side
    (VERTICAL, "720", "mp4", "v720"),
])
def test_resolution_comes_before_file_type(formats, quality, container, expected):
    assert chosen_video(formats, quality, container) == expected


def make_engine(folder, version):
    (folder / "yt_dlp").mkdir(parents=True)
    (folder / "yt_dlp" / "__init__.py").write_text("")
    (folder / "yt_dlp" / "version.py").write_text(f"__version__ = '{version}'\n")


@pytest.fixture
def engine_dir(monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(updater, "_bundled_engine_version", lambda: "2026.5.1")
    return pathlib.Path(updater.get_ytdlp_update_dir())


def test_pending_engine_is_swapped_in_at_start(engine_dir):
    make_engine(engine_dir, "2026.6.1")
    make_engine(engine_dir.with_name(engine_dir.name + "_pending"), "2026.7.1")
    assert updater.setup_ytdlp_override() is True
    assert updater._read_engine_version(str(engine_dir)) == "2026.7.1"
    assert sys.path[0] == str(engine_dir)


def test_engine_not_newer_than_bundled_is_removed(engine_dir):
    make_engine(engine_dir, "2026.05.01")
    assert updater.setup_ytdlp_override() is False
    assert not engine_dir.exists()


def test_broken_engine_is_set_aside(engine_dir):
    make_engine(engine_dir, "2026.6.1")
    updater.setup_ytdlp_override()
    loaded = {n: m for n, m in sys.modules.items() if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")}
    try:
        assert updater.disable_ytdlp_override() is True
        assert str(engine_dir) not in sys.path and not engine_dir.exists()
        assert updater.disable_ytdlp_override() is False
    finally:
        sys.modules.update(loaded)


def test_old_data_moves_to_the_app_folder():
    new_dir = updater.get_local_appdata_dir()
    old_dir = os.path.dirname(new_dir)
    os.makedirs(old_dir)
    for name in ("settings.json", "cookies.txt", "extension_cookies_1.txt"):
        with open(os.path.join(old_dir, name), "w", encoding="utf-8") as f:
            json.dump({"theme": "light"}, f)

    updater.migrate_old_data()
    updater.remove_stray_cookie_files()

    assert os.path.isfile(os.path.join(new_dir, "settings.json"))
    assert os.path.isfile(os.path.join(new_dir, "cookies.txt"))
    assert sorted(os.listdir(old_dir)) == ["MediaDownloader", "settings.json"]


def test_batch_reports_the_row_on_screen(monkeypatch, tmp_path):
    def fake_download(url, **kwargs):
        if url.endswith("bad"):
            raise RuntimeError("boom")
        return {"success": True, "file_path": None}

    monkeypatch.setattr(downloader, "download_media", fake_download)
    calls = []
    items = [{"url": "https://x.com/bad", "title": "B", "_origIdx": 2},
             {"url": "https://x.com/ok", "title": "C", "_origIdx": 5}]
    result = downloader.download_bulk_queue(items, "video", "best", str(tmp_path), auto_cookies=False,
                                            overall_hook=lambda *args: calls.append(args[3:]))

    assert calls == [("downloading", 2), ("error", 2, "boom"), ("downloading", 5), ("finished", 5), ("summary",)]
    assert result["failed"] == [("B", "boom")]


def test_unfinished_queue_survives_a_restart(tmp_path):
    saved = tmp_path / "queue.json"
    gate = threading.Lock()
    gate.acquire()  # nothing starts, as if the app is closed with jobs still waiting
    before = download_queue.DownloadQueue(lambda job: {"success": True}, gate=gate)
    before.persist_to(str(saved))
    before.add("https://x.com/a", options={"clip_start": "5"}, title="A")
    before.add("https://x.com/b", "audio", "MP3")
    removed = before.add("https://x.com/c")
    before.remove(removed["id"])
    before.stop_saving()
    before.clear_finished()

    seen = []
    after = download_queue.DownloadQueue(lambda job: seen.append(job) or {"success": True})
    after.persist_to(str(saved))
    deadline = time.monotonic() + 5
    while (len(seen) < 2 or json.loads(saved.read_text())) and time.monotonic() < deadline:
        time.sleep(0.01)

    assert [(j["url"], j["media_type"], j["options"]) for j in seen] == [
        ("https://x.com/a", "video", {"clip_start": "5"}), ("https://x.com/b", "audio", {})]
    assert json.loads(saved.read_text()) == []  # finished downloads are not brought back again


def test_release_without_a_hash_opens_the_release_page():
    release = {"tag_name": "v9.0.0", "body": "", "assets": [{"name": "Husnexa_Setup_v9.0.0.exe"}]}
    assert updater._process_release_data(release)["can_auto_update"] is False
