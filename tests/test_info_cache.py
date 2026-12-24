import downloader


class FakeYdl:
    def __init__(self, cached_fails=False):
        self.calls = []
        self.cached_fails = cached_fails

    def process_ie_result(self, info, download):
        self.calls.append("cached")
        if self.cached_fails:
            raise RuntimeError("HTTP Error 403: Forbidden")
        info["changed"] = True
        return info

    def extract_info(self, url, download):
        self.calls.append("fresh")
        return {"title": "fresh"}


def setup_function():
    downloader._info_cache.clear()


def test_download_reuses_what_analyze_read():
    downloader.remember_info("u", {"title": "t", "webpage_url": "w"})
    for url in ("u", "w"):
        ydl = FakeYdl()
        assert downloader.fetch_and_download(ydl, url)["title"] == "t"
        assert ydl.calls == ["cached"]
    assert "changed" not in downloader.recall_info("u")


def test_stale_details_are_read_again(monkeypatch):
    monkeypatch.setattr(downloader, "log_error", lambda message: None)
    downloader.remember_info("u", {"title": "t"})
    ydl = FakeYdl(cached_fails=True)
    assert downloader.fetch_and_download(ydl, "u")["title"] == "fresh"
    assert ydl.calls == ["cached", "fresh"]
    assert downloader.recall_info("u") is None


def test_old_or_unwanted_details_are_not_used(monkeypatch):
    downloader.remember_info("u", {"title": "t"})
    ydl = FakeYdl()
    downloader.fetch_and_download(ydl, "u", use_cache=False)
    assert ydl.calls == ["fresh"]
    later = downloader.time.time() + downloader.INFO_CACHE_SECONDS + 1
    monkeypatch.setattr(downloader.time, "time", lambda: later)
    assert downloader.recall_info("u") is None
