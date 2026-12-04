# GpuMon — 贴在任务栏里的两行硬件监控小窗

**作者：姜老阳 PoroJiang** · 小红书/抖音 **@野生姜老阳** · MIT License

一个 40 多像素高的常驻小窗，**嵌在 Windows 任务栏条内部左下角**，两行定宽文字 +
右侧一个像素宠物，外加系统托盘图标。tkinter，无服务、无网络、无遥测。

```
GPU  16%  1.9/8G  53°C   PING 185ms   ↓  18K ↑ 684K   息屏 14:26   🐱像素宠物
CPU  28%   RAM 16.5/32G   FAN 385/4991/4166/406   TOK 12.3K/min 今日 46.8M
```

## 功能

- **行1（硬件/网络）**：GPU 占用率、显存 used/total、GPU 温度、VPN 链路 ping
  （ICMP 经隧道测量，目标可改 `PING_TARGET`）、下载 ↓ / 上传 ↑ 速率、息屏倒计时
  （15 分钟无操作自动关屏，动一下鼠标键盘就重新计时）
- **行2（系统/AI）**：CPU、内存、风扇转速（4 路，Alienware AWCC）、AI Token 消耗
- **Token 消耗**：每分钟消耗速率 + 今日总量，统计 9 款工具：
  Hermes / OpenAI Codex / Claude Code / Gemini CLI / Qwen Code / Cline / Roo Code / Kilo / OpenCode
- **像素宠物（可自定义）**：**10 个角色 10 选 1**——海鸥猫 / 大橘猫 / 铁皮机器人 / 战斗鸭 /
  小恐龙 / 小幽灵 / 功夫熊猫 / 太空人 / 鲨鱼辣椒 / 战斗鸡，「设置…」窗口一键换角。
  每个角色在小窗右侧滚动做动作：健身（哑铃）、跑步、举重（杠铃）、打羽毛球、跳绳、
  办公（敲键盘+咖啡杯），每个动作 3 帧循环、播 3 轮换下一个；`pet.ini` 里可改动作列表、
  播放速度、开关。宠物关闭或缺依赖时自动退回随机「干劲」Emoji
- **两种姿势**：锁定任务栏条（默认），或自由拖动到屏幕任意处（带鱼屏友好）——都永远置顶，
  被任何窗口压住 0.3 秒内自动浮回来
- **托盘图标**：绿=显示中/灰=已隐藏；左键切换显隐，右键菜单=设置 / 立即息屏 / 隐私说明 / 退出
- **自愈**：窗口每 2 秒按内容重算尺寸、按任务栏条位置自动归位、强制置顶（全屏游戏
  压住也能自己浮回来）；单实例（双击两次不会开出第二个）

## 隐私承诺（重要）

Token 统计**只读取各家 AI 工具自己记录的「用量数字」**：

| 来源 | 读什么 | 不读什么 |
| --- | --- | --- |
| Hermes | `state.db` 的 `session_model_usage` 表（token 计数列） | 一切对话/内容字段 |
| Codex CLI | rollout 日志里的 `token_usage_record` 行（计数字段） | 一切 prompt/代码内容 |
| Claude Code | 会话 JSONL 的 `usage` 字段 | 一切消息内容 |
| Gemini CLI / Qwen Code | 会话 JSON 的用量字段（`usageMetadata` 等） | 一切对话内容 |
| Cline / Roo Code / Kilo | 任务记录 `api_req_started` 的计数字段 | 一切 prompt/代码内容 |
| OpenCode | 会话 JSON 的 `tokens` 计数字段 | 一切消息内容 |

**统计不了的工具**：Grammarly、Grok / ChatGPT 网页版、Cursor、GitHub Copilot 这类纯云端
服务不把用量写到本地文件，读不到（不是不想统计）。想要支持新工具：本地只要有用量文件，
加一个解析器就行——开 issue 或留言说一声。

不读取任何对话内容、代码内容、文件内容；**不联网、不上传、不共享任何数据**。
统计哪些软件由你在「设置…」窗口里勾选（背后写 `token_sources.ini`，1=统计 0=忽略，保存即生效），
右键菜单「隐私说明」可随时查看本承诺。

## 安装

1. `pip install psutil pillow pystray`
2. 双击 `gpumon.pyw` 即运行（需要 pythonw，随 Python 一起装）
3. 开机自启：右键 `install.ps1` → 使用 PowerShell 运行（或
   `powershell -ExecutionPolicy Bypass -File install.ps1`），会在
   `shell:Startup` 建一个指向 pythonw 的快捷方式
4. （可选，Alienware 机型）风扇转速需要管理员权限的小助手：
   ```
   schtasks /create /tn GpuMonFan /sc onlogon /rl highest /tr "powershell -WindowStyle Hidden -ExecutionPolicy Bypass -File <路径>\fan_helper.ps1"
   ```
   它每 4 秒把转速写进 `fan.txt`，小窗读取显示（15 秒没更新自动显示 n/a）。
   非 Alienware 机型忽略此项，FAN 显示 n/a。

## 配置

| 想改什么 | 改哪里 |
| --- | --- |
| 息屏时间（5/10/15/30 分钟档） | 「设置…」窗口选档（写 `widget.ini`，并同步 Windows 电源计划） |
| 停靠模式（锁定任务栏 / 自由拖动置顶） | 「设置…」窗口切换（写 `widget.ini`） |
| ping 目标（默认 8.8.8.8，走隧道） | `PING_TARGET` |
| Token 统计哪些软件 | 「设置…」窗口勾选（写 `token_sources.ini`） |
| 宠物动作/速度/开关 | 「设置…」窗口勾选（写 `pet.ini`） |
| 新增统计的 AI 软件 | `gpumon.pyw` 加一个 `_extract_xxx` + 目录扫描函数，配置里加一个键 |

Token 口径：input + output + reasoning（Codex 的 `total_tokens` 已含缓存命中部分，
不重复计）。

## 内存占用

实测约 **38 MB 私有内存 / 59 MB 工作集**（含托盘图标栈 Pillow+pystray ≈ 7 MB）。
纯跑数据约 12 MB；要极限瘦身可去掉托盘图标，意义不大。

## macOS 版（beta）

`gpumon_mac.pyw`：同一套两行排版 + 像素宠物 + Token 统计，平台差异：
GPU/风扇在 Mac 上显示 n/a（无 nvidia-smi/AWCC），息屏用 `osascript` 取闲置时间 +
`pmset displaysleepnow`，窗口为屏幕左下角可拖动的置顶小窗。
**注意：未经真机验证**，欢迎提 issue 反馈。

## 交个朋友

- 小红书：**野生姜老阳**
- 抖音：**野生姜老阳**

用得好玩、撞上 bug、想加功能，欢迎来留言找我——送大家试用，交个朋友。

## License

MIT © 2026 姜老阳 PoroJiang
