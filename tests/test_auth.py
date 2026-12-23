import pytest

from bilibili_welcome import auth


def test_load_any_tries_preferred_first_and_falls_back(monkeypatch):
    calls = []

    def fake_load(browser="chrome"):
        calls.append(browser)
        if browser == "edge":
            return {"SESSDATA": "s", "bili_jct": "j"}
        raise auth.BrowserCookieError("no cookie")

    monkeypatch.setattr(auth, "load_bilibili_cookies", fake_load)

    cookies, browser = auth.load_bilibili_cookies_any("chrome")

    assert cookies == {"SESSDATA": "s", "bili_jct": "j"}
    assert browser == "edge"
    assert calls[0] == "chrome"


def test_load_any_gives_friendly_error_when_all_fail(monkeypatch):
    def fail(browser="chrome"):
        raise auth.BrowserCookieError("no cookie")

    monkeypatch.setattr(auth, "load_bilibili_cookies", fail)

    with pytest.raises(auth.BrowserCookieError, match="bilibili.com"):
        auth.load_bilibili_cookies_any("chrome")


def test_persist_and_load_cookie_cache_roundtrip(tmp_path):
    cache = tmp_path / "local" / "cookies.json"

    auth.persist_cookies(
        cache,
        {"SESSDATA": "s", "bili_jct": "j", "DedeUserID": "7", "other": "x"},
    )

    assert auth.load_cached_cookies(cache) == {
        "SESSDATA": "s",
        "bili_jct": "j",
        "DedeUserID": "7",
    }


def test_load_cached_cookies_ignores_missing_or_broken_file(tmp_path):
    assert auth.load_cached_cookies(tmp_path / "missing.json") == {}
    broken = tmp_path / "cookies.json"
    broken.write_text("not json", encoding="utf-8")
    assert auth.load_cached_cookies(broken) == {}
