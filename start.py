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


def create_env_file(root: Path = ROOT) -> Path | None:
    """首次启动时用 .env.example 生成 local/.env，返回生成的路径。"""
    target = root / "local" / ".env"
    example = root / ".env.example"
    if target.is_file() or not example.is_file():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(example, target)
    return target


def open_in_editor(path: Path) -> None:
    """尽力用系统默认文本编辑器打开配置，失败也不影响启动。"""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-e", str(path)])
        elif os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except (OSError, AttributeError):
        pass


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
        created = create_env_file()
        if created is not None:
            print("首次运行：已自动创建配置文件 local/.env，并帮你打开它。")
            print("请在打开的文本编辑器里填好下面三项，保存后重新双击启动：")
            print("  BILI_ROOM_ID：你的直播间号码（直播网址 live.bilibili.com/ 后面的数字）")
            print("  BILI_SESSDATA：浏览器的 B 站 Cookie 里 SESSDATA 的值")
            print("  BILI_BILI_JCT：浏览器的 B 站 Cookie 里 bili_jct 的值")
            print("不会弄？看项目根目录的 README.md，里面有一步步的说明。")
            open_in_editor(created)
        else:
            print("错误：未找到配置文件 local/.env，也找不到模板 .env.example。")
            print("请重新下载完整的项目后再试。")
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
