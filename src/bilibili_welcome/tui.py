from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.selection import Selection
from textual.strip import Strip
from textual.widgets import Button, Input, OptionList, RichLog, Static
from textual.widgets._option_list import Option

from .api import BilibiliAPIError, Emoticon, Gift, RoomInfo, Wallet
from .events import ViewEvent

if TYPE_CHECKING:
    from .runtime import LiveSession


EMOTICON_CATEGORY_NAMES = {1: "通用表情", 2: "房间表情"}
# 划选弹幕时反色显示：正常黑底白字，选中白底黑字。
SELECTION_STYLE = Style(color="black", bgcolor="white")


def emoticon_category(package_type: int) -> tuple[int, str]:
    """pkg_type：1 通用、2 房间专属、3 及以上是装扮表情（粉丝装扮套装）。"""
    if package_type in EMOTICON_CATEGORY_NAMES:
        return package_type, EMOTICON_CATEGORY_NAMES[package_type]
    if package_type >= 3:
        return 3, "装扮表情"
    return 99, "其他表情"


def gift_label(gift: Gift) -> str:
    mark = f" · {gift.corner_mark}" if gift.corner_mark else ""
    return f"{gift.name}  {gift.price / 100:.2f} 电池{mark}"


class PickerOptionList(OptionList):
    """弹窗里的列表：滚轮每次 1 行，翻页比整页少 2 行。"""

    PAGE_OVERLAP = 2
    WHEEL_ROWS = 1

    def _on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        if event.ctrl or event.shift:
            super()._on_mouse_scroll_down(event)
            return
        if self.allow_vertical_scroll:
            self.scroll_to(y=self.scroll_target_y + self.WHEEL_ROWS, animate=False)
            event.stop()

    def _on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        if event.ctrl or event.shift:
            super()._on_mouse_scroll_up(event)
            return
        if self.allow_vertical_scroll:
            self.scroll_to(y=self.scroll_target_y - self.WHEEL_ROWS, animate=False)
            event.stop()

    def action_page_down(self) -> None:
        self._page(1)

    def action_page_up(self) -> None:
        self._page(-1)

    def _page(self, direction: int) -> None:
        if not self.options:
            return
        if self.highlighted is None:
            self.highlighted = 0 if direction > 0 else self.option_count - 1
            return
        step = max(1, self.scrollable_content_region.height - self.PAGE_OVERLAP)
        self.highlighted = max(
            0, min(self.highlighted + direction * step, self.option_count - 1)
        )


