#!/bin/bash
# macOS 双击入口。真正的启动在 start.py。
cd "$(dirname "$0")" || exit 1

# 浏览器、微信、隔空投送会给文件打上隔离标记。别人第一次双击时系统会拒绝执行，
# 这里先清掉自己的标记。已经能跑到这里，说明这次是从终端打开的，标记已经不挡事。
xattr -d com.apple.quarantine "$0" 2>/dev/null || true

PYTHON=$(command -v python3 || command -v python || true)
if [ -z "$PYTHON" ]; then
  # 连 Python 都没有：自动下载 uv，让 uv 准备好 Python 3.11 再继续。
  printf '%s\n' '未找到 Python，正在自动准备运行环境（只需要一次，请稍等）……'
  mkdir -p local/bin
  UV_INSTALL_DIR="$PWD/local/bin" UV_NO_MODIFY_PATH=1 sh -c 'curl -LsSf https://astral.sh/uv/install.sh | sh' || true
  if [ -x local/bin/uv ]; then
    exec local/bin/uv run --no-project --python 3.11 python ./start.py
  fi
  printf '%s\n' '错误：自动准备运行环境失败，请检查网络后重试。'
  printf '%s\n' '也可以手动安装 Python：https://www.python.org/downloads/'
  printf '%s\n' '按回车关闭窗口。'
  read _
  exit 1
fi
exec "$PYTHON" ./start.py
