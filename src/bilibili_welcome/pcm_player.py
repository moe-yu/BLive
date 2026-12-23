"""Windows / Linux 播放器：ffmpeg 把直播 FLV 解成 PCM，sounddevice 输出。

参数：<ffmpeg> <url> <user_agent>
退出码与 macOS 播放器对齐：3 是读流失败，4 是本机播放失败。
"""
from __future__ import annotations

import subprocess
import sys

SAMPLE_RATE = 48_000
CHANNELS = 2
# 一次交给声卡的数据量：20ms。
CHUNK_FRAMES = 960
BYTES_PER_FRAME = CHANNELS * 2
CHUNK_BYTES = CHUNK_FRAMES * BYTES_PER_FRAME
# 起播前先攒这么多数据，避免首包抖动造成一开口就卡。
PREBUFFER_BYTES = CHUNK_BYTES * 5
REFERER = "Referer: https://live.bilibili.com/\r\n"


def main() -> int:
    if len(sys.argv) < 4:
        print("usage: pcm_player <ffmpeg> <url> <user-agent>", file=sys.stderr)
        return 2
    ffmpeg, url, user_agent = sys.argv[1], sys.argv[2], sys.argv[3]
    try:
        import sounddevice as sd
    except ImportError:
        print("audio output failed: 未安装 sounddevice", file=sys.stderr)
        return 4

    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-user_agent",
        user_agent,
        "-headers",
        REFERER,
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
        str(SAMPLE_RATE),
        "-ac",
        str(CHANNELS),
        "-f",
        "s16le",
        "-",
    ]
    try:
        decoder = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        print(f"audio output failed: 启动 ffmpeg 失败：{exc}", file=sys.stderr)
        return 4

    stdout = decoder.stdout
    assert stdout is not None
    try:
        with sd.RawOutputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=CHUNK_FRAMES,
        ) as stream:
            pending = bytearray()
            while True:
                data = stdout.read(CHUNK_BYTES)
                if not data:
                    break
                pending.extend(data)
                ready = len(pending) >= PREBUFFER_BYTES or stream.write_available < CHUNK_FRAMES
                if not ready:
                    continue
                while len(pending) >= CHUNK_BYTES:
                    stream.write(bytes(pending[:CHUNK_BYTES]))
                    del pending[:CHUNK_BYTES]
    except Exception as exc:
        print(f"audio output failed: {exc}", file=sys.stderr)
        decoder.kill()
        return 4
    finally:
        if decoder.poll() is None:
            decoder.terminate()
        decoder.wait(timeout=2)

    if decoder.returncode not in (0, None):
        error = b""
        if decoder.stderr is not None:
            error = decoder.stderr.read()
        line = error.decode("utf-8", "replace").strip().splitlines()
        detail = line[-1] if line else f"ffmpeg 退出码 {decoder.returncode}"
        print(f"audio stream failed: {detail}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
