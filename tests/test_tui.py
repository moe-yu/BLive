from textual.app import App
from textual.widgets import Input

from bilibili_welcome.tui import DraftInput


class DraftInputApp(App):
    def compose(self):
        yield DraftInput(id="draft", select_on_focus=False, compact=True)


async def test_ctrl_a_selects_all_input_text_only():
    async with DraftInputApp().run_test() as pilot:
        field = pilot.app.query_one(DraftInput)
        field.focus()
        field.value = "hello world"
        field.cursor_position = 2

        await pilot.press("ctrl+a")

        assert field.selected_text == "hello world"
        assert pilot.app.screen.get_selected_text() is None


async def test_super_a_selects_all_input_text():
    async with DraftInputApp().run_test() as pilot:
        field = pilot.app.query_one(Input)
        field.focus()
        field.value = "hello world"

        await pilot.press("super+a")

        assert field.selected_text == "hello world"
        assert pilot.app.screen.get_selected_text() is None


async def test_ctrl_a_clears_previous_screen_selection():
    async with DraftInputApp().run_test() as pilot:
        field = pilot.app.query_one(DraftInput)
        field.focus()
        field.value = "hello world"
        pilot.app.screen.selections = {field: None}

        await pilot.press("ctrl+a")

        assert field.selected_text == "hello world"
        assert pilot.app.screen.selections == {}

    # 输入框的 Home 键仍可用（Base Input 原有绑定保留）
    async with DraftInputApp().run_test() as pilot:
        field = pilot.app.query_one(DraftInput)
        field.focus()
        field.value = "hello"
        field.cursor_position = 3

        await pilot.press("home")

        assert field.cursor_position == 0
