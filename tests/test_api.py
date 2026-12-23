import json

import pytest

from bilibili_welcome.api import (
    BilibiliAPIError,
    BilibiliDanmakuAPI,
    Emoticon,
    Gift,
)


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, **kwargs):
        return self.payload


class FakeSession:
    def __init__(self, payload, routes=None):
        self.payload = payload
        self.routes = routes or {}
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        for marker, payload in self.routes.items():
            if marker in url:
                return FakeResponse(payload)
        return FakeResponse(self.payload)


@pytest.mark.asyncio
async def test_send_includes_csrf_and_room():
    session = FakeSession({"code": 0, "message": "0"})
    api = BilibiliDanmakuAPI(
        session, {"SESSDATA": "session", "bili_jct": "csrf"}, "agent"
    )
    await api.send_danmaku(123, "你好")
    method, url, kwargs = session.calls[0]
    assert method == "POST"
    assert url.endswith("/msg/send")
    assert kwargs["data"]["roomid"] == "123"
    assert kwargs["data"]["msg"] == "你好"
    assert kwargs["data"]["csrf"] == "csrf"
    assert kwargs["data"]["csrf_token"] == "csrf"


@pytest.mark.asyncio
async def test_reads_emoticons_from_room_response():
    session = FakeSession(
        {
            "code": 0,
            "data": {
                "fans_brand": 1,
                "data": [
                    {
                        "pkg_name": "房间表情",
                        "pkg_type": 2,
                        "emoticons": [
                            {
                                "emoji": "[猫]",
                                "emoticon_unique": "room_123_1",
                                "url": "https://example.test/cat.png",
                                "perm": 1,
                                "in_player_area": 1,
                            },
                            {"emoji": "锁定", "emoticon_unique": "locked", "perm": 0},
                        ],
                    }
                ],
            },
        }
    )
    api = BilibiliDanmakuAPI(session, {"bili_jct": "csrf"}, "agent")

    result = await api.get_emoticons(123)

    assert result == (
        Emoticon(
            emoji="[猫]",
            package_name="房间表情",
            package_type=2,
            unique="room_123_1",
            url="https://example.test/cat.png",
            width=0,
            height=0,
            in_player_area=1,
            is_dynamic=0,
            bulge_display=0,
            perm=1,
            identity=0,
            unlock_need_gift=0,
            unlock_need_level=0,
        ),
    )
    assert session.calls[0][2]["params"] == {"platform": "pc", "room_id": "123"}


@pytest.mark.asyncio
async def test_reads_costume_emoticons_from_panel_and_skips_unadded():
    live = {"code": 0, "data": {"data": []}}
    panel = {
        "code": 0,
        "data": {
            "packages": [
                {
                    "id": 380,
                    "text": "嘉然个性装扮2.0",
                    "type": 3,
                    "flags": {"added": True},
                    "emote": [
                        {
                            "id": 6281,
                            "package_id": 380,
                            "text": "[嘉然2.0_我们是]",
                            "url": "http://i0.hdslb.com/bfs/emote/x.png",
                            "meta": {"alias": "我们是"},
                        }
                    ],
                },
                {
                    "id": 999,
                    "text": "没加入面板的套装",
                    "type": 3,
                    "flags": {"added": False},
                    "emote": [{"text": "[X_不该出现]", "url": "http://x/y.png"}],
                },
                {"id": 7, "text": "非装扮包", "type": 1, "emote": [{"text": "[不该出现]"}]},
            ]
        },
    }
    session = FakeSession(live, routes={"panel/web": panel})
    api = BilibiliDanmakuAPI(session, {"bili_jct": "csrf"}, "agent")

    result = await api.get_emoticons(123)

    assert len(result) == 1
    item = result[0]
    assert item.package_name == "嘉然个性装扮2.0"
    assert item.package_type == 3
    assert item.emoji == "[嘉然2.0_我们是]"
    assert item.unique == "upower_[嘉然2.0_我们是]"
    assert item.display_name == "我们是"
    assert item.url == "https://i0.hdslb.com/bfs/emote/x.png"
    assert session.calls[1][2]["params"] == {"business": "reply"}


