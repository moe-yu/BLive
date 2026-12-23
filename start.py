"""跨平台启动入口。

macOS 双击 start.command，Windows 双击 start.bat。两个文件只负责找到
Python，安装依赖、缩窗口和运行都在这里。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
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


def create_env_file(root: Path = ROOT) -> Path | None:
    """首次启动时用 .env.example 生成 local/.env，返回生成的路径。"""
    target = root / "local" / ".env"
    example = root / ".env.example"
    if target.is_file() or not example.is_file():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(example, target)
    return target


def read_env_value(path: Path, key: str) -> str:
    """读取配置文件里某一项的值。"""
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            name, value = stripped.split("=", 1)
            if name.strip() == key:
                return value.strip()
    except OSError:
        pass
    return ""


def save_env_value(path: Path, key: str, value: str) -> None:
    """更新配置文件里某一项；其他内容、注释保持不变。"""
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        content = ""
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=.*$")
    lines = content.splitlines(keepends=True)
    updated = False
    for index, line in enumerate(lines):
        if pattern.match(line.rstrip("\r\n")):
            newline = "\r\n" if line.endswith("\r\n") else "\n"
            lines[index] = f"{key}={value}{newline}"
            updated = True
            break
    if not updated:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += "\n"
        lines.append(f"{key}={value}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8")


def parse_room_id(text: str) -> int | None:
    """从纯数字或直播间网址里取出直播间号码；认不出返回 None。"""
    text = text.strip()
    if not text:
        return None
    match = re.search(r"live\.bilibili\.com/(\d+)", text)
    raw = match.group(1) if match else text
    if not raw.isdigit():
        return None
    room_id = int(raw)
    return room_id if room_id > 0 else None


ROOM_API = "https://api.live.bilibili.com/room/v1/Room/room_init?id={}"
ROOM_API_USER_AGENT = "Mozilla/5.0 AppleWebKit/537.36 Chrome/140 Safari/537.36"


def lookup_room(room_id: int) -> tuple[bool | None, int]:
    """向 B 站确认直播间是否存在。

    返回 (是否存在, 真实房间号)：True 表示存在（短号会换成真实房间号）；
    False 表示 B 站说没有这个直播间；None 表示网络异常，暂时无法确认。
    """
    request = urllib.request.Request(
        ROOM_API.format(room_id), headers={"User-Agent": ROOM_API_USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        return None, room_id
    if payload.get("code") == 0 and payload.get("data"):
        try:
            real_id = int(payload["data"].get("room_id") or room_id)
        except (TypeError, ValueError):
            real_id = room_id
        return True, real_id
    return False, room_id


def prompt_room_id() -> str | None:
    """在终端里问用户直播间号码，并用 B 站接口确认；取消或关掉窗口返回 None。"""
    print("请输入你的直播间号码（直接粘贴直播间网址也可以）：")
    print("例如网址是 https://live.bilibili.com/123456 ，号码就是 123456。")
    while True:
        try:
            answer = input("直播间号码：")
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        room_id = parse_room_id(answer)
        if room_id is None:
            print("没看懂，请输入纯数字的直播间号码，或粘贴完整的直播间网址。")
            continue
        print("正在向 B 站确认这个直播间……")
        exists, real_id = lookup_room(room_id)
        if exists is False:
            print("B 站没有这个直播间，请检查号码后重新输入。")
            continue
        if exists is None:
            print("网络不通，暂时无法向 B 站确认；先按你输入的号码继续。")
            return str(room_id)
        if real_id != room_id:
            print(f"已识别为直播间 {real_id}。")
        return str(real_id)


def _local_uv_path(root: Path = ROOT) -> Path:
    return root / "local" / "bin" / ("uv.exe" if os.name == "nt" else "uv")


def find_uv(root: Path = ROOT) -> str | None:
    """返回可用的 uv：优先系统 PATH，其次之前自动装在 local/bin 里的。"""
    if shutil.which("uv"):
        return "uv"
    local = _local_uv_path(root)
    if local.is_file():
        return str(local)
    return None


def install_uv(root: Path = ROOT) -> str | None:
    """自动下载官方 uv 到 local/bin，用户不需要自己安装任何东西。"""
    install_dir = root / "local" / "bin"
    install_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["UV_INSTALL_DIR"] = str(install_dir)
    env["UV_NO_MODIFY_PATH"] = "1"
    print("未找到 uv，正在自动下载安装运行环境（只需一次，请稍等）……")
    if os.name == "nt":
        command = [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-Command", "irm https://astral.sh/uv/install.ps1 | iex",
        ]
    else:
        command = ["sh", "-c", "curl -LsSf https://astral.sh/uv/install.sh | sh"]
    try:
        subprocess.run(command, env=env)
    except OSError:
        print("自动安装 uv 失败。")
        return None
    local = _local_uv_path(root)
    if local.is_file():
        try:
            local.chmod(local.stat().st_mode | 0o111)
        except OSError:
            pass
        return str(local)
    print("自动安装 uv 失败，将尝试用系统 Python 直接安装依赖。")
    return None


def ensure_runtime(root: Path = ROOT) -> Path:
    """返回装好依赖的虚拟环境 Python。已可用时不再安装。"""
    venv = root / "local" / ".venv"
    python = venv_python(venv)
    if python.is_file() and imports_ok(python):
        return python

    print("正在准备运行环境并安装依赖（首次运行需要几分钟，请耐心等待）……" if not python.is_file() else "正在修复/更新运行环境……")
    env = os.environ.copy()
    env["UV_PROJECT_ENVIRONMENT"] = str(venv)
    uv = find_uv(root) or install_uv(root)
    if uv:
        command = [uv, "sync"]
        # 虚拟环境还不存在时指定 3.11；已有环境则沿用它的 Python。
        if not python.is_file():
            command.extend(["--python", "3.11"])
        result = subprocess.run(command, cwd=root, env=env)
        if result.returncode != 0 or not python.is_file():
            raise StartupError("错误：运行环境安装失败，请检查网络后重新双击启动。")
        return python

    if not python.is_file():
        created = subprocess.run([sys.executable, "-m", "venv", str(venv)], cwd=root)
        if created.returncode != 0:
            raise StartupError("错误：未找到 uv，且创建虚拟环境失败，请检查网络后重试。")
    installed = subprocess.run([str(python), "-m", "pip", "install", "-e", str(root)], cwd=root)
    if installed.returncode != 0:
        raise StartupError("错误：依赖安装失败，请检查网络后重试。")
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
        if create_env_file() is None:
            print("错误：未找到配置文件 local/.env，也找不到模板 .env.example。")
            print("请重新下载完整的项目后再试。")
            pause()
            return 1
        print("首次运行：已自动生成配置文件。")

    if parse_room_id(read_env_value(ENV_FILE, "BILI_ROOM_ID")) is None:
        room_id = prompt_room_id()
        if room_id is None:
            print("没有填写直播间号码，已退出。")
            pause()
            return 1
        save_env_value(ENV_FILE, "BILI_ROOM_ID", room_id)
        print(f"已保存直播间号码：{room_id}")
        print("B 站 Cookie 会自动从浏览器读取，不需要填写。\n")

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
