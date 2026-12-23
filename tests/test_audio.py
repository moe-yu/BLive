import asyncio
import sys
from types import SimpleNamespace

import pytest

from bilibili_welcome import audio
from bilibili_welcome.audio import (
    AudioPlaybackError,
    LiveAudioPlayer,
    bundled_ffmpeg,
    ensure_native_player,
    ffmpeg_pcm_command,
    native_player_command,
)


def make_stream(url="https://example.test/live.flv", hls_url=""):
    return SimpleNamespace(url=url, hls_url=hls_url)


def test_ffmpeg_pcm_command_decodes_audio_only_with_referer():
    command = ffmpeg_pcm_command("/usr/bin/ffmpeg", "https://example.test/live.flv", "agent")

    assert command[0] == "/usr/bin/ffmpeg"
    assert command[command.index("-user_agent") + 1] == "agent"
    assert "Referer: https://live.bilibili.com/" in command[command.index("-headers") + 1]
    assert command[command.index("-i") + 1] == "https://example.test/live.flv"
    assert command[command.index("-acodec") + 1] == "pcm_s16le"
    assert command[-1] == "-"


def test_native_player_command_passes_stream_now_playing_and_ffmpeg():
    command = native_player_command(
        "/opt/bin/bili-audio-player",
        "https://example.test/live.flv",
        "agent",
        "B站直播音频",
        "直播间 123",
        "/bundle/ffmpeg",
    )

    assert command == [
        "/opt/bin/bili-audio-player",
        "https://example.test/live.flv",
        "agent",
        "B站直播音频",
        "直播间 123",
        "/bundle/ffmpeg",
    ]


@pytest.mark.asyncio
async def test_ensure_native_player_requires_swiftc(monkeypatch):
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    monkeypatch.setattr(audio.shutil, "which", lambda name: None)

    assert await ensure_native_player() is None


@pytest.mark.asyncio
async def test_ensure_native_player_reuses_fresh_build(monkeypatch, tmp_path):
    source = tmp_path / "macos_audio_player.swift"
    source.write_text("// source")
    binary = tmp_path / "bin" / "bili-audio-player"
    binary.parent.mkdir()
    binary.write_text("binary")
    monkeypatch.setattr(audio, "SWIFT_SOURCE", source)
    monkeypatch.setattr(audio, "NATIVE_PLAYER", binary)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/swiftc")

    assert await ensure_native_player() == str(binary)


def test_bundled_ffmpeg_prefers_imageio_binary(monkeypatch):
    class FakeImageio:
        @staticmethod
        def get_ffmpeg_exe():
            return "/site-packages/ffmpeg-bin"

    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", FakeImageio)
    monkeypatch.setattr(audio.os.path, "isfile", lambda path: True)
    monkeypatch.setattr(audio.os, "access", lambda path, mode: True)

    assert bundled_ffmpeg() == "/site-packages/ffmpeg-bin"


def test_bundled_ffmpeg_raises_without_any_ffmpeg(monkeypatch):
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)
    monkeypatch.setattr(audio.shutil, "which", lambda name: None)

    with pytest.raises(AudioPlaybackError, match="ffmpeg"):
        bundled_ffmpeg()


@pytest.mark.asyncio
async def test_player_requires_ffmpeg_without_native_backend(monkeypatch):
    monkeypatch.setattr(audio.sys, "platform", "linux")

    def broken_ffmpeg():
        raise AudioPlaybackError("未找到 ffmpeg。请重新安装项目依赖后再试")

    monkeypatch.setattr(audio, "bundled_ffmpeg", broken_ffmpeg)
    player = LiveAudioPlayer()

    with pytest.raises(AudioPlaybackError, match="ffmpeg"):
        await player.start(make_stream(), "agent")
    assert player.playing is False


class FakeProcess:
    def __init__(self, stderr=None):
        self.returncode = None
        self._done = asyncio.Event()
        self.terminated = False
        self.killed = False
        self.stderr = stderr

    def terminate(self):
        self.terminated = True
        self.returncode = -15
        self._done.set()

    def kill(self):
        self.killed = True
        self.returncode = -9
        self._done.set()

    async def wait(self):
        await self._done.wait()
        return self.returncode


