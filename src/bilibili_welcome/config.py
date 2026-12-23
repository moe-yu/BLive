from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from dotenv import load_dotenv

from . import auth
from .messages import load_messages


class ConfigurationError(ValueError):
    """配置缺失或格式不正确。"""


LIVE_FEED_TYPES = ("danmaku", "gift", "superchat", "guard", "interact")
# 互动消息的类型编号：1 进房、2 关注、3 分享、4 特别关注、5 互粉、6 点赞。
LIVE_FEED_INTERACT_TYPES = (1, 2, 3, 4, 5, 6)
# 互动类型编号全集：1 进房、2 关注、3 分享、4 特别关注、5 互粉、6 点赞。
# 默认只显示关注和互粉。
DEFAULT_LIVE_FEED_INTERACT_TYPES = (2, 5)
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


def _env_non_negative_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        result = int(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} 必须是整数") from exc
    if result < 0:
        raise ConfigurationError(f"{name} 不能小于 0")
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
    welcome_enabled: bool = False
    env_file: Path = Path(".env")
    cookies_file: Path = Path("cookies.json")
    gift_thank_min_battery: int = 100
    live_feed_enabled: bool = True
    live_feed_types: Tuple[str, ...] = LIVE_FEED_TYPES
    live_feed_interact_types: Tuple[int, ...] = DEFAULT_LIVE_FEED_INTERACT_TYPES
    live_feed_show_uid: bool = False
    live_feed_show_medal: bool = True
    live_feed_show_mirror: bool = False

    @classmethod
    def from_env(cls, env_file: Optional[str] = ".env") -> "Settings":
        env_path = _resolve_env_file(env_file)
        load_dotenv(env_path, override=False)

        cookies_file = env_path.parent / "cookies.json"
        cookies = auth.load_cached_cookies(cookies_file)
        if not cookies.get("SESSDATA") or not cookies.get("bili_jct"):
            # Cookie 不开放给用户配置：一律自动从本机已登录 B 站的浏览器读取并缓存。
            try:
                cookies, _browser = auth.load_bilibili_cookies_any()
            except auth.BrowserCookieError as exc:
                raise ConfigurationError(str(exc)) from None
            auth.persist_cookies(cookies_file, cookies)

        messages_file_value = os.getenv("WELCOME_MESSAGES_FILE", "welcome-messages.md").strip()
        if not messages_file_value:
            raise ConfigurationError("WELCOME_MESSAGES_FILE 不能为空")
        messages_file = _resolve_resource_path(messages_file_value, env_path)
        welcome_enabled = _env_bool("WELCOME_ENABLED", False)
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

        return cls(
            room_id=_env_room_id(),
            cookies=cookies,
            cookies_file=cookies_file,
            welcome_messages=welcome_messages,
            welcome_messages_file=messages_file,
            welcome_enabled=welcome_enabled,
            gift_messages=gift_messages,
            gift_messages_file=gift_messages_file,
            gift_thank_enabled=gift_thank_enabled,
            gift_thank_min_battery=_env_non_negative_int("GIFT_THANK_MIN_BATTERY", 100),
            user_cooldown=_env_float("WELCOME_USER_COOLDOWN", 300),
            send_interval=_env_float("WELCOME_SEND_INTERVAL_MS", 410) / 1000,
            max_message_length=_env_int("BILI_MAX_MESSAGE_LENGTH", 40),
            user_agent=os.getenv(
                "BILI_USER_AGENT",
                "Mozilla/5.0 AppleWebKit/537.36 Chrome/140 Safari/537.36",
            ).strip(),
            env_file=env_path,
            live_feed_enabled=_env_bool("LIVE_FEED_ENABLED", True),
            live_feed_types=_env_csv("LIVE_FEED_TYPES", LIVE_FEED_TYPES),
            live_feed_interact_types=_env_int_csv(
                "LIVE_FEED_INTERACT_TYPES", DEFAULT_LIVE_FEED_INTERACT_TYPES
            ),
            live_feed_show_uid=_env_bool("LIVE_FEED_SHOW_UID", False),
            live_feed_show_medal=_env_bool("LIVE_FEED_SHOW_MEDAL", True),
            live_feed_show_mirror=_env_bool("LIVE_FEED_SHOW_MIRROR", False),
        )
