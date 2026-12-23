from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable, Optional

from .api import BilibiliAPIError, BilibiliDanmakuAPI
from .config import Settings


LOGGER = logging.getLogger("bilibili_welcome.sender")

# 1 电池 = 100 金瓜子；礼物消息的 price/total_coin 都是金瓜子。
COINS_PER_BATTERY = 100


class ActionDebounce:
    """丢弃窗口内的重复触发：第一次立即生效，连点不会重复发送也不会补发。"""

    def __init__(self, interval: float) -> None:
        self.interval = max(interval, 0.0)
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def acquire(self) -> bool:
        if self.interval <= 0:
            return True
        async with self._lock:
            now = time.monotonic()
            if now - self._last < self.interval:
                return False
            self._last = now
            return True


class MessageSender:
    """Separate immediate user sends from rate-limited automatic sends."""

    def __init__(
        self,
        api: BilibiliDanmakuAPI,
        settings: Settings,
        refresh_auth: Optional[Callable[[], Awaitable[None]]] = None,
    ) -> None:
        self.api = api
        self.settings = settings
        self._refresh_auth = refresh_auth
        self._auto_lock = asyncio.Lock()
        self._request_lock = asyncio.Lock()
        self._last_auto_send = 0.0

    async def send_manual(self, text: str) -> bool:
        return await self._send(text, "手动发言")

    async def send_auto(self, text: str, action: str) -> bool:
        async with self._auto_lock:
            wait = self.settings.send_interval - (time.monotonic() - self._last_auto_send)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_auto_send = time.monotonic()
            return await self._send(text, action)

    async def _send(self, text: str, action: str) -> bool:
        async with self._request_lock:
            try:
                await self.api.send_danmaku(self.settings.room_id, text)
                return True
            except BilibiliAPIError as exc:
                if not exc.authentication_related or self._refresh_auth is None:
                    LOGGER.error("%s发送失败：%s", action, exc)
                    return False
                try:
                    await self._refresh_auth()
                    await self.api.send_danmaku(self.settings.room_id, text)
                    return True
                except Exception as retry_error:
                    LOGGER.error("%s刷新 Cookie 后仍发送失败：%s", action, retry_error)
                    return False
            except Exception as exc:
                LOGGER.error("%s发送失败：%s", action, exc)
                return False


class AutoResponder:
    """Create automatic welcome and gift-thanks requests without blocking events."""

    def __init__(self, sender: MessageSender, settings: Settings) -> None:
        self.sender = sender
        self.settings = settings
        self._last_welcome: dict[int, float] = {}
        self._tasks: set[asyncio.Task] = set()

    def welcome(self, uid: int, username: str) -> None:
        if not self.settings.welcome_enabled:
            return
        now = time.monotonic()
        expiry = now - max(self.settings.user_cooldown * 2, 60)
        self._last_welcome = {
            known_uid: timestamp
            for known_uid, timestamp in self._last_welcome.items()
            if timestamp >= expiry
        }
        previous = self._last_welcome.get(uid)
        if previous is not None and now - previous < self.settings.user_cooldown:
            return
        self._last_welcome[uid] = now
        from .messages import choose_message

        text = choose_message(
            self.settings.welcome_messages,
            self.settings.max_message_length,
            username=username or "观众",
        )
        self._queue(text, "欢迎")

    def gift_thanks(
        self, username: str, gift_name: str, count: int, total_coins: int = 0
    ) -> None:
        if not self.settings.gift_thank_enabled or not gift_name:
            return
        if total_coins < self.settings.gift_thank_min_battery * COINS_PER_BATTERY:
            return
        from .messages import choose_message

        text = choose_message(
            self.settings.gift_messages,
            self.settings.max_message_length,
            username=username or "观众",
            gift_name=gift_name,
            num=max(count, 1),
        )
        self._queue(text, "谢礼物")

    def _queue(self, text: str, action: str) -> None:
        task = asyncio.create_task(self.sender.send_auto(text, action))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self, timeout: float = 2.0) -> None:
        # 退出时尽量把已排队的自动消息发完，但不为限流间隔无限等待。
        pending = tuple(self._tasks)
        if not pending:
            return
        _, unfinished = await asyncio.wait(pending, timeout=timeout)
        for task in unfinished:
            task.cancel()
        if unfinished:
            await asyncio.gather(*unfinished, return_exceptions=True)
