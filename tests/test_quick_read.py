import downloader


def test_clip_points_yt_dlp_at_the_apps_ffmpeg():
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
    opts = {}
    downloader._prepare_clip(opts, "C:/app/ffmpeg.exe", 10, None, None)
    try:
        assert FFmpegPostProcessor._ffmpeg_location.get() == "C:/app/ffmpeg.exe"
        assert opts["external_downloader_args"]["ffmpeg_o"][0] == "-progress"
    finally:
        downloader._finish_clip()


def test_quick_read_is_only_for_signed_out_youtube_videos():
    runtimes = {"js_runtimes": {"deno": {}}}
    assert downloader._quick_read("https://x.com/a/status/1", runtimes) is None
    assert downloader._quick_read("https://www.youtube.com/playlist?list=abc", runtimes) is None
    for signed_in in ({"cookiefile": "c.txt"}, {"cookiesfrombrowser": ("edge",)}):
        assert downloader._quick_read("https://youtu.be/abc", {**runtimes, **signed_in}) is None


def test_ready_file_is_skipped_only_when_much_bigger(monkeypatch):
    info = {"formats": [
        {"height": 720, "width": 1280, "vcodec": "avc1", "protocol": "m3u8_native", "filesize_approx": 10_000_000},
        {"height": 720, "width": 1280, "protocol": "https", "url": "https://video.example/a.mp4"},
    ]}
    monkeypatch.setattr(downloader, "_file_size", lambda fmt: 12_000_000)
    assert not downloader.ready_file_is_bigger(info, "best")
    monkeypatch.setattr(downloader, "_file_size", lambda fmt: 40_000_000)
    assert downloader.ready_file_is_bigger(info, "best")
    assert not downloader.ready_file_is_bigger(None, "best")


def test_extension_cookies_go_first_once_a_site_asked_for_sign_in(monkeypatch):
    monkeypatch.setattr(downloader, "find_installed_browsers", lambda: [])
    monkeypatch.setattr(downloader, "get_cookie_file", lambda: None)
    monkeypatch.setattr(downloader, "log_error", lambda message: None)
    monkeypatch.setattr(downloader, "_signin_hosts", {})
    tried = []

    def action(source):
        tried.append(source)
        if source is None:
            raise Exception("Sign in to confirm you're not a bot")
        return source

    for _ in range(2):
        downloader.with_cookie_fallback("https://www.youtube.com/watch?v=a", action, extension=True)
    assert tried == [None, "extension", "extension"]
    # A link typed into the app has no extension cookies to start with.
    tried.clear()
    downloader.with_cookie_fallback("https://www.youtube.com/watch?v=a", lambda source: tried.append(source))
    assert tried == [None]
