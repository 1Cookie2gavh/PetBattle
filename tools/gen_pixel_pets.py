"""Generate pixel-art pet sprites and animations for PetBattle v1.4.3.

v1.4.3 规格（取代 v1.4.2 的不透明彩色工作流）：
  * 原生逻辑网格 60x60，4x 最近邻放大 -> 240x240，无抗锯齿。
  * 透明背景：背景像素 alpha=0，主体像素 alpha=255，绝不合成底色背景块。
  * 静态图 PNG：RGBA 模式，240x240，透明背景。
  * GIF：P 模式 + 共享调色板 + transparency=0 + disposal=2；
    背景索引 0（alpha=0），主体索引 1..N（alpha=255）。
  * 1px 深色轮廓 + 内部至少 3 阶色差（亮部/主色/暗部）。
  * 19 只宠物（pet_i 坚果墙已删除），其中 5 只方向性角色额外生成镜像资源。
  * 每只：静态 PNG + 待机 GIF + attack(6)/defend(5)/charge(6) 动作 GIF。
  * 导出后逐帧自检（尺寸/模式/透明背景/主体/彩色像素/镜像一致性）。

输出（全部相对 __file__）：
  assets/pets/pet_X.png            静态图（RGBA，透明背景，240x240）
  assets/pets/pet_X_idle.gif       待机循环（透明背景）
  assets/pets/anim/pet_X_attack.gif / _defend.gif / _charge.gif
  方向性角色额外：
  assets/pets/pet_X_mirror.png / pet_X_mirror_idle.gif
  assets/pets/anim/pet_X_mirror_attack.gif / _defend.gif / _charge.gif
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from PIL import Image, ImageDraw

N = 60
SCALE = 4
OUT = N * SCALE          # 240
CANVAS = 240

HEX = re.compile(r"#[0-9A-Fa-f]{6}\Z")
REQUIRED_KEYS = ("out", "main", "dark", "light", "white", "eye")


def rgb(v: str) -> tuple[int, int, int]:
    if not HEX.match(v or ""):
        raise ValueError(f"非法颜色 {v!r}（必须 #RRGGBB）")
    return (int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16))


def set_palette(name: str, colors: dict[str, str]) -> dict[str, str]:
    """锁定调色板：每个颜色显式 #RRGGBB；至少 6 色且含必需键。"""
    for key, val in colors.items():
        if not HEX.match(val or ""):
            raise ValueError(f"调色板 {name}.{key}={val!r} 非法")
    for key in REQUIRED_KEYS:
        if key not in colors:
            raise ValueError(f"调色板 {name} 缺少必需颜色 {key!r}")
    distinct = set(colors.values())
    if len(distinct) < 6:
        raise ValueError(f"调色板 {name} 只有 {len(distinct)} 个不同颜色，要求至少 6")
    return dict(colors)


