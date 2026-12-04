# -*- coding: utf-8 -*-
# GpuMon 像素宠物 © 2026 姜老阳 PoroJiang：海鸥身体 + 猫头的像素小人（18x18 逻辑像素、2x 最近邻放大）
# 动作滚动：workout 健身 / run 跑步 / lift 举重 / badminton 羽毛球 / sport 跳绳 / office 办公
# 纯画图模块：不联网、不读任何个人信息（隐私承诺与 GpuMon 一致）
from PIL import Image, ImageDraw

GRID = 18
SCALE = 2

BASE_PALETTE = {
    "head":    (245, 194, 107, 255),   # 头部主色
    "head_dk": (214, 158,  74, 255),   # 头部暗部/纹路
    "body":    (242, 242, 242, 255),   # 身体
    "shade":   (206, 206, 206, 255),   # 肚子
    "wing":    (154, 160, 166, 255),   # 翅/尾
    "foot":    (232, 163,  61, 255),   # 脚蹼/嘴/鼻
    "dark":    ( 43,  43,  43, 255),
    "metal":   (122, 126, 132, 255),   # 器械
    "rope":    (232, 179,  75, 255),
    "white":   (252, 252, 252, 255),
    "accent":  (220,  60,  50, 255),   # 点缀色（鸡冠/机器人眼等）
}
C = dict(BASE_PALETTE)   # 当前生效配色（render 时按角色重绑）

