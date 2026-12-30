import json

import pytest
import yt_dlp

import downloader
import husnexa_extractors


def read(monkeypatch, post, url="https://www.threads.com/share/abc"):
    page = '<script type="application/json">' + json.dumps({"data": [post]}) + "</script>"

    class Reply:
        url = "https://www.threads.com/@someone/post/CODE1?x=1"

    ie = husnexa_extractors.HusnexaThreadsIE()
    monkeypatch.setattr(ie, "_download_webpage_handle", lambda *a, **k: (page, Reply()))
    ie.set_downloader(yt_dlp.YoutubeDL({"quiet": True}))
    return ie._real_extract(url)


VIDEO = {"video_versions": [{"url": "https://cdn.example/a.mp4"}, {"url": "https://cdn.example/a.mp4"}],
         "original_width": 1080, "original_height": 1920}


def test_threads_video_post(monkeypatch):
    info = read(monkeypatch, {"code": "CODE1", "media_type": 2, "user": {"username": "someone"},
                              "caption": {"text": "A  sample\nclip"}, **VIDEO})
    assert info["title"] == "A sample clip"
    assert [f["url"] for f in info["formats"]] == ["https://cdn.example/a.mp4"]
    assert downloader.detect_platform("https://www.threads.com/share/abc") == "Threads"


def test_threads_quoted_video_and_no_video(monkeypatch):
    post = {"code": "CODE1", "media_type": 19, "text_post_app_info": {"share_info": {"quoted_post": VIDEO}}}
    assert read(monkeypatch, post)["formats"]
    with pytest.raises(yt_dlp.utils.ExtractorError, match="no video"):
        read(monkeypatch, {"code": "CODE1", "media_type": 19})