# ---------------------------------------------------------------------------
# 调色板
#   v1.4.3 文档给出的 10 只使用精确色值；文档外宠物沿用旧调色板但删掉 bg。
# ---------------------------------------------------------------------------
PALETTES: dict[str, dict[str, str]] = {
    # ---- 宝可梦组 ----
    "pet_a": set_palette("小火龙", dict(  # 文档精确色值
        out="#7E5109", main="#F5A623", dark="#D68910", light="#F8C471",
        belly="#FDE8C8", eye="#2E86C1", white="#FDFEFE", fire1="#FFD93D",
        fire2="#F39C12", fire3="#E74C3C", blush="#F1948A", shade="#C96E0A")),
    "pet_b": set_palette("杰尼龟", dict(  # 文档精确色值
        out="#1B2A33", main="#5DADE2", dark="#2E86C1", light="#AED6F1",
        belly="#F7DC6F", eye="#5D4037", white="#FDFEFE", shell="#A04000",
        shell_dark="#6E2C00", shell_light="#F9E79F", blush="#F1948A",
        shade="#3B7FA8")),
    "pet_c": set_palette("妙蛙草", dict(  # 文档精确色值
        out="#14332A", main="#48C9B0", dark="#1E8449", light="#7FE0CD",
        belly="#EAFAF1", eye="#E74C3C", white="#FDFEFE", spot="#196F3D",
        bud1="#C0392B", bud2="#F1948A", blush="#F5B7B1")),
    "pet_d": set_palette("皮卡丘", dict(  # 沿用旧调色板（已删 bg）
        out="#2B2410", main="#F7DC6F", dark="#D4AC0D", light="#FCF3CF",
        belly="#FFF4CF", eye="#1C1C1C", white="#FDFEFE", cheek="#E74C3C",
        stripe="#B7950B", dark2="#9A7D0A", blush="#F5A3A3", shade="#E5C158")),
    "pet_e": set_palette("胖丁", dict(  # 文档精确色值
        out="#4A2A40", main="#F5B7B1", dark="#E6B0AA", light="#FDEDEC",
        belly="#FDFEFE", eye="#3498DB", white="#FFF9F9", inner="#D7BDE2",
        blush="#F1948A", mouth="#922B21")),
    "pet_f": set_palette("喷火龙", dict(  # 文档精确色值
        out="#2A1810", main="#E67E22", dark="#BA4A00", light="#F5B041",
        belly="#FDEBD0", eye="#2E86C1", white="#FDFEFE", wing="#1ABC9C",
        wing_dark="#117A65", fire1="#FFD93D", fire2="#F39C12",
        fire3="#C0392B", blush="#F1948A")),
    # ---- 植物大战僵尸组 ----
    "pet_g": set_palette("豌豆射手", dict(  # 文档精确色值
        out="#2E4C0D", main="#9CD437", dark="#5B8C1A", light="#C6E86A",
        mouth="#3E6B0E", stem="#6DAE2B", stem_dark="#3E6B0E",
        belly="#D9F0BD", eye="#1C1C1C", white="#FDFEFE", blush="#A9DFBF")),
    "pet_h": set_palette("向日葵", dict(  # 沿用旧调色板（已删 bg）
        out="#3A2A12", main="#C19A4B", dark="#A67C2E", light="#E0BD72",
        belly="#FEF9E7", eye="#5D4037", white="#FDFEFE", petal="#FDF276",
        petal_dark="#F4D03F", stem="#6DAE2B", stem_dark="#4A7A20",
        shade="#B7950B")),
    "pet_j": set_palette("樱桃炸弹", dict(  # 沿用旧调色板（已删 bg）
        out="#2A1010", main="#F04146", dark="#B03A2E", light="#F5A3A3",
        belly="#FADBD8", eye="#1C1C1C", white="#FDFEFE", stem="#6DAE2B",
        leaf="#2ECC71", dark2="#7B241C", light2="#F8BBD0", shade="#922B21")),
    "pet_q": set_palette("寒冰射手", dict(  # 文档精确色值
        out="#1F5A6B", main="#79D7F2", dark="#3A9EBF", light="#D6F3FC",
        ice="#FFFFFF", leaf="#4F9E82", leaf_dark="#2E7D68", mouth="#2E7D9E",
        belly="#C6F0FA", eye="#1C1C1C", white="#FFFFFF", blush="#AED6F1")),
    "pet_r": set_palette("玉米投手", dict(  # 文档精确色值
        out="#6E5310", main="#F4D03F", dark="#B7950B", light="#F9E79F",
        husk="#52BE80", husk_dark="#2E8B57", silk="#A04000", butter="#FFD93D",
        belly="#FDEBD0", eye="#1C1C1C", white="#FDFEFE", blush="#F5B7B1")),
    "pet_s": set_palette("西瓜投手", dict(  # 文档精确色值
        out="#0E3B22", main="#58D68D", dark="#145A32", light="#82E1AA",
        stripe="#1E8449", vine="#196F3D", belly="#A9DFBF", eye="#1C1C1C",
        white="#FDFEFE", blush="#F5B7B1")),
    "pet_t": set_palette("仙人掌", dict(  # 文档精确色值
        out="#0C3D24", main="#27AE60", dark="#145A32", light="#58D68D",
        flower="#F1948A", flower_dark="#C0392B", spike="#FCF3CF",
        belly="#A9DFBF", eye="#1C1C1C", white="#FDFEFE", blush="#F5B7B1")),
    # ---- 奥特曼组（沿用旧调色板，已删 bg）----
    "pet_k": set_palette("奥特曼", dict(
        out="#7F8C8D", main="#D5D8DC", dark="#AEB6BF", light="#FCFCFC",
        belly="#BDC3C7", eye="#F4D03F", white="#FFFFFF", red="#C0392B",
        red_dark="#922B21", timer="#3498DB", glow="#85C1E9", shade="#95A5A6")),
    "pet_l": set_palette("赛文奥特曼", dict(
        out="#7F8C8D", main="#D5D8DC", dark="#AEB6BF", light="#FCFCFC",
        belly="#BDC3C7", eye="#F4D03F", white="#FFFFFF", red="#C0392B",
        red_dark="#922B21", timer="#3498DB", slugger="#E5E7E9", glow="#85C1E9")),
    "pet_m": set_palette("迪迦奥特曼", dict(
        out="#641E16", main="#FCFCFC", dark="#BDC3C7", light="#FFFFFF",
        belly="#E5E7E9", eye="#F4D03F", white="#F4F6F7", red="#B22C3B",
        purple="#7D3C98", purple_dark="#4A235A", timer="#3498DB",
        glow="#85C1E9")),
    # ---- 经典宠物组（沿用旧调色板，已删 bg）----
    "pet_n": set_palette("猫咪", dict(
        out="#7F8C8D", main="#F5B041", dark="#C98220", light="#FFD08A",
        belly="#FDFEFE", eye="#2ECC71", white="#FFFAF0", inner="#F5B7B1",
        stripe="#B9770E", dark2="#A04000", blush="#F1948A", shade="#D35400")),
    "pet_o": set_palette("小狗", dict(
        out="#A04000", main="#F9E79F", dark="#DC7633", light="#FFF3C4",
        belly="#FDEBD0", eye="#1C1C1C", white="#FDFEFE", nose="#5D4037",
        dark2="#BA4A00", light2="#FCF3CF", blush="#F5B7B1")),
    "pet_p": set_palette("小兔子", dict(
        out="#AEB6BF", main="#FDFEFE", dark="#D0C8D0", light="#FFFFFF",
        belly="#FEF9E7", eye="#E74C3C", white="#FFF5F5", inner="#F5B7B1",
        dark2="#BDC3C7", shade2="#E5E7E9", blush="#F1948A", shade="#CACFD2")),
}

# 分组顺序必须如下（pet_i 已删除，新增 pet_q/r/s/t）
PET_GROUPS: dict[str, list[str]] = {
    "宝可梦": ["pet_a", "pet_b", "pet_c", "pet_d", "pet_e", "pet_f"],
    "植物大战僵尸": ["pet_g", "pet_h", "pet_j", "pet_q", "pet_r", "pet_s", "pet_t"],
    "奥特曼": ["pet_k", "pet_l", "pet_m"],
    "经典宠物": ["pet_n", "pet_o", "pet_p"],
}
PET_ORDER: list[str] = [pid for ids in PET_GROUPS.values() for pid in ids]
GROUP_OF: dict[str, str] = {pid: g for g, ids in PET_GROUPS.items() for pid in ids}

# 方向性角色（默认朝右，B 玩家镜像）
MIRROR_IDS = ("pet_g", "pet_q", "pet_r", "pet_s", "pet_t")

IDLE_FRAMES = {"宝可梦": 4, "植物大战僵尸": 3, "奥特曼": 3, "经典宠物": 3}
IDLE_FRAMES_BY_PET = {
    "pet_g": 3, "pet_h": 3, "pet_j": 3, "pet_q": 3, "pet_r": 3, "pet_s": 3, "pet_t": 3,
}

