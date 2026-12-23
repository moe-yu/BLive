from pathlib import Path
import pytest

from bilibili_welcome.config import ConfigurationError, Settings


def test_loads_cookie_and_options(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    messages_file = tmp_path / "messages.md"
    messages_file.write_text("# 集合\n- 欢迎 {username}\n- {username} 来啦～\n", encoding="utf-8")
    gift_messages_file = tmp_path / "gift-thanks-messages.md"
    gift_messages_file.write_text("- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8")
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "BILI_COOKIE=SESSDATA=from-cookie; bili_jct=old; DedeUserID=9\n"
        "BILI_BILI_JCT=explicit\n"
        "WELCOME_MESSAGES_FILE=messages.md\n"
        "BILI_ACTION_DEBOUNCE=2.5\n",
        encoding="utf-8",
    )
    settings = Settings.from_env(str(env_file))
    assert settings.room_id == 123
    assert settings.cookies["SESSDATA"] == "from-cookie"
    assert settings.bili_jct == "explicit"
    assert settings.cookies["DedeUserID"] == "9"
    assert settings.welcome_messages == ("欢迎 {username}", "{username} 来啦～")
    assert settings.welcome_enabled is True
    assert settings.gift_messages == ("谢谢 {username} 的 {gift_name} × {num}",)
    assert settings.gift_thank_enabled is True
    assert settings.action_debounce == 2.5


def test_real_send_requires_auth(tmp_path, monkeypatch):
    for key in (
        "BILI_ROOM_ID", "BILI_SESSDATA", "BILI_BILI_JCT", "BILI_COOKIE",
        "BILI_DEDEUSERID", "WELCOME_MESSAGES_FILE",
        "BILI_AUTO_REFRESH_COOKIE", "BILI_BROWSER",
    ):
        monkeypatch.delenv(key, raising=False)
    messages_file = tmp_path / "messages.md"
    messages_file.write_text("- 欢迎 {username}\n", encoding="utf-8")
    gift_messages_file = tmp_path / "gift-thanks-messages.md"
    gift_messages_file.write_text("- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8")
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\nWELCOME_MESSAGES_FILE=messages.md\nBILI_AUTO_REFRESH_COOKIE=0\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="BILI_SESSDATA"):
        Settings.from_env(str(env_file))


def test_welcome_can_be_disabled_without_messages_file(tmp_path, monkeypatch):
    for key in (
        "BILI_ROOM_ID", "WELCOME_MESSAGES_FILE", "WELCOME_ENABLED",
        "GIFT_MESSAGES_FILE",
    ):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / "gift.md").write_text(
        "- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "BILI_SESSDATA=session\n"
        "BILI_BILI_JCT=csrf\n"
        "WELCOME_ENABLED=0\n"
        "WELCOME_MESSAGES_FILE=missing.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n",
        encoding="utf-8",
    )

    settings = Settings.from_env(str(env_file))

    assert settings.welcome_enabled is False
    assert settings.welcome_messages == ()


def test_missing_messages_file_is_rejected(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\nWELCOME_MESSAGES_FILE=missing.md\n", encoding="utf-8"
    )
    with pytest.raises(ConfigurationError, match="不存在"):
        Settings.from_env(str(env_file))


def test_relative_message_paths_are_resolved_from_env_file_directory(tmp_path, monkeypatch):
    for key in (
        "BILI_ROOM_ID", "BILI_SESSDATA", "BILI_BILI_JCT", "BILI_COOKIE",
        "BILI_DEDEUSERID", "WELCOME_MESSAGES_FILE", "GIFT_MESSAGES_FILE",
        "GIFT_THANK_ENABLED",
    ):
        monkeypatch.delenv(key, raising=False)
    project = tmp_path / "copied-project"
    project.mkdir()
    (project / "welcome.md").write_text("- 欢迎 {username}\n", encoding="utf-8")
    (project / "gift.md").write_text("- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8")
    env_file = project / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "BILI_SESSDATA=session\n"
        "BILI_BILI_JCT=csrf\n"
        "WELCOME_MESSAGES_FILE=welcome.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n",
        encoding="utf-8",
    )

    settings = Settings.from_env(str(env_file))

    assert settings.env_file == env_file.resolve()
    assert settings.welcome_messages_file == (project / "welcome.md").resolve()
    assert settings.gift_messages_file == (project / "gift.md").resolve()


