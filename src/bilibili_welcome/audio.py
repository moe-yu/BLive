from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Deque, List, Optional

if TYPE_CHECKING:
    from .api import LiveStream


REFERER_HEADER = "Referer: https://live.bilibili.com/\r\n"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SWIFT_SOURCE = Path(__file__).resolve().with_name("macos_audio_player.swift")
PCM_PLAYER_SOURCE = Path(__file__).resolve().with_name("pcm_player.py")
NATIVE_PLAYER = PROJECT_ROOT / "local" / "bin" / "bili-audio-player"
# 20ms × 48kHz × 立体声 × s16le。和 macOS 播放器的一块数据量一致。
PCM_CHUNK_BYTES = 960 * 2 * 2


class AudioPlaybackError(RuntimeError):
    """无法启动或播放直播间音频。"""


def ffmpeg_pcm_command(ffmpeg: str, url: str, user_agent: str) -> List[str]:
    """把直播 FLV 解成 48kHz 立体声 s16le，从 stdout 流出。"""
    return [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-user_agent",
        user_agent,
        "-headers",
        REFERER_HEADER,
        "-fflags",
        "nobuffer",
        "-flags",
        "low_delay",
        "-probesize",
        "131072",
        "-analyzeduration",
        "500000",
        "-i",
        url,
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-f",
        "s16le",
        "-",
    ]


def native_player_command(
    binary: str, url: str, user_agent: str, title: str, artist: str, ffmpeg: str
) -> List[str]:
    """macOS 原生小工具：用传入的 ffmpeg 解 FLV 成 PCM 播放，并注册系统媒体控制。"""
    return [binary, url, user_agent, title, artist, ffmpeg]


def bundled_ffmpeg() -> str:
    """优先用随依赖安装的 ffmpeg，找不到再退回系统 PATH。"""
    try:
        import imageio_ffmpeg

        path = imageio_ffmpeg.get_ffmpeg_exe()
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    except (ImportError, OSError, RuntimeError):
        pass
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise AudioPlaybackError("未找到 ffmpeg。请重新安装项目依赖后再试")


async def ensure_native_player() -> Optional[str]:
    """编译并缓存 macOS 原生播放器；macOS 上不可用时返回 None。"""
    if sys.platform != "darwin":
        return None
    swiftc = shutil.which("swiftc")
    if swiftc is None or not SWIFT_SOURCE.is_file():
        return None
    binary = NATIVE_PLAYER
    try:
        if binary.is_file() and binary.stat().st_mtime >= SWIFT_SOURCE.stat().st_mtime:
            return str(binary)
    except OSError:
        pass
    temp = binary.with_name(f"{binary.name}.{os.getpid()}.tmp")
    try:
        binary.parent.mkdir(parents=True, exist_ok=True)
        result = await asyncio.to_thread(
            subprocess.run,
            [swiftc, "-O", str(SWIFT_SOURCE), "-o", str(temp)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            return None
        os.replace(temp, binary)
    except (OSError, subprocess.SubprocessError):
        return None
    return str(binary)


class LiveAudioPlayer:
    """一个音频播放子进程：启动后持续播放，stop() 立刻结束。"""

    def __init__(self) -> None:
        self._process: Optional[asyncio.subprocess.Process] = None
        self._stderr_task: Optional[asyncio.Task[None]] = None
        self._stderr_tail: Deque[str] = deque(maxlen=5)

    @property
    def playing(self) -> bool:
        return self._process is not None and self._process.returncode is None

    @property
    def last_stderr(self) -> str:
        """播放器最近一行错误输出，用于在中断时给出原因。"""
        return self._stderr_tail[-1] if self._stderr_tail else ""

    async def start(
        self,
        stream: "LiveStream",
        user_agent: str,
        *,
        title: str = "B站直播音频",
        artist: str = "",
    ) -> None:
        if self.playing:
            return
        command = await self._command(stream, user_agent, title, artist)
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise AudioPlaybackError(f"启动音频播放器失败：{exc}") from exc
        self._stderr_tail.clear()
        self._process = process
        stderr = getattr(process, "stderr", None)
        if stderr is not None:
            self._stderr_task = asyncio.create_task(self._drain_stderr(stderr))

    async def _drain_stderr(self, stream: asyncio.StreamReader) -> None:
        try:
            while True:
                line = await stream.readline()
                if not line:
                    break
                text = line.decode("utf-8", "replace").strip()
                if text:
                    self._stderr_tail.append(text)
        except (asyncio.CancelledError, OSError):
            pass

    async def _finish_stderr(self) -> None:
        task = self._stderr_task
        self._stderr_task = None
        if task is None:
            return
        try:
            await asyncio.wait_for(task, timeout=1)
        except asyncio.TimeoutError:
            pass

    async def _command(
        self, stream: "LiveStream", user_agent: str, title: str, artist: str
    ) -> List[str]:
        ffmpeg = bundled_ffmpeg()
        # macOS 用原生播放器播 FLV：AVAudioEngine 出声并注册系统媒体键。
        if sys.platform == "darwin":
            binary = await ensure_native_player()
            if binary is None:
                raise AudioPlaybackError("macOS 音频播放器编译失败，请确认已安装 Xcode 命令行工具")
            return native_player_command(
                binary, stream.url, user_agent, title, artist, ffmpeg
            )
        return [
            sys.executable,
            str(PCM_PLAYER_SOURCE),
            ffmpeg,
            stream.url,
            user_agent,
        ]

    async def wait(self) -> int:
        process = self._process
        if process is None:
            return 0
        code = await process.wait()
        await self._finish_stderr()
        return code

    async def stop(self) -> None:
        process = self._process
        if process is None:
            return
        if process.returncode is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
            else:
                try:
                    await asyncio.wait_for(process.wait(), timeout=2)
                except asyncio.TimeoutError:
                    process.kill()
                    await process.wait()
        await self._finish_stderr()
        if self._process is process:
            self._process = None
