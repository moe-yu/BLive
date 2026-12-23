from __future__ import annotations

import random
import re
from pathlib import Path
from string import Formatter
from typing import Any, List, Tuple


class MessageCollectionError(ValueError):
    """欢迎语文档缺失或内容不合法。"""


def load_messages(path: Path, allowed_fields: Tuple[str, ...] = ("username",)) -> Tuple[str, ...]:
    """读取 Markdown 文案集合：每个无序列表项是一条候选文案。"""
    if not path.is_file():
        raise MessageCollectionError(f"欢迎语文档不存在：{path}")

    messages: List[str] = []
    in_fence = False
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not line or line.startswith("#"):
            continue
        if line.startswith("-") or line.startswith("*"):
            line = line[1:].strip()
        else:
            # 文档说明文字不是欢迎语；只有列表项会被纳入集合。
            continue
        if line:
            _validate_message(line, path, allowed_fields)
            messages.append(line)

    if not messages:
        raise MessageCollectionError(f"欢迎语文档没有找到任何列表项：{path}")
    return tuple(messages)


def choose_message(
    messages: Tuple[str, ...], max_length: int, **values: Any
) -> str:
    """随机选择一条文案，并确保发送长度不超过配置上限。

    文案模板中的排版空格会被移除，但用户名、礼物名等动态值原样保留。
    优先从完整可发送的候选中随机选择；只有所有候选都过长时，才截短最短的一条。
    """
    if not messages:
        raise MessageCollectionError("文案集合不能为空")
    if max_length < 1:
        raise ValueError("max_length 必须大于 0")

    rendered = tuple(render_message(message, **values) for message in messages)
    fitting = tuple(message for message in rendered if len(message) <= max_length)
    if fitting:
        return random.choice(fitting)

    shortest = min(rendered, key=len)
    return shorten_message(shortest, max_length)


def render_message(template: str, **values: Any) -> str:
    """渲染文案，并去掉模板自身的空格，不改动占位符值中的空格。"""
    compact_template = re.sub(r"[ \t\r\n\f\v]+", "", template)
    return compact_template.format(**values)


def shorten_message(message: str, max_length: int) -> str:
    """把文案截短到上限，尽量用省略号提示内容被截断。"""
    if len(message) <= max_length:
        return message
    if max_length == 1:
        return "…"
    return message[: max_length - 1].rstrip() + "…"


def _validate_message(
    message: str, path: Path, allowed_fields: Tuple[str, ...] = ("username",)
) -> None:
    try:
        fields = {
            field_name.split(".", 1)[0].split("[", 1)[0]
            for _, field_name, _, _ in Formatter().parse(message)
            if field_name is not None
        }
        if fields - set(allowed_fields):
            raise ValueError("unknown field")
        sample_values = {field: "示例用户" for field in allowed_fields}
        sample_values.update({"gift_name": "小礼物", "num": 1})
        message.format(**sample_values)
    except (KeyError, ValueError, IndexError, AttributeError) as exc:
        raise MessageCollectionError(
            f"文案文档中存在非法占位符（允许 {', '.join(allowed_fields)}）：{path} -> {message}"
        ) from exc