class EmoticonPicker(ModalScreen[None]):
    CSS = """
    EmoticonPicker { align: center middle; }
    #emoticon-dialog {
        width: 88%;
        max-width: 92;
        height: 88%;
        max-height: 40;
        padding: 1 2;
        background: $surface;
    }
    #emoticon-header { height: 1; }
    #emoticon-header #dialog-title { width: 1fr; height: 1; color: $primary; text-style: bold; }
    #dialog-status { height: 1; color: $text-muted; }
    #emoticon-body { height: 1fr; }
    #emoticon-packages {
        width: 40%;
        max-width: 34;
        border: none;
        padding: 0 1 0 0;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    #emoticons { width: 1fr; border: none; padding: 0; }
    #dialog-close {
        height: 1;
        min-width: 0;
        border: none;
        background: transparent;
        color: $primary;
        padding: 0 1;
    }
    #dialog-close:hover, #dialog-close:focus {
        color: $accent;
        background: transparent;
    }
    """

    BINDINGS = [Binding("escape", "close", "返回", show=False)]

    def action_close(self) -> None:
        self.dismiss(None)

    def __init__(self, session: LiveSession) -> None:
        super().__init__()
        self._session = session
        self._groups: list[tuple[str, list[tuple[str, tuple[Emoticon, ...]]]]] = []
        self._collapsed: set[int] = set()
        self._current: tuple[Emoticon, ...] = ()

    def compose(self) -> ComposeResult:
        with Container(id="emoticon-dialog"):
            with Horizontal(id="emoticon-header"):
                yield Static("表情", id="dialog-title")
                yield Button("返回", id="dialog-close")
            yield Static("正在读取当前直播间表情…", id="dialog-status")
            with Horizontal(id="emoticon-body"):
                yield PickerOptionList(id="emoticon-packages", compact=True)
                yield PickerOptionList(id="emoticons", compact=True)

    def on_mount(self) -> None:
        self.run_worker(self._load)

    async def _load(self) -> None:
        try:
            items = await self._session.get_emoticons(self._session.settings.room_id)
        except (BilibiliAPIError, ValueError) as exc:
            self.query_one("#dialog-status", Static).update(str(exc))
            return
        grouped: dict[int, tuple[str, dict[str, list[Emoticon]]]] = {}
        for item in items:
            order, label = emoticon_category(item.package_type)
            buckets = grouped.setdefault(order, (label, {}))[1]
            buckets.setdefault(item.package_name, []).append(item)
        self._groups = [
            (label, [(name, tuple(values)) for name, values in buckets.items()])
            for _, (label, buckets) in sorted(grouped.items())
        ]
        if not self._groups:
            self.query_one("#dialog-status", Static).update("当前直播间没有可用表情")
            return
        self._render_rows()
        self._show_package(0, 0)
        rows = self.query_one("#emoticon-packages", OptionList)
        if rows.option_count:
            rows.highlighted = 0
        rows.focus()

    def _render_rows(self) -> None:
        """类别行永远显示；一个类别下有多个套装时才缩进列出套装。"""
        options: list[Option] = []
        for index, (label, packages) in enumerate(self._groups):
            total = sum(len(values) for _, values in packages)
            if len(packages) == 1:
                options.append(Option(f"{label}（{total}）", id=f"c{index}"))
                continue
            mark = "▸" if index in self._collapsed else "▾"
            options.append(Option(f"{mark} {label}（{total}）", id=f"g{index}"))
            if index in self._collapsed:
                continue
            for position, (name, values) in enumerate(packages):
                options.append(
                    Option(f"  {name}（{len(values)}）", id=f"p{index}_{position}")
                )
        rows = self.query_one("#emoticon-packages", OptionList)
        rows.clear_options()
        rows.add_options(options)

    def _show_package(self, group_index: int, position: int) -> None:
        emoticons = self.query_one("#emoticons", OptionList)
        emoticons.clear_options()
        self._current = ()
        if not 0 <= group_index < len(self._groups):
            return
        label, packages = self._groups[group_index]
        if not 0 <= position < len(packages):
            return
        name, values = packages[position]
        self._current = values
        emoticons.add_options(
            [Option(item.display_name or item.emoji, id=str(index)) for index, item in enumerate(values)]
        )
        if values:
            emoticons.highlighted = 0
        title = label if len(packages) == 1 else f"{label} · {name}"
        self.query_one("#dialog-status", Static).update(
            f"{title} · {len(values)} 个表情，回车发送"
        )

    def _toggle_group(self, option_id: str) -> None:
        index = int(option_id[1:])
        if index in self._collapsed:
            self._collapsed.discard(index)
        else:
            self._collapsed.add(index)
        self._render_rows()
        rows = self.query_one("#emoticon-packages", OptionList)
        for position in range(rows.option_count):
            if rows.get_option_at_index(position).id == option_id:
                rows.highlighted = position
                break

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "dialog-close":
            self.dismiss(None)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_id is None:
            return
        if event.option_list.id == "emoticon-packages":
            option_id = event.option_id
            if option_id.startswith("g"):
                self._toggle_group(option_id)
            elif option_id.startswith("c"):
                self._show_package(int(option_id[1:]), 0)
            else:
                group_text, _, package_text = option_id[1:].partition("_")
                self._show_package(int(group_text), int(package_text))
            return
        position = int(event.option_id)
        if 0 <= position < len(self._current):
            self.run_worker(self._send(self._current[position]), exclusive=True)

    async def _send(self, emoticon: Emoticon) -> None:
        status = self.query_one("#dialog-status", Static)
        status.update(f"正在发送 {emoticon.emoji}…")
        try:
            await self._session.send_emoticon(self._session.settings.room_id, emoticon)
        except (BilibiliAPIError, ValueError) as exc:
            status.update(str(exc))
            return
        self.dismiss(None)


