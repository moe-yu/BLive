from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import aiohttp


LOGGER = logging.getLogger("bilibili_welcome.api")


SEND_URL = "https://api.live.bilibili.com/msg/send"
NAV_URL = "https://api.bilibili.com/x/web-interface/nav"
ROOM_INFO_URL = "https://api.live.bilibili.com/xlive/web-room/v1/index/getInfoByRoom"
EMOTE_PANEL_URL = "https://api.bilibili.com/x/emote/user/panel/web"
UPOWER_PREFIX = "upower_"
EMOTICON_URL = "https://api.live.bilibili.com/xlive/web-ucenter/v2/emoticon/GetEmoticons"
GIFT_LIST_URL = "https://api.live.bilibili.com/xlive/web-room/v1/giftPanel/roomGiftList"
WALLET_URL = "https://api.live.bilibili.com/xlive/revenue/v1/wallet/myGoldWallet"
GIFT_SEND_URL = "https://api.live.bilibili.com/xlive/revenue/v2/gift/sendGoldMultiUser"
PLAY_INFO_URL = "https://api.live.bilibili.com/xlive/web-room/v2/index/getRoomPlayInfo"


class BilibiliAPIError(RuntimeError):
    """B站 API 返回错误。"""

    def __init__(self, message: str, code: Optional[int] = None) -> None:
        super().__init__(message)
        self.code = code

    @property
    def authentication_related(self) -> bool:
        if self.code in {-101, -111}:
            return True
        text = str(self).lower()
        return any(token in text for token in ("未登录", "登录失效", "csrf", "cookie 无效"))


@dataclass(frozen=True)
class RoomInfo:
    room_id: int
    anchor_uid: int
    title: str


@dataclass(frozen=True)
class Emoticon:
    emoji: str
    package_name: str
    package_type: int
    unique: str
    url: str
    width: int
    height: int
    in_player_area: int
    is_dynamic: int
    bulge_display: int
    perm: int
    identity: int
    unlock_need_gift: int
    unlock_need_level: int
    display_name: str = ""


@dataclass(frozen=True)
class Gift:
    gift_id: int
    name: str
    price: int
    coin_type: str
    max_send_limit: int
    count_set: tuple[int, ...]
    bind_ruid: int
    gift_type: int
    corner_mark: str = ""


@dataclass(frozen=True)
class Wallet:
    gold: int


@dataclass(frozen=True)
class LiveStream:
    """直播间当前推流的播放地址；网页端音视频是合在一起的。"""

    url: str
    protocol: str
    format_name: str
    hls_url: str = ""


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _https(url: str) -> str:
    if url.startswith("http://"):
        return "https://" + url[len("http://") :]
    return url

def _require_success(payload: Dict[str, Any], action: str) -> Dict[str, Any]:
    if payload.get("code") != 0:
        raise BilibiliAPIError(
            f"{action}失败（code={payload.get('code')}，message={payload.get('message', payload.get('msg', ''))}）",
            code=payload.get("code"),
        )
    return payload


def _join_stream_url(host: str, base_url: str, extra: str) -> str:
    """B 站把播放地址拆成 host、base_url、extra 三段，拼回完整 URL。"""
    if not host or not base_url:
        return ""
    url = _https(host) + base_url
    if not extra:
        return url
    if url.endswith("?") or url.endswith("&"):
        return url + extra
    return url + ("&" if "?" in url else "?") + extra


def _iter_stream_urls(playurl: Dict[str, Any]):
    for stream in playurl.get("stream") or []:
        if not isinstance(stream, dict):
            continue
        protocol = str(stream.get("protocol_name") or "")
        for fmt in stream.get("format") or []:
            if not isinstance(fmt, dict):
                continue
            format_name = str(fmt.get("format_name") or "")
            for codec in fmt.get("codec") or []:
                if not isinstance(codec, dict):
                    continue
                base_url = str(codec.get("base_url") or "")
                for info in codec.get("url_info") or []:
                    if not isinstance(info, dict):
                        continue
                    url = _join_stream_url(
                        str(info.get("host") or ""),
                        base_url,
                        str(info.get("extra") or ""),
                    )
                    if url:
                        yield protocol, format_name, url


