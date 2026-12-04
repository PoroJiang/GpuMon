# -*- coding: utf-8 -*-
# Mac port of GpuMon (C) 2026 姜老阳 PoroJiang
# GpuMon macOS 移植版：屏幕左下角常驻置顶小窗（可左键拖动），两行 + 右侧像素宠物 + 可选托盘图标
# 行1：GPU%/显存或显卡占用/温度 + VPN ping/下行/上行 + 息屏倒计时
# 行2：CPU%/内存/风扇转速 + AI Token（每分钟速率+今日总量）
# Token 源在 token_sources.ini 里选，只读用量数字不碰内容（隐私承诺与 PC 版一致）
#
# ⚠ BETA：本移植版只做过语法/逻辑保证（python -m py_compile 通过），未经 macOS 真机验证。
#
# 已知限制（macOS 平台差异，全部尽力而为 + try/except 兜底，绝不崩窗）：
#   1. GPU/显存/温度：macOS 无 nvidia-smi，也禁止 sudo powermetrics。占用与显存改为
#      尽力读 ioreg 的 IOAccelerator 节点（部分 Mac 有、部分没有）；GPU 温度没有免提权
#      数据源，恒显示 n/a。读不到任何数据时整段显示 "GPU  n/a"（灰色，非故障红）。
#   2. FAN 风扇转速：macOS 无 Alienware AWCC，恒显示 n/a（保留字段宽度）。
#      如果有第三方工具把转速写进同目录 fan.txt（格式 "2450 2500"），会照 PC 版读取显示。
#   3. 息屏倒计时：闲置检测用 AppleScript "System Events" idle time（osascript），
#      到点用 pmset displaysleepnow 关屏。首次运行 macOS 会弹「自动化」授权（允许
#      终端/pythonw 控制 System Events）；拒绝授权则倒计时显示 n/a、不自动息屏。
#   4. 托盘图标：pystray 在 macOS 需要 PyObjC 且不稳定，做成可选（缺失就只有小窗右键菜单）。
#   5. 单实例互斥：fcntl 文件锁（~/Library/Application Support/GpuMon.lock，失败退 /tmp/gpumon.lock）。
#
# 依赖：pip install psutil pillow（pystray 可选）；同目录需要 pet.py / pet.ini / token_sources.ini。
import os, re, sys, time, glob, json, queue, random, sqlite3, threading, subprocess
import tkinter as tk
import tkinter.font as tkfont
import tkinter.messagebox as msgbox
from datetime import date, timedelta
from urllib.parse import quote
import psutil

try:
    from PIL import Image, ImageDraw
    import pystray
    HAS_TRAY = True
except Exception:
    HAS_TRAY = False

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import pet
    from PIL import ImageTk
    HAS_PET = True
except Exception:
    HAS_PET = False

REFRESH_MS = 2000
TRAY_POLL_MS = 200  # 轮询托盘事件队列（托盘线程只投递事件，Tk 线程执行）
PADX = 6
# 边距沿用 PC 版实测校平值（bd=0 后上下各 6px 视觉等宽）
PADY_TOP, PADY_BOT = 2, 4
MARGIN = 2  # 距屏幕左缘/下缘的小缝（初始落位用，之后用户拖到哪算哪）
BG = "#141414"
FG_OK = "#7ec97e"
FG_WARN = "#e8b34b"
FG_CRIT = "#e05c5c"
FG_DIM = "#9aa0a6"
EMO_GAP = 10         # 文本块与右侧宠物/Emoji 的间距
EMO_TRIM = 2         # Emoji 字形墨迹比字格窄，窗口收 2px 让右边距与左边等宽
ICON_OK = (126, 201, 126)   # 托盘图标：绿=显示中
ICON_DIM = (154, 160, 166)  # 托盘图标：灰=已隐藏

IDLE_LIMIT_S = 15 * 60  # 无操作 15 分钟 → 自动息屏；任何鼠标/键盘动作归零重计
FAN_MAX_AGE_S = 15      # fan.txt 超过这么久没更新就显示 n/a