# 角色特征帧循环数（idle 相位）：小火龙火焰 3、杰尼龟头摆 2、妙蛙草呼吸 2、
# 胖丁弹跳 3、喷火龙扇翅 3、豌豆/寒冰发射 2、玉米 3、西瓜下沉 2、仙人掌摇晃 2。
PHASE_COUNT = {
    "pet_a": 3, "pet_b": 2, "pet_c": 2, "pet_d": 2, "pet_e": 3, "pet_f": 3,
    "pet_g": 2, "pet_h": 2, "pet_j": 2, "pet_q": 2, "pet_r": 3, "pet_s": 2, "pet_t": 2,
    "pet_k": 2, "pet_l": 2, "pet_m": 2, "pet_n": 2, "pet_o": 2, "pet_p": 2,
}
# 整体位移（体现摇摆/发射/呼吸/下沉/弹跳）
PHASE_DX = {"pet_b": (0, 1), "pet_g": (0, -2), "pet_q": (0, -2), "pet_t": (-1, 1)}
PHASE_DY = {"pet_c": (0, -1), "pet_e": (0, -1, 0), "pet_s": (0, 2), "pet_r": (0, -1, 0)}


def ordered_colors(p: dict[str, str]) -> list[str]:
    """调色板有序颜色列表（去重），索引 i+1 对应 GIF 调色板第 i+1 项。"""
    seen: list[str] = []
    for v in p.values():
        if v not in seen:
            seen.append(v)
    return seen


# ---------------------------------------------------------------------------
# 绘图原语：1px 轮廓 + 椭圆/多边形/矩形/线，坐标在 60x60 网格
# ---------------------------------------------------------------------------
def cell() -> Image.Image:
    return Image.new("RGBA", (N, N), (0, 0, 0, 0))


def E(d, box, fill, out=None, w=1):
    d.ellipse([int(v) for v in box], fill=fill, outline=out, width=w if out else 1)


def P(d, pts, fill, out=None, w=1):
    d.polygon([(int(x), int(y)) for x, y in pts], fill=fill, outline=out, width=w if out else 1)


def R(d, box, fill, out=None, w=1):
    d.rectangle([int(v) for v in box], fill=fill, outline=out, width=w if out else 1)


def L(d, pts, fill, w=1):
    d.line([(int(x), int(y)) for x, y in pts], fill=fill, width=w)


def arc(d, box, a0, a1, fill, w=1):
    d.arc([int(v) for v in box], a0, a1, fill=fill, width=w)


def eyes(d, p, lx, rx, y, r=3, blink=False, iris=None, w=1):
    ec, wc = p["eye"], p["white"]
    for cx in (lx, rx):
        if blink:
            L(d, [(cx - r, y), (cx + r, y)], ec, 2)
        else:
            E(d, (cx - r, y - r, cx + r, y + r), wc, ec, w)
            ir = max(1, r - 1)
            ic = iris or ec
            E(d, (cx - ir, y - ir + 1, cx + ir, y + ir + 1), ic)
            d.point((cx - ir, y - ir + 1), fill=wc)


def blush(d, p, lx, rx, y):
    col = p.get("blush") or p.get("light")
    for cx in (lx, rx):
        E(d, (cx - 3, y - 1, cx + 3, y + 2), col)


# ---------------------------------------------------------------------------
# 角色图层（坐标 60x60）。phase 控制各角色的特征动画。
# ---------------------------------------------------------------------------
def draw_a(d, p, blink, phase):  # 小火龙：火焰 3 帧跳动，头身比约 1:1
    fy = (0, -2, -1)[phase % 3]
    P(d, [(36, 44), (48, 40), (52, 28), (49, 26), (45, 38), (35, 41)], p["main"], p["out"])
    P(d, [(48, 30 + fy), (47, 18 + fy), (54, 12 + fy), (55, 22 + fy), (52, 30 + fy)],
      p["fire3"], p["out"])
    P(d, [(49, 27 + fy), (49, 19 + fy), (53, 15 + fy), (53, 23 + fy)], p["fire2"])
    P(d, [(50, 24 + fy), (51, 19 + fy), (52, 21 + fy)], p["fire1"])
    E(d, (18, 31, 43, 55), p["main"], p["out"])          # 身体
    E(d, (24, 39, 38, 53), p["belly"])
    E(d, (14, 37, 21, 45), p["main"], p["out"])          # 手 + 爪
    E(d, (40, 37, 47, 45), p["main"], p["out"])
    for cx in (16, 45):
        L(d, [(cx - 1, 45), (cx - 1, 47)], p["out"], 1)
        L(d, [(cx + 1, 45), (cx + 1, 47)], p["out"], 1)
    E(d, (22, 51, 30, 56), p["main"], p["out"])          # 足
    E(d, (34, 51, 42, 56), p["main"], p["out"])
    E(d, (14, 10, 46, 38), p["main"], p["out"])          # 头
    E(d, (18, 14, 30, 26), p["light"])
    E(d, (37, 28, 44, 36), p["dark"])
    eyes(d, p, 24, 36, 24, 3, blink)
    d.point((27, 31), fill=p["out"]); d.point((33, 31), fill=p["out"])
    arc(d, (26, 30, 35, 36), 20, 160, p["out"])
    blush(d, p, 20, 40, 31)


