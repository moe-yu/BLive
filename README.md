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
2. 窗口里会显示“请输入你的直播间号码”，输入号码后按回车：
   - 直播间网址是 `live.bilibili.com/123456` 的话，号码就是 `123456`；直接粘贴整段网址也可以。
   - 输入后程序会向 B 站确认这个直播间是否存在，不存在会提示重新输入；短号会自动换成真实房间号。
3. 程序会自动保存号码、准备其余东西并进入直播控制台，不用手动改任何文件。

B 站的 Cookie 不用填：程序会自动从你电脑上已经登录过 B 站的浏览器里读取并缓存，下次启动直接用。目前会自动尝试 Chrome、Edge、Firefox、Safari。

> 只要浏览器里登录过 https://www.bilibili.com 就行，程序不会替你登录，也不会动你的浏览器密码。

### 平时使用

- 底部输入框直接打字，按回车发送弹幕
- `Ctrl+E` 打开表情面板，`Ctrl+G` 打开发送礼物面板
- `PageUp` / `PageDown` 翻看旧消息 / 新消息
- 选中文字后按 `Ctrl+C` 复制；没有选中文字时按 `Ctrl+C` 退出程序

## 想改设置

一般不用改。想调整可选设置时，用文本编辑器打开 `local/.env`，每项前面都有中文注释：

- 开启自动欢迎：`WELCOME_ENABLED=1`（默认关闭）；关闭自动谢礼物：`GIFT_THANK_ENABLED=0`
- 只感谢价值不低于某个电池数的礼物：`GIFT_THANK_MIN_BATTERY=100`（默认 100 电池，0 表示全部都感谢）
- 修改欢迎语、谢礼物文案：编辑 `welcome-messages.md`、`gift-thanks-messages.md`
- 不想看某些消息：改 `LIVE_FEED_TYPES`，或 `LIVE_FEED_ENABLED=0` 全部关闭
- 自动发言最小间隔（毫秒）、同一人欢迎冷却：`WELCOME_SEND_INTERVAL_MS=410`、`WELCOME_USER_COOLDOWN`

## 遇到问题

- **提示“没能从本机浏览器读到 B 站登录信息”**：先用 Chrome / Edge / Firefox / Safari 打开并登录 https://www.bilibili.com ，然后再重新双击启动即可。
- **想换直播间号码**：打开 `local/.env`，把 `BILI_ROOM_ID=` 后面的数字改掉；或者把它清空后重新启动，程序会再问一次。
- **登录失败 / Cookie 失效**：在浏览器重新登录 B 站，再启动一次程序会自动重新读取。
- **双击没反应或自动安装失败**：确认电脑能联网后重新双击；仍然失败的话，窗口里会显示原因。也可以自己安装 Python（https://www.python.org/downloads/ ，Windows 安装时勾选 “Add python.exe to PATH”）后重新双击。
- **macOS 没声音**：需要装一下 Xcode 命令行工具（终端里运行 `xcode-select --install`），不播声音不影响其他功能。
- **想看详细原因**：日志在 `local/logs/` 文件夹里。

## 安全提醒

`local` 文件夹里是你的个人配置、Cookie 缓存和日志，只保存在你自己电脑上，不会上传到 GitHub。请不要把 `local` 文件夹发给别人。
