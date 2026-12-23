from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

from .api import BilibiliAPIError
from .auth import BrowserCookieError
from .config import ConfigurationError, Settings
from .runtime import LiveSession
from .tui import run_tui


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _default_env_file() -> Path:
    explicit = os.getenv("BILI_ENV_FILE", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    cwd_env = Path.cwd() / ".env"
    if cwd_env.is_file():
        return cwd_env
    local_env = _project_root() / "local" / ".env"
    if local_env.is_file():
        return local_env
    return _project_root() / ".env"


def _configure_logging(log_dir: Path) -> None:
    """配置日志：输出到 local/logs/，按天滚动，保留最近 7 天。"""
    log_dir.mkdir(parents=True, exist_ok=True)
    
    # 清理 7 天前的日志
    import time
    cutoff = time.time() - 7 * 86400
    for log_file in log_dir.glob("*.log"):
        try:
            if log_file.stat().st_mtime < cutoff:
                log_file.unlink()
        except OSError:
            pass
    
    # 按天滚动：每天一个文件
    from logging.handlers import TimedRotatingFileHandler
    from datetime import datetime
    log_file = log_dir / f"bilibili_welcome_{datetime.now().strftime('%Y%m%d')}.log"
    
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    handler.setFormatter(formatter)
    
    # 根日志器：只输出 INFO 及以上到文件
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    
    # 第三方库静音（不写文件），只记录本项目的
    for noisy in ["aiohttp", "asyncio", "blivedm"]:
        logging.getLogger(noisy).setLevel(logging.WARNING)


def main() -> int:
    log_dir = _project_root() / "local" / "logs"
    _configure_logging(log_dir)
    term = os.getenv("TERM", "")
    if not (sys.stdin.isatty() and sys.stdout.isatty() and term != "dumb"):
        print("需要在交互式终端中启动此程序", file=sys.stderr)
        return 2
    try:
        settings = Settings.from_env(str(_default_env_file()))
        asyncio.run(run_tui(LiveSession(settings)))
    except KeyboardInterrupt:
        return 0
    except ConfigurationError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2
    except BrowserCookieError as exc:
        print(f"浏览器 Cookie 刷新失败：{exc}", file=sys.stderr)
        return 1
    except BilibiliAPIError as exc:
        print(f"B站 API 错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