def _pick_stream(playurl: Dict[str, Any]) -> Optional[LiveStream]:
    """挑播放地址：播放器用 FLV，HLS 只作为没有 FLV 时的备选。"""
    flv: Optional[Tuple[str, str, str]] = None
    hls: Optional[Tuple[str, str, str]] = None
    other: Optional[Tuple[str, str, str]] = None
    for protocol, format_name, url in _iter_stream_urls(playurl):
        if protocol == "http_stream" and format_name == "flv":
            if flv is None:
                flv = (url, protocol, format_name)
        elif protocol == "http_hls":
            if hls is None or (format_name == "ts" and hls[2] != "ts"):
                hls = (url, protocol, format_name)
        elif other is None:
            other = (url, protocol, format_name)
    primary = flv or hls or other
    if primary is None:
        return None
    return LiveStream(
        url=primary[0],
        protocol=primary[1],
        format_name=primary[2],
        hls_url=hls[0] if hls else "",
    )


class BilibiliDanmakuAPI:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        cookies: Dict[str, str],
        user_agent: str,
        timeout: float = 15,
    ) -> None:
        self.session = session
        self.cookies = cookies
        self.headers = {
            "User-Agent": user_agent,
            "Referer": "https://live.bilibili.com/",
            "Origin": "https://live.bilibili.com",
        }
        self.timeout = aiohttp.ClientTimeout(total=timeout)

    async def current_user(self) -> Dict[str, Any]:
        """验证当前 Cookie 对应的账号，返回 B站 nav data。"""
        payload = await self._request_json("GET", NAV_URL)
        _require_success(payload, "账号验证")
        data = payload.get("data") or {}
        if not data.get("isLogin"):
            raise BilibiliAPIError("Cookie 无效或已过期，B站返回未登录")
        return data

    async def room_info(self, room_id: int) -> RoomInfo:
        payload = await self._request_json(
            "GET", ROOM_INFO_URL, params={"room_id": str(room_id)}
        )
        data = _require_success(payload, "直播间信息").get("data") or {}
        info = data.get("room_info") or {}
        anchor_uid = _int(info.get("uid"))
        if not anchor_uid:
            raise BilibiliAPIError("直播间信息缺少主播 UID")
        return RoomInfo(
            room_id=_int(info.get("room_id"), room_id),
            anchor_uid=anchor_uid,
            title=str(info.get("title") or "未知直播间"),
        )

    async def get_emoticons(self, room_id: int) -> tuple[Emoticon, ...]:
        items = await self._live_emoticons(room_id)
        items.extend(await self._costume_emoticons())
        return tuple(items)

    async def _live_emoticons(self, room_id: int) -> List[Emoticon]:
        """直播间自己的表情：通用表情（pkg_type 1）和房间专属表情（pkg_type 2）。"""
        payload = await self._request_json(
            "GET",
            EMOTICON_URL,
            params={"platform": "pc", "room_id": str(room_id)},
        )
        data = _require_success(payload, "读取表情").get("data") or {}
        result: List[Emoticon] = []
        for package in data.get("data") or []:
            package_name = str(package.get("pkg_name") or "表情")
            package_type = _int(package.get("pkg_type"), 1)
            for item in package.get("emoticons") or []:
                if _int(item.get("perm"), 1) != 1:
                    continue
                unique = str(item.get("emoticon_unique") or "")
                if not unique:
                    continue
                result.append(
                    Emoticon(
                        emoji=str(item.get("emoji") or item.get("descript") or unique),
                        package_name=package_name,
                        package_type=package_type,
                        unique=unique,
                        url=str(item.get("url") or ""),
                        width=_int(item.get("width")),
                        height=_int(item.get("height")),
                        in_player_area=_int(item.get("in_player_area"), 1),
                        is_dynamic=_int(item.get("is_dynamic")),
                        bulge_display=_int(item.get("bulge_display")),
                        perm=_int(item.get("perm"), 1),
                        identity=_int(item.get("identity")),
                        unlock_need_gift=_int(item.get("unlock_need_gift")),
                        unlock_need_level=_int(item.get("unlock_need_level")),
                    )
                )
        return result

    async def _costume_emoticons(self) -> List[Emoticon]:
        """账号已加入面板的装扮套装：每套装一包，表情 unique 形如 upower_[套装_表情]。"""
        try:
            payload = await self._request_json(
                "GET", EMOTE_PANEL_URL, params={"business": "reply"}
            )
        except (BilibiliAPIError, aiohttp.ClientError) as exc:
            LOGGER.warning("读取装扮表情失败：%s", exc)
            return []
        if payload.get("code") != 0:
            LOGGER.warning("读取装扮表情失败：%s", payload.get("message"))
            return []
        data = payload.get("data") or {}
        result: List[Emoticon] = []
        for package in data.get("packages") or []:
            if not isinstance(package, dict) or _int(package.get("type")) != 3:
                continue
            package_name = str(package.get("text") or "").strip()
            if not package_name:
                continue
            if (package.get("flags") or {}).get("added") is False:
                continue
            for item in package.get("emote") or []:
                code = str(item.get("text") or "").strip()
                if not code:
                    continue
                meta = item.get("meta") or {}
                result.append(
                    Emoticon(
                        emoji=code,
                        package_name=package_name,
                        package_type=3,
                        unique=UPOWER_PREFIX + code,
                        url=_https(str(item.get("url") or "")),
                        width=0,
                        height=0,
                        in_player_area=1,
                        is_dynamic=0,
                        bulge_display=0,
                        perm=1,
                        identity=0,
                        unlock_need_gift=0,
                        unlock_need_level=0,
                        display_name=str(meta.get("alias") or code),
                    )
                )
        return result

    async def get_gifts(self, room_id: int) -> tuple[Gift, ...]:
        payload = await self._request_json(
            "GET",
            GIFT_LIST_URL,
            params={"room_id": str(room_id), "platform": "pc", "source": "live"},
        )
        data = _require_success(payload, "读取礼物").get("data") or {}
        gift_data = data.get("gift_data") or {}
        room_gifts = (gift_data.get("room_gift_list") or {}).get("gold_list") or []
        available_ids = {
            _int(item.get("gift_id") or item.get("id")) for item in room_gifts
        }
        gift_config = data.get("gift_config") or {}
        base_list = ((gift_config.get("base_config") or {}).get("list")) or []
        # room_config 是房间自带的礼物配置：玩法礼物（猫猫那类）、大航海礼物等，
        # 这些不在 gold_list 里，只按 gold_list 过滤会把它们整类漏掉。
        room_config = gift_config.get("room_config") or []

        result: List[Gift] = []
        seen: set[int] = set()

        def append(item: Dict[str, Any], *, require_available: bool) -> None:
            gift_id = _int(item.get("id"))
            if not gift_id or gift_id in seen:
                return
            if require_available and gift_id not in available_ids:
                return
            if str(item.get("coin_type") or "gold") != "gold":
                return
            price = _int(item.get("price"))
            max_send_limit = _int(item.get("max_send_limit"), 1)
            # price/上限为 0 的是入口型礼物（如「发红包」），不是可赠送礼物。
            if price <= 0 or max_send_limit <= 0:
                return
            count_set = tuple(
                _int(count.get("num"))
                for count in item.get("count_map") or []
                if _int(count.get("num")) > 0
            ) or (1,)
            seen.add(gift_id)
            result.append(
                Gift(
                    gift_id=gift_id,
                    name=str(item.get("name") or "未知礼物"),
                    price=price,
                    coin_type="gold",
                    max_send_limit=max_send_limit,
                    count_set=count_set,
                    bind_ruid=_int(item.get("bind_ruid")),
                    gift_type=_int(item.get("gift_type")),
                    corner_mark=str(item.get("corner_mark") or ""),
                )
            )

        for item in base_list:
            append(item, require_available=True)
        for item in room_config:
            append(item, require_available=False)
        # 面板按价格升序展示；同价按名称固定顺序，避免每次打开顺序漂移。
        result.sort(key=lambda gift: (gift.price, gift.name))
        return tuple(result)

    async def get_wallet(self) -> Wallet:
        payload = await self._request_json(
            "GET",
            WALLET_URL,
            params={
                "need_bp": "1",
                "need_metal": "1",
                "platform": "pc",
                "bp_with_decimal": "0",
                "ios_bp_afford_party": "0",
            },
        )
        data = _require_success(payload, "读取余额").get("data") or {}
        return Wallet(gold=_int(data.get("gold")))

    async def live_stream(self, room_id: int) -> LiveStream:
        """取当前直播间可播放的音视频流地址；未开播时抛错。"""
        payload = await self._request_json(
            "GET",
            PLAY_INFO_URL,
            params={
                "room_id": str(room_id),
                "protocol": "0,1",
                "format": "0,1,2",
                "codec": "0,1",
                # 只要声音，请求最低画质（流畅）以尽量少下载视频数据；服务端会取可用的最低档。
                "qn": "80",
                "platform": "web",
                "ptype": "8",
                "dolby": "5",
                "panorama": "1",
            },
        )
        data = _require_success(payload, "读取直播流地址").get("data") or {}
        live_status = _int(data.get("live_status"))
        if live_status == 0:
            raise BilibiliAPIError("主播还没有开播")
        if live_status == 2:
            raise BilibiliAPIError("直播间正在轮播，暂时没有直播音频")
        playurl = ((data.get("playurl_info") or {}).get("playurl")) or {}
        stream = _pick_stream(playurl)
        if stream is None:
            raise BilibiliAPIError("直播间没有可播放的音频流")
        return stream

    async def send_emoticon(
        self, room_id: int, emoticon: Emoticon, fans_brand: int = 1
    ) -> Dict[str, Any]:
        options = {
            "width": emoticon.width,
            "height": emoticon.height,
            "inPlayerArea": emoticon.in_player_area,
            "url": emoticon.url,
            "emoji": emoticon.emoji,
            "isDynamic": emoticon.is_dynamic,
            "bulgeDisplay": emoticon.bulge_display,
            "emoticonUnique": emoticon.unique,
        }
        data = {
            "bubble": "0",
            "msg": emoticon.unique,
            "color": "16777215",
            "mode": "1",
            "fontsize": "25",
            "rnd": str(int(time.time())),
            "roomid": str(room_id),
            "dm_type": "1",
            "emoticon_options": json.dumps(options, ensure_ascii=False, separators=(",", ":")),
            "csrf": self.cookies.get("bili_jct", ""),
            "csrf_token": self.cookies.get("bili_jct", ""),
        }
        if not data["csrf"]:
            raise BilibiliAPIError("缺少 bili_jct，不能发送表情")
        payload = await self._request_json("POST", SEND_URL, data=data)
        return _require_success(payload, "发送表情")

    async def send_gift(
        self,
        room_id: int,
        sender_uid: int,
        anchor_uid: int,
        gift: Gift,
        count: int,
    ) -> Dict[str, Any]:
        if count < 1 or count > gift.max_send_limit:
            raise ValueError(f"礼物数量必须在 1 到 {gift.max_send_limit} 之间")
        csrf = self.cookies.get("bili_jct", "")
        if not csrf:
            raise BilibiliAPIError("缺少 bili_jct，不能发送礼物")
        params = {
            "uid": str(sender_uid),
            "gift_id": str(gift.gift_id),
            "ruid": str(anchor_uid),
            "gift_num": str(count),
            "coin_type": gift.coin_type,
            "bag_id": "0",
            "platform": "pc",
            "biz_code": "Live",
            "biz_id": str(room_id),
            "price": str(gift.price),
            "receive_users": json.dumps([{"uid": anchor_uid}], separators=(",", ":")),
            "csrf": csrf,
            "csrf_token": csrf,
        }
        payload = await self._request_json("POST", GIFT_SEND_URL, params=params)
        return _require_success(payload, "发送礼物")

    async def send_danmaku(self, room_id: int, message: str) -> Dict[str, Any]:
        message = message.strip()
        if not message:
            raise ValueError("弹幕内容不能为空")
        csrf = self.cookies.get("bili_jct", "")
        if not csrf:
            raise BilibiliAPIError("缺少 bili_jct，不能发送弹幕")

        # 这是网页端发送普通文字弹幕所需的最小参数集。
        data = {
            "bubble": "0",
            "msg": message,
            "color": "16777215",
            "mode": "1",
            "fontsize": "25",
            "rnd": str(int(time.time())),
            "roomid": str(room_id),
            "csrf": csrf,
            "csrf_token": csrf,
        }
        payload = await self._request_json("POST", SEND_URL, data=data)
        return _require_success(payload, "发送弹幕")

    async def _request_json(self, method: str, url: str, **kwargs: Any) -> Dict[str, Any]:
        kwargs.setdefault("headers", self.headers)
        kwargs.setdefault("cookies", self.cookies)
        kwargs.setdefault("timeout", self.timeout)
        try:
            async with self.session.request(method, url, **kwargs) as response:
                if response.status != 200:
                    raise BilibiliAPIError(f"HTTP {response.status} from {url}")
                payload = await response.json(content_type=None)
        except aiohttp.ClientError as exc:
            raise BilibiliAPIError(f"请求 B站失败：{exc}") from exc
        if not isinstance(payload, dict):
            raise BilibiliAPIError("B站返回了无法解析的响应")
        return payload
