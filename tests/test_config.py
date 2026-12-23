import json
from pathlib import Path

import pytest

from bilibili_welcome import auth
from bilibili_welcome.config import ConfigurationError, Settings


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for key in (
        "BILI_ROOM_ID", "WELCOME_MESSAGES_FILE", "GIFT_MESSAGES_FILE",
        "WELCOME_ENABLED", "GIFT_THANK_ENABLED",
        "WELCOME_USER_COOLDOWN", "WELCOME_SEND_INTERVAL_MS",
        "BILI_MAX_MESSAGE_LENGTH", "BILI_USER_AGENT", "GIFT_THANK_MIN_BATTERY",
        "LIVE_FEED_ENABLED", "LIVE_FEED_TYPES", "LIVE_FEED_INTERACT_TYPES",
        "LIVE_FEED_SHOW_UID", "LIVE_FEED_SHOW_MEDAL", "LIVE_FEED_SHOW_MIRROR",
    ):
        monkeypatch.delenv(key, raising=False)


def _write_cookie_cache(directory: Path, cookies=None) -> Path:
    cache = directory / "cookies.json"
    cache.write_text(
        json.dumps(cookies or {"SESSDATA": "session", "bili_jct": "csrf"}),
        encoding="utf-8",
    )
    return cache


def test_loads_settings_and_cookie_cache(tmp_path, monkeypatch):
    _write_cookie_cache(
        tmp_path,
        {"SESSDATA": "cached-session", "bili_jct": "cached-csrf", "DedeUserID": "9"},
    )

    def fail(preferred="chrome"):
        raise AssertionError("已经缓存了 Cookie，不应该再去读浏览器")

    monkeypatch.setattr(auth, "load_bilibili_cookies_any", fail)
    messages_file = tmp_path / "messages.md"
    messages_file.write_text("# 集合\n- 欢迎 {username}\n- {username} 来啦～\n", encoding="utf-8")
    gift_messages_file = tmp_path / "gift-thanks-messages.md"
    gift_messages_file.write_text("- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8")
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "WELCOME_ENABLED=1\n"
        "WELCOME_MESSAGES_FILE=messages.md\n",
        encoding="utf-8",
    )

    settings = Settings.from_env(str(env_file))

    assert settings.room_id == 123
    assert settings.cookies["SESSDATA"] == "cached-session"
    assert settings.cookies["bili_jct"] == "cached-csrf"
    assert settings.cookies["DedeUserID"] == "9"
    assert settings.cookies_file == env_file.resolve().parent / "cookies.json"
    assert settings.welcome_messages == ("欢迎 {username}", "{username} 来啦～")
    assert settings.welcome_enabled is True
    assert settings.gift_messages == ("谢谢 {username} 的 {gift_name} × {num}",)
    assert settings.gift_thank_enabled is True
    assert settings.send_interval == 0.41
    assert settings.gift_thank_min_battery == 100


def test_missing_cookie_cache_reads_browser_and_writes_cache(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\nWELCOME_ENABLED=0\nGIFT_THANK_ENABLED=0\n",
        encoding="utf-8",
    )

    def fake_any(preferred="chrome"):
        return (
            {"SESSDATA": "auto-session", "bili_jct": "auto-csrf", "DedeUserID": "77"},
            "edge",
        )

    monkeypatch.setattr(auth, "load_bilibili_cookies_any", fake_any)

    settings = Settings.from_env(str(env_file))

    assert settings.cookies["SESSDATA"] == "auto-session"
    assert settings.cookies["bili_jct"] == "auto-csrf"
    assert settings.cookies["DedeUserID"] == "77"
    saved = json.loads((tmp_path / "cookies.json").read_text(encoding="utf-8"))
    assert saved == {"SESSDATA": "auto-session", "bili_jct": "auto-csrf", "DedeUserID": "77"}


def test_missing_cookie_cache_and_browser_failure_tells_user(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\nWELCOME_ENABLED=0\nGIFT_THANK_ENABLED=0\n",
        encoding="utf-8",
    )

    def fail(preferred="chrome"):
        raise auth.BrowserCookieError("没能从本机浏览器读到 B 站登录信息")

    monkeypatch.setattr(auth, "load_bilibili_cookies_any", fail)

    with pytest.raises(ConfigurationError, match="浏览器"):
        Settings.from_env(str(env_file))
    assert not (tmp_path / "cookies.json").exists()


def test_welcome_can_be_disabled_without_messages_file(tmp_path):
    _write_cookie_cache(tmp_path)
    (tmp_path / "gift.md").write_text(
        "- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "WELCOME_ENABLED=0\n"
        "WELCOME_MESSAGES_FILE=missing.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n",
        encoding="utf-8",
    )

    settings = Settings.from_env(str(env_file))

    assert settings.welcome_enabled is False
    assert settings.welcome_messages == ()


def test_missing_messages_file_is_rejected(tmp_path):
    _write_cookie_cache(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\nWELCOME_MESSAGES_FILE=missing.md\n", encoding="utf-8"
    )
    with pytest.raises(ConfigurationError, match="不存在"):
        Settings.from_env(str(env_file))


