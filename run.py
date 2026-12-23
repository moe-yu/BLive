"""跨平台启动入口：在项目目录执行 `python run.py` 即可。"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from bilibili_welcome.__main__ import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
