from types import SimpleNamespace

from bilibili_welcome.sender import AutoResponder


def _responder(min_battery=100, enabled=True):
    settings = SimpleNamespace(
        gift_thank_enabled=enabled,
        gift_thank_min_battery=min_battery,
        gift_messages=("谢谢 {username} 的 {gift_name} × {num}",),
        max_message_length=40,
    )
    responder = AutoResponder(sender=None, settings=settings)
    queued = []
    responder._queue = lambda text, action: queued.append((text, action))
    return responder, queued


def test_gift_thanks_skips_gifts_below_battery_threshold():
    responder, queued = _responder(min_battery=100)

    responder.gift_thanks("观众", "小心心", 1, total_coins=9900)  # 99 电池

    assert queued == []


def test_gift_thanks_thanks_at_or_above_threshold():
    responder, queued = _responder(min_battery=100)

    responder.gift_thanks("观众", "应援棒", 1, total_coins=10000)  # 100 电池

    assert queued == [("谢谢观众的应援棒×1", "谢礼物")]


def test_gift_thanks_threshold_zero_thanks_everything():
    responder, queued = _responder(min_battery=0)

    responder.gift_thanks("观众", "辣条", 1, total_coins=0)

    assert len(queued) == 1


def test_gift_thanks_disabled_skips():
    responder, queued = _responder(enabled=False)

    responder.gift_thanks("观众", "应援棒", 1, total_coins=100000)

    assert queued == []