def draw_b(d, p, blink, phase):  # 杰尼龟：龟壳分块 + 浅黄包边（头摆靠 PHASE_DX）
    E(d, (7, 26, 35, 55), p["shell"], p["out"])
    E(d, (9, 28, 33, 53), p["shell_light"])             # 浅黄色包边
    E(d, (11, 30, 31, 51), p["shell"])
    for yy in (34, 42, 50):                              # 分块深色纹理线
        arc(d, (12, 30, 30, 51), 10 + yy // 3, 170 - yy // 3, p["shell_dark"])
    E(d, (21, 32, 45, 55), p["main"], p["out"])
    E(d, (27, 40, 41, 53), p["belly"])
    E(d, (15, 10, 47, 38), p["main"], p["out"])
    E(d, (19, 14, 31, 26), p["light"])
    E(d, (38, 28, 45, 36), p["dark"])
    eyes(d, p, 24, 38, 24, 4, blink, iris=p["eye"])
    blush(d, p, 19, 43, 32)


def draw_c(d, p, blink, phase):  # 妙蛙草：四足着地爬行动物姿态（呼吸靠 PHASE_DY）
    # 背部巨大花苞：底部深红 + 粉色花瓣
    E(d, (5, 5, 28, 27), p["bud2"], p["out"])
    E(d, (9, 9, 22, 22), p["bud1"])
    P(d, [(20, 12), (28, 8), (26, 21), (18, 21)], p["bud2"], p["out"])
    P(d, [(7, 20), (13, 26), (17, 22)], p["dark"], p["out"])  # 托叶
    # 水平躯干 + 四足
    E(d, (14, 32, 48, 50), p["main"], p["out"])
    E(d, (20, 38, 42, 49), p["belly"])
    E(d, (14, 44, 21, 53), p["main"], p["out"])
    E(d, (22, 46, 29, 54), p["main"], p["out"])
    E(d, (36, 46, 43, 54), p["main"], p["out"])
    E(d, (44, 44, 51, 53), p["main"], p["out"])
    for (sx, sy) in ((19, 37), (27, 42), (34, 36)):
        E(d, (sx - 2, sy - 2, sx + 2, sy + 2), p["spot"])
    # 头（低位）
    E(d, (33, 18, 53, 40), p["main"], p["out"])
    E(d, (36, 21, 45, 30), p["light"])
    E(d, (46, 32, 52, 38), p["dark"])
    E(d, (37, 34, 41, 37), p["spot"])
    eyes(d, p, 39, 48, 28, 2, blink, iris=p["eye"])


def draw_d(d, p, blink, phase):  # 皮卡丘
    P(d, [(38, 36), (47, 32), (44, 24), (53, 20), (49, 14), (57, 10), (52, 7),
          (43, 15), (46, 23), (36, 28)], p["main"], p["out"])
    L(d, [(49, 14), (53, 11), (56, 9)], p["light"], 2)
    P(d, [(20, 18), (13, 1), (25, 11)], p["main"], p["out"])
    P(d, [(13, 1), (16, 2), (18, 6)], p["cheek"])
    P(d, [(40, 18), (47, 1), (35, 11)], p["main"], p["out"])
    P(d, [(47, 1), (44, 2), (42, 6)], p["cheek"])
    E(d, (17, 30, 44, 55), p["main"], p["out"])
    E(d, (23, 38, 39, 53), p["belly"])
    E(d, (14, 12, 46, 40), p["main"], p["out"])
    E(d, (18, 16, 30, 28), p["light"])
    E(d, (37, 30, 44, 38), p["dark"])
    for (sx, sy) in ((18, 33), (22, 36), (26, 38)):
        L(d, [(sx - 2, sy), (sx + 2, sy + 2)], p["stripe"], 2)
    eyes(d, p, 24, 36, 25, 3, blink)
    E(d, (16, 30, 24, 37), p["cheek"], p["out"])
    E(d, (36, 30, 44, 37), p["cheek"], p["out"])
    arc(d, (27, 31, 34, 36), 20, 160, p["out"])


def draw_e(d, p, blink, phase):  # 胖丁：卷毛 + 猫耳（弹跳靠 PHASE_DY）
    P(d, [(19, 16), (16, 3), (30, 13)], p["main"], p["out"])
    P(d, [(41, 16), (44, 3), (30, 13)], p["main"], p["out"])
    P(d, [(20, 13), (19, 7), (25, 12)], p["inner"])
    P(d, [(40, 13), (41, 7), (35, 12)], p["inner"])
    E(d, (6, 12, 54, 57), p["main"], p["out"])
    E(d, (8, 14, 52, 55), p["dark"])                    # 暗边体积
    E(d, (12, 18, 32, 36), p["light"])
    arc(d, (26, 9, 35, 18), 200, 340, p["out"], 2)      # 头顶卷毛
    arc(d, (28, 11, 34, 17), 200, 340, p["dark"], 1)
    eyes(d, p, 23, 37, 31, 4, blink, iris=p["eye"])
    E(d, (14, 39, 22, 45), p["blush"])
    E(d, (38, 39, 46, 45), p["blush"])
    E(d, (28, 38, 32, 42), p["mouth"])


def draw_f(d, p, blink, phase):  # 喷火龙：展翅，翅膀 3 帧扇动 + 尾焰
    wy = (0, -3, 2)[phase % 3]
    P(d, [(18, 26), (2, 10 + wy), (3, 32 + wy), (16, 40)], p["wing"], p["out"])
    P(d, [(42, 26), (58, 10 + wy), (57, 32 + wy), (44, 40)], p["wing"], p["out"])
    L(d, [(18, 26), (3, 11 + wy)], p["wing_dark"], 2)
    L(d, [(42, 26), (57, 11 + wy)], p["wing_dark"], 2)
    P(d, [(38, 46), (51, 42), (53, 33), (48, 34), (45, 43), (37, 44)], p["main"], p["out"])
    fy = (0, -2, -1)[phase % 3]
    P(d, [(51, 36 + fy), (49, 22 + fy), (58, 16 + fy), (58, 30 + fy)], p["fire3"], p["out"])
    P(d, [(52, 33 + fy), (51, 24 + fy), (56, 20 + fy), (56, 28 + fy)], p["fire2"])
    P(d, [(53, 29 + fy), (54, 24 + fy), (55, 26 + fy)], p["fire1"])
    E(d, (19, 31, 42, 55), p["main"], p["out"])
    E(d, (25, 39, 38, 53), p["belly"])
    E(d, (16, 13, 44, 40), p["main"], p["out"])
    E(d, (20, 17, 32, 28), p["light"])
    E(d, (37, 30, 43, 37), p["dark"])
    P(d, [(18, 15), (15, 8), (23, 13)], p["main"], p["out"])   # 犄角
    P(d, [(42, 15), (45, 8), (37, 13)], p["main"], p["out"])
    eyes(d, p, 24, 36, 25, 3, blink, iris=p["eye"])
    blush(d, p, 20, 40, 32)


def draw_g(d, p, blink, phase):  # 豌豆射手：横向椭圆炮筒（发射靠 PHASE_DX）
    R(d, (27, 33, 34, 56), p["stem"], p["out"])
    P(d, [(27, 42), (12, 36), (14, 47), (27, 49)], p["stem"], p["out"])
    L(d, [(26, 44), (15, 41)], p["stem_dark"], 1)
    L(d, [(26, 46), (16, 45)], p["stem_dark"], 1)
    P(d, [(34, 40), (49, 35), (47, 47), (34, 47)], p["stem"], p["out"])
    L(d, [(35, 42), (46, 39)], p["stem_dark"], 1)
    L(d, [(35, 44), (45, 43)], p["stem_dark"], 1)
    E(d, (7, 11, 45, 39), p["main"], p["out"])           # 横向椭圆头
    E(d, (11, 15, 26, 30), p["light"])
    E(d, (33, 17, 43, 34), p["dark"])
    E(d, (36, 19, 47, 33), p["mouth"], p["out"])         # 炮筒内
    E(d, (39, 22, 45, 30), p["dark"])
    eyes(d, p, 23, 31, 22, 2, blink)


def draw_h(d, p, blink, phase):  # 向日葵
    R(d, (27, 38, 33, 56), p["stem"], p["out"])
    P(d, [(27, 46), (14, 42), (16, 52), (27, 52)], p["stem"], p["out"])
    P(d, [(33, 44), (46, 41), (44, 51), (33, 50)], p["stem_dark"], p["out"])
    cx, cy = 30, 27
    for k in range(10):
        a = 2 * math.pi * k / 10
        px, py = cx + 17 * math.cos(a), cy + 17 * math.sin(a)
        E(d, (px - 5, py - 5, px + 5, py + 5), p["petal"], p["out"])
        E(d, (px - 4, py - 4, px, py), p["petal_dark"])
    E(d, (15, 13, 45, 42), p["main"], p["out"])
    E(d, (19, 16, 33, 28), p["light"])
    eyes(d, p, 24, 36, 25, 2, blink, iris=p["eye"])
    arc(d, (26, 29, 35, 36), 20, 160, p["eye"], 2)


def draw_j(d, p, blink, phase):  # 樱桃炸弹
    L(d, [(30, 12), (20, 28)], p["stem"], 2)
    L(d, [(30, 12), (40, 26)], p["stem"], 2)
    P(d, [(30, 12), (38, 4), (44, 10), (34, 14)], p["leaf"], p["out"])
    E(d, (5, 27, 29, 51), p["main"], p["out"])
    E(d, (9, 31, 19, 41), p["light"])
    E(d, (20, 40, 27, 48), p["dark2"])
    E(d, (31, 25, 55, 49), p["main"], p["out"])
    E(d, (35, 29, 45, 39), p["light"])
    E(d, (46, 38, 53, 46), p["dark2"])
    eyes(d, p, 13, 23, 39, 2, blink)
    eyes(d, p, 37, 47, 37, 2, blink)


def draw_q(d, p, blink, phase):  # 寒冰射手：冰晶突起 + 寒气发射（PHASE_DX）
    R(d, (27, 33, 34, 56), p["leaf"], p["out"])
    P(d, [(27, 42), (12, 36), (14, 47), (27, 49)], p["leaf"], p["out"])
    L(d, [(26, 44), (15, 41)], p["leaf_dark"], 1)
    P(d, [(34, 40), (49, 35), (47, 47), (34, 47)], p["leaf"], p["out"])
    L(d, [(35, 42), (46, 39)], p["leaf_dark"], 1)
    E(d, (7, 11, 45, 39), p["main"], p["out"])
    E(d, (11, 15, 26, 30), p["light"])
    E(d, (33, 17, 43, 34), p["dark"])
    E(d, (36, 19, 47, 33), p["mouth"], p["out"])
    E(d, (39, 22, 45, 30), p["ice"])
    for (cx, cy) in ((12, 13), (20, 10), (30, 12), (40, 15), (44, 20), (9, 22)):
        d.point((cx, cy), fill=p["ice"])
        d.point((cx, cy + 1), fill=p["ice"])
    eyes(d, p, 23, 31, 22, 2, blink, iris=p["ice"])
    if phase % 2:                                        # 炮口寒气粒子
        for (cx, cy) in ((49, 22), (52, 26), (50, 30)):
            d.point((cx, cy), fill=p["ice"])


def draw_r(d, p, blink, phase):  # 玉米投手：玉米粒网格 + 苞叶 + 玉米须 + 黄油
    P(d, [(18, 30), (8, 34), (12, 46), (20, 44), (17, 39)], p["husk"], p["out"])
    P(d, [(42, 30), (52, 34), (48, 46), (40, 44), (43, 39)], p["husk"], p["out"])
    L(d, [(18, 32), (11, 36)], p["husk_dark"], 1)
    L(d, [(42, 32), (49, 36)], p["husk_dark"], 1)
    E(d, (16, 16, 44, 46), p["main"], p["out"])
    for gy in range(22, 43, 5):                          # 交错玉米粒
        for gx in range(19, 42, 5):
            E(d, (gx, gy, gx + 2, gy + 2), p["dark"])
    E(d, (20, 18, 29, 28), p["light"])
    sw = (-1, 0, 1)[phase % 3]                           # 玉米须晃动
    for sx in (24, 29, 34):
        L(d, [(sx, 16), (sx + sw, 8), (sx + sw + 1, 4)], p["silk"], 1)
    eyes(d, p, 24, 35, 27, 2, blink)
    L(d, [(44, 36), (50, 33)], p["husk"], 3)             # 右手
    E(d, (49, 27, 56, 34), p["butter"], p["out"])        # 黄油
    L(d, [(16, 36), (10, 33)], p["husk"], 3)             # 左手


def draw_s(d, p, blink, phase):  # 西瓜投手：波浪条纹 + 藤蔓（下沉靠 PHASE_DY）
    R(d, (25, 46, 35, 56), p["vine"], p["out"])
    P(d, [(25, 50), (13, 46), (15, 55), (25, 54)], p["vine"], p["out"])
    P(d, [(35, 49), (47, 45), (45, 55), (35, 54)], p["vine"], p["out"])
    E(d, (12, 14, 48, 50), p["main"], p["out"])
    E(d, (16, 18, 27, 28), p["light"])
    for sx in (18, 27, 36, 43):                          # 波浪形深绿条纹
        L(d, [(sx + 1, 17), (sx - 1, 24), (sx + 2, 31), (sx - 1, 38), (sx + 1, 46)],
          p["stripe"], 2)
    arc(d, (27, 5, 35, 15), 180, 360, p["vine"], 2)
    L(d, [(30, 14), (30, 16)], p["vine"], 2)
    eyes(d, p, 23, 36, 30, 3, blink)
    L(d, [(46, 34), (53, 30)], p["vine"], 2)
    E(d, (49, 24, 58, 34), p["main"], p["out"])          # 小西瓜
    L(d, [(53, 25), (52, 33)], p["stripe"], 2)


def draw_t(d, p, blink, phase):  # 仙人掌：圆柱高光 + 尖刺 + 分叉臂 + 粉花（摇晃靠 PHASE_DX）
    E(d, (9, 26, 24, 34), p["main"], p["out"])           # 左臂
    R(d, (12, 28, 15, 31), p["light"])
    E(d, (36, 24, 51, 32), p["main"], p["out"])          # 右臂
    R(d, (45, 26, 48, 29), p["light"])
    E(d, (20, 10, 40, 53), p["main"], p["out"])          # 柱身
    R(d, (24, 14, 28, 49), p["light"])                   # 垂直高光
    R(d, (35, 15, 38, 48), p["dark"])
    for sy in range(16, 50, 5):                          # 尖刺
        d.point((21, sy), fill=p["spike"]); d.point((20, sy + 1), fill=p["spike"])
        d.point((39, sy + 2), fill=p["spike"]); d.point((40, sy + 3), fill=p["spike"])
    for sx in (13, 17, 44, 48):
        d.point((sx, 27), fill=p["spike"]); d.point((sx, 31), fill=p["spike"])
    E(d, (26, 4, 34, 12), p["flower"], p["out"])         # 粉花
    E(d, (29, 6, 32, 10), p["flower_dark"])
    eyes(d, p, 26, 34, 30, 2, blink, iris=p["out"])


def _ultraman(d, p, blink, style):  # 奥特曼三兄妹
    R(d, (20, 40, 26, 55), p["main"], p["out"])
    R(d, (34, 40, 40, 55), p["main"], p["out"])
    R(d, (19, 51, 27, 56), p["out"])
    R(d, (33, 51, 41, 56), p["out"])
    R(d, (8, 26, 14, 43), p["main"], p["out"])
    R(d, (46, 26, 52, 43), p["main"], p["out"])
    E(d, (17, 24, 43, 46), p["main"], p["out"])
    E(d, (17, 25, 43, 31), p["red"])
    E(d, (21, 30, 25, 44), p["red"])
    E(d, (35, 30, 39, 44), p["red"])
    E(d, (27, 33, 33, 40), p["timer"], p["out"])
    E(d, (28, 34, 31, 37), p["glow"])
    if style == "m":
        E(d, (17, 38, 43, 44), p["purple"])
    E(d, (18, 5, 42, 27), p["main"], p["out"])
    E(d, (22, 9, 38, 22), p["light"])
    P(d, [(22, 16), (28, 14), (27, 19), (22, 19)], p["eye"])
    P(d, [(38, 16), (32, 14), (33, 19), (38, 19)], p["eye"])
    if blink:
        R(d, (22, 16, 38, 17), p["main"])
    if style == "k":
        R(d, (29, 7, 31, 14), p["red"])
    elif style == "l":
        P(d, [(30, 3), (34, 8), (30, 13), (26, 8)], p["slugger"], p["out"])
        R(d, (29, 4, 31, 12), p["red_dark"])
    else:
        E(d, (29, 6, 31, 10), p["glow"])


def draw_k(d, p, blink, phase): _ultraman(d, p, blink, "k")
def draw_l(d, p, blink, phase): _ultraman(d, p, blink, "l")
def draw_m(d, p, blink, phase): _ultraman(d, p, blink, "m")


def draw_n(d, p, blink, phase):  # 猫咪
    P(d, [(42, 44), (53, 38), (55, 24), (51, 23), (49, 36), (40, 41)], p["main"], p["out"])
    E(d, (16, 32, 45, 56), p["main"], p["out"])
    E(d, (22, 40, 39, 54), p["belly"])
    E(d, (14, 13, 47, 42), p["main"], p["out"])
    E(d, (18, 17, 32, 29), p["light"])
    E(d, (39, 32, 46, 40), p["dark"])
    P(d, [(16, 18), (14, 5), (26, 14)], p["main"], p["out"])
    P(d, [(45, 18), (47, 5), (35, 14)], p["main"], p["out"])
    P(d, [(18, 15), (17, 9), (23, 14)], p["inner"])
    P(d, [(43, 15), (44, 9), (38, 14)], p["inner"])
    for sx in (22, 29, 36):
        L(d, [(sx, 9), (sx, 13)], p["stripe"], 2)
    eyes(d, p, 24, 38, 28, 3, blink, iris=p["eye"])
    P(d, [(28, 33), (34, 33), (31, 36)], p["inner"])
    arc(d, (28, 35, 34, 39), 20, 160, p["out"])
    blush(d, p, 20, 42, 34)


def draw_o(d, p, blink, phase):  # 小狗
    P(d, [(42, 42), (53, 36), (55, 28), (50, 29), (48, 37), (40, 40)], p["main"], p["out"])
    E(d, (16, 33, 45, 56), p["main"], p["out"])
    E(d, (22, 41, 39, 54), p["belly"])
    E(d, (14, 14, 47, 42), p["main"], p["out"])
    E(d, (18, 18, 32, 29), p["light2"])
    E(d, (39, 32, 46, 40), p["dark"])
    E(d, (7, 14, 17, 32), p["dark"], p["out"])
    E(d, (44, 14, 54, 32), p["dark"], p["out"])
    eyes(d, p, 24, 38, 28, 3, blink)
    E(d, (27, 33, 35, 39), p["nose"], p["out"])
    L(d, [(31, 39), (31, 42)], p["nose"], 1)
    arc(d, (27, 41, 35, 45), 20, 160, p["out"])
    blush(d, p, 19, 43, 34)


def draw_p(d, p, blink, phase):  # 小兔子
    E(d, (17, 0, 24, 24), p["main"], p["out"])
    E(d, (36, 0, 43, 24), p["main"], p["out"])
    E(d, (19, 3, 22, 20), p["inner"])
    E(d, (38, 3, 41, 20), p["inner"])
    E(d, (17, 35, 45, 57), p["main"], p["out"])
    E(d, (38, 41, 50, 51), p["main"], p["out"])
    E(d, (14, 19, 46, 45), p["main"], p["out"])
    E(d, (18, 22, 32, 34), p["light"])
    E(d, (38, 36, 45, 43), p["dark"])
    eyes(d, p, 24, 37, 31, 3, blink, iris=p["eye"])
    P(d, [(28, 36), (34, 36), (31, 39)], p["inner"])
    L(d, [(31, 39), (31, 41)], p["inner"], 1)
    arc(d, (28, 40, 34, 44), 20, 160, p["out"])
    blush(d, p, 19, 42, 36)


DRAW = {
    "pet_a": draw_a, "pet_b": draw_b, "pet_c": draw_c, "pet_d": draw_d,
    "pet_e": draw_e, "pet_f": draw_f, "pet_g": draw_g, "pet_h": draw_h,
    "pet_j": draw_j, "pet_q": draw_q, "pet_r": draw_r, "pet_s": draw_s,
    "pet_t": draw_t, "pet_k": draw_k, "pet_l": draw_l, "pet_m": draw_m,
    "pet_n": draw_n, "pet_o": draw_o, "pet_p": draw_p,
}


# ---------------------------------------------------------------------------
# 动画帧（特效色复用宠物自身调色板，不用默认黑白）
# ---------------------------------------------------------------------------
def shift(img, dx=0, dy=0):
    out = cell()
    out.paste(img, (dx, dy))
    return out


def base(pid, blink=False, phase=0):
    im = cell()
    DRAW[pid](ImageDraw.Draw(im), PALETTES[pid], blink, phase)
    dx = PHASE_DX.get(pid, (0,))[phase % len(PHASE_DX.get(pid, (0,)))]
    dy = PHASE_DY.get(pid, (0,))[phase % len(PHASE_DY.get(pid, (0,)))]
    if dx or dy:
        im = shift(im, dx, dy)
    return im


def idle_frames(pid):
    n = IDLE_FRAMES_BY_PET.get(pid, IDLE_FRAMES[GROUP_OF[pid]])
    frames = []
    for i in range(n):
        phase = i % PHASE_COUNT.get(pid, 2)
        blink = (i == n - 1)              # 末帧眨眼
        frames.append(base(pid, blink=blink, phase=phase))
    return frames


def attack_frames(pid):
    p = PALETTES[pid]
    fx = p["light"]
    offsets = [0, 1, 2, 3, 2, 0]
    frames = []
    for i, dx in enumerate(offsets):
        im = shift(base(pid, False, i % 3), dx, -1 if i in (2, 3) else 0)
        d = ImageDraw.Draw(im)
        if i in (3, 4):                    # 发射特效（复用调色板色）
            for yy in (20, 28, 36):
                L(d, [(46, yy), (57, yy)], fx, 2)
        frames.append(im)
    return frames


def defend_frames(pid):
    p = PALETTES[pid]
    fx = p["light"]
    frames = []
    for i, r in enumerate([6, 12, 18, 24, 28]):  # 5 帧互不相同
        im = base(pid, False, i % 2)
        d = ImageDraw.Draw(im)
        arc(d, (30 - r, 30 - r, 30 + r, 30 + r), 20, 160, fx, 2)
        arc(d, (30 - r, 30 - r, 30 + r, 30 + r), 200, 340, fx, 2)
        frames.append(im)
    return frames


def charge_frames(pid):
    p = PALETTES[pid]
    seq = [p["light"], p["belly"], p["main"], p.get("accent", p["light"]),
           p.get("fire2", p["main"]), p["light"]]
    frames = []
    for i in range(6):
        im = base(pid, blink=(i == 3), phase=i % 3)
        d = ImageDraw.Draw(im)
        r = 8 + i * 3
        col = seq[i]
        arc(d, (30 - r, 30 - r, 30 + r, 30 + r), 0, 360, col, 2)
        if i >= 3:
            arc(d, (26 - r, 26 - r, 34 + r, 34 + r), 0, 360, col, 1)
        frames.append(im)
    return frames


# ---------------------------------------------------------------------------
# 导出：透明背景 PNG + 共享调色板透明 GIF
# ---------------------------------------------------------------------------
def upscale(im):
    return im.resize((OUT, OUT), Image.Resampling.NEAREST)


def save_png(im, path):
    out = upscale(im)                       # RGBA 透明背景
    out.save(path)
    verify_png(out, path)


def frame_to_p(frame60, colors):
    """把 60x60 RGBA 帧映射为 P 模式：背景索引 0，主体索引 1..N。"""
    cmap = {rgb(h): i + 1 for i, h in enumerate(colors)}
    flat = [0, 0, 0]                        # 索引 0 = 背景（任意色，透明）
    for h in colors:
        flat.extend(rgb(h))
    flat += [0, 0, 0] * (256 - 1 - len(colors))
    pimg = Image.new("P", frame60.size, 0)
    pimg.putpalette(flat)
    src, dst = frame60.load(), pimg.load()
    for y in range(N):
        for x in range(N):
            r, g, b, a = src[x, y]
            if a:
                key = (r, g, b)
                if key not in cmap:
                    raise AssertionError(f"颜色 {key} 不在共享调色板中")
                dst[x, y] = cmap[key]
    return pimg


def upscale_p(p60):
    out = p60.resize((OUT, OUT), Image.Resampling.NEAREST)
    out.putpalette(p60.getpalette())        # NEAREST 放大后重新绑定共享调色板
    return out


def save_gif(frames60, path, durations, p):
    colors = ordered_colors(p)
    pframes = [upscale_p(frame_to_p(f, colors)) for f in frames60]
    # 第一帧含调色板；transparency=0 + disposal=2 -> 背景透明
    pframes[0].save(path, save_all=True, append_images=pframes[1:],
                    duration=durations, loop=0, transparency=0,
                    disposal=2, optimize=False)
    verify_gif(path)


def mirror(img):
    return img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)


