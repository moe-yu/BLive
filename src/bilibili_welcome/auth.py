from __future__ import annotations

import asyncio
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, Optional, Tuple


class BrowserCookieError(RuntimeError):
    """无法从浏览器读取 B 站 Cookie。"""


_BROWSER_LOADERS = {
    "chrome": "chrome",
    "chromium": "chromium",
    "edge": "edge",
    "firefox": "firefox",
    "safari": "safari",
}
_REQUIRED_COOKIE_NAMES = ("SESSDATA", "bili_jct")
_PERSISTED_COOKIE_NAMES = ("SESSDATA", "bili_jct", "DedeUserID")


def load_bilibili_cookies(browser: str = "chrome") -> Dict[str, str]:
    """从本机浏览器读取 bilibili.com 的 Cookie。

    browser-cookie3 只负责读取浏览器已有的登录状态；不会替用户登录，也不会
    保存新的浏览器密码。读取失败时抛出带有操作提示的 BrowserCookieError。
    """
    browser = browser.strip().lower()
    loader_name = _BROWSER_LOADERS.get(browser)
    if not loader_name:
        supported = ", ".join(sorted(_BROWSER_LOADERS))
        raise BrowserCookieError(f"不支持的浏览器 {browser!r}，可选：{supported}")

    try:
        import browser_cookie3

        loader = getattr(browser_cookie3, loader_name)
        cookie_jar = loader(domain_name="bilibili.com")
    except ImportError as exc:
        raise BrowserCookieError(
            "缺少 browser-cookie3 依赖，请重新执行 uv sync 或 uv pip install -e ."
        ) from exc
    except Exception as exc:
        raise BrowserCookieError(
            f"读取 {browser} 浏览器 Cookie 失败。请确认浏览器已登录 B 站；"
            "macOS 可能会要求允许访问钥匙串，必要时先退出浏览器再重试。"
        ) from exc

    cookies: Dict[str, str] = {}
    for cookie in cookie_jar:
        if cookie.name in _PERSISTED_COOKIE_NAMES and cookie.value:
            cookies[cookie.name] = cookie.value

    missing = [name for name in _REQUIRED_COOKIE_NAMES if not cookies.get(name)]
    if missing:
        raise BrowserCookieError(
            f"从 {browser} 没有读到 B 站 Cookie：{', '.join(missing)}。"
            "请在该浏览器中登录 bilibili.com 后再启动机器人。"
        )
    return cookies


def _auto_browser_order() -> Tuple[str, ...]:
    """当前系统上最可能存有 B 站登录状态的浏览器顺序。"""
    if sys.platform == "darwin":
        return ("chrome", "edge", "firefox", "safari", "chromium")
    if sys.platform.startswith("win"):
        return ("edge", "chrome", "firefox", "chromium")
    return ("chrome", "chromium", "firefox", "edge")


def load_bilibili_cookies_any(preferred: str = "chrome") -> Tuple[Dict[str, str], str]:
    """依次尝试本机浏览器，返回 (cookies, 成功读到 Cookie 的浏览器名)。

    用户只填直播间号时，靠它自动找到浏览器里的 B 站登录状态，不需要手动复制 Cookie。
    """
    preferred = (preferred or "chrome").strip().lower()
    browsers = [preferred] + [name for name in _auto_browser_order() if name != preferred]
    for browser in browsers:
        try:
            return load_bilibili_cookies(browser), browser
        except BrowserCookieError:
            continue
    raise BrowserCookieError(
        "没能从本机浏览器自动读取 B 站 Cookie。请先用浏览器打开并登录 bilibili.com；"
        "如果登录的不是默认浏览器，把 BILI_BROWSER 改成你用的浏览器"
        "（chrome、edge、firefox、safari）"
    )


def persist_cookies(env_file: Path, cookies: Dict[str, str]) -> None:
    """把新 Cookie 写回 .env，同时尽量保留原文件的注释和排版。"""
    env_file = env_file.expanduser()
    env_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        content = env_file.read_text(encoding="utf-8") if env_file.exists() else ""
    except OSError as exc:
        raise BrowserCookieError(f"读取配置文件失败：{env_file}") from exc

    lines = content.splitlines(keepends=True)
    replacements = {
        name: value for name, value in cookies.items() if name in _PERSISTED_COOKIE_NAMES
    }
    env_names = {
        "SESSDATA": "BILI_SESSDATA",
        "bili_jct": "BILI_BILI_JCT",
        "DedeUserID": "BILI_DEDEUSERID",
    }
    seen = set()
    pattern = re.compile(r"^(\s*)(BILI_SESSDATA|BILI_BILI_JCT|BILI_DEDEUSERID)(\s*=).*$")
    updated_lines = []
    for line in lines:
        match = pattern.match(line.rstrip("\r\n"))
        if match:
            env_name = match.group(2)
            cookie_name = next(name for name, mapped in env_names.items() if mapped == env_name)
            if cookie_name in replacements:
                newline = "\r\n" if line.endswith("\r\n") else "\n"
                updated_lines.append(f"{env_name}={replacements[cookie_name]}{newline}")
                seen.add(cookie_name)
                continue
        updated_lines.append(line)

    if updated_lines and not updated_lines[-1].endswith(("\n", "\r")):
        updated_lines[-1] += "\n"
    for cookie_name, value in replacements.items():
        if cookie_name not in seen:
            updated_lines.append(f"{env_names[cookie_name]}={value}\n")

    _atomic_write_private(env_file, "".join(updated_lines))


def _atomic_write_private(path: Path, content: str) -> None:
    fd: Optional[int] = None
    temporary: Optional[str] = None
    try:
        fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = None
            handle.write(content)
        os.replace(temporary, path)
        temporary = None
    except OSError as exc:
        raise BrowserCookieError(f"写入配置文件失败：{path}") from exc
    finally:
        if fd is not None:
            os.close(fd)
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass


class BrowserCookieRefresher:
    """线程安全地读取浏览器 Cookie 并更新当前 API Cookie。"""

    def __init__(self, browser: str, env_file: Path) -> None:
        self.browser = browser
        self.env_file = env_file
        self._lock = asyncio.Lock()

    async def refresh(self, cookies: Dict[str, str]) -> None:
        async with self._lock:
            fresh = await asyncio.to_thread(load_bilibili_cookies, self.browser)
            cookies.clear()
            cookies.update(fresh)
            await asyncio.to_thread(persist_cookies, self.env_file, fresh)
