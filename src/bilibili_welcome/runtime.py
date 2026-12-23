from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, Dict, Optional

import aiohttp
import blivedm
import blivedm.models.web as web_models

from .api import BilibiliAPIError, BilibiliDanmakuAPI, Emoticon, Gift, RoomInfo, Wallet
from .audio import AudioPlaybackError, LiveAudioPlayer
from .auth import BrowserCookieRefresher
from .config import Settings
from .events import EventFormatter, ViewEvent
from .sender import ActionDebounce, AutoResponder, MessageSender


AUDIO_RESTART_DELAY = 2.0
AUDIO_MAX_RESTARTS = 3
AUDIO_STABLE_SECONDS = 60.0

# 表情/礼物连点防抖窗口固定为 1 秒，不开放配置。
ACTION_DEBOUNCE_SECONDS = 1.0


@dataclass
class SessionState:
    online_count: Optional[str] = None
    connected: bool = False
    audio_playing: bool = False


class LiveEventHandler(blivedm.BaseHandler):
    """Translate blivedm callbacks into lightweight session events."""

    def __init__(
        self,
        session: LiveSession,
        formatter: EventFormatter,
        responder: AutoResponder,
    ) -> None:
        super().__init__()
        self.session = session
        self.formatter = formatter
        self.responder = responder

    def _publish(self, event: ViewEvent | None) -> None:
        if event is not None:
            self.session.publish(event)

    def _on_danmaku(
        self, client: blivedm.BLiveClient, message: web_models.DanmakuMessage
    ) -> None:
        self._publish(self.formatter.danmaku(message))

    def _on_gift(
        self, client: blivedm.BLiveClient, message: web_models.GiftMessage
    ) -> None:
        self._publish(self.formatter.gift(message))
        num = max(int(message.num or 1), 1)
        total_coins = max(int(message.total_coin or 0), 0)
        price = max(int(message.price or 0), 0)
        if total_coins <= 0 and price > 0:
            total_coins = price * num
        self.responder.gift_thanks(
            str(message.uname or "观众"),
            str(message.gift_name or ""),
            num,
            total_coins,
        )

    def _on_super_chat(
        self, client: blivedm.BLiveClient, message: web_models.SuperChatMessage
    ) -> None:
        self._publish(self.formatter.super_chat(message))

    def _on_super_chat_delete(
        self, client: blivedm.BLiveClient, message: web_models.SuperChatDeleteMessage
    ) -> None:
        self._publish(self.formatter.super_chat_delete(tuple(message.ids)))

    def _on_buy_guard(
        self, client: blivedm.BLiveClient, message: web_models.GuardBuyMessage
    ) -> None:
        self._publish(self.formatter.guard(message))

    def _on_user_toast_v2(
        self, client: blivedm.BLiveClient, message: web_models.UserToastV2Message
    ) -> None:
        if message.source != 2:
            self._publish(self.formatter.guard(message, unit=message.unit))

    def _on_interact_word_v2(
        self, client: blivedm.BLiveClient, message: web_models.InteractWordV2Message
    ) -> None:
        self._publish(
            self.formatter.interact(
                message.uid,
                message.username,
                message.msg_type,
                message.timestamp,
            )
        )
        if message.msg_type == 1:
            self.responder.welcome(message.uid, message.username)

    def handle(self, client: blivedm.BLiveClient, command: dict) -> None:
        command_name = command.get("cmd", "").split(":", 1)[0]
        if command_name == "ONLINE_RANK_COUNT":
            self.session.set_online_count(self.formatter.online_count(command))
            return
        if command_name == "PREPARING":
            self.session.set_online_count(None)
            self.session.audio_stream_ended()
            return
        if command_name == "LIVE":
            self.session.audio_stream_started()
            return
        if command_name == "INTERACT_WORD":
            data = command.get("data") or {}
            uid = int(data.get("uid") or 0)
            username = str(data.get("uname") or data.get("username") or "观众")
            msg_type = int(data.get("msg_type") or 1)
            timestamp = int(data.get("timestamp") or data.get("trigger_time") or 0)
            self._publish(self.formatter.interact(uid, username, msg_type, timestamp))
            if uid and msg_type == 1:
                self.responder.welcome(uid, username)
            return
        super().handle(client, command)


