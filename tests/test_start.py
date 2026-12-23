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


def test_create_env_file_copies_example_once(tmp_path):
    (tmp_path / ".env.example").write_text("BILI_ROOM_ID=\n", encoding="utf-8")

    created = start.create_env_file(tmp_path)

    assert created == tmp_path / "local" / ".env"
    assert created.read_text(encoding="utf-8") == "BILI_ROOM_ID=\n"
    assert start.create_env_file(tmp_path) is None


def test_create_env_file_without_example(tmp_path):
    assert start.create_env_file(tmp_path) is None


def test_find_uv_prefers_path_then_local_bin(monkeypatch, tmp_path):
    monkeypatch.setattr(start.shutil, "which", lambda name: "/usr/bin/uv")
    assert start.find_uv(tmp_path) == "uv"

    monkeypatch.setattr(start.shutil, "which", lambda name: None)
    assert start.find_uv(tmp_path) is None

    local = start._local_uv_path(tmp_path)
    local.parent.mkdir(parents=True)
    local.write_text("")
    assert start.find_uv(tmp_path) == str(local)


def test_install_uv_puts_uv_in_local_bin(monkeypatch, tmp_path):
    seen = {}

    def fake_run(command, env=None):
        seen["dir"] = env["UV_INSTALL_DIR"]
        local = start._local_uv_path(tmp_path)
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_text("")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(start.subprocess, "run", fake_run)

    assert start.install_uv(tmp_path) == str(start._local_uv_path(tmp_path))
    assert seen["dir"] == str(tmp_path / "local" / "bin")


def test_ensure_runtime_auto_installs_uv_when_missing(monkeypatch, tmp_path):
    python = tmp_path / "local" / ".venv" / "bin" / "python"
    seen = {}

    def exists(self):
        return bool(seen)

    def fake_run(command, cwd=None, env=None):
        seen["command"] = command
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text("")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(Path, "is_file", exists)
    monkeypatch.setattr(start.shutil, "which", lambda name: None)
    monkeypatch.setattr(start, "install_uv", lambda root=None: "/fake/uv")
    monkeypatch.setattr(start.subprocess, "run", fake_run)

    assert start.ensure_runtime(tmp_path) == python
    assert seen["command"] == ["/fake/uv", "sync", "--python", "3.11"]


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

    with pytest.raises(start.StartupError, match="安装失败"):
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


def test_parse_room_id_accepts_number_and_url():
    assert start.parse_room_id("123456") == 123456
    assert start.parse_room_id("  https://live.bilibili.com/987654?foo=1 ") == 987654
    assert start.parse_room_id("abc") is None
    assert start.parse_room_id("") is None
    assert start.parse_room_id("0") is None


def test_prompt_room_id_retries_until_valid(monkeypatch, capsys):
    answers = iter(["乱写的", "https://live.bilibili.com/123456"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(start, "lookup_room", lambda room_id: (True, room_id))

    assert start.prompt_room_id() == "123456"
    assert "没看懂" in capsys.readouterr().out


def test_prompt_room_id_returns_none_on_closed_stdin(monkeypatch):
    def closed(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", closed)

    assert start.prompt_room_id() is None


def test_save_env_value_keeps_other_lines(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# 注释\nBILI_ROOM_ID=\nWELCOME_ENABLED=1\n", encoding="utf-8"
    )

    start.save_env_value(env_file, "BILI_ROOM_ID", "123456")

    assert env_file.read_text(encoding="utf-8") == (
        "# 注释\nBILI_ROOM_ID=123456\nWELCOME_ENABLED=1\n"
    )
    assert start.read_env_value(env_file, "BILI_ROOM_ID") == "123456"


def test_save_env_value_appends_missing_key(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("WELCOME_ENABLED=1", encoding="utf-8")

    start.save_env_value(env_file, "BILI_ROOM_ID", "42")

    assert env_file.read_text(encoding="utf-8") == "WELCOME_ENABLED=1\nBILI_ROOM_ID=42\n"


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_lookup_room_returns_real_room_id(monkeypatch):
    monkeypatch.setattr(
        start.urllib.request,
        "urlopen",
        lambda request, timeout=None: _FakeResponse(
            b'{"code":0,"data":{"room_id":7734200,"short_id":6}}'
        ),
    )

    assert start.lookup_room(6) == (True, 7734200)


def test_lookup_room_reports_missing_room(monkeypatch):
    monkeypatch.setattr(
        start.urllib.request,
        "urlopen",
        lambda request, timeout=None: _FakeResponse(
            '{"code":60004,"msg":"房间不存在","data":[]}'.encode("utf-8")
        ),
    )

    assert start.lookup_room(999999999) == (False, 999999999)


def test_lookup_room_treats_network_error_as_unknown(monkeypatch):
    def fail(request, timeout=None):
        raise OSError("network down")

    monkeypatch.setattr(start.urllib.request, "urlopen", fail)

    assert start.lookup_room(123456) == (None, 123456)


def test_prompt_room_id_rejects_room_missing_from_api(monkeypatch, capsys):
    answers = iter(["999999999", "123456"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(
        start, "lookup_room", lambda room_id: (room_id == 123456, room_id)
    )

    assert start.prompt_room_id() == "123456"
    assert "没有这个直播间" in capsys.readouterr().out


def test_prompt_room_id_returns_real_id_for_short_room(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt="": "6")
    monkeypatch.setattr(start, "lookup_room", lambda room_id: (True, 7734200))

    assert start.prompt_room_id() == "7734200"
    assert "7734200" in capsys.readouterr().out


def test_prompt_room_id_accepts_input_when_network_unknown(monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt="": "123456")
    monkeypatch.setattr(start, "lookup_room", lambda room_id: (None, room_id))

    assert start.prompt_room_id() == "123456"
    assert "网络不通" in capsys.readouterr().out
