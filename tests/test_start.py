import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import start


def test_venv_python_uses_scripts_on_windows(monkeypatch):
    # 只替换 start 模块里的 os，不能改全局 os.name，否则 pathlib 在 macOS 上会去构造 WindowsPath
    monkeypatch.setattr(start, "os", SimpleNamespace(name="nt"))

    assert start.venv_python(Path("local/.venv")).parts[-2:] == ("Scripts", "python.exe")


def test_venv_python_uses_bin_elsewhere(monkeypatch):
    monkeypatch.setattr(start, "os", SimpleNamespace(name="posix"))

    assert start.venv_python(Path("local/.venv")) == Path("local/.venv/bin/python")


def test_ensure_runtime_reuses_working_venv(monkeypatch, tmp_path):
    python = tmp_path / "local" / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("")
    calls = []
    monkeypatch.setattr(start, "venv_python", lambda venv: python)
    monkeypatch.setattr(start, "imports_ok", lambda path: True)
    monkeypatch.setattr(start.subprocess, "run", lambda *args, **kwargs: calls.append(args))

    assert start.ensure_runtime(tmp_path) == python
    assert calls == []


def test_ensure_runtime_syncs_with_uv_into_local_venv(monkeypatch, tmp_path):
    python = tmp_path / "local" / ".venv" / "bin" / "python"
    seen = {}

    def exists(self):
        return bool(seen)

    def fake_run(command, cwd=None, env=None):
        seen["command"] = command
        seen["cwd"] = cwd
        seen["env"] = env["UV_PROJECT_ENVIRONMENT"]
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text("")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(Path, "is_file", exists)
    monkeypatch.setattr(start.shutil, "which", lambda name: "/usr/bin/uv" if name == "uv" else None)
    monkeypatch.setattr(start.subprocess, "run", fake_run)

    assert start.ensure_runtime(tmp_path) == python
    assert seen["command"] == ["uv", "sync", "--python", "3.11"]
    assert seen["cwd"] == tmp_path
    assert seen["env"] == str(tmp_path / "local" / ".venv")


def test_ensure_runtime_raises_when_uv_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    monkeypatch.setattr(start.shutil, "which", lambda name: "/usr/bin/uv")
    monkeypatch.setattr(
        start.subprocess,
        "run",
        lambda command, cwd=None, env=None: subprocess.CompletedProcess(command, 1),
    )

    with pytest.raises(start.StartupError, match="uv"):
        start.ensure_runtime(tmp_path)


def test_resize_skips_non_macos(monkeypatch):
    monkeypatch.setattr(start.sys, "platform", "win32")
    called = []
    monkeypatch.setattr(start, "_osascript", lambda source: called.append(source))

    start.resize_macos_terminal()

    assert called == []


def test_pause_survives_closed_stdin(monkeypatch, capsys):
    def fake_input(prompt=""):
        # 真实 input() 会先把提示语写到 stdout 再读 stdin，替身也要照做
        print(prompt, end="")
        raise EOFError

    monkeypatch.setattr("builtins.input", fake_input)

    start.pause()

    assert "按回车关闭窗口" in capsys.readouterr().out