@pytest.mark.asyncio
async def test_player_captures_stderr_tail_for_diagnostics(monkeypatch):
    monkeypatch.setattr(audio.sys, "platform", "linux")
    monkeypatch.setattr(audio, "bundled_ffmpeg", lambda: "/bundle/ffmpeg")

    process = FakeProcess()
    options = {}

    async def fake_exec(*command, **kwargs):
        options.update(kwargs)
        options["command"] = command
        return process

    monkeypatch.setattr(audio.asyncio, "create_subprocess_exec", fake_exec)
    player = LiveAudioPlayer()

    stream = asyncio.StreamReader()
    stream.feed_data(b"audio stream failed: HTTP 403\n")
    stream.feed_eof()
    process.stderr = stream

    await player.start(make_stream(), "agent")
    process.returncode = 3
    process._done.set()

    assert await player.wait() == 3
    assert options["stderr"] == asyncio.subprocess.PIPE
    assert player.last_stderr == "audio stream failed: HTTP 403"


@pytest.mark.asyncio
async def test_player_uses_native_macos_player_with_flv(monkeypatch):
    """macOS：原生播放器播放 FLV，并把自带 ffmpeg 路径传给它。"""

    async def fake_native():
        return "/opt/bin/bili-audio-player"

    process = FakeProcess()
    commands = []

    async def fake_exec(*command, **kwargs):
        commands.append(command)
        return process

    monkeypatch.setattr(audio, "ensure_native_player", fake_native)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    monkeypatch.setattr(audio, "bundled_ffmpeg", lambda: "/bundle/ffmpeg")
    monkeypatch.setattr(audio.asyncio, "create_subprocess_exec", fake_exec)
    player = LiveAudioPlayer()

    await player.start(
        make_stream(url="https://example.test/live.flv", hls_url="https://example.test/live.m3u8"),
        "agent",
        title="直播",
        artist="房间",
    )

    assert player.playing is True
    assert commands[0][0] == "/opt/bin/bili-audio-player"
    assert commands[0][1] == "https://example.test/live.flv"
    assert commands[0][2] == "agent"
    assert commands[0][3:] == ("直播", "房间", "/bundle/ffmpeg")


@pytest.mark.asyncio
async def test_player_uses_pcm_player_on_non_macos(monkeypatch):
    """非 macOS：用自带 ffmpeg 解 FLV，pcm_player 用 sounddevice 出声。"""
    process = FakeProcess()
    commands = []

    async def fake_exec(*command, **kwargs):
        commands.append(command)
        return process

    monkeypatch.setattr(audio.sys, "platform", "win32")
    monkeypatch.setattr(audio, "bundled_ffmpeg", lambda: "/bundle/ffmpeg")
    monkeypatch.setattr(audio.asyncio, "create_subprocess_exec", fake_exec)
    player = LiveAudioPlayer()

    await player.start(
        make_stream(url="https://example.test/live.flv", hls_url="https://example.test/live.m3u8"),
        "agent",
    )

    assert commands[0][0] == sys.executable
    assert commands[0][1] == str(audio.PCM_PLAYER_SOURCE)
    assert commands[0][2] == "/bundle/ffmpeg"
    assert commands[0][3] == "https://example.test/live.flv"


@pytest.mark.asyncio
async def test_player_starts_and_stops_pcm_player(monkeypatch):
    process = FakeProcess()
    commands = []

    async def fake_exec(*command, **kwargs):
        commands.append(command)
        return process

    monkeypatch.setattr(audio.sys, "platform", "linux")
    monkeypatch.setattr(audio, "bundled_ffmpeg", lambda: "/bundle/ffmpeg")
    monkeypatch.setattr(audio.asyncio, "create_subprocess_exec", fake_exec)
    player = LiveAudioPlayer()

    await player.start(make_stream(), "agent")
    assert player.playing is True
    assert commands[0][0] == sys.executable

    waiter = asyncio.create_task(player.wait())
    await asyncio.sleep(0)
    await player.stop()
    assert process.terminated is True
    assert player.playing is False
    assert await waiter == -15


@pytest.mark.asyncio
async def test_player_raises_on_macos_without_ffmpeg(monkeypatch):
    """macOS 上找不到 ffmpeg 时报明确错误。"""

    async def fake_native():
        return "/opt/bin/bili-audio-player"

    def broken_ffmpeg():
        raise AudioPlaybackError("未找到 ffmpeg。请重新安装项目依赖后再试")

    monkeypatch.setattr(audio, "ensure_native_player", fake_native)
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    monkeypatch.setattr(audio, "bundled_ffmpeg", broken_ffmpeg)
    player = LiveAudioPlayer()

    with pytest.raises(AudioPlaybackError, match="ffmpeg"):
        await player.start(make_stream(), "agent")