def test_loads_live_feed_options(tmp_path, monkeypatch):
    for key in (
        "BILI_ROOM_ID", "WELCOME_MESSAGES_FILE", "GIFT_MESSAGES_FILE",
        "LIVE_FEED_ENABLED", "LIVE_FEED_TYPES", "LIVE_FEED_SHOW_UID",
        "LIVE_FEED_SHOW_MEDAL", "LIVE_FEED_SHOW_MIRROR", "LIVE_FEED_INTERACT_TYPES",
    ):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / "welcome.md").write_text("- 欢迎 {username}\n", encoding="utf-8")
    (tmp_path / "gift.md").write_text(
        "- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "BILI_SESSDATA=session\n"
        "BILI_BILI_JCT=csrf\n"
        "WELCOME_MESSAGES_FILE=welcome.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n"
        "LIVE_FEED_ENABLED=1\n"
        "LIVE_FEED_TYPES=danmaku,gift,superchat\n"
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


def test_rejects_unknown_live_feed_type(tmp_path, monkeypatch):
    for key in (
        "BILI_ROOM_ID", "WELCOME_MESSAGES_FILE", "GIFT_MESSAGES_FILE",
        "LIVE_FEED_TYPES",
    ):
        monkeypatch.delenv(key, raising=False)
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


def _write_min_env(tmp_path, monkeypatch, extra: str) -> Path:
    for key in (
        "BILI_ROOM_ID", "WELCOME_MESSAGES_FILE", "GIFT_MESSAGES_FILE",
        "LIVE_FEED_TYPES", "LIVE_FEED_INTERACT_TYPES",
    ):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / "welcome.md").write_text("- 欢迎 {username}\n", encoding="utf-8")
    (tmp_path / "gift.md").write_text(
        "- 谢谢 {username} 的 {gift_name} × {num}\n", encoding="utf-8"
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "BILI_SESSDATA=session\n"
        "BILI_BILI_JCT=csrf\n"
        "WELCOME_MESSAGES_FILE=welcome.md\n"
        "GIFT_MESSAGES_FILE=gift.md\n" + extra,
        encoding="utf-8",
    )
    return env_file


def test_loads_interact_types(tmp_path, monkeypatch):
    env_file = _write_min_env(tmp_path, monkeypatch, "LIVE_FEED_INTERACT_TYPES=1,3,3\n")

    settings = Settings.from_env(str(env_file))

    assert settings.live_feed_interact_types == (1, 3)


def test_defaults_to_all_interact_types(tmp_path, monkeypatch):
    env_file = _write_min_env(tmp_path, monkeypatch, "")

    settings = Settings.from_env(str(env_file))

    assert settings.live_feed_interact_types == (1, 2, 3, 4, 5, 6)


def test_rejects_unknown_interact_type(tmp_path, monkeypatch):
    env_file = _write_min_env(tmp_path, monkeypatch, "LIVE_FEED_INTERACT_TYPES=9\n")

    with pytest.raises(ConfigurationError, match="未知互动类型"):
        Settings.from_env(str(env_file))


def test_rejects_non_numeric_interact_type(tmp_path, monkeypatch):
    env_file = _write_min_env(tmp_path, monkeypatch, "LIVE_FEED_INTERACT_TYPES=进房\n")

    with pytest.raises(ConfigurationError, match="只能是数字"):
        Settings.from_env(str(env_file))


def test_auto_reads_cookies_from_browser_when_missing(tmp_path, monkeypatch):
    from bilibili_welcome import auth

    for key in (
        "BILI_ROOM_ID", "BILI_SESSDATA", "BILI_BILI_JCT", "BILI_COOKIE",
        "BILI_DEDEUSERID", "WELCOME_MESSAGES_FILE", "GIFT_MESSAGES_FILE",
        "BILI_AUTO_REFRESH_COOKIE", "BILI_BROWSER",
    ):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\n"
        "WELCOME_ENABLED=0\n"
        "GIFT_THANK_ENABLED=0\n"
        "BILI_AUTO_REFRESH_COOKIE=1\n",
        encoding="utf-8",
    )
    called = {}

    def fake_any(preferred="chrome"):
        called["preferred"] = preferred
        return (
            {"SESSDATA": "auto-session", "bili_jct": "auto-csrf", "DedeUserID": "77"},
            "edge",
        )

    monkeypatch.setattr(auth, "load_bilibili_cookies_any", fake_any)

    settings = Settings.from_env(str(env_file))

    assert called["preferred"] == "chrome"
    assert settings.sessdata == "auto-session"
    assert settings.bili_jct == "auto-csrf"
    assert settings.browser == "edge"
    saved = env_file.read_text(encoding="utf-8")
    assert "BILI_SESSDATA=auto-session" in saved
    assert "BILI_BILI_JCT=auto-csrf" in saved


def test_auto_browser_cookie_failure_tells_user_what_to_do(tmp_path, monkeypatch):
    from bilibili_welcome import auth

    for key in (
        "BILI_ROOM_ID", "BILI_SESSDATA", "BILI_BILI_JCT", "BILI_COOKIE",
        "BILI_DEDEUSERID", "WELCOME_MESSAGES_FILE", "GIFT_MESSAGES_FILE",
        "BILI_AUTO_REFRESH_COOKIE", "BILI_BROWSER",
    ):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BILI_ROOM_ID=123\nWELCOME_ENABLED=0\nGIFT_THANK_ENABLED=0\n",
        encoding="utf-8",
    )

    def fail(preferred="chrome"):
        raise auth.BrowserCookieError("没能从本机浏览器自动读取 B 站 Cookie")

    monkeypatch.setattr(auth, "load_bilibili_cookies_any", fail)

    with pytest.raises(ConfigurationError, match="BILI_SESSDATA"):
        Settings.from_env(str(env_file))