@pytest.mark.asyncio
async def test_costume_panel_error_keeps_live_emoticons():
    live = {
        "code": 0,
        "data": {
            "data": [
                {
                    "pkg_name": "房间表情",
                    "pkg_type": 2,
                    "emoticons": [
                        {"emoji": "[猫]", "emoticon_unique": "room_123_1", "perm": 1}
                    ],
                }
            ]
        },
    }
    session = FakeSession(live, routes={"panel/web": {"code": -400, "message": "请求错误"}})
    api = BilibiliDanmakuAPI(session, {"bili_jct": "csrf"}, "agent")

    result = await api.get_emoticons(123)

    assert [item.unique for item in result] == ["room_123_1"]


@pytest.mark.asyncio
async def test_send_emoticon_uses_dynamic_options():
    session = FakeSession({"code": 0, "message": "0"})
    api = BilibiliDanmakuAPI(session, {"bili_jct": "csrf"}, "agent")
    emoticon = Emoticon(
        emoji="[猫]",
        package_name="房间表情",
        package_type=2,
        unique="room_123_1",
        url="https://example.test/cat.png",
        width=162,
        height=162,
        in_player_area=1,
        is_dynamic=0,
        bulge_display=1,
        perm=1,
        identity=0,
        unlock_need_gift=0,
        unlock_need_level=0,
    )

    await api.send_emoticon(123, emoticon)

    method, url, kwargs = session.calls[0]
    assert method == "POST"
    assert url.endswith("/msg/send")
    assert kwargs["data"]["msg"] == "room_123_1"
    assert kwargs["data"]["dm_type"] == "1"
    assert json.loads(kwargs["data"]["emoticon_options"])["emoticonUnique"] == "room_123_1"


@pytest.mark.asyncio
async def test_send_gift_uses_current_gift_parameters():
    session = FakeSession({"code": 0, "message": "0"})
    api = BilibiliDanmakuAPI(session, {"bili_jct": "csrf"}, "agent")
    gift = Gift(
        gift_id=31036,
        name="小花花",
        price=100,
        coin_type="gold",
        max_send_limit=5000,
        count_set=(1, 10),
        bind_ruid=0,
        gift_type=0,
    )

    await api.send_gift(123, 456, 789, gift, 2)

    method, url, kwargs = session.calls[0]
    assert method == "POST"
    assert url.endswith("/gift/sendGoldMultiUser")
    assert kwargs["params"]["uid"] == "456"
    assert kwargs["params"]["gift_id"] == "31036"
    assert kwargs["params"]["ruid"] == "789"
    assert kwargs["params"]["gift_num"] == "2"
    assert kwargs["params"]["price"] == "100"
    assert kwargs["params"]["csrf"] == "csrf"


@pytest.mark.asyncio
async def test_send_surfaces_bilibili_error():
    session = FakeSession({"code": -101, "message": "账号未登录"})
    api = BilibiliDanmakuAPI(session, {"bili_jct": "csrf"}, "agent")
    with pytest.raises(BilibiliAPIError, match="账号未登录"):
        await api.send_danmaku(123, "你好")


@pytest.mark.asyncio
async def test_authentication_error_keeps_code():
    session = FakeSession({"code": -101, "message": "账号未登录"})
    api = BilibiliDanmakuAPI(session, {}, "agent")
    with pytest.raises(BilibiliAPIError) as error:
        await api.current_user()
    assert error.value.code == -101
    assert error.value.authentication_related is True


