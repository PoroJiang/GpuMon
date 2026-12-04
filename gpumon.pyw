# -*- coding: utf-8 -*-
# GpuMon © 2026 姜老阳 PoroJiang —— 常驻桌面小窗（嵌在主屏任务栏条内、左下角，两行）+ 系统托盘图标
# 行1：GPU%/显存/温度 + VPN ping/下行/上行 + 息屏倒计时  行2：CPU%/内存/风扇转速 + AI Token（每分钟速率+今日总量）
# 行尾右侧：像素宠物（海鸥身+猫头，pet.ini 自选动作），关闭时退回随机干劲 Emoji；Token 源/宠物都在「设置…」窗口里选
# 托盘图标：绿=小窗显示中，灰=小窗已隐藏；左键切换显示/隐藏，右键菜单可设置/息屏/退出
import os, re, sys, time, glob, json, queue, random, sqlite3, threading, traceback
import subprocess, socket, tkinter as tk
import tkinter.font as tkfont
import tkinter.messagebox as msgbox
import ctypes
import ctypes.wintypes
from datetime import date, timedelta
import psutil

try:
    from PIL import Image, ImageDraw
    import pystray
    HAS_TRAY = True
except Exception:
    HAS_TRAY = False

try:
    import pet
    from PIL import ImageTk
    HAS_PET = True
except Exception:
    HAS_PET = False

REFRESH_MS = 2000
TRAY_POLL_MS = 200  # 轮询托盘事件队列（托盘线程只投递事件，Tk 线程执行）
PADX = 6
# 字体行高上沿墨迹缝、下沿空隙按实测校平（2026-12-04 bd=0 后实测）：上下各 6px 视觉等宽
PADY_TOP, PADY_BOT = 2, 4
MARGIN = 2  # 距屏幕左缘的小缝
BG = "#141414"
FG_OK = "#7ec97e"
FG_WARN = "#e8b34b"
FG_CRIT = "#e05c5c"
FG_DIM = "#9aa0a6"
EMO_GAP = 10         # 文本块与右侧 Emoji 的间距
EMO_TRIM = 2         # Emoji 字形墨迹比字格窄，窗口收 2px 让右边距与左边等宽
ICON_OK = (126, 201, 126)   # 托盘图标：绿=显示中
ICON_DIM = (154, 160, 166)  # 托盘图标：灰=已隐藏

IDLE_LIMIT_S = 15 * 60  # 无操作 15 分钟 → 自动息屏；任何鼠标/键盘动作归零重计
FAN_MAX_AGE_S = 15      # fan.txt 超过这么久没更新就显示 n/a

# ---- VPN 网络：ICMP ping（后台线程）+ 隧道口上下行速率 ----
PING_TARGET = "8.8.8.8"   # 经 Clash 隧道测量的链路延迟；要换目标改这里（写 IP）
PING_TIMEOUT_MS = 1500
PING_INTERVAL_S = 2
NET_INTERVAL_S = 2        # 网速采样窗口（跟随 tick）
TUN_NAME_HINTS = ("meta", "clash", "mihomo", "tun", "tap", "wintun", "sing")

HERE = os.path.dirname(os.path.abspath(__file__))
FAN_FILE = os.path.join(HERE, "fan.txt")

# ---- 黑匣子：pythonw 下 tk 回调一抛异常就是无声退出（stderr=None，回溯都打不出来），
# 一切异常先落 gpumon.log 再继续跑；配合计划任务 GpuMonWatch 每 5 分钟自动复活 ----
LOG_FILE = os.path.join(HERE, "gpumon.log")

def log_exc(where):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {where}\n")
            traceback.print_exc(file=f)
            f.write("\n")
    except Exception:
        pass

def _hook(exc_type, exc, tb):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] unhandled/thread\n")
            f.write("".join(traceback.format_exception(exc_type, exc, tb)) + "\n")
    except Exception:
        pass

sys.excepthook = _hook
threading.excepthook = lambda args: _hook(args.exc_type, args.exc_value, args.exc_traceback)

# user32 关键调用必须设 argtypes/restype：句柄被截断/传参错位 → 置顶静默失效（2026-12-05 实测坑）
_user32 = ctypes.windll.user32
_user32.GetParent.argtypes = [ctypes.wintypes.HWND]
_user32.GetParent.restype = ctypes.wintypes.HWND
_user32.SetWindowPos.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.HWND, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.wintypes.UINT]
_user32.SetWindowPos.restype = ctypes.wintypes.BOOL
HWND_TOPMOST = ctypes.wintypes.HWND(-1)
SWP_FLAGS = 0x0001 | 0x0002 | 0x0010   # SWP_NOSIZE|SWP_NOMOVE|SWP_NOACTIVATE

nvidia_smi = r"C:\Windows\System32\nvidia-smi.exe"
if not os.path.exists(nvidia_smi):
    nvidia_smi = "nvidia-smi"

