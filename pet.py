# -*- coding: utf-8 -*-
# GpuMon 像素宠物 © 2026 姜老阳 PoroJiang：海鸥身体 + 猫头的像素小人（18x18 逻辑像素、2x 最近邻放大）
# 动作滚动：workout 健身 / run 跑步 / lift 举重 / badminton 羽毛球 / sport 跳绳 / office 办公
# 纯画图模块：不联网、不读任何个人信息（隐私承诺与 GpuMon 一致）
from PIL import Image, ImageDraw

GRID = 18
SCALE = 2

C = {
    "head":    (245, 194, 107, 255),   # 橘猫头
    "head_dk": (214, 158,  74, 255),
    "body":    (242, 242, 242, 255),   # 海鸥白
    "shade":   (214, 214, 214, 255),
    "wing":    (154, 160, 166, 255),   # 灰翅/尾
    "foot":    (232, 163,  61, 255),   # 橙脚蹼/鼻子
    "dark":    ( 43,  43,  43, 255),
    "metal":   (122, 126, 132, 255),   # 器械
    "rope":    (232, 179,  75, 255),
    "white":   (250, 250, 250, 255),
}

def _px(d, x, y, w=1, h=1, c="dark"):
    """画一个像素块（允许轻微出格，自动裁到 18x18 画布内）。"""
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(GRID, x + w), min(GRID, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    d.rectangle([x0, y0, x1 - 1, y1 - 1], fill=C[c])

def _head(d, dy=0):
    # 耳（2x3 带深色内耳）
    _px(d, 4, 0 + dy, 2, 3, "head")
    _px(d, 12, 0 + dy, 2, 3, "head")
    _px(d, 4, 1 + dy, 1, 1, "head_dk")
    _px(d, 13, 1 + dy, 1, 1, "head_dk")
    # 脸 + 下颌影
    _px(d, 5, 2 + dy, 8, 6, "head")
    _px(d, 5, 7 + dy, 8, 1, "head_dk")
    # 眼（带白色高光）
    _px(d, 6, 4 + dy, 2, 2, "dark")
    _px(d, 10, 4 + dy, 2, 2, "dark")
    _px(d, 6, 4 + dy, 1, 1, "white")
    _px(d, 10, 4 + dy, 1, 1, "white")
    # 鼻 + 胡须
    _px(d, 8, 6 + dy, 2, 1, "foot")
    _px(d, 3, 5 + dy, 1, 1, "head_dk")
    _px(d, 14, 5 + dy, 1, 1, "head_dk")
    _px(d, 3, 6 + dy, 1, 1, "head_dk")
    _px(d, 14, 6 + dy, 1, 1, "head_dk")

def _base(d, bob=0, legs=(0, 0), wing_l=(3, 9), wing_r=(13, 9), head_dy=0):
    """通用身体：尾、腿、身体、双翅、猫头。bob>0 = 整体下沉。"""
    _px(d, 12, 11 + bob, 4, 2, "wing")               # 尾
    ll, lr = legs
    _px(d, 7 + ll, 15 + bob, 2, 1, "foot")           # 左腿
    _px(d, 6 + ll, 16 + bob, 3, 1, "foot")           # 左脚蹼
    _px(d, 10 + lr, 15 + bob, 2, 1, "foot")          # 右腿
    _px(d, 10 + lr, 16 + bob, 3, 1, "foot")          # 右脚蹼
    _px(d, 5, 9 + bob, 8, 6, "body")                 # 身体
    _px(d, 6, 12 + bob, 6, 3, "shade")               # 肚子
    _px(d, wing_l[0], wing_l[1] + bob, 2, 4, "wing")  # 左翅
    _px(d, wing_r[0], wing_r[1] + bob, 2, 4, "wing")  # 右翅
    _head(d, head_dy)

# ---- 六个动作（f = 帧号，动画循环 0,1,2；帧间差异刻意拉大，动作要一眼可读）----

def _workout(d, f):        # 健身：双手哑铃弯举（放下/举起两态）+ 汗珠
    up = f % 2
    wy = 7 if up else 12
    _base(d, bob=1 if up else 0, wing_l=(3, wy), wing_r=(13, wy))
    for x in (1, 15):
        _px(d, x, wy + 2, 1, 1, "metal")   # 杠
        _px(d, x, wy + 3, 2, 2, "dark")    # 铃片
    _px(d, 14 - 12 * up, 2 + (f % 2), 1, 1, "white")   # 汗珠

def _run(d, f):            # 跑步：大步幅交替 + 摆臂 + 速度线
    legs = [(-3, 3), (0, 0), (3, -3)][f % 3]
    bob = [0, 2, 0][f % 3]
    wl = [(3, 7), (3, 11), (3, 7)][f % 3]
    wr = [(13, 11), (13, 7), (13, 11)][f % 3]
    _base(d, bob=bob, legs=legs, wing_l=wl, wing_r=wr, head_dy=[0, 1, 0][f % 3])
    _px(d, 0, 9, 2, 1, "wing")
    _px(d, 1, 12, 2, 1, "wing")
    _px(d, 0, 15, 1, 1, "wing")

def _lift(d, f):           # 举重：杠铃过顶 ↔ 胸前，杠片粗
    up = f % 2
    by = 1 if up else 9
    wy = 5 if up else 8
    _base(d, wing_l=(3, wy), wing_r=(13, wy))
    _px(d, 3, by, 12, 1, "metal")        # 杠
    _px(d, 1, by - 1, 2, 3, "dark")      # 左片
    _px(d, 15, by - 1, 2, 3, "dark")     # 右片
    _px(d, 0, by, 1, 1, "metal")
    _px(d, 17, by, 1, 1, "metal")

def _badminton(d, f):      # 羽毛球：高举 → 挥中 → 随挥，球三段轨迹
    ry = [6, 9, 12][f % 3]
    _base(d, wing_l=(3, 10), wing_r=(13, ry))
    _px(d, 14, ry - 2, 1, 4, "metal")     # 拍柄
    _px(d, 13, ry - 6, 4, 4, "dark")      # 拍框
    _px(d, 14, ry - 5, 2, 2, "white")     # 拍面
    sx, sy = [(16, 2), (15, 5), (16, 9)][f % 3]
    _px(d, sx, sy, 1, 1, "white")         # 球
    _px(d, sx, sy + 1, 1, 1, "shade")     # 羽毛
    if f % 3 == 1:                        # 击球火花（围着球）
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (1, 1)):
            _px(d, 15 + dx, 4 + dy, 1, 1, "foot")

