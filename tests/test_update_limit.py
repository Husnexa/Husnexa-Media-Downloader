import updater

SHA = "a" * 64
FEED = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <link rel="alternate" href="https://github.com/{updater.GITHUB_REPO}/releases/tag/v99.0.0"/>
    <title>Version 99</title>
    <content type="html">&lt;p&gt;&lt;strong&gt;SHA256:&lt;/strong&gt; &lt;code&gt;{SHA}&lt;/code&gt;&lt;/p&gt;</content>
  </entry>
</feed>"""


class Reply:
    def __init__(self, status=200, headers=None, content=b""):
        self.status_code, self.headers, self.content = status, headers or {}, content

    def raise_for_status(self):
        pass


def limited(url, **kwargs):
    return Reply(content=FEED.encode()) if url.endswith(".atom") else Reply(403)


def test_update_is_found_when_the_api_limit_is_used_up(monkeypatch):
    monkeypatch.setattr(updater.requests, "get", limited)
    monkeypatch.setattr(updater.requests, "head", lambda url, **kwargs: Reply(
        302, {"Location": f"https://github.com/{updater.GITHUB_REPO}/releases/tag/v99.0.0"}))
    result = updater.check_app_update()
    assert result["error"] is None
    assert result["update_available"] and result["latest"] == "99.0.0"
    assert result["expected_sha256"] == SHA and result["can_auto_update"]
    assert result["asset_url"].endswith("/releases/download/v99.0.0/Husnexa_Setup_v99.0.0.exe")


def test_limit_message_stays_when_the_web_pages_fail_too(monkeypatch):
    monkeypatch.setattr(updater.requests, "get", limited)
    monkeypatch.setattr(updater.requests, "head", lambda url, **kwargs: Reply(200))
    assert "rate limit" in updater.check_app_update()["error"]