def _px(d, x, y, w=1, h=1, c="dark"):
    """画一个像素块（允许轻微出格，自动裁到 18x18 画布内）。"""
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(GRID, x + w), min(GRID, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    d.rectangle([x0, y0, x1 - 1, y1 - 1], fill=C[c])

# ---- 角色头雕（10 种）：同一骨架换头换色，6 个动作全通用 ----
def _eyes(d, dy, y=4, color="dark"):
    _px(d, 6, y + dy, 2, 2, color)
    _px(d, 10, y + dy, 2, 2, color)
    if color == "dark":
        _px(d, 6, y + dy, 1, 1, "white")
        _px(d, 10, y + dy, 1, 1, "white")

def _head_cat(d, dy=0):        # 海鸥猫：尖耳 + 胡须
    _px(d, 4, 0 + dy, 2, 3, "head")
    _px(d, 12, 0 + dy, 2, 3, "head")
    _px(d, 4, 1 + dy, 1, 1, "head_dk")
    _px(d, 13, 1 + dy, 1, 1, "head_dk")
    _px(d, 5, 2 + dy, 8, 6, "head")
    _px(d, 5, 7 + dy, 8, 1, "head_dk")
    _eyes(d, dy)
    _px(d, 8, 6 + dy, 2, 1, "foot")
    for x, y in ((3, 5), (14, 5), (3, 6), (14, 6)):
        _px(d, x, y + dy, 1, 1, "head_dk")

def _head_orange(d, dy=0):     # 大橘猫：圆耳 + 粗虎纹
    _px(d, 4, 1 + dy, 2, 2, "head")
    _px(d, 12, 1 + dy, 2, 2, "head")
    _px(d, 5, 2 + dy, 8, 6, "head")
    _px(d, 5, 7 + dy, 8, 1, "head_dk")
    _px(d, 6, 2 + dy, 2, 1, "head_dk")
    _px(d, 10, 2 + dy, 2, 1, "head_dk")
    _px(d, 8, 3 + dy, 1, 1, "head_dk")
    _eyes(d, dy)
    _px(d, 8, 6 + dy, 2, 1, "foot")

def _head_robot(d, dy=0):      # 铁皮机器人：天线 + 扫描嘴
    _px(d, 8, 0 + dy, 1, 2, "metal")
    _px(d, 8, 0 + dy, 1, 1, "accent")
    _px(d, 5, 2 + dy, 8, 6, "head")
    _px(d, 5, 2 + dy, 8, 1, "head_dk")
    _eyes(d, dy, color="accent")
    _px(d, 7, 6 + dy, 4, 1, "dark")

def _head_duck(d, dy=0):       # 战斗鸭：呆毛 + 超宽大扁嘴
    _px(d, 8, 0 + dy, 1, 1, "head_dk")
    _px(d, 5, 1 + dy, 8, 6, "head")
    _eyes(d, dy, y=3)
    _px(d, 3, 5 + dy, 12, 2, "foot")
    _px(d, 3, 7 + dy, 12, 1, "head_dk")

def _head_dino(d, dy=0):       # 小恐龙：头冠刺 + 牙齿笑
    _px(d, 5, 1 + dy, 1, 1, "head_dk")
    _px(d, 8, 0 + dy, 1, 1, "head_dk")
    _px(d, 11, 1 + dy, 1, 1, "head_dk")
    _px(d, 5, 2 + dy, 8, 6, "head")
    _eyes(d, dy)
    _px(d, 7, 6 + dy, 5, 1, "dark")
    _px(d, 8, 6 + dy, 1, 1, "white")
    _px(d, 10, 6 + dy, 1, 1, "white")

def _head_ghost(d, dy=0):      # 小幽灵：波浪下摆 + 空洞眼
    _px(d, 5, 2 + dy, 8, 5, "head")
    for x in (5, 8, 11):
        _px(d, x, 7 + dy, 1, 1, "head")
    _px(d, 6, 3 + dy, 2, 3, "dark")
    _px(d, 10, 3 + dy, 2, 3, "dark")

def _head_panda(d, dy=0):      # 功夫熊猫：大黑耳朵 + 大黑眼圈
    _px(d, 4, 0 + dy, 2, 3, "dark")
    _px(d, 12, 0 + dy, 2, 3, "dark")
    _px(d, 5, 2 + dy, 8, 6, "head")
    _px(d, 4, 3 + dy, 3, 3, "dark")
    _px(d, 11, 3 + dy, 3, 3, "dark")
    _px(d, 5, 4 + dy, 1, 1, "white")
    _px(d, 12, 4 + dy, 1, 1, "white")
    _px(d, 8, 6 + dy, 2, 1, "dark")

def _head_astro(d, dy=0):      # 太空人：头盔 + 面罩反光
    _px(d, 5, 2 + dy, 8, 6, "white")
    _px(d, 5, 2 + dy, 8, 1, "head_dk")
    _px(d, 6, 3 + dy, 6, 3, "dark")
    _px(d, 7, 3 + dy, 1, 1, "accent")
    _px(d, 5, 7 + dy, 8, 1, "head_dk")

def _head_shark(d, dy=0):      # 鲨鱼辣椒：头鳍 + 锯齿牙
    _px(d, 8, 0 + dy, 2, 2, "head_dk")
    _px(d, 5, 2 + dy, 8, 6, "head")
    _eyes(d, dy)
    _px(d, 6, 6 + dy, 7, 1, "dark")
    for x in (7, 9, 11):
        _px(d, x, 6 + dy, 1, 1, "white")

def _head_chicken(d, dy=0):    # 战斗鸡：红鸡冠 + 垂肉
    _px(d, 5, 0 + dy, 6, 1, "accent")
    _px(d, 6, 1 + dy, 1, 1, "accent")
    _px(d, 9, 1 + dy, 1, 1, "accent")
    _px(d, 5, 2 + dy, 8, 6, "head")
    _eyes(d, dy)
    _px(d, 7, 5 + dy, 3, 2, "foot")
    _px(d, 8, 7 + dy, 1, 1, "accent")

def _extra_dino(d, bob):       # 背脊刺
    _px(d, 11, 8 + bob, 1, 1, "head_dk")
    _px(d, 13, 10 + bob, 1, 1, "head_dk")

def _extra_shark(d, bob):      # 后背鳍
    _px(d, 11, 8 + bob, 2, 3, "head_dk")

def _extra_orange(d, bob):     # 橘猫虎纹尾巴
    _px(d, 13, 11 + bob, 1, 1, "head_dk")
    _px(d, 15, 11 + bob, 1, 1, "head_dk")

_HEADS = {
    "cat": _head_cat, "orange": _head_orange, "robot": _head_robot,
    "duck": _head_duck, "dino": _head_dino, "ghost": _head_ghost,
    "panda": _head_panda, "astro": _head_astro, "shark": _head_shark,
    "chicken": _head_chicken,
}

# 10 个角色（10 选 1）：配色覆盖 + 头雕风格 + 可选背饰
CHARACTERS = {
    "seagull_cat": {"label": "海鸥猫", "style": "cat", "palette": {}},
    "big_orange":  {"label": "大橘猫", "style": "orange", "extra": _extra_orange,
                    "palette": {"head": (242, 178, 88, 255), "head_dk": (168, 116, 52, 255),
                                "body": (238, 172, 78, 255), "shade": (214, 142, 60, 255),
                                "wing": (196, 132, 58, 255)}},
    "robot":       {"label": "铁皮机器人", "style": "robot",
                    "palette": {"head": (150, 156, 164, 255), "head_dk": (112, 118, 126, 255),
                                "body": (172, 178, 186, 255), "shade": (142, 148, 156, 255),
                                "wing": (112, 118, 126, 255), "foot": (122, 126, 132, 255),
                                "accent": (90, 205, 255, 255)}},
    "duck":        {"label": "战斗鸭", "style": "duck",
                    "palette": {"head": (250, 212, 88, 255), "head_dk": (222, 184, 66, 255),
                                "body": (250, 212, 88, 255), "shade": (230, 190, 70, 255),
                                "wing": (216, 178, 62, 255), "foot": (240, 150, 40, 255)}},
    "dino":        {"label": "小恐龙", "style": "dino", "extra": _extra_dino,
                    "palette": {"head": (120, 192, 110, 255), "head_dk": (86, 158, 82, 255),
                                "body": (120, 192, 110, 255), "shade": (96, 168, 92, 255),
                                "wing": (86, 158, 82, 255)}},
    "ghost":       {"label": "小幽灵", "style": "ghost",
                    "palette": {"head": (226, 233, 248, 255), "head_dk": (186, 198, 226, 255),
                                "body": (226, 233, 248, 255), "shade": (198, 208, 232, 255),
                                "wing": (186, 198, 226, 255), "foot": (150, 165, 200, 255)}},
    "panda":       {"label": "功夫熊猫", "style": "panda",
                    "palette": {"head": (248, 248, 248, 255), "head_dk": (43, 43, 43, 255),
                                "body": (248, 248, 248, 255), "shade": (216, 216, 216, 255),
                                "wing": (43, 43, 43, 255), "foot": (43, 43, 43, 255)}},
    "astronaut":   {"label": "太空人", "style": "astro",
                    "palette": {"head": (246, 248, 252, 255), "head_dk": (196, 204, 218, 255),
                                "body": (246, 248, 252, 255), "shade": (210, 218, 232, 255),
                                "wing": (186, 196, 212, 255), "foot": (122, 126, 132, 255),
                                "accent": (90, 205, 255, 255)}},
    "shark":       {"label": "鲨鱼辣椒", "style": "shark", "extra": _extra_shark,
                    "palette": {"head": (122, 152, 180, 255), "head_dk": (88, 118, 148, 255),
                                "body": (122, 152, 180, 255), "shade": (196, 214, 230, 255),
                                "wing": (100, 130, 158, 255), "foot": (196, 214, 230, 255)}},
    "chicken":     {"label": "战斗鸡", "style": "chicken",
                    "palette": {"head": (250, 250, 250, 255), "head_dk": (216, 216, 216, 255),
                                "body": (250, 250, 250, 255), "shade": (222, 222, 222, 255),
                                "wing": (206, 206, 206, 255), "foot": (240, 150, 40, 255),
                                "accent": (222, 62, 52, 255)}},
}
CH = CHARACTERS["seagull_cat"]   # 当前角色（render 时重绑）

def _head(d, dy=0):
    _HEADS.get(CH.get("style", "cat"), _head_cat)(d, dy)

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
    extra = CH.get("extra")                            # 背饰（背鳍/脊刺等）
    if extra:
        extra(d, bob)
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

def render(activity, frame, character=None):
    """画一帧，返回 36x36 RGBA PIL Image（2x 像素风放大）。character = CHARACTERS 的键。"""
    global C, CH
    CH = CHARACTERS.get(character or "seagull_cat", CHARACTERS["seagull_cat"])
    C = dict(BASE_PALETTE)
    C.update(CH.get("palette", {}))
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
        "# 角色（10 选 1）：seagull_cat 海鸥猫 / big_orange 大橘猫 / robot 铁皮机器人 / duck 战斗鸭 /\n"
        "#   dino 小恐龙 / ghost 小幽灵 / panda 功夫熊猫 / astronaut 太空人 / shark 鲨鱼辣椒 / chicken 战斗鸡\n"
        f"character = {cfg.get('character', 'seagull_cat')}\n"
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
    """pet.ini：enabled 1/0、character 角色、activities 动作列表、speed 倍率。读失败给默认值。"""
    cfg = {"enabled": True, "character": "seagull_cat",
           "activities": list(DEFAULT_ACTIVITIES), "speed": 1.0}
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
                elif k == "character":
                    if v in CHARACTERS:
                        cfg["character"] = v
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