# ---- VPN 网络：系统 ping（后台线程）+ 隧道口上下行速率 ----
PING_TARGET = "8.8.8.8"   # 经 Clash 隧道测量的链路延迟；要换目标改这里（写 IP）
PING_TIMEOUT_MS = 1500
PING_INTERVAL_S = 2
NET_INTERVAL_S = 2        # 网速采样窗口（跟随 tick）
# macOS 上 Clash 等隧道网卡叫 utun*；lo0 是回环
TUN_NAME_HINTS = ("meta", "clash", "mihomo", "utun", "tun", "tap", "sing")

FAN_FILE = os.path.join(HERE, "fan.txt")

# ioreg IOAccelerator 节点里可能带的字段（不同芯片/系统版本字段名不一，都按可选解析）
GPU_UTIL_RE = re.compile(r'"(?:Device|Renderer) Utilization %"\s*=\s*(\d+)')
GPU_MEM_USED_RE = re.compile(r'"In-use system memory"\s*=\s*(\d+)')
GPU_MEM_TOT_RE = re.compile(r'"Alloc system memory"\s*=\s*(\d+)')

def read_gpu():
    """macOS 尽力而为：从 ioreg 的 IOAccelerator 节点读 GPU 占用/显存，读不到返回 None。
    绝不调用 sudo/powermetrics；温度在 macOS 上没有免提权数据源，恒为 None（显示 n/a）。
    返回 (util%, mem_used_MB, mem_total_MB, temp_C)；util/mem/temp 各自可为 None。"""
    util = mu = mt = None
    try:
        out = subprocess.run(["ioreg", "-r", "IOAccelerator", "-d", "1"],
                             capture_output=True, text=True, errors="replace", timeout=5)
        txt = out.stdout or ""
        m = GPU_UTIL_RE.search(txt)
        if m:
            util = min(100, int(m.group(1)))
        m = GPU_MEM_USED_RE.search(txt)
        if m:
            mu = int(m.group(1)) // (1024 * 1024)
        m = GPU_MEM_TOT_RE.search(txt)
        if m:
            mt = int(m.group(1)) // (1024 * 1024)
    except Exception:
        pass
    if util is None and mu is None:
        return None
    return util, mu, mt, None  # 温度恒 None → 显示 n/a

def read_fan():
    # macOS 无 AWCC → 默认 n/a。第三方工具若把转速写进 fan.txt（形如 "2450 2500"）就照读。
    try:
        if time.time() - os.path.getmtime(FAN_FILE) > FAN_MAX_AGE_S:
            return None
        with open(FAN_FILE) as f:
            vals = [p for p in f.read().split() if p.isdigit()]
        return "/".join(vals) if vals else None
    except Exception:
        return None

# ---- VPN ping：系统 ping 一包（后台线程每 2s 一测），失败/超时返回 None ----
def ping_once(ip=PING_TARGET, timeout_ms=PING_TIMEOUT_MS):
    """返回往返毫秒数；不通/超时/异常一律 None，绝不崩窗。
    macOS ping 的 -W 单位是毫秒（Darwin 语义）。"""
    try:
        out = subprocess.run(["ping", "-c", "1", "-W", str(timeout_ms), ip],
                             capture_output=True, text=True, errors="replace",
                             timeout=timeout_ms / 1000.0 + 3)
        m = re.search(r"time[=<]([\d.]+)\s*ms", out.stdout or "")
        return int(round(float(m.group(1)))) if m else None
    except Exception:
        return None

def net_counters():
    """上网流量：优先取 TUN/隧道网卡计数（Clash TUN 模式下全部上网流量都过它，
    且不会把 NAS 局域网流量算进来）；没有隧道网卡就退回全部非回环网卡求和。
    返回 (sent, recv) 字节累计。"""
    try:
        per = psutil.net_io_counters(pernic=True)
        total_s = total_r = 0
        for name, c in per.items():
            low = name.lower()
            if low == "lo0" or low == "lo" or "loopback" in low:
                continue
            if any(t in low for t in TUN_NAME_HINTS):
                return c.bytes_sent, c.bytes_recv
            total_s += c.bytes_sent
            total_r += c.bytes_recv
        return total_s, total_r
    except Exception:
        return None