@pytest.mark.asyncio
async def test_gifts_are_sorted_by_price_then_name():
    def gift(gift_id, name, price):
        return {
            "id": gift_id,
            "name": name,
            "price": price,
            "coin_type": "gold",
            "max_send_limit": 1,
            "count_map": [{"num": 1}],
        }

    payload = {
        "code": 0,
        "data": {
            "gift_data": {
                "room_gift_list": {
                    "gold_list": [
                        {"gift_id": 1},
                        {"gift_id": 2},
                        {"gift_id": 3},
                        {"gift_id": 4},
                    ]
                }
            },
            "gift_config": {
                "base_config": {
                    "list": [
                        gift(1, "干杯", 500),
                        gift(2, "辣条", 100),
                        gift(3, "小花花", 100),
                        gift(4, "小心心", 1000),
                    ]
                }
            },
        },
    }
    session = FakeSession(payload)
    api = BilibiliDanmakuAPI(session, {"bili_jct": "csrf"}, "agent")

    result = await api.get_gifts(123)

    assert [(item.name, item.price) for item in result] == [
        ("小花花", 100),
        ("辣条", 100),
        ("干杯", 500),
        ("小心心", 1000),
    ]


@pytest.mark.asyncio
async def test_gifts_include_room_config_and_skip_entry_ones():
    def gift(gift_id, name, price, limit=1, corner=""):
        return {
            "id": gift_id,
            "name": name,
            "price": price,
            "coin_type": "gold",
            "max_send_limit": limit,
            "count_map": [{"num": 1}],
            "corner_mark": corner,
        }

    payload = {
        "code": 0,
        "data": {
            "gift_data": {"room_gift_list": {"gold_list": [{"gift_id": 1}]}},
            "gift_config": {
                "base_config": {"list": [gift(1, "人气票", 100)]},
                "room_config": [
                    gift(2, "毛线球", 500, 5000, "玩法"),
                    gift(3, "逗猫棒", 98000, 2040, "玩法"),
                    gift(1, "人气票", 100),
                    gift(4, "发红包", 0, 0),
                    gift(5, "舰长一号", 198000, 1010, "舰长"),
                ],
            },
        },
    }
    session = FakeSession(payload)
    api = BilibiliDanmakuAPI(session, {"bili_jct": "csrf"}, "agent")

    result = await api.get_gifts(123)
    names = [item.name for item in result]

    assert names.count("人气票") == 1
    assert {"毛线球", "逗猫棒", "舰长一号"} <= set(names)
    assert "发红包" not in names
    playable = next(item for item in result if item.name == "毛线球")
    assert playable.corner_mark == "玩法"
    assert playable.price == 500
    assert [item.price for item in result] == sorted(item.price for item in result)


@pytest.mark.asyncio
async def test_live_stream_prefers_flv_and_joins_url():
    payload = {
        "code": 0,
        "data": {
            "live_status": 1,
            "playurl_info": {
                "playurl": {
                    "stream": [
                        {
                            "protocol_name": "http_hls",
                            "format": [
                                {
                                    "format_name": "ts",
                                    "codec": [
                                        {
                                            "base_url": "/live.m3u8?",
                                            "url_info": [
                                                {"host": "https://hls.test", "extra": "token=hls"}
                                            ],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "protocol_name": "http_stream",
                            "format": [
                                {
                                    "format_name": "flv",
                                    "codec": [
                                        {
                                            "base_url": "/live.flv?",
                                            "url_info": [
                                                {
                                                    "host": "https://flv.test",
                                                    "extra": "expires=1&qn=10000",
                                                }
                                            ],
                                        }
                                    ],
                                }
                            ],
                        },
                    ]
                }
            },
        },
    }
    session = FakeSession(payload)
    api = BilibiliDanmakuAPI(session, {}, "agent")

    stream = await api.live_stream(123)

    assert stream.url == "https://flv.test/live.flv?expires=1&qn=10000"
    assert stream.protocol == "http_stream"
    assert stream.format_name == "flv"
    assert stream.hls_url == "https://hls.test/live.m3u8?token=hls"
    method, url, kwargs = session.calls[0]
    assert method == "GET"
    assert url.endswith("/xlive/web-room/v2/index/getRoomPlayInfo")
    assert kwargs["params"]["room_id"] == "123"
    assert kwargs["params"]["qn"] == "80"


@pytest.mark.asyncio
async def test_live_stream_rejects_room_that_is_not_live():
    session = FakeSession({"code": 0, "data": {"live_status": 0}})
    api = BilibiliDanmakuAPI(session, {}, "agent")

    with pytest.raises(BilibiliAPIError, match="开播"):
        await api.live_stream(123)