# 部分驱动温度返回带小数(如 50.72)，末列放宽为浮点
GPU_RE = re.compile(r"^\s*(\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\s*$")

def read_gpu():
    try:
        out = subprocess.run(
            [nvidia_smi, "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, creationflags=0x08000000)
        m = GPU_RE.match(out.stdout.splitlines()[0])
        if m:
            a, b, c, t = m.groups()
            return int(a), int(b), int(c), int(round(float(t)))  # util%, mem_used_MB, mem_total_MB, temp_C
    except Exception:
        pass
    return None

def read_fan():
    # 由提权助手 fan_helper.ps1（计划任务 GpuMonFan）写入，形如 "2450 2500"
    try:
        if time.time() - os.path.getmtime(FAN_FILE) > FAN_MAX_AGE_S:
            return None
        with open(FAN_FILE) as f:
            vals = [p for p in f.read().split() if p.isdigit()]
        return "/".join(vals) if vals else None
    except Exception:
        return None

# ---- VPN ping：IcmpSendEcho（不弹窗、不依赖外部 ping.exe），后台线程每 2s 一测 ----
_icmp = ctypes.windll.iphlpapi
_icmp.IcmpCreateFile.restype = ctypes.wintypes.HANDLE
_icmp.IcmpCreateFile.argtypes = []
_icmp.IcmpCloseHandle.argtypes = [ctypes.wintypes.HANDLE]
_icmp.IcmpSendEcho.argtypes = [ctypes.wintypes.HANDLE, ctypes.wintypes.ULONG,
                               ctypes.c_void_p, ctypes.wintypes.USHORT,
                               ctypes.c_void_p, ctypes.c_void_p,
                               ctypes.wintypes.ULONG, ctypes.wintypes.ULONG]
_icmp.IcmpSendEcho.restype = ctypes.wintypes.DWORD

def ping_once(ip=PING_TARGET, timeout_ms=PING_TIMEOUT_MS):
    """返回往返毫秒数；不通返回 None。必须给 Icmp* 设 argtypes/restype，
    否则 64 位句柄被截断成 32 位 → 访问违例崩溃（2026-12-04 实测）。"""
    h = _icmp.IcmpCreateFile()
    if not h or h == ctypes.wintypes.HANDLE(-1).value:
        return None
    req = ctypes.create_string_buffer(b"gpumon" + b"\x00" * 26, 32)
    reply = ctypes.create_string_buffer(256)
    addr = int.from_bytes(socket.inet_aton(ip), "little")
    n = _icmp.IcmpSendEcho(h, addr, req, 32, None, reply, 256, timeout_ms)
    rtt = int.from_bytes(reply.raw[8:10], "little") if n else None
    _icmp.IcmpCloseHandle(h)
    return rtt

def net_counters():
    """上网流量：优先取 TUN/隧道网卡计数（Clash TUN 模式下全部上网流量都过它，
    且不会把 NAS 局域网流量算进来）；没有隧道网卡就退回全部非回环网卡求和。
    返回 (sent, recv) 字节累计。"""
    try:
        per = psutil.net_io_counters(pernic=True)
        total_s = total_r = 0
        for name, c in per.items():
            low = name.lower()
            if "loopback" in low or "回环" in name:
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
WIDGET_CONFIG = os.path.join(HERE, "widget.ini")      # 停靠模式/息屏档位/自由拖动位置

def read_widget_cfg():
    """widget.ini：dock=taskbar|free、idle_minutes=5/10/15/30、pos_x/pos_y（free 模式拖动位置）。"""
    cfg = {"dock": "taskbar", "idle_minutes": 15, "pos_x": None, "pos_y": None}
    try:
        with open(WIDGET_CONFIG, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if "=" not in line:
                    continue
                k, v = (p.strip() for p in line.split("=", 1))
                if k == "dock" and v in ("taskbar", "free"):
                    cfg["dock"] = v
                elif k == "idle_minutes":
                    m = int(float(v))
                    if m in (5, 10, 15, 30):
                        cfg["idle_minutes"] = m
                elif k in ("pos_x", "pos_y"):
                    try:
                        cfg[k] = int(v)
                    except Exception:
                        pass
    except Exception:
        pass
    return cfg

def write_widget_cfg(cfg):
    text = (
        "# GpuMon 窗口与息屏设置（设置窗口保存时自动写入）\n"
        "#\n"
        f"dock = {cfg.get('dock', 'taskbar')}          # taskbar=锁定任务栏条 / free=自由拖动（置顶）\n"
        f"idle_minutes = {cfg.get('idle_minutes', 15)}    # 无操作多少分钟自动息屏（5/10/15/30）\n"
    )
    if cfg.get("pos_x") is not None and cfg.get("pos_y") is not None:
        text += f"pos_x = {cfg['pos_x']}\npos_y = {cfg['pos_y']}\n"
    try:
        with open(WIDGET_CONFIG, "w", encoding="utf-8") as f:
            f.write(text)
        return True
    except Exception:
        return False

def sync_system_display_timeout(minutes):
    """把 Windows 电源计划的“关闭显示器”同步成同一档（用户点名：设置时同步到系统）。"""
    for kind in ("ac", "dc"):
        try:
            subprocess.run(["powercfg", "/change", f"monitor-timeout-{kind}", str(minutes)],
                           capture_output=True, timeout=8, creationflags=0x08000000)
        except Exception:
            log_exc("powercfg")
_tok_file_cache = {}   # jsonl 路径 -> [已解析字节数, 累计 tokens]

PRIVACY_TEXT = (
    "GpuMon 的 Token 统计只读取各家 AI 工具自己记录的“用量数字”：\n\n"
    "· Hermes（state.db 用量表）· Codex / Claude Code（会话日志计数字段）\n"
    "· Gemini CLI / Qwen Code · Cline / Roo / Kilo · OpenCode（会话记录计数字段）\n\n"
    "不读取任何对话内容、代码内容、文件内容；\n"
    "不联网、不上传、不共享任何数据。\n\n"
    "统计哪些软件由你决定：右键菜单「设置…」里勾选。\n\n"
    "GpuMon © 2026 姜老阳 PoroJiang · 小红书/抖音 @野生姜老阳"
)

# 统计源注册表：key = ini 开关名 / label = 设置窗口显示名 / desc = ini 注释
TOKEN_SOURCES = [
    ("hermes",   "Hermes",       "Hermes Agent（state.db 用量表）"),
    ("codex",    "OpenAI Codex", "OpenAI Codex CLI（rollout 用量记录）"),
    ("claude",   "Claude Code",  "Claude Code（会话 JSONL usage）"),
    ("gemini",   "Gemini / Qwen", "Gemini CLI / Qwen Code（会话 JSON 用量）"),
    ("cline",    "Cline / Roo",  "Cline / Roo Code / Kilo（VSCode 插件任务记录）"),
    ("opencode", "OpenCode",     "OpenCode（会话 JSON 用量）"),
]
# 无法本地统计的（纯云端、不落本地用量文件）：Grammarly、Grok/ChatGPT 网页版、Cursor、Copilot

def tok_sources():
    """统计源开关：token_sources.ini 里 key = 1开 0关，改完即时生效。"""
    en = {key: True for key, _, _ in TOKEN_SOURCES}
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
    """Hermes 的 API 用量表。返回 (今日 tokens, 历史累计 tokens)。"""
    db = os.path.join(os.environ.get("LOCALAPPDATA", ""), "hermes", "state.db")
    try:
        con = sqlite3.connect(f"file:{db.replace(chr(92), '/')}?mode=ro", uri=True, timeout=3)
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

# ---- 通用 JSON 用量提取：兼容各家字段名（Gemini/OpenAI/Cline/OpenCode 风格）----
_JSON_CACHE = {}   # 整文件 JSON：path -> [size, mtime, tokens]，没变不重解析

def _usage_pair(d):
    """从一个 dict 取 (input, output)；认不出返回 None。cache 类字段不计（口径统一）。"""
    if not isinstance(d, dict):
        return None
    if "promptTokenCount" in d or "candidatesTokenCount" in d:      # Gemini
        i = int(d.get("promptTokenCount") or 0)
        o = int(d.get("candidatesTokenCount") or 0) + int(d.get("thoughtsTokenCount") or 0)
        return (i, o)
    if "input_tokens" in d or "output_tokens" in d:                 # OpenAI / Codex / Claude
        i = int(d.get("input_tokens") or 0)
        o = int(d.get("output_tokens") or 0)
        r = d.get("reasoning_output_tokens", d.get("reasoning_tokens", 0)) or 0
        return (i, o + int(r))
    if "inputTokens" in d or "outputTokens" in d:                   # Cline 4.x metrics 等
        return (int(d.get("inputTokens") or 0), int(d.get("outputTokens") or 0))
    if "tokensIn" in d or "tokensOut" in d:                         # Cline 旧版
        return (int(d.get("tokensIn") or 0), int(d.get("tokensOut") or 0))
    if isinstance(d.get("tokens"), dict):                           # OpenCode: tokens:{input,output,...}
        t = d["tokens"]
        return (int(t.get("input") or 0),
                int(t.get("output") or 0) + int(t.get("reasoning") or 0))
    return None

def _usage_sum(obj):
    """递归把整个 JSON 里所有用量 dict 加起来。"""
    total = 0
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            pair = _usage_pair(cur)
            if pair:
                total += pair[0] + pair[1]
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return total

def _cline_ui_usage(obj):
    """Cline/Roo 的 ui_messages.json：api_req_started 事件的 text 里藏用量 JSON。"""
    if not isinstance(obj, list):
        return _usage_sum(obj)
    total = 0
    for ev in obj:
        try:
            if isinstance(ev, dict) and ev.get("type") == "say" and ev.get("say") == "api_req_started":
                pair = _usage_pair(json.loads(ev.get("text") or "{}"))
                if pair:
                    total += pair[0] + pair[1]
        except Exception:
            continue
    return total

def _json_file_tokens(path, extract):
    try:
        st = os.stat(path)
        ent = _JSON_CACHE.get(path)
        if ent and ent[0] == st.st_size and ent[1] == st.st_mtime:
            return ent[2]
        with open(path, encoding="utf-8", errors="replace") as f:
            tok = extract(json.load(f))
        _JSON_CACHE[path] = [st.st_size, st.st_mtime, tok]
        return tok
    except Exception:
        return 0

def _tok_json_dirs(bases, today):
    """扫一组目录下的 *.json 会话文件（mtime 两天内的），按 mtime 归今日。"""
    day0 = time.mktime(today.timetuple())
    t_today = t_all = 0
    for base in bases:
        if not base or not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for name in files:
                if not name.endswith(".json"):
                    continue
                p = os.path.join(root, name)
                try:
                    mt = os.path.getmtime(p)
                except Exception:
                    continue
                if mt < day0 - 2 * 86400:
                    continue
                n = _json_file_tokens(p, _usage_sum)
                t_all += n
                if mt >= day0:
                    t_today += n
    return t_today, t_all

def _gemini_dirs():
    home = os.path.expanduser("~")
    return [os.path.join(home, ".gemini", "tmp"),      # Gemini CLI
            os.path.join(home, ".qwen", "tmp")]        # Qwen Code（Gemini 系）

def _opencode_dirs():
    return [os.path.join(os.path.expanduser("~"), ".local", "share", "opencode"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "opencode")]

def _tok_cline(today):
    """Cline / Roo Code / Kilo：VSCode 系 globalStorage 的任务记录 + Cline 4.x 的 ~/.cline。"""
    day0 = time.mktime(today.timetuple())
    bases = []
    for app in ("Code", "Cursor", "VSCodium", "Windsurf", "Trae"):
        for ext in ("saoudrizwan.claude-dev", "rooveterinaryinc.roo-cline",
                    "kilocode.kilo-code", "kilocode.kilo"):
            bases.append(os.path.join(os.environ.get("APPDATA", ""), app, "User",
                                      "globalStorage", ext, "tasks"))
    bases.append(os.path.join(os.path.expanduser("~"), ".cline", "data", "sessions"))
    t_today = t_all = 0
    for base in bases:
        if not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for name in files:
                if not name.endswith(".json"):
                    continue
                p = os.path.join(root, name)
                try:
                    mt = os.path.getmtime(p)
                except Exception:
                    continue
                if mt < day0 - 2 * 86400:
                    continue
                if name == "ui_messages.json":
                    n = _json_file_tokens(p, _cline_ui_usage)
                elif "message" in name:
                    n = _json_file_tokens(p, _usage_sum)   # Cline 4.x *.messages.json
                else:
                    continue
                t_all += n
                if mt >= day0:
                    t_today += n
    return t_today, t_all

def token_scan():
    """返回 (今日 tokens, 累计 tokens)。按 token_sources.ini 开关统计；单家失败不影响其他。"""
    today = date.today()
    since_ts = time.mktime(today.timetuple())
    en = tok_sources()
    fns = {
        "hermes": lambda: _tok_hermes(since_ts),
        "codex": lambda: _tok_codex(today),
        "claude": lambda: _tok_claude(today),
        "gemini": lambda: _tok_json_dirs(_gemini_dirs(), today),
        "cline": lambda: _tok_cline(today),
        "opencode": lambda: _tok_json_dirs(_opencode_dirs(), today),
    }
    t_today = t_all = 0
    for key, _, _ in TOKEN_SOURCES:
        if en.get(key) and key in fns:
            try:
                a, b = fns[key]()
                t_today += a; t_all += b
            except Exception:
                pass
    return t_today, t_all

# ---- 设置窗口：Token 统计源 + 像素宠物（用户点名：不许弹 .ini 文件，给真窗口）----
ACT_LABELS = [("workout", "健身"), ("run", "跑步"), ("lift", "举重"),
              ("badminton", "羽毛球"), ("sport", "跳绳"), ("office", "办公")]

def write_tok_sources(en):
    lines = [
        "# GpuMon Token 统计源开关（1=统计 0=忽略，保存即生效，不用重启）",
        "#",
        "# 隐私承诺：只读取各家 AI 工具自己记录的 token 用量数字，",
        "# 不读取任何对话内容、代码内容、文件内容；不联网、不上传任何数据。",
        "#",
        "# 支持的软件（要加别的软件，跟毛球说一声，加一个解析器就行）：",
    ]
    for key, _label, desc in TOKEN_SOURCES:
        lines.append(f"{key} = {1 if en.get(key, True) else 0}    # {desc}")
    try:
        with open(TOK_CONFIG, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return True
    except Exception:
        return False

class SettingsWin(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("GpuMon 设置")
        self.configure(bg=BG)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        tok = tok_sources()
        pcfg = pet.read_config(PET_CONFIG) if HAS_PET else {
            "enabled": False, "activities": [k for k, _ in ACT_LABELS], "speed": 1.0}
        wcfg = read_widget_cfg()

        f0 = tk.LabelFrame(self, text=" 窗口 / 息屏 ",
                           bg=BG, fg=FG_OK, font=("Consolas", 10, "bold"))
        f0.grid(row=0, column=0, sticky="we", padx=12, pady=(12, 6))
        self.dock_var = tk.StringVar(self, value=wcfg.get("dock", "taskbar"))
        tk.Label(f0, text="停靠", bg=BG, fg=FG_DIM, font=("Consolas", 10)
                 ).grid(row=0, column=0, sticky="w", padx=10, pady=(5, 0))
        tk.Radiobutton(f0, text="锁定任务栏条", variable=self.dock_var, value="taskbar",
                       bg=BG, fg=FG_DIM, selectcolor=BG, activebackground=BG,
                       activeforeground=FG_OK, font=("Consolas", 10)
                       ).grid(row=0, column=1, sticky="w", pady=(5, 0))
        tk.Radiobutton(f0, text="自由拖动（置顶）", variable=self.dock_var, value="free",
                       bg=BG, fg=FG_DIM, selectcolor=BG, activebackground=BG,
                       activeforeground=FG_OK, font=("Consolas", 10)
                       ).grid(row=0, column=2, sticky="w", padx=8, pady=(5, 0))
        self.idle_var = tk.IntVar(self, value=wcfg.get("idle_minutes", 15))
        tk.Label(f0, text="息屏", bg=BG, fg=FG_DIM, font=("Consolas", 10)
                 ).grid(row=1, column=0, sticky="w", padx=10, pady=(2, 0))
        for i, m in enumerate((5, 10, 15, 30)):
            tk.Radiobutton(f0, text=f"{m} 分钟", variable=self.idle_var, value=m,
                           bg=BG, fg=FG_DIM, selectcolor=BG, activebackground=BG,
                           activeforeground=FG_OK, font=("Consolas", 10)
                           ).grid(row=1, column=1 + i, sticky="w", pady=(2, 0))
        tk.Label(f0, text="保存时同步 Windows 电源计划的“关闭显示器”时间", bg=BG, fg=FG_DIM,
                 font=("Consolas", 8)).grid(row=2, column=0, columnspan=5, sticky="w",
                                            padx=10, pady=(0, 5))

        f1 = tk.LabelFrame(self, text=" Token 统计源（只读用量数字，不碰内容） ",
                           bg=BG, fg=FG_OK, font=("Consolas", 10, "bold"))
        f1.grid(row=1, column=0, sticky="we", padx=12, pady=6)
        self.tok_vars = {}
        for i, (key, label, _desc) in enumerate(TOKEN_SOURCES):
            v = tk.IntVar(self, value=1 if tok.get(key, True) else 0)
            self.tok_vars[key] = v
            tk.Checkbutton(f1, text=label, variable=v, bg=BG, fg=FG_DIM, selectcolor=BG,
                           activebackground=BG, activeforeground=FG_OK,
                           font=("Consolas", 10)).grid(row=i // 3, column=i % 3,
                                                       sticky="w", padx=10, pady=2)

        f2 = tk.LabelFrame(self, text=" 像素宠物（10 角色 10 选 1） ",
                           bg=BG, fg=FG_OK, font=("Consolas", 10, "bold"))
        f2.grid(row=2, column=0, sticky="we", padx=12, pady=6)
        self.pet_on = tk.IntVar(self, value=1 if pcfg.get("enabled", True) else 0)
        tk.Checkbutton(f2, text="启用宠物（关掉自动退回随机 emoji）", variable=self.pet_on,
                       bg=BG, fg=FG_DIM, selectcolor=BG, activebackground=BG,
                       activeforeground=FG_OK, font=("Consolas", 10)
                       ).grid(row=0, column=0, columnspan=3, sticky="w", padx=10, pady=(5, 0))
        # 角色 10 选 1
        self._char_by_label = {}
        for k, v in (pet.CHARACTERS.items() if HAS_PET else [("seagull_cat", {"label": "海鸥猫"})]):
            self._char_by_label[v["label"]] = k
        cur_key = pcfg.get("character", "seagull_cat")
        cur_label = next((lb for lb, k in self._char_by_label.items() if k == cur_key), "海鸥猫")
        self.char_label = tk.StringVar(self, value=cur_label)
        tk.Label(f2, text="角色", bg=BG, fg=FG_DIM, font=("Consolas", 10)
                 ).grid(row=1, column=0, sticky="w", padx=10, pady=(4, 0))
        om = tk.OptionMenu(f2, self.char_label, *self._char_by_label.keys())
        om.configure(bg=BG, fg=FG_DIM, activebackground=BG, activeforeground=FG_OK,
                     highlightthickness=0, font=("Consolas", 10))
        om["menu"].configure(bg=BG, fg=FG_DIM, activebackground="#2a2a2a")
        om.grid(row=1, column=1, columnspan=2, sticky="w", padx=8, pady=(4, 0))
        self.act_vars = []
        for i, (key, label) in enumerate(ACT_LABELS):
            v = tk.IntVar(self, value=1 if key in pcfg.get("activities", []) else 0)
            self.act_vars.append((key, v))
            tk.Checkbutton(f2, text=label, variable=v, bg=BG, fg=FG_DIM, selectcolor=BG,
                           activebackground=BG, activeforeground=FG_OK,
                           font=("Consolas", 10)).grid(row=2 + i // 3, column=i % 3, sticky="w", padx=10)
        self.speed = tk.DoubleVar(self, value=float(pcfg.get("speed", 1.0)))
        tk.Label(f2, text="速度", bg=BG, fg=FG_DIM, font=("Consolas", 10)).grid(row=4, column=0, sticky="w", padx=10, pady=(2, 8))
        tk.Scale(f2, from_=0.3, to=3.0, resolution=0.1, orient="horizontal", variable=self.speed,
                 bg=BG, fg=FG_DIM, highlightthickness=0, troughcolor="#2a2a2a", length=200
                 ).grid(row=4, column=1, columnspan=2, sticky="we", pady=(2, 8))

        tk.Label(self, text="GpuMon © 2026 姜老阳 PoroJiang · 小红书/抖音 @野生姜老阳", bg=BG, fg=FG_DIM,
                 font=("Consolas", 9)).grid(row=3, column=0, sticky="w", padx=14, pady=(6, 0))
        bf = tk.Frame(self, bg=BG)
        bf.grid(row=4, column=0, sticky="e", padx=12, pady=(2, 12))
        tk.Button(bf, text="保存", command=self._save, width=8).pack(side="left", padx=4)
        tk.Button(bf, text="取消", command=self.destroy, width=8).pack(side="left")

    def _save(self):
        try:
            # 窗口 / 息屏：写 widget.ini + 同步系统电源计划
            old = read_widget_cfg()
            new_cfg = {"dock": self.dock_var.get(), "idle_minutes": int(self.idle_var.get()),
                       "pos_x": old.get("pos_x"), "pos_y": old.get("pos_y")}
            write_widget_cfg(new_cfg)
            sync_system_display_timeout(new_cfg["idle_minutes"])
            try:
                self.master._wcfg = read_widget_cfg()
                if new_cfg["dock"] == "taskbar":
                    self.master._dock()
            except Exception:
                pass
            write_tok_sources({k: bool(v.get()) for k, v in self.tok_vars.items()})
            acts = [k for k, v in self.act_vars if v.get()]
            if HAS_PET:
                pet.write_config(PET_CONFIG, {
                    "enabled": bool(self.pet_on.get()),
                    "character": self._char_by_label.get(self.char_label.get(), "seagull_cat"),
                    "activities": acts or [k for k, _ in ACT_LABELS],
                    "speed": float(self.speed.get()),
                })
                try:
                    self.master._pet_cfg = pet.read_config(PET_CONFIG)  # 即时生效
                except Exception:
                    pass
        except Exception:
            log_exc("settings_save")
        self.destroy()

# 干劲 Emoji：今日 tokens 越多等级越高，等级内随机换
EMOJI_TIERS = [
    (0,        ("🐣", "🙂", "😌", "🍵")),
    (50_000,   ("😃", "😊", "👋", "☕")),
    (300_000,  ("😄", "💪", "😁", "⚡")),
    (1_000_000, ("🤩", "🚀", "😎", "✨")),
    (5_000_000, ("🔥", "⭐", "🏆", "🎉")),
]


# ---- 息屏倒计时：系统级"最后输入时间"，任何鼠标/键盘动作都会重置 15 分钟 ----
class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]

def idle_seconds():
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
        return None
    now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((now - (lii.dwTime & 0xFFFFFFFF)) & 0xFFFFFFFF) / 1000.0

def screen_off():
    # WM_SYSCOMMAND / SC_MONITORPOWER, 2 = 关显示器（动鼠标即唤醒）
    ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)

# ---- 停靠位：嵌进主屏任务栏条内部、左下角、垂直居中 ----
def work_area():
    r = ctypes.wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA
    return r.left, r.top, r.right, r.bottom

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
                            font=("Consolas", 11, "bold"), justify="left", anchor="nw",
                            bd=0, padx=0, pady=0)
        self.lbl.place(x=PADX, y=PADY_TOP)
        self.emo = tk.Label(self, text="🙂", bg=BG, fg=FG_DIM,
                            font=("Segoe UI Emoji", 13), bd=0, padx=0, pady=0)
        self.pet_lbl = tk.Label(self, bg=BG, bd=0, padx=0, pady=0)
        self.pet_photo = None   # 防 PhotoImage 被 GC
        self._pet_i = 0         # 帧号
        self._pet_act_i = 0     # 动作序号
        self._pet_cfg = pet.read_config(PET_CONFIG) if HAS_PET else {"enabled": False}
        # tk 回调异常默认会在 pythonw 下变成无声退出 → 统一落黑匣子日志
        self.report_callback_exception = lambda *a: log_exc("tk_callback")
        self._settings = None  # 设置窗口（单例）
        self._size = None  # 窗口尺寸跟内容走，不再只量一次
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
        self._wcfg = read_widget_cfg()   # 停靠模式 / 息屏档位
        self._drag_off = None            # 自由拖动模式的抓取偏移
        if self._wcfg.get("dock") == "free" and self._wcfg.get("pos_x") is not None:
            self.geometry(f"+{self._wcfg['pos_x']}+{self._wcfg['pos_y']}")
        for w in (self, self.lbl, self.emo, self.pet_lbl):
            w.bind("<Button-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)
        threading.Thread(target=self._ping_loop, daemon=True).start()
        threading.Thread(target=self._tok_loop, daemon=True).start()
        self.after(200, self._pet_anim)
        self.after(300, self._reassert)
        self.tray = None
        self.bind("<Button-3>", self.menu_up)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="隐藏小窗", command=lambda: self._q.put(("toggle",)))
        self.menu.add_command(label="立即息屏", command=screen_off)
        self.menu.add_command(label="设置…", command=self.open_settings)
        self.menu.add_command(label="隐私说明", command=lambda: self._q.put(("privacy",)))
        self.menu.add_command(label="退出", command=lambda: self._q.put(("quit",)))
        if HAS_TRAY:
            threading.Thread(target=self._tray_main, daemon=True).start()
        self._poll_tray()
        self.tick()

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
                    self.pet_photo = ImageTk.PhotoImage(
                        pet.render(act, self._pet_i % 3, cfg.get("character")))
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
            log_exc("pet_anim")
        finally:
            self.after(ms, self._pet_anim)

    # ---- 托盘图标（独立线程跑消息循环，只往队列投事件，Tk 线程统一执行）----
    def _tray_main(self):
        def on_toggle(icon, item):
            self._q.put(("toggle",))
        def on_screenoff(icon, item):
            self._q.put(("screenoff",))
        def on_quit(icon, item):
            self._q.put(("quit",))
        def on_settings(icon, item):
            self._q.put(("settings",))
        def on_privacy(icon, item):
            self._q.put(("privacy",))
        menu = pystray.Menu(
            pystray.MenuItem(lambda item: "小窗：显示中" if self._shown else "小窗：已隐藏",
                             None, enabled=False),
            pystray.MenuItem(lambda item: "隐藏小窗" if self._shown else "显示小窗",
                             on_toggle, default=True),
            pystray.MenuItem("立即息屏", on_screenoff),
            pystray.MenuItem("设置…", on_settings),
            pystray.MenuItem("隐私说明", on_privacy),
            pystray.MenuItem("退出 GpuMon", on_quit),
        )
        self.tray = pystray.Icon("GpuMon", make_icon(ICON_OK), "GpuMon 监控：显示中", menu)
        self.tray.run()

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
                        self._dock()
                    else:
                        self.withdraw()
                    self._tray_state()
                elif kind == "screenoff":
                    screen_off()
                elif kind == "settings":
                    self.open_settings()
                elif kind == "privacy":
                    msgbox.showinfo("GpuMon 隐私说明", PRIVACY_TEXT)
                elif kind == "quit":
                    self._quit()
                    return
        except queue.Empty:
            pass
        except Exception:
            log_exc("poll_tray")  # 菜单事件处理的异常也不能弄死进程
        self.after(TRAY_POLL_MS, self._poll_tray)

    def _dock(self):
        # 每轮校准：嵌在任务栏条内左下角（任务栏高度/分辨率变了也跟得上）
        if self._wcfg.get("dock") != "taskbar":
            return  # 自由拖动模式：位置归用户管，置顶由 _reassert 每 300ms 保证
        self.update_idletasks()
        wl, wt, wr, wb = work_area()
        screen_h = ctypes.windll.user32.GetSystemMetrics(1)  # SM_CYSCREEN 主屏高
        strip = screen_h - wb  # 任务栏条高度
        h = self.winfo_height()
        if strip >= h + 2:
            dy = wb + (strip - h) // 2  # 垂直居中嵌进任务栏条
        else:
            dy = wb - h - MARGIN  # 任务栏太薄/自动隐藏 → 贴工作区下缘
        dx = wl + MARGIN
        if (self.winfo_x(), self.winfo_y()) != (dx, dy):
            self.geometry(f"+{dx}+{dy}")
        # 强制置顶：全屏游戏/别的 topmost 窗口/点任务栏都会压层级，靠 _reassert 每 300ms 钉回来
        self._raise_topmost()

    def _hwnd(self):
        h = _user32.GetParent(ctypes.wintypes.HWND(self.winfo_id()))
        return h if h else ctypes.wintypes.HWND(self.winfo_id())

    def _raise_topmost(self):
        _user32.SetWindowPos(self._hwnd(), HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS)

    def _reassert(self):
        # 每 300ms 钉回置顶层最前：点任务栏/全屏应用压住也马上浮回来（用户点名"一直存在"）
        try:
            self.attributes("-topmost", True)
            self._raise_topmost()
        except Exception:
            log_exc("reassert")
        self.after(300, self._reassert)

    # ---- 自由拖动（free 模式）：左键拖到任意位置，松手记住位置 ----
    def _drag_start(self, e):
        if self._wcfg.get("dock") != "free":
            return
        self._drag_off = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y())

    def _drag_move(self, e):
        if self._wcfg.get("dock") != "free" or not self._drag_off:
            return
        ox, oy = self._drag_off
        self.geometry(f"+{e.x_root - ox}+{e.y_root - oy}")

    def _drag_end(self, e):
        if self._wcfg.get("dock") != "free" or not self._drag_off:
            return
        self._drag_off = None
        self._wcfg["pos_x"], self._wcfg["pos_y"] = self.winfo_x(), self.winfo_y()
        write_widget_cfg(self._wcfg)

    def menu_up(self, e):
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        except Exception:
            log_exc("menu_up")  # tk_popup 在 Windows 偶发 grab failed，不能让它弄死进程

    def open_settings(self):
        # 设置窗口单例：开着就提到前面，不开新的
        try:
            if self._settings is not None and self._settings.winfo_exists():
                self._settings.lift()
                self._settings.focus_force()
                return
        except Exception:
            pass
        try:
            self._settings = SettingsWin(self)
        except Exception:
            log_exc("open_settings")

    def tick(self):
        # 全壳防崩：任何异常落日志后继续跑，绝不无声退出（pythonw 下裸异常=进程直接消失）
        try:
            self._tick_impl()
        except Exception:
            log_exc("tick")
        finally:
            self.after(REFRESH_MS, self.tick)

    def _tick_impl(self):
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

        # 息屏倒计时：无操作满设定分钟数自动关屏；任何输入立即归零重计（档位在「设置…」里选）
        idle = idle_seconds()
        if idle is None:
            scr = "n/a"
        else:
            limit = int(self._wcfg.get("idle_minutes", 15)) * 60
            remain = max(0, limit - int(idle))
            if idle >= limit and not self._fired:
                screen_off()
                self._fired = True
            if self._fired and idle < 5:
                self._fired = False  # 用户动了 → 重新武装，下轮再倒计时
            scr = f"{remain//60:02d}:{remain%60:02d}"

        if gpu:
            util, mu, mt, temp = gpu
            vram_pct = mu / mt * 100
            line1 = (f"GPU {util:3d}%  {mu/1024:4.1f}/{mt/1024:.0f}G  {temp:2d}°C"
                     + netstr + f"   息屏 {scr}")
            if vram_pct >= 92 or temp >= 85:
                c1 = FG_CRIT
            elif util >= 80 or vram_pct >= 80:
                c1 = FG_WARN
            else:
                c1 = FG_OK
        else:
            line1 = "GPU  n/a" + netstr + f"   息屏 {scr}"
            c1 = FG_CRIT

        fan = read_fan()
        fanstr = fan if fan else "n/a"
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
        # 尺寸跟内容走（FAN 位数/网速量级会变宽），但高度必须留在任务栏条内（用户点名两行）
        self.update_idletasks()
        w_text = self.lbl.winfo_reqwidth()
        sw, sh = slot.winfo_reqwidth(), slot.winfo_reqheight()
        w = PADX + w_text + EMO_GAP + sw - trim + PADX
        h = max(self.lbl.winfo_reqheight(), sh) + PADY_TOP + PADY_BOT
        if (w, h) != self._size:
            self._size = (w, h)
            self.geometry(f"{w}x{h}")
        self.lbl.place(x=PADX, y=PADY_TOP)
        slot.place(x=PADX + w_text + EMO_GAP, y=(h - sh) // 2)
        if self._shown:
            self._dock()

if __name__ == "__main__":
    # 单实例：快捷方式双击两次也不会开出第二个小窗/第二个托盘图标
    ctypes.windll.kernel32.CreateMutexW(None, False, "GpuMon_singleton_mutex")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        raise SystemExit
    Mon().mainloop()
