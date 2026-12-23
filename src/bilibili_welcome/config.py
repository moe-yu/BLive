from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, Optional, Tuple

from dotenv import load_dotenv

from .messages import load_messages


class ConfigurationError(ValueError):
    """配置缺失或格式不正确。"""


LIVE_FEED_TYPES = ("danmaku", "gift", "superchat", "guard", "interact")
# 互动消息的类型编号：1 进房、2 关注、3 分享、4 特别关注、5 互粉、6 点赞。
LIVE_FEED_INTERACT_TYPES = (1, 2, 3, 4, 5, 6)
_LIVE_FEED_TYPE_SET = frozenset(LIVE_FEED_TYPES)


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_csv(name: str, default: Tuple[str, ...]) -> Tuple[str, ...]:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    result = tuple(dict.fromkeys(part.strip().lower() for part in value.split(",") if part.strip()))
    unknown = sorted(set(result) - _LIVE_FEED_TYPE_SET)
    if unknown:
        allowed = ", ".join(LIVE_FEED_TYPES)
        raise ConfigurationError(
            f"{name} 包含未知类型：{', '.join(unknown)}；可选值：{allowed}"
        )
    return result


def _env_int_csv(name: str, default: Tuple[int, ...]) -> Tuple[int, ...]:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    result: list[int] = []
    for part in value.split(","):
        piece = part.strip()
        if not piece:
            continue
        try:
            number = int(piece)
        except ValueError:
            raise ConfigurationError(
                f"{name} 只能是数字（互动类型编号），收到：{piece}"
            ) from None
        if number not in LIVE_FEED_INTERACT_TYPES:
            allowed = ", ".join(str(item) for item in LIVE_FEED_INTERACT_TYPES)
            raise ConfigurationError(
                f"{name} 包含未知互动类型：{number}；可选值：{allowed}"
            )
        if number not in result:
            result.append(number)
    return tuple(result)

def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        result = float(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} 必须是数字") from exc
    if result < 0:
        raise ConfigurationError(f"{name} 不能小于 0")
    return result


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        result = int(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} 必须是整数") from exc
    if result < 1:
        raise ConfigurationError(f"{name} 必须大于 0")
    return result


def _env_room_id() -> int:
    raw = os.getenv("BILI_ROOM_ID", "").strip()
    try:
        room_id = int(raw)
    except ValueError as exc:
        raise ConfigurationError("BILI_ROOM_ID 必须是直播间数字 ID") from exc
    if room_id <= 0:
        raise ConfigurationError("BILI_ROOM_ID 必须大于 0")
    return room_id