# ---------------------------------------------------------------------------
# 逐帧自检
# ---------------------------------------------------------------------------
def _check_rgba(data, label):
    if not any(a == 0 for (*_, a) in data):
        raise AssertionError(f"{label}: 无 alpha=0 背景像素")
    if not any(a == 255 for (*_, a) in data):
        raise AssertionError(f"{label}: 无 alpha=255 主体像素")
    if not any(a == 255 and not (r == g == b) for r, g, b, a in data):
        raise AssertionError(f"{label}: 无彩色主体像素")


def verify_png(im, path):
    if im.mode != "RGBA" or im.size != (CANVAS, CANVAS):
        raise AssertionError(f"{path.name}: 非 240x240 RGBA（{im.mode}/{im.size}）")
    _check_rgba(list(im.getdata()), f"{path.name} PNG")


def verify_gif(path):
    im = Image.open(path)
    if im.mode != "P":
        raise AssertionError(f"{path.name}: 非 P 模式")
    pal = im.getpalette() or []
    if len(pal) < 768 or not any(v != 0 for v in pal[:768]):
        raise AssertionError(f"{path.name}: 第一帧调色板无效")
    n = getattr(im, "n_frames", 1)
    for i in range(n):
        im.seek(i)
        _check_rgba(list(im.convert("RGBA").getdata()), f"{path.name} frame {i}")