def fmt_rate(bps):
    """字节/秒 → 定宽 5 字符：'  0B' / ' 999K' / '12.3M'"""
    if bps < 1024:
        return f"{bps:4.0f}B"
    if bps < 1024 ** 2:
        return f"{bps / 1024:4.0f}K"
    return f"{bps / 1024 ** 2:4.1f}M"

def fmt_num(v):
    """token 数 → 定宽 5 字符：' 123' / ' 999K' / '12.3M'"""
    if v < 1024:
        return f"{v:4.0f} "
    if v < 1024 ** 2:
        return f"{v / 1024:4.0f}K"
    return f"{v / 1024 ** 2:4.1f}M"

# ---- AI Token 消耗：Hermes(state.db) / Codex CLI(rollout jsonl) / Claude Code(jsonl) ----
# 口径：input+output+reasoning（Codex 用 usage.total_tokens=in+out，已含缓存命中部分，不重复加）
# 隐私承诺：只读各家工具自己记的 token 用量数字，不读对话/代码内容，不联网、不上传任何数据
TOK_SCAN_S = 15        # 后台扫描周期（秒）
TOK_EMOJI_S = 45       # Emoji 多久换一次随机
TOK_CONFIG = os.path.join(HERE, "token_sources.ini")  # 统计源开关，改完即时生效
PET_CONFIG = os.path.join(HERE, "pet.ini")            # 像素宠物设置，改完即时生效
_tok_file_cache = {}   # jsonl 路径 -> [已解析字节数, 累计 tokens]

PRIVACY_TEXT = (
    "GpuMon 的 Token 统计只读取各家 AI 工具自己记录的“用量数字”：\n\n"
    "· Hermes —— state.db 的 session_model_usage 表（token 计数列）\n"
    "· Codex —— rollout 日志里的 token_usage_record 行（计数字段）\n"
    "· Claude Code —— 会话 JSONL 的 usage 字段（计数字段）\n\n"
    "不读取任何对话内容、代码内容、文件内容；\n"
    "不联网、不上传、不共享任何数据。\n\n"
    "统计哪些软件由你决定：菜单「Token 统计源设置…」编辑 token_sources.ini。"
)