def _parse_cookie_string(cookie: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for item in cookie.split(";"):
        item = item.strip()
        if not item or "=" not in item:
            continue
        key, value = item.split("=", 1)
        key = key.strip()
        if key:
            result[key] = value.strip()
    return result


def _resolve_env_file(env_file: Optional[str]) -> Path:
    """返回绝对配置路径，确保从任意工作目录启动时资源路径仍稳定。"""
    if env_file:
        return Path(env_file).expanduser().resolve()
    return (Path.cwd() / ".env").resolve()


def _resolve_resource_path(value: str, env_path: Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = env_path.parent / path
    return path.resolve()


@dataclass(frozen=True)
class Settings:
    room_id: int
    cookies: Dict[str, str]
    welcome_messages: Tuple[str, ...]
    welcome_messages_file: Path
    gift_messages: Tuple[str, ...]
    gift_messages_file: Path
    gift_thank_enabled: bool
    user_cooldown: float
    send_interval: float
    max_message_length: int
    user_agent: str
    welcome_enabled: bool = True
    env_file: Path = Path(".env")
    auto_refresh_cookie: bool = True
    browser: str = "chrome"
    live_feed_enabled: bool = True
    live_feed_types: Tuple[str, ...] = LIVE_FEED_TYPES
    live_feed_interact_types: Tuple[int, ...] = LIVE_FEED_INTERACT_TYPES
    live_feed_show_uid: bool = False
    live_feed_show_medal: bool = True
    live_feed_show_mirror: bool = False
    action_debounce: float = 1.0

    @property
    def sessdata(self) -> str:
        return self.cookies.get("SESSDATA", "")

    @property
    def bili_jct(self) -> str:
        return self.cookies.get("bili_jct", "")

    @classmethod
    def from_env(cls, env_file: Optional[str] = ".env") -> "Settings":
        env_path = _resolve_env_file(env_file)
        load_dotenv(env_path, override=False)

        cookies = _parse_cookie_string(os.getenv("BILI_COOKIE", ""))
        # 显式字段优先，便于只从浏览器复制 SESSDATA/bili_jct。
        if os.getenv("BILI_SESSDATA", "").strip():
            cookies["SESSDATA"] = os.environ["BILI_SESSDATA"].strip()
        if os.getenv("BILI_BILI_JCT", "").strip():
            cookies["bili_jct"] = os.environ["BILI_BILI_JCT"].strip()
        if os.getenv("BILI_DEDEUSERID", "").strip():
            cookies["DedeUserID"] = os.environ["BILI_DEDEUSERID"].strip()

        # 默认开启：Cookie 可以留空，启动时自动从本机浏览器读取。
        auto_refresh_cookie = _env_bool("BILI_AUTO_REFRESH_COOKIE", True)
        browser = os.getenv("BILI_BROWSER", "chrome").strip().lower() or "chrome"

        messages_file_value = os.getenv("WELCOME_MESSAGES_FILE", "welcome-messages.md").strip()
        if not messages_file_value:
            raise ConfigurationError("WELCOME_MESSAGES_FILE 不能为空")
        messages_file = _resolve_resource_path(messages_file_value, env_path)
        welcome_enabled = _env_bool("WELCOME_ENABLED", True)
        if welcome_enabled:
            try:
                welcome_messages = load_messages(messages_file)
            except (OSError, UnicodeError, ValueError) as exc:
                raise ConfigurationError(str(exc)) from exc
        else:
            # 关闭自动欢迎后不强制要求文案文件存在，方便临时停用该功能。
            welcome_messages = ()

        gift_messages_file_value = os.getenv(
            "GIFT_MESSAGES_FILE", "gift-thanks-messages.md"
        ).strip()
        if not gift_messages_file_value:
            raise ConfigurationError("GIFT_MESSAGES_FILE 不能为空")
        gift_messages_file = _resolve_resource_path(gift_messages_file_value, env_path)
        gift_thank_enabled = _env_bool("GIFT_THANK_ENABLED", True)
        if gift_thank_enabled:
            try:
                gift_messages = load_messages(
                    gift_messages_file, ("username", "gift_name", "num")
                )
            except (OSError, UnicodeError, ValueError) as exc:
                raise ConfigurationError(str(exc)) from exc
        else:
            # 关闭谢礼物后不强制要求文案文件存在，方便临时停用该功能。
            gift_messages = ()

        settings = cls(
            room_id=_env_room_id(),
            cookies=cookies,
            welcome_messages=welcome_messages,
            welcome_messages_file=messages_file,
            welcome_enabled=welcome_enabled,
            gift_messages=gift_messages,
            gift_messages_file=gift_messages_file,
            gift_thank_enabled=gift_thank_enabled,
            user_cooldown=_env_float("WELCOME_USER_COOLDOWN", 300),
            send_interval=_env_float("WELCOME_SEND_INTERVAL", 6),
            max_message_length=_env_int("BILI_MAX_MESSAGE_LENGTH", 40),
            user_agent=os.getenv(
                "BILI_USER_AGENT",
                "Mozilla/5.0 AppleWebKit/537.36 Chrome/140 Safari/537.36",
            ).strip(),
            env_file=env_path,
            auto_refresh_cookie=auto_refresh_cookie,
            browser=browser,
            live_feed_enabled=_env_bool("LIVE_FEED_ENABLED", True),
            live_feed_types=_env_csv("LIVE_FEED_TYPES", LIVE_FEED_TYPES),
            live_feed_interact_types=_env_int_csv(
                "LIVE_FEED_INTERACT_TYPES", LIVE_FEED_INTERACT_TYPES
            ),
            live_feed_show_uid=_env_bool("LIVE_FEED_SHOW_UID", False),
            live_feed_show_medal=_env_bool("LIVE_FEED_SHOW_MEDAL", True),
            live_feed_show_mirror=_env_bool("LIVE_FEED_SHOW_MIRROR", False),
            action_debounce=_env_float("BILI_ACTION_DEBOUNCE", 1.0),
        )
        if (not settings.sessdata or not settings.bili_jct) and settings.auto_refresh_cookie:
            # 只填了直播间号也能用：自动从本机已登录 B 站的浏览器读取 Cookie，并写回 local/.env。
            from .auth import BrowserCookieError, load_bilibili_cookies_any, persist_cookies

            try:
                fresh_cookies, used_browser = load_bilibili_cookies_any(settings.browser)
            except BrowserCookieError as exc:
                raise ConfigurationError(
                    f"{exc}；也可以在 local/.env 里手动填写 BILI_SESSDATA 和 BILI_BILI_JCT"
                ) from None
            settings.cookies.update(fresh_cookies)
            persist_cookies(settings.env_file, fresh_cookies)
            if used_browser != settings.browser:
                settings = replace(settings, browser=used_browser)
        if not settings.sessdata or not settings.bili_jct:
            raise ConfigurationError(
                "没有可用的 B 站 Cookie：请先用浏览器登录 bilibili.com，"
                "或在 local/.env 里手动填写 BILI_SESSDATA 和 BILI_BILI_JCT"
            )
        return settings