def verify_mirror(orig_path, mir_path):
    a, b = Image.open(orig_path), Image.open(mir_path)
    if a.size != b.size:
        raise AssertionError(f"{mir_path.name}: 尺寸与非镜像不一致")
    if a.mode == "P":
        na, nb = getattr(a, "n_frames", 1), getattr(b, "n_frames", 1)
        if na != nb:
            raise AssertionError(f"{mir_path.name}: 帧数与非镜像不一致")
        for i in range(na):
            a.seek(i); b.seek(i)
            left = list(a.convert("RGBA").transpose(Image.Transpose.FLIP_LEFT_RIGHT).getdata())
            right = list(b.convert("RGBA").getdata())
            if left != right:
                raise AssertionError(f"{mir_path.name} frame {i}: 非水平翻转")
    else:
        left = list(a.transpose(Image.Transpose.FLIP_LEFT_RIGHT).getdata())
        right = list(b.getdata())
        if left != right:
            raise AssertionError(f"{mir_path.name}: 非水平翻转")


def main():
    root = Path(__file__).resolve().parents[1]
    pets_dir = root / "assets" / "pets"
    anim_dir = pets_dir / "anim"
    anim_dir.mkdir(parents=True, exist_ok=True)

    # 删除旧的 pet_i 坚果墙资源（仅 pet_i 前缀）
    removed = 0
    for directory in (pets_dir, anim_dir):
        for path in list(directory.glob("pet_i*")):
            path.unlink()
            removed += 1

    total = 0
    for pid in PET_ORDER:
        p = PALETTES[pid]
        idle = idle_frames(pid)
        save_png(idle[0], pets_dir / f"{pid}.png")
        save_gif(idle, pets_dir / f"{pid}_idle.gif", [240] * len(idle), p)
        save_gif(attack_frames(pid), anim_dir / f"{pid}_attack.gif", [110] * 6, p)
        save_gif(defend_frames(pid), anim_dir / f"{pid}_defend.gif", [120] * 5, p)
        save_gif(charge_frames(pid), anim_dir / f"{pid}_charge.gif", [110] * 6, p)
        total += 5
        print(f"generated {pid}: {GROUP_OF[pid]}, {len(ordered_colors(p))} colors, "
              f"idle={len(idle)} frames")

        if pid in MIRROR_IDS:
            mir_idle = [mirror(f) for f in idle]
            save_png(mir_idle[0], pets_dir / f"{pid}_mirror.png")
            save_gif(mir_idle, pets_dir / f"{pid}_mirror_idle.gif", [240] * len(mir_idle), p)
            save_gif([mirror(f) for f in attack_frames(pid)],
                     anim_dir / f"{pid}_mirror_attack.gif", [110] * 6, p)
            save_gif([mirror(f) for f in defend_frames(pid)],
                     anim_dir / f"{pid}_mirror_defend.gif", [120] * 5, p)
            save_gif([mirror(f) for f in charge_frames(pid)],
                     anim_dir / f"{pid}_mirror_charge.gif", [110] * 6, p)
            # 镜像一致性自检
            verify_mirror(pets_dir / f"{pid}.png", pets_dir / f"{pid}_mirror.png")
            verify_mirror(pets_dir / f"{pid}_idle.gif", pets_dir / f"{pid}_mirror_idle.gif")
            verify_mirror(anim_dir / f"{pid}_attack.gif", anim_dir / f"{pid}_mirror_attack.gif")
            verify_mirror(anim_dir / f"{pid}_defend.gif", anim_dir / f"{pid}_mirror_defend.gif")
            verify_mirror(anim_dir / f"{pid}_charge.gif", anim_dir / f"{pid}_mirror_charge.gif")
            total += 5
            print(f"  mirrored {pid}: 5 files verified")

    print(f"DONE: {len(PET_ORDER)} pets, {total} files generated & verified, "
          f"{removed} old pet_i files removed")


if __name__ == "__main__":
    main()
