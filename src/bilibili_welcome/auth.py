from __future__ import annotations

import asyncio
import json
import os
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
        "没能从本机浏览器读到 B 站登录信息。请先用 Chrome / Edge / Firefox / Safari "
        "打开并登录 bilibili.com，然后再启动本程序"
    )


def load_cached_cookies(cache_file: Path) -> Dict[str, str]:
    """读取上次自动保存的 Cookie 缓存；不存在或损坏时返回空字典。"""
    try:
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        name: value
        for name, value in raw.items()
        if name in _PERSISTED_COOKIE_NAMES and isinstance(value, str) and value
    }


def persist_cookies(cache_file: Path, cookies: Dict[str, str]) -> None:
    """把 Cookie 自动缓存到本地文件（仅当前用户可读写）。"""
    cache_file = cache_file.expanduser()
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        name: value
        for name, value in cookies.items()
        if name in _PERSISTED_COOKIE_NAMES and value
    }
    _atomic_write_private(cache_file, json.dumps(payload, ensure_ascii=False))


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
        raise BrowserCookieError(f"写入 Cookie 缓存失败：{path}") from exc
    finally:
        if fd is not None:
            os.close(fd)
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass


class BrowserCookieRefresher:
    """线程安全地从浏览器重新读取 Cookie 并更新当前 API Cookie。"""

    def __init__(self, cookies_file: Path) -> None:
        self.cookies_file = cookies_file
        self._lock = asyncio.Lock()

    async def refresh(self, cookies: Dict[str, str]) -> None:
        async with self._lock:
            fresh, _browser = await asyncio.to_thread(load_bilibili_cookies_any)
            cookies.clear()
            cookies.update(fresh)
            await asyncio.to_thread(persist_cookies, self.cookies_file, fresh)