class GiftPicker(ModalScreen[None]):
    """礼物面板分两层：先选礼物（列表层），再填数量并确认（确认层）。"""

    CSS = """
    GiftPicker { align: center middle; }
    #gift-dialog {
        width: 88%;
        max-width: 92;
        height: 92%;
        max-height: 40;
        padding: 1 2;
        background: $surface;
    }
    #gift-header { height: 1; }
    #gift-header #dialog-title { width: 1fr; height: 1; color: $primary; text-style: bold; }
    #gift-list-view { height: 1fr; }
    #gift-confirm-view { display: none; height: auto; }
    #gift-wallet { height: 1; color: $primary; }
    #gifts { height: 1fr; border: none; }
    #confirm-gift { height: 1; color: $text; text-style: bold; }
    #gift-count-row { height: 1; }
    #gift-count { width: 8; height: 1; border: none; padding: 0 1; background: transparent; }
    #gift-minus, #gift-plus {
        width: 3;
        height: 1;
        padding: 0;
        color: $primary;
        content-align: center middle;
    }
    #gift-minus:hover, #gift-plus:hover { color: $accent; }
    #gift-hint {
        height: 1;
        padding: 0 1;
        color: $text-muted;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    #gift-summary {
        height: 1;
        padding: 0 1;
        color: $text-muted;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    #gift-prepare, #dialog-close {
        height: 1;
        min-width: 0;
        border: none;
        background: transparent;
        color: $primary;
        padding: 0 1;
    }
    #gift-prepare { width: 1fr; content-align: right middle; }
    #gift-prepare:hover, #gift-prepare:focus,
    #dialog-close:hover, #dialog-close:focus {
        color: $accent;
        background: transparent;
    }
    """

    BINDINGS = [Binding("escape", "back", "返回", show=False)]

    def action_back(self) -> None:
        if self._index is None:
            self.dismiss(None)
        else:
            self._show_list()

    def __init__(self, session: LiveSession) -> None:
        super().__init__()
        self._session = session
        self._room: RoomInfo | None = None
        self._sender_uid = 0
        self._gifts: tuple[Gift, ...] = ()
        self._wallet: Wallet | None = None
        self._index: int | None = None

    def compose(self) -> ComposeResult:
        with Container(id="gift-dialog"):
            with Horizontal(id="gift-header"):
                yield Static("礼物", id="dialog-title")
                yield Button("返回", id="dialog-close")
            yield Static("正在读取礼物目录和余额…", id="dialog-status")
            with Vertical(id="gift-list-view"):
                yield Static("余额：—", id="gift-wallet")
                yield PickerOptionList(id="gifts", compact=True)
            with Vertical(id="gift-confirm-view"):
                yield Static("", id="confirm-gift", markup=False)
                with Horizontal(id="gift-count-row"):
                    yield Static("-", id="gift-minus")
                    yield Input("1", placeholder="数量", id="gift-count", compact=True)
                    yield Static("+", id="gift-plus")
                yield Static("", id="gift-hint", markup=False)
                yield Static("", id="gift-summary", markup=False)
                yield Button("确认发送", id="gift-prepare", disabled=True)

    def on_mount(self) -> None:
        self.run_worker(self._load)

    async def _load(self) -> None:
        status = self.query_one("#dialog-status", Static)
        wallet_line = self.query_one("#gift-wallet", Static)
        try:
            self._wallet = await self._session.get_wallet()
        except (BilibiliAPIError, ValueError) as exc:
            wallet_line.update(f"余额：读取失败（{exc}）")
        else:
            wallet_line.update(f"余额：{self._wallet.gold / 100:.2f} 电池")
        try:
            self._room = await self._session.room_info(self._session.settings.room_id)
            user = await self._session.current_user()
            self._sender_uid = int(user.get("mid") or 0)
            gifts = await self._session.get_gifts(self._room.room_id)
        except (BilibiliAPIError, ValueError) as exc:
            status.update(f"礼物列表读取失败：{exc}")
            return
        self._gifts = gifts
        status.update(f"{len(self._gifts)} 个可发送礼物")
        option_list = self.query_one("#gifts", OptionList)
        option_list.add_options(
            [
                Option(gift_label(gift), id=str(index))
                for index, gift in enumerate(self._gifts)
            ]
        )
        if self._gifts:
            option_list.highlighted = 0
        option_list.focus()

    def _show_list(self) -> None:
        self._index = None
        self.query_one("#gift-confirm-view").display = False
        self.query_one("#gift-list-view").display = True
        self.query_one("#dialog-title", Static).update("礼物")
        self.query_one("#dialog-status", Static).update(
            f"{len(self._gifts)} 个可发送礼物，回车选择"
        )
        self.query_one("#gifts", OptionList).focus()

    def _show_confirm(self, index: int) -> None:
        if not 0 <= index < len(self._gifts):
            return
        self._index = index
        self.query_one("#gift-list-view").display = False
        self.query_one("#gift-confirm-view").display = True
        self.query_one("#dialog-title", Static).update("确认礼物")
        self.query_one("#gift-count", Input).value = "1"
        self._update_summary()
        self.query_one("#gift-prepare", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "dialog-close":
            self.action_back()
        elif event.button.id == "gift-prepare":
            self.run_worker(self._send, exclusive=True)

    def on_click(self, event: events.Click) -> None:
        if event.widget.id == "gift-minus":
            self._step(-1)
        elif event.widget.id == "gift-plus":
            self._step(1)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_id is not None:
            self._show_confirm(event.option_index)

    def _selected_gift(self) -> Gift | None:
        if self._index is None or not 0 <= self._index < len(self._gifts):
            return None
        return self._gifts[self._index]

    def _count(self) -> int:
        raw = self.query_one("#gift-count", Input).value.strip() or "1"
        try:
            return int(raw)
        except ValueError:
            raise ValueError("礼物数量必须是整数") from None

    def _step(self, direction: int) -> None:
        gift = self._selected_gift()
        if gift is None:
            return
        field = self.query_one("#gift-count", Input)
        try:
            current = self._count()
        except ValueError:
            current = 1
        steps = sorted(
            {value for value in gift.count_set if 0 < value <= gift.max_send_limit}
        ) or [1]
        if direction > 0:
            target = next((value for value in steps if value > current), current + 1)
        else:
            target = next(
                (value for value in reversed(steps) if value < current), current - 1
            )
        field.value = str(max(1, min(target, gift.max_send_limit)))

    def _update_summary(self) -> None:
        status = self.query_one("#dialog-status", Static)
        gift_line = self.query_one("#confirm-gift", Static)
        summary = self.query_one("#gift-summary", Static)
        hint = self.query_one("#gift-hint", Static)
        confirm = self.query_one("#gift-prepare", Button)
        gift = self._selected_gift()
        if gift is None or self._room is None or self._wallet is None:
            confirm.disabled = True
            return
        gift_line.update(f"{gift.name}  {gift.price / 100:.2f} 电池")
        quick = " / ".join(str(value) for value in gift.count_set)
        hint.update(f"主播可选数量：{quick}，也可直接输入")
        try:
            count = self._count()
        except ValueError as exc:
            summary.update(str(exc))
            confirm.disabled = True
            return
        if count < 1 or count > gift.max_send_limit:
            summary.update(f"数量必须在 1 到 {gift.max_send_limit} 之间")
            confirm.disabled = True
            return
        total = gift.price * count
        summary.update(
            f"总价：{total / 100:.2f} 电池 · "
            f"购买后余额：{(self._wallet.gold - total) / 100:.2f} 电池"
        )
        if self._wallet.gold < total:
            status.update(f"余额不足，需要 {total / 100:.2f} 电池")
            confirm.disabled = True
            return
        status.update(f"直播间：{self._room.title}")
        confirm.disabled = False

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "gift-count":
            self._update_summary()

    async def _send(self) -> None:
        status = self.query_one("#dialog-status", Static)
        selected = self._selected_gift()
        if selected is None or self._room is None or self._wallet is None:
            status.update("请先选择礼物")
            return
        try:
            count = self._count()
            current_room = await self._session.room_info(self._session.settings.room_id)
            current_gifts = await self._session.get_gifts(current_room.room_id)
            current_wallet = await self._session.get_wallet()
            current_gift = next(
                (item for item in current_gifts if item.gift_id == selected.gift_id), None
            )
            if (
                current_room.anchor_uid != self._room.anchor_uid
                or current_gift is None
                or current_gift.price != selected.price
                or current_wallet.gold != self._wallet.gold
            ):
                self._room = current_room
                self._gifts = current_gifts
                self._wallet = current_wallet
                self.query_one("#gift-wallet", Static).update(
                    f"余额：{current_wallet.gold / 100:.2f} 电池"
                )
                self._update_summary()
                status.update("交易信息已变化，未发送")
                return
            if count < 1 or count > current_gift.max_send_limit:
                raise ValueError(f"礼物数量必须在 1 到 {current_gift.max_send_limit} 之间")
            total = current_gift.price * count
            if current_wallet.gold < total:
                raise ValueError(
                    f"余额不足，需要 {total / 100:.2f} 电池，当前 {current_wallet.gold / 100:.2f} 电池"
                )
            status.update("正在发送礼物…")
            await self._session.send_gift(
                current_room.room_id,
                self._sender_uid,
                current_room.anchor_uid,
                current_gift,
                count,
            )
        except (BilibiliAPIError, ValueError) as exc:
            status.update(str(exc))
            return
        self.dismiss(None)


class SelectableRichLog(RichLog):
    """RichLog 默认不支持划选；这里补上选区取文本与高亮。"""

    def get_selection(self, selection: Selection) -> tuple[str, str] | None:
        text = "\n".join(strip.text for strip in self.lines)
        selected = selection.extract(text)
        return "\n".join(line.rstrip() for line in selected.split("\n")), "\n"

    def render_line(self, y: int) -> Strip:
        scroll_x, scroll_y = self.scroll_offset
        line_index = scroll_y + y
        strip = self._render_line(
            line_index, scroll_x, self.scrollable_content_region.width
        )
        strip = strip.apply_style(self.rich_style)
        strip = strip.apply_offsets(scroll_x, line_index)
        selection = self.text_selection
        if selection is None:
            return strip
        span = selection.get_span(line_index)
        if span is None:
            return strip
        return self._highlight(strip, *span)

    def _highlight(self, strip: Strip, start: int, end: int) -> Strip:
        total = sum(len(segment.text) for segment in strip)
        if end == -1 or end > total:
            end = total
        if start >= end:
            return strip
        selection_style = SELECTION_STYLE
        segments: list[Segment] = []
        position = 0
        for segment in strip:
            text = segment.text
            segment_start = position
            segment_end = position + len(text)
            position = segment_end
            if segment_end <= start or segment_start >= end:
                segments.append(segment)
                continue
            left = max(start, segment_start) - segment_start
            right = min(end, segment_end) - segment_start
            if left > 0:
                segments.append(Segment(text[:left], segment.style, segment.control))
            style = (
                segment.style + selection_style if segment.style else selection_style
            )
            segments.append(Segment(text[left:right], style, segment.control))
            if right < len(text):
                segments.append(Segment(text[right:], segment.style, segment.control))
        return Strip(segments, strip.cell_length)


class DraftInput(Input):
    """弹幕输入框：Ctrl/Cmd+A 只全选输入框里的文字。

    Textual 默认把 ctrl+a 绑成「回到行首」，command+a 则没有绑定，
    在终端里按全选就会选中整个终端。这里改成全选输入框自身。
    """

    BINDINGS = [
        Binding("ctrl+a,super+a", "select_all", "全选输入框", show=False),
    ]

    def action_select_all(self) -> None:
        # 消息区可能残留鼠标划选；先清掉，Ctrl+C 才复制输入框的文字。
        self.screen.clear_selection()
        self.select_all()


class LiveConsole(App[Exception]):
    CSS = """
    Screen { layout: vertical; }
    #title { height: 1; padding: 0 1; color: $text; text-style: bold; }
    #room { height: 1; padding: 0 1; color: $text-muted; }
    #feed { height: 1fr; border: none; padding: 0 1; }
    #draft-row { height: 1; padding: 0 1; }
    #prompt { width: auto; color: $primary; text-style: bold; }
    #draft { width: 1fr; height: 1; padding: 0; border: none; background: transparent; }
    #draft:focus { border: none; background: transparent; }
    #draft.error { color: $error; }
    #count { width: auto; padding: 0 1; color: $text-muted; }
    #count.error { color: $error; }
    #entry-actions { width: auto; height: 1; }
    #entry-actions Button { height: 1; min-width: 0; border: none; background: transparent; color: $primary; padding: 0 1; }
    #entry-actions Button:hover, #entry-actions Button:focus { color: $accent; background: transparent; }
    """
    BINDINGS = [
        Binding("pageup", "older", "翻看旧消息"),
        Binding("pagedown", "newer", "翻看新消息"),
        Binding("ctrl+e", "open_emoticons", "表情", show=False),
        Binding("ctrl+g", "open_gifts", "礼物", show=False),
        Binding("ctrl+c", "copy_or_quit", "退出", priority=True),
    ]

    def __init__(self, session: LiveSession) -> None:
        super().__init__()
        self._session = session

    def compose(self) -> ComposeResult:
        yield Static("B 站直播  /  弹幕控制台", id="title")
        yield Static(self._room_label(), id="room", markup=False)
        yield SelectableRichLog(max_lines=1000, min_width=1, wrap=True, id="feed")
        with Horizontal(id="draft-row"):
            yield Static("> ", id="prompt")
            yield DraftInput(placeholder="输入弹幕，回车发送", id="draft", select_on_focus=False, compact=True)
            yield Static(f"0/{self._session.settings.max_message_length}", id="count")
            with Horizontal(id="entry-actions"):
                yield Button("表情", id="emoticon-entry")
                yield Button("礼物", id="gift-entry")


    def on_mount(self) -> None:
        self.query_one(Input).focus()
        self.run_worker(self._run_session)
        self.run_worker(self._consume_events)

    async def _run_session(self) -> None:
        try:
            await self._session.run()
        except Exception as exc:
            self._log(str(exc), error=True)
            self.exit(exc)
        else:
            self.exit()

    async def _consume_events(self) -> None:
        feed = self.query_one(RichLog)
        while True:
            event = await self._session.events.get()
            if event.kind == "online":
                self.query_one("#room", Static).update(self._room_label())
                continue
            if event.kind == "status":
                feed.write(Text(f"[系统] {event.text}", style="yellow"))
                continue
            feed.write(Text(event.text, style=event.style))

    def _room_label(self) -> str:
        return f"在线人数 {self._session.state.online_count or '—'}"

    def action_older(self) -> None:
        self.query_one(RichLog).scroll_page_up(animate=False)

    def action_newer(self) -> None:
        self.query_one(RichLog).scroll_page_down(animate=False)

    def action_open_emoticons(self) -> None:
        self.push_screen(EmoticonPicker(self._session))

    def action_open_gifts(self) -> None:
        self.push_screen(GiftPicker(self._session))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "emoticon-entry":
            self.action_open_emoticons()
        elif event.button.id == "gift-entry":
            self.action_open_gifts()

    def action_copy_or_quit(self) -> None:
        selected = self.screen.get_selected_text()
        if selected:
            self.copy_to_clipboard(selected)
            return
        field = self.focused
        if isinstance(field, Input) and field.selected_text:
            field.action_copy()
        else:
            self.exit()

    def copy_to_clipboard(self, text: str) -> None:
        super().copy_to_clipboard(text)
        if sys.platform == "darwin":
            # Terminal.app 不支持 OSC 52，直接写入系统剪贴板才能用 Cmd+V 粘贴。
            try:
                env = {**os.environ, "LC_ALL": "en_US.UTF-8"}
                subprocess.run(
                    ["pbcopy"],
                    input=text.encode("utf-8"),
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=2,
                )
            except (OSError, subprocess.SubprocessError):
                pass
        elif sys.platform == "win32":
            # Windows：直接写入剪贴板，不依赖外部命令。
            try:
                import ctypes
                ctypes.windll.user32.OpenClipboard(0)
                ctypes.windll.user32.EmptyClipboard()
                encoded = (text + "\x00").encode("utf-16-le")
                h = ctypes.windll.kernel32.GlobalAlloc(0x0042, len(encoded))
                ptr = ctypes.windll.kernel32.GlobalLock(h)
                ctypes.memmove(ptr, encoded, len(encoded))
                ctypes.windll.kernel32.GlobalUnlock(h)
                ctypes.windll.user32.SetClipboardData(13, h)  # CF_UNICODETEXT
                ctypes.windll.user32.CloseClipboard()
            except Exception:
                pass

    def on_input_changed(self, event: Input.Changed) -> None:
        length = len(event.value.strip())
        limit = self._session.settings.max_message_length
        count = self.query_one("#count", Static)
        count.update(f"{length}/{limit}")
        count.set_class(length > limit, "error")
        event.input.set_class(length > limit, "error")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if not event.value.strip():
            return
        self._send(event.input, event.value)

    @work
    async def _send(self, field: Input, draft: str) -> None:
        try:
            if await self._session.send_manual_message(draft):
                if field.value == draft:
                    field.clear()
            else:
                self._log("发送失败，详细原因见日志", error=True)
        except (BilibiliAPIError, ValueError) as exc:
            self._log(str(exc), error=True)

    def _log(self, message: str, *, error: bool = False) -> None:
        style = "red" if error else "yellow"
        self.query_one(RichLog).write(Text(f"[系统] {message}", style=style))


async def run_tui(session: LiveSession) -> None:
    app = LiveConsole(session)
    error = await app.run_async()
    await session.stop()
    if error is not None:
        raise error