def tok_sources():
    """统计源开关：token_sources.ini 里 hermes/codex/claude = 1开 0关，改完即时生效。"""
    en = {"hermes": True, "codex": True, "claude": True}
    try:
        with open(TOK_CONFIG, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if "=" not in line:
                    continue
                k, v = (p.strip().lower() for p in line.split("=", 1))
                if k in en:
                    en[k] = v in ("1", "true", "yes", "on")
    except Exception:
        pass
    return en

def _tok_jsonl(path, extract):
    """增量解析 jsonl 文件：只读上次没读过的尾部，只算完整行。返回文件累计 tokens。"""
    try:
        st = os.stat(path)
        ent = _tok_file_cache.get(path)
        if ent and st.st_size >= ent[0]:
            pos, total = ent[0], ent[1]
        else:
            pos, total = 0, 0
        if st.st_size > pos:
            with open(path, "rb") as f:
                f.seek(pos)
                for raw in f:
                    if not raw.endswith(b"\n"):
                        break  # 半行（正在写入），下轮再算
                    pos += len(raw)
                    total += extract(raw.decode("utf-8", "replace"))
        _tok_file_cache[path] = [pos, total]
        return total
    except Exception:
        return 0

def _extract_codex(line):
    if '"token_usage_record"' not in line:
        return 0
    try:
        u = (json.loads(line).get("payload") or {}).get("usage") or {}
        return int(u.get("total_tokens") or 0)
    except Exception:
        return 0

def _extract_claude(line):
    if '"usage"' not in line:
        return 0
    try:
        d = json.loads(line)
        u = (d.get("message") or {}).get("usage") or d.get("usage") or {}
        return int(u.get("input_tokens") or 0) + int(u.get("output_tokens") or 0)
    except Exception:
        return 0

def _tok_hermes(since_ts):
    """Hermes 的 API 用量表。返回 (今日 tokens, 历史累计 tokens)。
    跨平台找 state.db：macOS 试 ~/Library/Application Support/hermes/ 与
    ~/.local/share/hermes/，Windows 退回 %LOCALAPPDATA%\\hermes\\；找不到就 (0, 0)。"""
    home = os.path.expanduser("~")
    cands = [
        os.path.join(home, "Library", "Application Support", "hermes", "state.db"),
        os.path.join(home, ".local", "share", "hermes", "state.db"),
    ]
    la = os.environ.get("LOCALAPPDATA")
    if la:
        cands.append(os.path.join(la, "hermes", "state.db"))
    db = next((p for p in cands if os.path.isfile(p)), None)
    if not db:
        return 0, 0
    try:
        # 只读模式打开（隐私承诺：绝不写入）；quote 处理 "Application Support" 空格
        con = sqlite3.connect(f"file:{quote(db)}?mode=ro", uri=True, timeout=3)
        q = ("SELECT COALESCE(SUM(input_tokens+output_tokens+reasoning_tokens),0) "
             "FROM session_model_usage")
        today = con.execute(q + " WHERE last_seen >= ?", (since_ts,)).fetchone()[0] or 0
        total = con.execute(q).fetchone()[0] or 0
        con.close()
        return int(today), int(total)
    except Exception:
        return 0, 0

def _tok_codex(today):
    """Codex CLI rollout：sessions/YYYY/MM/DD/rollout-*.jsonl，只扫今天+昨天目录。"""
    base = os.path.join(os.path.expanduser("~"), ".codex", "sessions")
    t_today = t_total = 0
    for delta in (0, 1):
        d = today - timedelta(days=delta)
        day = os.path.join(base, f"{d.year:04d}", f"{d.month:02d}", f"{d.day:02d}")
        for p in glob.glob(os.path.join(day, "rollout-*.jsonl")):
            n = _tok_jsonl(p, _extract_codex)
            t_total += n
            if delta == 0:
                t_today += n
    return t_today, t_total

def _tok_claude(today):
    """Claude Code：~/.claude/projects/**/*.jsonl（没装就静默返回 0）。"""
    base = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    if not os.path.isdir(base):
        return 0, 0
    day0 = time.mktime(today.timetuple())
    t_today = t_total = 0
    for root, _dirs, files in os.walk(base):
        for name in files:
            if not name.endswith(".jsonl"):
                continue
            p = os.path.join(root, name)
            try:
                mt = os.path.getmtime(p)
            except Exception:
                continue
            if mt < day0 - 86400:  # 两天没动过的旧会话不扫
                continue
            n = _tok_jsonl(p, _extract_claude)
            t_total += n
            if mt >= day0:
                t_today += n
    return t_today, t_total

def token_scan():
    """返回 (今日 tokens, 累计 tokens)。按 token_sources.ini 开关统计；单家失败不影响其他。"""
    today = date.today()
    since_ts = time.mktime(today.timetuple())
    en = tok_sources()
    t_today = t_all = 0
    if en["hermes"]:
        a, b = _tok_hermes(since_ts)
        t_today += a; t_all += b
    if en["codex"]:
        a, b = _tok_codex(today)
        t_today += a; t_all += b
    if en["claude"]:
        a, b = _tok_claude(today)
        t_today += a; t_all += b
    return t_today, t_all

def _open_path(path):
    """用 macOS 的 open 命令打开配置文件（Windows 退回 os.startfile）。"""
    try:
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write("# GpuMon 配置（保存即生效）\n")
    except Exception:
        pass
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", path], capture_output=True, timeout=5)
        elif hasattr(os, "startfile"):
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.run(["xdg-open", path], capture_output=True, timeout=5)
    except Exception:
        pass

def open_tok_settings():
    _open_path(TOK_CONFIG)

def open_pet_settings():
    _open_path(PET_CONFIG)

# 干劲 Emoji（宠物关闭/不可用时的退路）：今日 tokens 越多等级越高，等级内随机换
EMOJI_TIERS = [
    (0,        ("🐣", "🙂", "😌", "🍵")),
    (50_000,   ("😃", "😊", "👋", "☕")),
    (300_000,  ("😄", "💪", "😁", "⚡")),
    (1_000_000, ("🤩", "🚀", "😎", "✨")),
    (5_000_000, ("🔥", "⭐", "🏆", "🎉")),
]


# ---- 息屏倒计时：AppleScript 系统级"闲置时间"，任何鼠标/键盘动作都会重置 15 分钟 ----
def idle_seconds():
    """系统级闲置秒数：osascript 问 System Events 的 idle time。
    需要 macOS「自动化」授权（首次运行会弹窗）；失败返回 None → 显示 n/a。"""
    try:
        out = subprocess.run(
            ["osascript", "-e", 'tell application "System Events" to get idle time'],
            capture_output=True, text=True, errors="replace", timeout=5)
        return float((out.stdout or "").strip())
    except Exception:
        return None

def screen_off():
    # pmset displaysleepnow：立即关显示器（动鼠标/键盘即唤醒），无需 sudo
    try:
        subprocess.run(["pmset", "displaysleepnow"], capture_output=True, timeout=5)
    except Exception:
        pass

def make_icon(rgb):
    # 32x32 显示器小图形：屏体填色（绿/灰）+ 底座
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([3, 5, 28, 22], radius=3, fill=rgb + (255,))
    d.rectangle([14, 22, 18, 26], fill=(140, 140, 140, 255))
    d.rectangle([9, 26, 23, 29], fill=(140, 140, 140, 255))
    return img

class Mon(tk.Tk):
    def __init__(self):
        super().__init__()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=BG)
        self.lbl = tk.Label(self, text="GpuMon 启动中…", bg=BG, fg=FG_DIM,
                            font=("Menlo", 11, "bold"), justify="left", anchor="nw",
                            bd=0, padx=0, pady=0)
        self.lbl.place(x=PADX, y=PADY_TOP)
        self.emo = tk.Label(self, text="🙂", bg=BG, fg=FG_DIM,
                            font=("Apple Color Emoji", 13), bd=0, padx=0, pady=0)
        self.pet_lbl = tk.Label(self, bg=BG, bd=0, padx=0, pady=0)
        self.pet_photo = None   # 防 PhotoImage 被 GC
        self._pet_i = 0         # 帧号
        self._pet_act_i = 0     # 动作序号
        self._pet_cfg = pet.read_config(PET_CONFIG) if HAS_PET else {"enabled": False}
        self._size = None  # 窗口尺寸跟内容走（首帧顺便定左下角初始落位）
        self._fired = False  # 已发过息屏指令，用户重新操作后才复位
        self._shown = True   # 小窗当前是否显示（托盘图标状态与之同步）
        self._q = queue.Queue()  # 托盘线程 → Tk 线程 的事件队列
        self._ping = None        # VPN ping 毫秒数（后台线程写、Tk 线程读）
        self._net_prev = None    # 上一轮网卡累计计数（算速率用）
        self._net_t = 0.0
        self._tok_rate = 0.0     # token/分钟（EMA 平滑）
        self._tok_today = 0      # 今日 token 总量
        self._emo_tier = -1      # 当前干劲等级（-1 强制首轮选表情）
        self._emo_t = 0.0
        self._drag = None        # 左键拖动偏移（mac 用户自己放位置，不写 pos.txt）
        threading.Thread(target=self._ping_loop, daemon=True).start()
        threading.Thread(target=self._tok_loop, daemon=True).start()
        self.after(200, self._pet_anim)
        self.tray = None
        # mac 触控板右键/双指点按在 Tk 里可能是 Button-2 或 Button-3，都绑上
        self.bind("<Button-2>", self.menu_up)
        self.bind("<Button-3>", self.menu_up)
        self.bind("<Control-Button-1>", self.menu_up)
        self.bind("<ButtonPress-1>", self._drag_start)
        self.bind("<B1-Motion>", self._drag_move)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="隐藏小窗", command=lambda: self._q.put(("toggle",)))
        self.menu.add_command(label="立即息屏", command=lambda: self._q.put(("screenoff",)))
        self.menu.add_command(label="Token 统计源设置…", command=open_tok_settings)
        self.menu.add_command(label="宠物设置…", command=open_pet_settings)
        self.menu.add_command(label="隐私说明", command=lambda: self._q.put(("privacy",)))
        self.menu.add_command(label="退出", command=lambda: self._q.put(("quit",)))
        if HAS_TRAY:
            threading.Thread(target=self._tray_main, daemon=True).start()
        self._poll_tray()
        self.tick()

    # ---- 左键拖动：mac 无任务栏条可嵌，初始放左下角后由用户自己摆 ----
    def _drag_start(self, e):
        self._drag = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y())

    def _drag_move(self, e):
        if self._drag:
            self.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    # ---- VPN ping 后台线程：只写一个数，不碰 tk 控件 ----
    def _ping_loop(self):
        while True:
            try:
                self._ping = ping_once()
            except Exception:
                self._ping = None
            time.sleep(PING_INTERVAL_S)

    # ---- Token 扫描线程：每 15s 增量统计各家 AI 用量，速率=总量差分 EMA ----
    def _tok_loop(self):
        prev_all, prev_t, warm = None, 0.0, 0
        while True:
            time.sleep(TOK_SCAN_S)
            try:
                today, alltok = token_scan()
                now = time.time()
                if prev_all is not None and now > prev_t and warm >= 2:
                    inst = max(0.0, (alltok - prev_all) / ((now - prev_t) / 60.0))
                    self._tok_rate = self._tok_rate * 0.5 + inst * 0.5
                if prev_all is None:
                    warm = 0  # 首轮是全量解析的假峰值，头两轮只建基线
                prev_all, prev_t = alltok, now
                warm += 1
                self._tok_today = today
            except Exception:
                pass

    # ---- 像素宠物动画：每帧 ~400ms（pet.ini 可调速），每个动作播 3 轮换下一个 ----
    def _pet_anim(self):
        ms = 400
        try:
            if HAS_PET:
                cfg = self._pet_cfg
                if cfg.get("enabled", True):
                    acts = cfg.get("activities") or ["workout"]
                    act = acts[self._pet_act_i % len(acts)]
                    self.pet_photo = ImageTk.PhotoImage(pet.render(act, self._pet_i % 3))
                    self.pet_lbl.config(image=self.pet_photo)
                    self._pet_i += 1
                    if self._pet_i % 9 == 0:
                        self._pet_act_i += 1
                        self._pet_cfg = pet.read_config(PET_CONFIG)  # 换动作时热更新设置
                    ms = max(80, int(400 / cfg.get("speed", 1.0)))
                else:
                    self._pet_cfg = pet.read_config(PET_CONFIG)  # 等用户在设置里开启
                    ms = 1500
        except Exception:
            pass
        self.after(ms, self._pet_anim)

    # ---- 托盘图标（可选；独立线程跑消息循环，只往队列投事件，Tk 线程统一执行）----
    def _tray_main(self):
        try:
            def on_toggle(icon, item):
                self._q.put(("toggle",))
            def on_screenoff(icon, item):
                self._q.put(("screenoff",))
            def on_quit(icon, item):
                self._q.put(("quit",))
            def on_settings(icon, item):
                self._q.put(("settings",))
            def on_pet(icon, item):
                self._q.put(("petsettings",))
            def on_privacy(icon, item):
                self._q.put(("privacy",))
            menu = pystray.Menu(
                pystray.MenuItem(lambda item: "小窗：显示中" if self._shown else "小窗：已隐藏",
                                 None, enabled=False),
                pystray.MenuItem(lambda item: "隐藏小窗" if self._shown else "显示小窗",
                                 on_toggle, default=True),
                pystray.MenuItem("立即息屏", on_screenoff),
                pystray.MenuItem("Token 统计源设置…", on_settings),
                pystray.MenuItem("宠物设置…", on_pet),
                pystray.MenuItem("隐私说明", on_privacy),
                pystray.MenuItem("退出 GpuMon", on_quit),
            )
            self.tray = pystray.Icon("GpuMon", make_icon(ICON_OK), "GpuMon 监控：显示中", menu)
            self.tray.run()
        except Exception:
            self.tray = None  # macOS 上 pystray 不稳（缺 PyObjC 等）→ 退回纯右键菜单

    def _tray_state(self):
        if not self.tray:
            return
        try:
            self.tray.icon = make_icon(ICON_OK if self._shown else ICON_DIM)
            self.tray.title = "GpuMon 监控：显示中" if self._shown else "GpuMon 监控：小窗已隐藏"
            self.tray.update_menu()
        except Exception:
            pass

    def _quit(self):
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.destroy()

    def _poll_tray(self):
        try:
            while True:
                ev = self._q.get_nowait()
                kind = ev[0]
                if kind == "toggle":
                    self._shown = not self._shown
                    if self._shown:
                        self.deiconify()
                    else:
                        self.withdraw()
                    self._tray_state()
                elif kind == "screenoff":
                    screen_off()
                elif kind == "settings":
                    open_tok_settings()
                elif kind == "petsettings":
                    open_pet_settings()
                elif kind == "privacy":
                    msgbox.showinfo("GpuMon 隐私说明", PRIVACY_TEXT)
                elif kind == "quit":
                    self._quit()
                    return
        except queue.Empty:
            pass
        self.after(TRAY_POLL_MS, self._poll_tray)

    def menu_up(self, e):
        self.menu.tk_popup(e.x_root, e.y_root)

    def tick(self):
        gpu = read_gpu()
        cpu = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()
        ram_gb = vm.total / (1024 ** 3)
        ram_used = vm.used / (1024 ** 3)
        # VPN 侧：ping（后台线程结果）+ 上下行速率（相邻两轮网卡计数差）
        net = net_counters()
        rate = None
        if net is not None and self._net_prev is not None:
            dt = time.time() - self._net_t
            if dt > 0.5:
                rate = ((net[0] - self._net_prev[0]) / dt,   # 上行 字节/秒
                        (net[1] - self._net_prev[1]) / dt)   # 下行 字节/秒
        if net is not None:
            self._net_prev, self._net_t = net, time.time()
        p = self._ping
        pstr = f"{p:3d}ms" if isinstance(p, int) else " n/a"
        if rate:
            dn, up = fmt_rate(rate[1]), fmt_rate(rate[0])
        else:
            dn = up = "  n/a"
        netstr = f"   PING {pstr}   ↓{dn} ↑{up}"

        # 息屏倒计时：无操作满 15 分钟自动关屏；任何输入立即归零重计（放行1末尾）
        idle = idle_seconds()
        if idle is None:
            scr = "n/a"
        else:
            remain = max(0, IDLE_LIMIT_S - int(idle))
            if idle >= IDLE_LIMIT_S and not self._fired:
                screen_off()
                self._fired = True
            if self._fired and idle < 5:
                self._fired = False  # 用户动了 → 重新武装，下轮再倒计时
            scr = f"{remain//60:02d}:{remain%60:02d}"

        # GPU 段：各字段定宽，缺哪个 n/a 哪个（macOS 已知限制，占位不改宽）
        if gpu:
            util, mu, mt, temp = gpu
            g_util = f"GPU {util:3d}%" if util is not None else "GPU  n/a"
            if mu is not None and mt:
                g_mem = f"  {mu/1024:4.1f}/{mt/1024:.0f}G"
            else:
                g_mem = "     n/a"
            g_temp = f"  {temp:2d}°C" if temp is not None else "   n/a"
            line1 = g_util + g_mem + g_temp + netstr + f"   息屏 {scr}"
            vram_pct = (mu / mt * 100) if (mu is not None and mt) else None
            if ((temp is not None and temp >= 85) or
                    (vram_pct is not None and vram_pct >= 92)):
                c1 = FG_CRIT
            elif ((util is not None and util >= 80) or
                  (vram_pct is not None and vram_pct >= 80)):
                c1 = FG_WARN
            else:
                c1 = FG_OK
        else:
            # macOS 上 GPU 整段不可用是常态（非故障）→ 灰色 n/a，别吓人
            line1 = "GPU  n/a" + netstr + f"   息屏 {scr}"
            c1 = FG_DIM

        fanstr = read_fan() or "n/a"  # macOS 无 AWCC → 默认 n/a（保留字段宽度）
        line2 = (f"CPU {cpu:3.0f}%   RAM {ram_used:4.1f}/{ram_gb:.0f}G   FAN {fanstr}"
                 f"   TOK {fmt_num(self._tok_rate)}/min 今日 {fmt_num(self._tok_today)}")

        # 右侧槽位：像素宠物（默认）；pet.py 不可用/关闭时退回随机干劲 Emoji
        use_pet = HAS_PET and self._pet_cfg.get("enabled", True)
        if use_pet:
            self.emo.place_forget()
            slot, trim = self.pet_lbl, 0
        else:
            self.pet_lbl.place_forget()
            slot, trim = self.emo, EMO_TRIM
            tier = max(i for i, (th, _) in enumerate(EMOJI_TIERS) if self._tok_today >= th)
            now = time.time()
            if tier != self._emo_tier or now - self._emo_t > TOK_EMOJI_S:
                self._emo_tier, self._emo_t = tier, now
                self.emo.config(text=random.choice(EMOJI_TIERS[tier][1]))

        # 两行右缘对齐：补空格到最宽行的像素宽，块面整齐
        font = tkfont.Font(font=self.lbl.cget("font"))
        wmax = max(font.measure(l) for l in (line1, line2))
        while font.measure(line1) < wmax:
            line1 += " "
        while font.measure(line2) < wmax:
            line2 += " "

        self.lbl.config(text=line1 + "\n" + line2, fg=c1)
        # 尺寸每 tick 跟内容重算（FAN 位数/网速量级会变宽），两行高度不变
        self.update_idletasks()
        w_text = self.lbl.winfo_reqwidth()
        sw, sh = slot.winfo_reqwidth(), slot.winfo_reqheight()
        w = PADX + w_text + EMO_GAP + sw - trim + PADX
        h = max(self.lbl.winfo_reqheight(), sh) + PADY_TOP + PADY_BOT
        if self._size is None:
            # 首帧定尺寸：放到主屏左下角；之后只改 w/h 不挪窝（用户拖到哪算哪）
            screen_h = self.winfo_screenheight()
            self.geometry(f"{w}x{h}+{MARGIN}+{screen_h - h - MARGIN}")
            self._size = (w, h)
        elif (w, h) != self._size:
            self._size = (w, h)
            self.geometry(f"{w}x{h}")
        self.lbl.place(x=PADX, y=PADY_TOP)
        slot.place(x=PADX + w_text + EMO_GAP, y=(h - sh) // 2)
        try:
            self.attributes("-topmost", True)  # 每轮重新钉置顶（mac 全屏应用会压层）
        except Exception:
            pass
        self.after(REFRESH_MS, self.tick)

# ---- 单实例：fcntl 文件锁（替代 Windows 的 CreateMutexW）----
def acquire_lock():
    """返回持有锁的文件对象 = 本实例拿锁成功；None = 已有实例在跑（调用方应退出）；
    False = 锁文件建不了但照常启动（互斥尽力而为，不挡功能）。文件对象必须全局持有，
    GC 关文件 = 放锁。"""
    try:
        import fcntl
    except Exception:
        return False
    for p in (os.path.join(os.path.expanduser("~"), "Library",
                           "Application Support", "GpuMon.lock"),
              "/tmp/gpumon.lock"):
        try:
            d = os.path.dirname(p)
            if d:
                os.makedirs(d, exist_ok=True)
            f = open(p, "w")
        except Exception:
            continue
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except Exception:
            f.close()
            return None  # 锁被别的实例持有
        try:
            f.write(str(os.getpid()))
            f.flush()
        except Exception:
            pass
        return f
    return False

if __name__ == "__main__":
    # 单实例：双击两次不会开出第二个小窗/第二个托盘图标
    _lock = acquire_lock()
    if _lock is None:
        raise SystemExit
    Mon().mainloop()