class LiveSession:
    """Own the live connection, event channel, API and outbound services."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.state = SessionState()
        self.events: asyncio.Queue[ViewEvent] = asyncio.Queue(maxsize=1200)
        self._ready = asyncio.Event()
        self._client: blivedm.BLiveClient | None = None
        self._handler: LiveEventHandler | None = None
        self._http: aiohttp.ClientSession | None = None
        self._api: BilibiliDanmakuAPI | None = None
        self._sender: MessageSender | None = None
        self._responder: AutoResponder | None = None
        self._stopped = False
        self._stop_requested = False
        self._action_debounce = ActionDebounce(ACTION_DEBOUNCE_SECONDS)
        self._audio: LiveAudioPlayer | None = None
        self._audio_watch: asyncio.Task | None = None
        self._audio_lock = asyncio.Lock()
        self._audio_started_at = 0.0
        self._audio_failures = 0

    @property
    def api(self) -> BilibiliDanmakuAPI:
        if self._api is None:
            raise RuntimeError("直播会话尚未准备完成")
        return self._api

    def publish(self, event: ViewEvent) -> None:
        if self.events.full():
            if event.kind in {"danmaku", "interact"}:
                return
            try:
                self.events.get_nowait()
            except asyncio.QueueEmpty:
                return
        try:
            self.events.put_nowait(event)
        except asyncio.QueueFull:
            pass

    def set_online_count(self, count: Optional[str]) -> None:
        self.state.online_count = count
        self.publish(ViewEvent(kind="online", online_count=count))

    async def wait_ready(self) -> None:
        await self._ready.wait()
        if self._api is None or not self.state.connected:
            raise BilibiliAPIError("直播会话未能建立")

    async def run(self) -> None:
        if self._stopped:
            return
        cookies = dict(self.settings.cookies)
        self._http = aiohttp.ClientSession(
            cookies=cookies,
            headers={"User-Agent": self.settings.user_agent},
            timeout=aiohttp.ClientTimeout(total=15),
        )
        self._api = BilibiliDanmakuAPI(
            self._http, cookies, self.settings.user_agent
        )
        refresh_auth = self._make_refresh_auth(cookies)
        formatter = EventFormatter(self.settings)
        try:
            self.publish(ViewEvent("status", "正在验证 B 站账号…"))
            user = await self._authenticate(refresh_auth)
            if self._stop_requested:
                return
            self.publish(ViewEvent("status", f"已登录：{user.get('uname', '当前账号')}"))
            self._sender = MessageSender(self._api, self.settings, refresh_auth)
            self._responder = AutoResponder(self._sender, self.settings)
            self._handler = LiveEventHandler(self, formatter, self._responder)
            self._client = blivedm.BLiveClient(self.settings.room_id, session=self._http)
            self._client.set_handler(self._handler)
            self._client.start()
            self.state.connected = True
            self._ready.set()
            self.publish(ViewEvent("status", f"已连接直播间 {self.settings.room_id}"))
            await self.start_audio()
            await self._client.join()
        finally:
            self._ready.set()
            await self.stop()

    def _make_refresh_auth(
        self, cookies: Dict[str, str]
    ) -> Callable[[], Awaitable[None]]:
        refresher = BrowserCookieRefresher(self.settings.cookies_file)

        async def refresh() -> None:
            await refresher.refresh(cookies)
            if self._http is not None:
                self._http.cookie_jar.update_cookies(cookies)
            await self.api.current_user()

        return refresh

    async def _authenticate(
        self, refresh_auth: Callable[[], Awaitable[None]]
    ) -> Dict[str, object]:
        try:
            return await self.api.current_user()
        except BilibiliAPIError:
            self.publish(ViewEvent("status", "Cookie 已失效，正在自动重新读取浏览器 Cookie…"))
            await refresh_auth()
            return await self.api.current_user()

    async def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        self._stop_requested = True
        self.state.connected = False
        await self.stop_audio()
        if self._client is not None:
            await self._client.stop_and_close()
            self._client = None
        if self._responder is not None:
            await self._responder.close()
            self._responder = None
        if self._http is not None:
            await self._http.close()
            self._http = None

    async def send_manual_message(self, text: str) -> bool:
        await self.wait_ready()
        text = text.strip()
        if not text:
            raise ValueError("弹幕内容不能为空")
        if len(text) > self.settings.max_message_length:
            raise ValueError(
                f"内容超过 {self.settings.max_message_length} 个字符"
                f"（当前 {len(text)} 个）"
            )
        if self._sender is None:
            raise BilibiliAPIError("发送服务尚未准备完成")
        return await self._sender.send_manual(text)

    def audio_stream_started(self) -> None:
        """收到开播通知时补上音频播放（启动时主播尚未开播的情况）。"""
        asyncio.create_task(self.start_audio())

    def audio_stream_ended(self) -> None:
        """收到 PREPARING 后停止音频，不再空拉直播流。"""
        asyncio.create_task(self.stop_audio())

    async def start_audio(self) -> None:
        """自动播放当前直播间的直播音频；失败只提示，不影响弹幕连接。"""
        async with self._audio_lock:
            if self._audio is not None and self._audio.playing:
                return
            try:
                stream = await self.api.live_stream(self.settings.room_id)
            except BilibiliAPIError as exc:
                self.publish(ViewEvent("status", f"未播放直播间音频：{exc}"))
                return
            player = LiveAudioPlayer()
            try:
                await player.start(
                    stream,
                    self.settings.user_agent,
                    title="B站直播音频",
                    artist=f"直播间 {self.settings.room_id}",
                )
            except AudioPlaybackError as exc:
                self.publish(ViewEvent("status", f"未播放直播间音频：{exc}"))
                return
            self._audio = player
            self.state.audio_playing = True
            self._audio_started_at = time.monotonic()
            self.publish(ViewEvent("status", "正在播放直播间音频（只要声音）"))
            self._audio_watch = asyncio.create_task(self._watch_audio(player))

    async def _watch_audio(self, player: LiveAudioPlayer) -> None:
        try:
            code = await player.wait()
            if self._audio is not player:
                return
            self._audio = None
            self.state.audio_playing = False
            if code == 0:
                self._audio_failures = 0
                self.publish(ViewEvent("status", "直播间音频已结束"))
                return
            if self._stopped:
                return
            if time.monotonic() - self._audio_started_at >= AUDIO_STABLE_SECONDS:
                self._audio_failures = 0
            self._audio_failures += 1
            if self._audio_failures > AUDIO_MAX_RESTARTS:
                reason = player.last_stderr
                suffix = f"：{reason}" if reason else ""
                self.publish(
                    ViewEvent("status", f"直播间音频已停止（退出码 {code}）{suffix}")
                )
                return
            self.publish(
                ViewEvent(
                    "status",
                    f"直播间音频已中断（退出码 {code}），正在重新获取播放地址…",
                )
            )
            await asyncio.sleep(AUDIO_RESTART_DELAY)
            if self._stopped:
                return
            await self.start_audio()
        finally:
            if self._audio_watch is asyncio.current_task():
                self._audio_watch = None

    async def stop_audio(self) -> None:
        async with self._audio_lock:
            player = self._audio
            watch = self._audio_watch
            self._audio = None
            self._audio_watch = None
            self.state.audio_playing = False
            self._audio_failures = 0
            self._audio_started_at = 0.0
            if watch is not None:
                watch.cancel()
                try:
                    await watch
                except asyncio.CancelledError:
                    pass
            if player is not None:
                await player.stop()
                self.publish(ViewEvent("status", "已停止播放直播间音频"))

    async def current_user(self) -> Dict[str, object]:
        await self.wait_ready()
        return await self.api.current_user()

    async def room_info(self, room_id: int) -> RoomInfo:
        await self.wait_ready()
        return await self.api.room_info(room_id)

    async def get_emoticons(self, room_id: int) -> tuple[Emoticon, ...]:
        await self.wait_ready()
        return await self.api.get_emoticons(room_id)

    async def send_emoticon(self, room_id: int, emoticon: Emoticon) -> Dict[str, object]:
        await self.wait_ready()
        await self._accept_interaction()
        return await self.api.send_emoticon(room_id, emoticon)

    async def get_gifts(self, room_id: int) -> tuple[Gift, ...]:
        await self.wait_ready()
        return await self.api.get_gifts(room_id)

    async def get_wallet(self) -> Wallet:
        await self.wait_ready()
        return await self.api.get_wallet()

    async def send_gift(
        self, room_id: int, sender_uid: int, anchor_uid: int, gift: Gift, count: int
    ) -> Dict[str, object]:
        await self.wait_ready()
        await self._accept_interaction()
        return await self.api.send_gift(room_id, sender_uid, anchor_uid, gift, count)

    async def _accept_interaction(self) -> None:
        """表情/礼物的连点防抖：窗口内的重复触发直接拒绝，不排队补发。"""
        if not await self._action_debounce.acquire():
            raise ValueError(
                f"操作太快，请 {ACTION_DEBOUNCE_SECONDS:g} 秒后再试"
            )
