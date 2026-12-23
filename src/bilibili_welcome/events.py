from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Dict, Optional

from .config import Settings


_INTERACT_LABELS = {
    1: ("进房", "进入直播间"),
    2: ("关注", "关注了主播"),
    3: ("分享", "分享了直播间"),
    4: ("特别关注", "特别关注了主播"),
    5: ("互粉", "与主播互粉了"),
    6: ("点赞", "为主播点赞了"),
}
_GUARD_NAMES = {1: "总督", 2: "提督", 3: "舰长"}
_ONLINE_COUNT_TEXT = re.compile(
    r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?[万亿])\+?"
)


@dataclass(frozen=True)
class ViewEvent:
    kind: str
    text: str = ""
    style: str = ""
    online_count: Optional[str] = None


class EventFormatter:
    """Format protocol messages into bounded, render-ready UI events."""

    def __init__(self, settings: Settings) -> None:
        self.enabled = settings.live_feed_enabled
        self.types = frozenset(settings.live_feed_types)
        self.show_uid = settings.live_feed_show_uid
        self.show_medal = settings.live_feed_show_medal
        self.show_mirror = settings.live_feed_show_mirror
        self.interact_types = frozenset(settings.live_feed_interact_types)
        self._seen: Dict[str, float] = {}
        self._dedupe_ttl = 30.0

    def _user(self, username: str, uid: int = 0) -> str:
        name = username or "观众"
        return f"{name}(uid={uid})" if self.show_uid and uid else name

    def _medal(self, message: object) -> str:
        if not self.show_medal:
            return ""
        name = str(getattr(message, "medal_name", "") or "")
        level = int(getattr(message, "medal_level", 0) or 0)
        if not name:
            return ""
        return f"[{name}{level}] " if level else f"[{name}] "

    def _duplicate(self, key: Optional[str]) -> bool:
        if not key:
            return False
        now = time.monotonic()
        expiry = now - self._dedupe_ttl
        if len(self._seen) >= 256:
            self._seen = {
                old_key: timestamp
                for old_key, timestamp in self._seen.items()
                if timestamp >= expiry
            }
        previous = self._seen.get(key)
        self._seen[key] = now
        return previous is not None and previous >= expiry

    def _event(self, kind: str, text: str, key: Optional[str] = None) -> ViewEvent | None:
        if not self.enabled or kind not in self.types or self._duplicate(key):
            return None
        return ViewEvent(kind=kind, text=text)

    def danmaku(self, message: object) -> ViewEvent | None:
        if bool(getattr(message, "is_mirror", False)) and not self.show_mirror:
            return None
        uid = int(getattr(message, "uid", 0) or 0)
        extra = getattr(message, "extra_dict", None) or {}
        unique = str(extra.get("id_str") or "")
        if not unique:
            timestamp = int(getattr(message, "timestamp", 0) or 0)
            content = str(getattr(message, "msg", "") or "")
            unique = f"{timestamp}:{content}" if timestamp else ""
        key = f"danmaku:{uid}:{unique}" if unique else None
        username = self._user(str(getattr(message, "uname", "") or ""), uid)
        content = str(getattr(message, "msg", "") or "")
        return self._event("danmaku", f"[弹幕] {self._medal(message)}{username}：{content}", key)

    @staticmethod
    def _rmb(coins: int) -> str:
        amount = f"{coins / 1000:.3f}".rstrip("0").rstrip(".")
        return f"¥{amount}"

    def gift(self, message: object) -> ViewEvent | None:
        uid = int(getattr(message, "uid", 0) or 0)
        username = self._user(str(getattr(message, "uname", "") or ""), uid)
        gift_name = str(getattr(message, "gift_name", "") or "未知礼物")
        num = max(int(getattr(message, "num", 1) or 1), 1)
        identity = getattr(message, "tid", "") or getattr(message, "rnd", "")
        key = f"gift:{uid}:{identity}:{gift_name}:{num}" if identity else None
        try:
            price = max(int(getattr(message, "price", 0) or 0), 0)
            total = max(int(getattr(message, "total_coin", 0) or 0), 0)
        except (TypeError, ValueError):
            price = total = 0
        if total <= 0 and price > 0:
            total = price * num
        details = []
        if price > 0:
            details.append(f"单价 {self._rmb(price)}")
        if total > 0:
            details.append(f"合计 {self._rmb(total)}")
        suffix = f"（{'，'.join(details)}）" if details else ""
        return self._event("gift", f"[礼物] {username} 赠送 {gift_name} × {num}{suffix}", key)

    def super_chat(self, message: object) -> ViewEvent | None:
        uid = int(getattr(message, "uid", 0) or 0)
        username = self._user(str(getattr(message, "uname", "") or ""), uid)
        price = getattr(message, "price", 0) or 0
        content = str(getattr(message, "message", "") or "")
        message_id = getattr(message, "id", 0) or 0
        key = f"superchat:{message_id}" if message_id else None
        return self._event(
            "superchat",
            f"[SC ¥{price}] {self._medal(message)}{username}：{content}",
            key,
        )

    def super_chat_delete(self, ids: tuple[int, ...]) -> ViewEvent | None:
        if not ids:
            return None
        joined = ", ".join(f"#{message_id}" for message_id in ids)
        return self._event("superchat", f"[SC撤回] 已删除醒目留言 {joined}")

    def guard(self, message: object, *, unit: str = "") -> ViewEvent | None:
        uid = int(getattr(message, "uid", 0) or 0)
        username = self._user(
            str(getattr(message, "username", "") or getattr(message, "uname", "") or ""),
            uid,
        )
        level = int(getattr(message, "guard_level", 0) or 0)
        guard_name = _GUARD_NAMES.get(
            level, str(getattr(message, "gift_name", "") or "大航海")
        )
        num = max(int(getattr(message, "num", 1) or 1), 1)
        start_time = getattr(message, "start_time", 0) or 0
        key = f"guard:{uid}:{level}:{start_time}" if start_time else None
        suffix = f" × {num}{unit}" if unit else f" × {num}"
        return self._event("guard", f"[上舰] {username} 开通{guard_name}{suffix}", key)

    def interact(
        self, uid: int, username: str, msg_type: int, timestamp: int = 0
    ) -> ViewEvent | None:
        if msg_type not in self.interact_types:
            return None
        label, action = _INTERACT_LABELS.get(
            msg_type, ("互动", f"进行了互动(type={msg_type})")
        )
        key = f"interact:{uid}:{msg_type}:{timestamp}" if timestamp else None
        return self._event("interact", f"[{label}] {self._user(username, uid)} {action}", key)

    @staticmethod
    def online_count(command: dict) -> Optional[str]:
        data = command.get("data")
        if not isinstance(data, dict):
            return None
        text = data.get("online_count_text")
        text = text.strip() if isinstance(text, str) else ""
        count = data.get("online_count")
        if _ONLINE_COUNT_TEXT.fullmatch(text):
            return text
        if type(count) is int and count >= 0:
            return f"{count:,}"
        return None
