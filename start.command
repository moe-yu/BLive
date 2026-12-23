#!/bin/bash
# macOS 双击入口。真正的启动在 start.py。
cd "$(dirname "$0")" || exit 1

# 浏览器、微信、隔空投送会给文件打上隔离标记。别人第一次双击时系统会拒绝执行，
# 这里先清掉自己的标记。已经能跑到这里，说明这次是从终端打开的，标记已经不挡事。
xattr -d com.apple.quarantine "$0" 2>/dev/null || true

PYTHON=$(command -v python3 || command -v python || true)
if [ -z "$PYTHON" ]; then
  printf '%s\n' '错误：未找到 Python 3。请先安装 Python 或 uv。'
  printf '%s\n' '按回车关闭窗口。'
  read _
  exit 1
fi
exec "$PYTHON" ./start.py
