# BLive — B 站直播控制台

在电脑上双击就能用的 B 站直播间小工具：实时看弹幕、礼物、醒目留言、上舰，自动欢迎进房、自动感谢礼物，还能自己发弹幕、听直播声音。

**不需要懂编程，也不用自己安装 Python、uv 或其他依赖**：第一次双击启动时，程序会自动下载并配置好运行环境。

## 准备什么

- 一台能上网的电脑（macOS 或 Windows；Linux 也能用，在终端里运行 `start.py`）
- 一个已经登录 B 站的浏览器账号（弹幕功能需要用到）
- 你要看的直播间号码

## 三步开始

### 第一步：下载项目

**不会用 Git 也没关系**：打开 https://github.com/moe-yu/BLive ，点右上角绿色的 `Code` 按钮 → `Download ZIP`，下载好后解压到任意文件夹（比如桌面）。

<details>
<summary>如果会用 Git</summary>

```bash
git clone https://github.com/moe-yu/BLive.git
```

</details>

### 第二步：双击启动

- **macOS**：双击 `start.command`。
  - 如果系统提示“无法打开，因为来自身份不明的开发者”，请**右键点击** `start.command` → 选择“打开” → 在弹窗里再点“打开”。
- **Windows**：双击 `start.bat`。
- 第一次启动会自动下载 Python、依赖等运行环境，需要联网，可能要等 1～3 分钟。请耐心看黑窗口里的提示文字，不要关掉。
- 如果电脑上还没有 Python，脚本也会自动帮你装好，不需要你手动操作。

### 第三步：填写配置

第一次启动会自动在 `local` 文件夹里生成配置文件 `local/.env`，并自动用文本编辑器打开它（如果没有自动打开，就用记事本/文本编辑打开 `local/.env`）。

只需要填 **3 个地方**：

1. `BILI_ROOM_ID=` 后面写你的直播间号码
   例如直播间网址是 `https://live.bilibili.com/123456`，那号码就是 `123456`
2. `BILI_SESSDATA=` 后面粘贴 SESSDATA 的值
3. `BILI_BILI_JCT=` 后面粘贴 bili_jct 的值

保存文件，然后重新双击 `start.command`（Windows 是 `start.bat`），就会进入直播控制台了。

#### 怎么找 SESSDATA 和 bili_jct

1. 打开浏览器（Chrome / Edge 都行），登录 https://www.bilibili.com ，保持登录状态
2. 在同一个浏览器里按键盘 `F12`（有的笔记本要按 `Fn + F12`），会弹出“开发者工具”
3. 点开顶部的 **Application**（中文版叫“应用”，找不到就在 `>>` 菜单里），在左边找到 **Cookies**，再点 `https://www.bilibili.com`
4. 在列表里找到 `SESSDATA`，点一下它，右边的 **Value** 就是它的值，复制下来，粘贴到 `local/.env` 的 `BILI_SESSDATA=` 后面
5. 同样找到 `bili_jct`，复制它的 Value，粘贴到 `BILI_BILI_JCT=` 后面
6. 按 `Ctrl+S`（Mac 是 `Cmd+S`）保存 `local/.env`

> 粘贴时只复制 `=` 后面的内容，不要带多余的空格或引号。

## 怎么用

启动后会出现一个文字界面：

- 实时显示弹幕、礼物、醒目留言、上舰、进房等消息
- 底部输入框直接打字，按回车发送弹幕
- `Ctrl+E` 打开表情面板，`Ctrl+G` 打开发送礼物面板
- `PageUp` / `PageDown` 翻看旧消息 / 新消息
- 选中文字后按 `Ctrl+C` 复制；没有选中文字时按 `Ctrl+C` 退出程序

## 想改设置？

用文本编辑器打开 `local/.env` 就能改，每个配置项前面都有中文注释：

- 关掉自动欢迎：`WELCOME_ENABLED=0`
- 关掉自动谢礼物：`GIFT_THANK_ENABLED=0`
- 不想在终端看消息：`LIVE_FEED_ENABLED=0`
- 只显示部分消息类型：改 `LIVE_FEED_TYPES`（可选 `danmaku` 弹幕、`gift` 礼物、`superchat` 醒目留言、`guard` 上舰、`interact` 进房等互动）
- 改欢迎语 / 感谢礼物的文案：编辑 `welcome-messages.md` 和 `gift-thanks-messages.md`
- 自动发弹幕的间隔、同一人冷却：改 `WELCOME_SEND_INTERVAL`、`WELCOME_USER_COOLDOWN`
- Cookie 过期后想自动从浏览器重新读取：把 `BILI_AUTO_REFRESH_COOKIE=0` 改成 `1`，并把 `BILI_BROWSER` 改成你用的浏览器（`chrome`、`edge`、`firefox`、`safari` 等）

所有配置项和默认值都写在 `.env.example` 里，看注释就能懂。

## 遇到问题？

- **双击没反应 / 提示未找到 Python / 安装失败**：确认电脑能联网后重新双击即可，脚本会自动下载所需环境。如果还不行，窗口里会告诉你原因；也可以手动安装 Python（https://www.python.org/downloads/ ，Windows 安装时勾选 “Add python.exe to PATH”）后再双击。
- **提示“BILI_ROOM_ID 必须是直播间数字 ID”**：直播间号码没填，或者填成了网址，填纯数字就行。
- **提示“发送弹幕需要 BILI_SESSDATA 和 BILI_BILI_JCT”**：Cookie 还没填好，按第三步重新复制粘贴。
- **提示“Cookie 已失效”或登录失败**：在浏览器重新登录 B 站，再重新复制 `SESSDATA` 和 `bili_jct`。
- **macOS 提示无法打开**：右键点击 `start.command` → “打开”。
- **macOS 放不出直播声音**：需要装一下 Xcode 命令行工具（终端里运行 `xcode-select --install`）；不播声音也没影响。
- **程序出错想看原因**：日志在 `local/logs/` 文件夹里。

## 这些文件是干什么的

- `start.command` / `start.bat`：双击启动的入口
- `local/.env`：你的个人配置和 Cookie（只在你电脑上，不会被上传）
- `welcome-messages.md` / `gift-thanks-messages.md`：欢迎语和感谢礼物的文案，可以随便改
- 其他文件是程序代码，不用理会

## 安全提醒

`local` 文件夹里放的是你电脑专用的东西（配置文件、Cookie、日志、装好的运行环境），已经设置了不上传到 GitHub。请不要把 `local/.env` 或里面的 Cookie 发给别人或发到网上。

## 给开发者

```bash
uv sync
uv run pytest
```

说明：`start.py` 运行时的虚拟环境是 `local/.venv`，而直接 `uv sync` 会用项目根目录的 `.venv`，两者互不影响。想和启动器共用环境可以用 `UV_PROJECT_ENVIRONMENT=local/.venv uv sync`。