def _sport(d, f):          # 跳绳：跳起（绳在脚下）↔ 落下（绳过顶），身体弹跳
    up = f % 2
    bob = -1 if up else 1
    _base(d, bob=bob, legs=(0, 0), wing_l=(3, 10), wing_r=(13, 10), head_dy=bob)
    if up:
        _px(d, 1, 16, 2, 1, "rope")
        _px(d, 15, 16, 2, 1, "rope")
        _px(d, 3, 17, 12, 1, "rope")
    else:
        _px(d, 1, 1, 2, 1, "rope")
        _px(d, 15, 1, 2, 1, "rope")
        _px(d, 3, 0, 12, 1, "rope")
        _px(d, 3, 17, 2, 1, "shade")      # 落地尘土
        _px(d, 13, 17, 2, 1, "shade")

def _office(d, f):         # 办公：左右翅交替敲键盘 + 脑袋一点一点 + 咖啡杯
    tap = f % 2
    _base(d, head_dy=tap, wing_l=(4, 11 + tap), wing_r=(12, 12 - tap))
    _px(d, 3, 15, 12, 2, "metal")         # 键盘
    for kx in range(4, 14, 2):
        _px(d, kx, 15, 1, 1, "shade")     # 键帽
    for kx in range(5, 13, 2):
        _px(d, kx, 16, 1, 1, "shade")
    _px(d, 0, 13, 2, 2, "white")          # 咖啡杯
    _px(d, 2, 13, 1, 1, "metal")          # 杯把
    _px(d, 0, 12 - (f % 2), 1, 1, "shade")  # 热气

ACTIVITIES = {
    "workout": _workout, "run": _run, "lift": _lift,
    "badminton": _badminton, "sport": _sport, "office": _office,
}
DEFAULT_ACTIVITIES = ["workout", "run", "lift", "badminton", "sport", "office"]

def render(activity, frame):
    """画一帧，返回 36x36 RGBA PIL Image（2x 像素风放大）。"""
    img = Image.new("RGBA", (GRID, GRID), (0, 0, 0, 0))
    fn = ACTIVITIES.get(activity, _workout)
    fn(ImageDraw.Draw(img), frame % 3)
    return img.resize((GRID * SCALE, GRID * SCALE), Image.NEAREST)

def write_config(path, cfg):
    """把设置写回 pet.ini（保持人类可读格式，设置窗口用）。"""
    acts = ", ".join(a for a in (cfg.get("activities") or DEFAULT_ACTIVITIES) if a in ACTIVITIES)
    text = (
        "# GpuMon 像素宠物设置（保存即生效，不用重启）\n"
        "# 角色：海鸥身体 + 猫头的像素小人，在小窗右侧滚动做动作\n"
        "#\n"
        "# 隐私承诺：宠物只是一张本地画出来的像素图，不联网、不读任何信息。\n"
        "#\n"
        f"enabled = {1 if cfg.get('enabled', True) else 0}\n"
        "# 参与滚动的动作（可删减排序）：\n"
        "#   workout 健身 / run 跑步 / lift 举重 / badminton 羽毛球 / sport 跳绳 / office 办公\n"
        f"activities = {acts}\n"
        "# 播放速度倍率（0.3 ~ 3.0）\n"
        f"speed = {float(cfg.get('speed', 1.0)):.1f}\n"
    )
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return True
    except Exception:
        return False

def read_config(path):
    """pet.ini：enabled 1/0、activities 动作列表、speed 倍率。读失败给默认值。"""
    cfg = {"enabled": True, "activities": list(DEFAULT_ACTIVITIES), "speed": 1.0}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if "=" not in line:
                    continue
                k, v = (p.strip() for p in line.split("=", 1))
                k = k.lower()
                if k == "enabled":
                    cfg["enabled"] = v.lower() in ("1", "true", "yes", "on")
                elif k == "activities":
                    acts = [a.strip() for a in v.split(",") if a.strip() in ACTIVITIES]
                    if acts:
                        cfg["activities"] = acts
                elif k == "speed":
                    try:
                        cfg["speed"] = max(0.3, min(3.0, float(v)))
                    except Exception:
                        pass
    except Exception:
        pass
    return cfg
