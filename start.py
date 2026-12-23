"""跨平台启动入口。

macOS 双击 start.command，Windows 双击 start.bat。两个文件只负责找到
Python，安装依赖、缩窗口和运行都在这里。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / "local"
VENV = LOCAL / ".venv"
ENV_FILE = LOCAL / ".env"


class StartupError(RuntimeError):
    """启动前就能确定失败，窗口需要停下来等人看完提示。"""


def venv_python(venv: Path) -> Path:
    name = "python.exe" if os.name == "nt" else "python"
    folder = "Scripts" if os.name == "nt" else "bin"
    return Path(f"{venv}/{folder}/{name}")


def imports_ok(python: Path) -> bool:
    result = subprocess.run(
        [str(python), "-c", "import blivedm, blivedm.models.web, textual"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def ensure_runtime(root: Path = ROOT) -> Path:
    """返回装好依赖的虚拟环境 Python。已可用时不再调用 uv。"""
    venv = root / "local" / ".venv"
    python = venv_python(venv)
    if python.is_file() and imports_ok(python):
        return python

    print("首次运行：正在创建 Python 虚拟环境并安装依赖……" if not python.is_file() else "正在修复/更新 Python 依赖……")
    env = os.environ.copy()
    env["UV_PROJECT_ENVIRONMENT"] = str(venv)
    if shutil.which("uv"):
        command = ["uv", "sync"]
        # 虚拟环境还不存在时指定 3.11；已有环境则沿用它的 Python。
        if not python.is_file():
            command.extend(["--python", "3.11"])
        result = subprocess.run(command, cwd=root, env=env)
        if result.returncode != 0 or not python.is_file():
            raise StartupError("错误：依赖安装失败，请检查 Python/uv 和网络后重试。")
        return python

    if not python.is_file():
        created = subprocess.run([sys.executable, "-m", "venv", str(venv)], cwd=root)
        if created.returncode != 0:
            raise StartupError("错误：未找到 uv，且创建虚拟环境失败。请先安装其中一个。")
    installed = subprocess.run([str(python), "-m", "pip", "install", "-e", str(root)], cwd=root)
    if installed.returncode != 0:
        raise StartupError("错误：依赖安装失败，请检查 Python/pip 和网络后重试。")
    return python


def resize_macos_terminal() -> None:
    """把 macOS 终端缩到 65x11。失败或不在已知终端时静默跳过。"""
    if sys.platform != "darwin" or shutil.which("osascript") is None:
        return
    try:
        tty_name = os.ttyname(sys.stdout.fileno())
    except OSError:
        tty_name = ""
    program = os.environ.get("TERM_PROGRAM", "")
    if tty_name and program == "Apple_Terminal":
        _osascript(
            f'''
            tell application "Terminal"
              try
                repeat with w in windows
                  repeat with t in tabs of w
                    if tty of t is "{tty_name}" then
                      set number of columns of w to 65
                      set number of rows of w to 11
                    end if
                  end repeat
                end repeat
              end try
            end tell
            '''
        )
    elif tty_name and program == "iTerm.app":
        _osascript(
            f'''
            tell application "iTerm2"
              try
                repeat with w in windows
                  repeat with t in tabs of w
                    repeat with s in sessions of t
                      if tty of s is "{tty_name}" then
                        set columns of s to 65
                        set rows of s to 11
                      end if
                    end repeat
                  end repeat
                end repeat
              end try
            end tell
            '''
        )
    elif sys.stdout.isatty() and program not in {"Apple_Terminal", "iTerm.app"}:
        sys.stdout.write("\033[8;11;65t")
        sys.stdout.flush()


def _osascript(source: str) -> None:
    subprocess.run(
        ["osascript"],
        input=source,
        text=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def pause() -> None:
    try:
        input("按回车关闭窗口。")
    except EOFError:
        pass


def main() -> int:
    LOCAL.mkdir(parents=True, exist_ok=True)
    resize_macos_terminal()
    sys.stdout.write("\033]0;B站直播控制台\007")
    print("========================================")
    print("         B站直播控制台正在启动")
    print("========================================")
    print(f"项目目录：{ROOT}")
    print("界面将在本窗口打开，按 Ctrl+C 退出。\n")

    if not ENV_FILE.is_file():
        print("错误：未找到本机配置 local/.env。")
        print("请把项目根目录的 .env.example 复制为 local/.env，至少填写 BILI_ROOM_ID、BILI_SESSDATA、BILI_BILI_JCT。")
        print("  macOS / Linux：cp .env.example local/.env")
        print("  Windows：copy .env.example local\\.env")
        pause()
        return 1

    try:
        python = ensure_runtime()
    except StartupError as exc:
        print(exc)
        pause()
        return 1

    env = os.environ.copy()
    env["BILI_ENV_FILE"] = str(ENV_FILE)
    try:
        code = subprocess.call([str(python), str(ROOT / "run.py")], cwd=ROOT, env=env)
    except KeyboardInterrupt:
        code = 130
    print(f"\n机器人已停止，退出码：{code}")
    pause()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
