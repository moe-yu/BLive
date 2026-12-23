# BLive — B 站直播控制台

在电脑上双击就能用的 B 站直播间小工具：

- 实时显示直播间的弹幕、礼物、醒目留言、上舰、进房等消息
- 自动欢迎进房、自动感谢礼物（文案可以自己改）
- 直接在窗口里发弹幕、发表情、送礼物
- 可以播放直播间的直播声音（可选）

不需要懂编程，也不用自己安装 Python 或其他依赖，程序会自动准备好运行环境。

## 怎么用

### 第一次使用

1. 双击 `start.command`（macOS）或 `start.bat`（Windows）。
   - macOS 如果提示“无法打开，因为来自身份不明的开发者”，右键点击 `start.command` → “打开” → 再点“打开”。
   - 第一次启动会自动下载运行环境，需要联网，大概等 1～3 分钟，看到窗口里的提示文字就说明在正常运行，不要关掉。
2. 程序会自动在 `local` 文件夹生成配置文件 `local/.env` 并打开它，只需要填 3 项：
   - `BILI_ROOM_ID=` 后面写你的直播间号码（直播间网址 `live.bilibili.com/123456` 里的数字就是 `123456`）
   - `BILI_SESSDATA=` 后面粘贴 SESSDATA 的值
   - `BILI_BILI_JCT=` 后面粘贴 bili_jct 的值
3. 保存文件（`Ctrl+S`，Mac 是 `Cmd+S`），重新双击启动，就进入直播控制台了。

#### 怎么找 SESSDATA 和 bili_jct

1. 用浏览器登录 https://www.bilibili.com ，保持登录状态
2. 按 `F12`（有的笔记本要按 `Fn + F12`）打开开发者工具
3. 选顶部的 **Application / 应用**（找不到就在 `>>` 里），左边找到 **Cookies**，点 `https://www.bilibili.com`
4. 找到 `SESSDATA`，复制它的 **Value**，粘贴到 `BILI_SESSDATA=` 后面
5. 找到 `bili_jct`，复制它的 **Value**，粘贴到 `BILI_BILI_JCT=` 后面

> 只复制 `=` 后面的内容，不要带多余的空格或引号。

### 平时使用

- 底部输入框直接打字，按回车发送弹幕
- `Ctrl+E` 打开表情面板，`Ctrl+G` 打开发送礼物面板
- `PageUp` / `PageDown` 翻看旧消息 / 新消息
- 选中文字后按 `Ctrl+C` 复制；没有选中文字时按 `Ctrl+C` 退出程序

## 想改设置

用文本编辑器打开 `local/.env`，每项前面都有中文注释：

- 关闭自动欢迎 / 自动谢礼物：`WELCOME_ENABLED=0` / `GIFT_THANK_ENABLED=0`
- 修改欢迎语、谢礼物文案：编辑 `welcome-messages.md`、`gift-thanks-messages.md`
- 不想看某些消息：改 `LIVE_FEED_TYPES`，或 `LIVE_FEED_ENABLED=0` 全部关闭
- 自动发言间隔、同一人冷却时间：`WELCOME_SEND_INTERVAL`、`WELCOME_USER_COOLDOWN`
- Cookie 过期后自动从浏览器重读：`BILI_AUTO_REFRESH_COOKIE=1`，并把 `BILI_BROWSER` 改成你用的浏览器

## 遇到问题

- **提示“BILI_ROOM_ID 必须是直播间数字 ID”**：号码没填或填成了网址，填纯数字就行。
- **提示“发送弹幕需要 BILI_SESSDATA 和 BILI_BILI_JCT”**：Cookie 还没填好，按上面的步骤重新复制粘贴。
- **登录失败 / Cookie 失效**：在浏览器重新登录 B 站，再重新复制一次。
- **双击没反应或自动安装失败**：确认电脑能联网后重新双击；仍然失败的话，窗口里会显示原因。也可以自己安装 Python（https://www.python.org/downloads/ ，Windows 安装时勾选 “Add python.exe to PATH”）后重新双击。
- **macOS 没声音**：需要装一下 Xcode 命令行工具（终端里运行 `xcode-select --install`），不播声音不影响其他功能。
- **想看详细原因**：日志在 `local/logs/` 文件夹里。

## 安全提醒

`local` 文件夹里是你的个人配置、Cookie 和日志，只保存在你自己电脑上，不会上传到 GitHub。请不要把 `local/.env` 或里面的 Cookie 发给别人。
