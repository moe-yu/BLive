# BLive

B 站直播控制台：用 [blivedm](https://github.com/xfgryujk/blivedm) 连接直播间，在终端里实时显示弹幕、礼物、醒目留言、上舰等消息，并支持自动欢迎、自动谢礼物、手动发送弹幕和直播间音频播放。

## 功能

- 终端界面实时消息流：弹幕、礼物、醒目留言、舰长、进房/关注等互动
- 手动发送弹幕：输入框回车发送；`Ctrl+E` 打开表情面板，`Ctrl+G` 打开发送礼物面板
- 自动欢迎进房、自动谢礼物，文案可自定义，开关和冷却时间可配置
- 直播间音频播放：macOS 用原生播放器（`macos_audio_player.swift`，需要 Xcode 命令行工具）；Windows / Linux 用 ffmpeg + sounddevice
- Cookie 失效时可尝试从本机已登录的浏览器自动读取并写回

## 环境要求

- **Python 3.10+**，推荐 3.11（启动器创建虚拟环境时默认指定 3.11）
- **[uv](https://docs.astral.sh/uv/)**：推荐的依赖管理工具，启动器会自动调用 `uv sync` 安装依赖；没有 uv 时会退回系统 `pip` + `venv`
- 首次安装依赖需要能访问 PyPI / GitHub 的网络
- 一个已登录 B 站网页版的账号，用于获取 Cookie（`SESSDATA`、`bili_jct`）
- macOS 或 Windows 可直接双击启动脚本；Linux 在终端运行

## 快速开始

### 1. 获取代码

```bash
git clone https://github.com/moe-yu/BLive.git
cd BLive
```

### 2. 创建本地配置

macOS / Linux：

```bash
mkdir -p local
cp .env.example local/.env
```

Windows（PowerShell / CMD）：

```bat
mkdir local
copy .env.example local\.env
```

`local/` 是每台电脑自己的运行目录（配置、日志、虚拟环境），已被 `.gitignore` 忽略，不会被提交。

### 3. 填写 B 站凭据

用任意编辑器打开 `local/.env`。每一项上方都有中文注释，最少需要填：

| 配置项 | 说明 |
| --- | --- |
| `BILI_ROOM_ID` | 要监听的直播间数字 ID，即直播间网址 `https://live.bilibili.com/<数字>` 里的数字 |
| `BILI_SESSDATA` | 当前登录账号的 Cookie 值 `SESSDATA` |
| `BILI_BILI_JCT` | 当前登录账号的 Cookie 值 `bili_jct`，发送弹幕必须要有 |
| `BILI_DEDEUSERID` | 可选，Cookie 值 `DedeUserID` |

怎么拿到这些 Cookie：

1. 用浏览器登录 `https://www.bilibili.com` 并保持登录状态
2. 按 `F12` 打开开发者工具 → **Application / 应用（存储）** → **Cookies** → `https://www.bilibili.com`
3. 找到 `SESSDATA`、`bili_jct`、`DedeUserID`，把各自的 Value 复制到 `local/.env` 对应项
4. 保存文件

其他开关（是否自动欢迎、消息流显示哪些类型、冷却时间等）可以先用模板里的默认值，详见 `.env.example` 里的注释。

### 4. 启动

- **macOS**：双击 `start.command`，或在终端执行 `python3 start.py`
- **Windows**：双击 `start.bat`，或在终端执行 `py -3 start.py`
- **Linux**：`python3 start.py`

启动器会：

1. 找到或创建 `local/.venv`，缺依赖时自动执行 `uv sync` 安装（首次可能需要几分钟）
2. 读取 `local/.env` 并校验必填项
3. 进入交互式终端界面；运行日志写入 `local/logs/`

如果看到“未找到本机配置 local/.env”，说明第 2 步还没做。如果看到“配置错误：发送弹幕需要 BILI_SESSDATA 和 BILI_BILI_JCT”，说明第 3 步的 Cookie 没填或填错。

## 配置说明

完整配置项和默认值见 [`.env.example`](.env.example)。常用的有：

- `WELCOME_ENABLED` / `GIFT_THANK_ENABLED`：是否开启自动欢迎 / 自动谢礼物（`1` 开启，`0` 关闭）
- `WELCOME_MESSAGES_FILE` / `GIFT_MESSAGES_FILE`：欢迎语、谢礼物文案文件，相对 `local/` 目录，默认指向项目根目录的两个 `.md` 文件
- `LIVE_FEED_ENABLED`、`LIVE_FEED_TYPES`、`LIVE_FEED_INTERACT_TYPES`：终端消息流是否显示、显示哪些类型（`danmaku`、`gift`、`superchat`、`guard`、`interact`）
- `WELCOME_USER_COOLDOWN`、`WELCOME_SEND_INTERVAL`、`BILI_MAX_MESSAGE_LENGTH`：发送频率与长度限制
- `BILI_AUTO_REFRESH_COOKIE`、`BILI_BROWSER`：开启后 Cookie 失效时尝试从本机浏览器重新读取

## 自定义文案

- `welcome-messages.md`：每行一条欢迎语，`{username}` 会替换成观众昵称
- `gift-thanks-messages.md`：每个 Markdown 列表项一条，可用 `{username}`、`{gift_name}`、`{num}`

## 开发与测试

```bash
uv sync
uv run pytest
```

说明：`start.py` 运行时的虚拟环境是 `local/.venv`，而直接 `uv sync` 会用项目根目录的 `.venv`，两者互不影响。想和启动器共用环境可以用 `UV_PROJECT_ENVIRONMENT=local/.venv uv sync`。

## 常见问题

- **提示找不到 Python 3**：安装 Python 3.10+（推荐 3.11），或安装 uv（uv 可以自动下载所需的 Python）。
- **首次装依赖慢或失败**：检查网络能否访问 PyPI / GitHub，重新运行启动脚本即可重试。
- **配置错误：发送弹幕需要 BILI_SESSDATA 和 BILI_BILI_JCT**：按第 3 步填写 Cookie，注意不要带多余引号或空格。
- **Cookie 过期**：重新从浏览器复制 `SESSDATA`、`bili_jct`；或开启 `BILI_AUTO_REFRESH_COOKIE=1` 并设置 `BILI_BROWSER`（`chrome`、`chromium`、`edge`、`firefox`、`safari`），让程序尝试自动读取。
- **macOS 音频播放失败**：需要安装 Xcode 命令行工具（`xcode-select --install`）才能编译 `macos_audio_player.swift`；不使用音频功能可以忽略。
- **还没填 `.env` 时构建成功但启动报错**：正常现象，按第 2、3 步准备好 `local/.env` 即可。

## 安全提示

`local/` 目录（包含 `.env`、日志、虚拟环境）不会进入 Git；`.env.example` 只是模板，不含任何真实 Cookie。请不要把 `local/.env` 或真实 Cookie 发到 issue、聊天或任何公开位置。