def test_relative_message_paths_are_resolved_from_env_file_directory(tmp_path):
    project = tmp_path / "copied-project"
    project.mkdir()
    _write_cookie_cache(project)
    (project / "welcome.md").write_text("- 欢迎 {username}\n", encoding="utf-8")
    (project / "gift.md").write_text("- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8")
    env_file = project / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "WELCOME_MESSAGES_FILE=welcome.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n",
        encoding="utf-8",
    )

    settings = Settings.from_env(str(env_file))

    assert settings.env_file == env_file.resolve()
    assert settings.welcome_messages_file == (project / "welcome.md").resolve()
    assert settings.gift_messages_file == (project / "gift.md").resolve()


def test_loads_live_feed_options(tmp_path):
    _write_cookie_cache(tmp_path)
    (tmp_path / "welcome.md").write_text("- 欢迎 {username}\n", encoding="utf-8")
    (tmp_path / "gift.md").write_text(
        "- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "WELCOME_MESSAGES_FILE=welcome.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n"
        "LIVE_FEED_ENABLED=1\n"
        "LIVE_FEED_TYPES=danmaku,gift,superchat\n"
        "LIVE_FEED_INTERACT_TYPES=1,2,3,4,5,6\n"
        "LIVE_FEED_SHOW_UID=1\n"
        "LIVE_FEED_SHOW_MEDAL=0\n"
        "LIVE_FEED_SHOW_MIRROR=1\n",
        encoding="utf-8",
    )

    settings = Settings.from_env(str(env_file))

    assert settings.live_feed_enabled is True
    assert settings.live_feed_types == ("danmaku", "gift", "superchat")
    assert settings.live_feed_interact_types == (1, 2, 3, 4, 5, 6)
    assert settings.live_feed_show_uid is True
    assert settings.live_feed_show_medal is False
    assert settings.live_feed_show_mirror is True


def test_rejects_unknown_live_feed_type(tmp_path):
    _write_cookie_cache(tmp_path)
    (tmp_path / "welcome.md").write_text("- 欢迎 {username}\n", encoding="utf-8")
    (tmp_path / "gift.md").write_text(
        "- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "WELCOME_MESSAGES_FILE=welcome.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n"
        "LIVE_FEED_TYPES=danmaku,unknown\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationError, match="unknown"):
        Settings.from_env(str(env_file))


def _write_min_env(tmp_path, extra: str) -> Path:
    _write_cookie_cache(tmp_path)
    (tmp_path / "welcome.md").write_text("- 欢迎 {username}\n", encoding="utf-8")
    (tmp_path / "gift.md").write_text(
        "- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "WELCOME_MESSAGES_FILE=welcome.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n" + extra,
        encoding="utf-8",
    )
    return env_file


def test_loads_interact_types(tmp_path):
    env_file = _write_min_env(tmp_path, "LIVE_FEED_INTERACT_TYPES=1,3,3\n")

    settings = Settings.from_env(str(env_file))

    assert settings.live_feed_interact_types == (1, 3)


def test_defaults_to_only_follow_and_mutual_follow_interacts(tmp_path):
    env_file = _write_min_env(tmp_path, "")

    settings = Settings.from_env(str(env_file))

    assert settings.live_feed_interact_types == (2, 5)


def test_rejects_unknown_interact_type(tmp_path):
    env_file = _write_min_env(tmp_path, "LIVE_FEED_INTERACT_TYPES=9\n")

    with pytest.raises(ConfigurationError, match="未知互动类型"):
        Settings.from_env(str(env_file))


def test_rejects_non_numeric_interact_type(tmp_path):
    env_file = _write_min_env(tmp_path, "LIVE_FEED_INTERACT_TYPES=进房\n")

    with pytest.raises(ConfigurationError, match="只能是数字"):
        Settings.from_env(str(env_file))


def test_defaults_match_new_settings(tmp_path):
    _write_cookie_cache(tmp_path)
    (tmp_path / "gift-thanks-messages.md").write_text(
        "- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text("BILI_ROOM_ID=123\n", encoding="utf-8")

    settings = Settings.from_env(str(env_file))

    assert settings.welcome_enabled is False
    assert settings.send_interval == 0.41
    assert settings.gift_thank_enabled is True
    assert settings.gift_thank_min_battery == 100
    assert settings.live_feed_interact_types == (2, 5)


def test_reads_millisecond_interval_and_gift_threshold(tmp_path):
    env_file = _write_min_env(
        tmp_path,
        "WELCOME_SEND_INTERVAL_MS=1500\nGIFT_THANK_MIN_BATTERY=0\n",
    )

    settings = Settings.from_env(str(env_file))

    assert settings.send_interval == 1.5
    assert settings.gift_thank_min_battery == 0


def test_rejects_negative_gift_threshold(tmp_path):
    env_file = _write_min_env(tmp_path, "GIFT_THANK_MIN_BATTERY=-1\n")

    with pytest.raises(ConfigurationError, match="不能小于 0"):
        Settings.from_env(str(env_file))
