"""宠物图片资源管理：标准画布适配、内置宠物清单、自定义宠物。

第一层兼容：所有宠物图统一贴到 240×240 透明画布，等比缩放居中，
不拉伸、不裁剪（QPixmap.scaled + KeepAspectRatio + 透明画布）。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap

from .config import app_dir, resource_path

CANVAS = 240  # 标准画布边长（正方形、透明背景）


@dataclass(frozen=True)
class PetAsset:
    """一只可选宠物的展示信息。"""

    pet_id: str
    name: str
    image_path: Path      # png 路径（运行时解析后的绝对路径）
    custom: bool = False  # 是否用户自定义宠物


# 内置宠物（v1.4.3 共 19 只，分 4 组），png 与动作 gif 位于 assets/pets/
# v1.4.3：删除 pet_i 坚果墙，新增 pet_q/r/s/t 四只方向性植物。
BUILTIN_PETS: list[tuple[str, str, str]] = [
    ("pet_a", "小火龙", "pet_a"),
    ("pet_b", "杰尼龟", "pet_b"),
    ("pet_c", "妙蛙草", "pet_c"),
    ("pet_d", "皮卡丘", "pet_d"),
    ("pet_e", "胖丁", "pet_e"),
    ("pet_f", "喷火龙", "pet_f"),
    ("pet_g", "豌豆射手", "pet_g"),
    ("pet_h", "向日葵", "pet_h"),
    ("pet_j", "樱桃炸弹", "pet_j"),
    ("pet_q", "寒冰射手", "pet_q"),
    ("pet_r", "玉米投手", "pet_r"),
    ("pet_s", "西瓜投手", "pet_s"),
    ("pet_t", "仙人掌", "pet_t"),
    ("pet_k", "奥特曼", "pet_k"),
    ("pet_l", "赛文奥特曼", "pet_l"),
    ("pet_m", "迪迦奥特曼", "pet_m"),
    ("pet_n", "猫咪", "pet_n"),
    ("pet_o", "小狗", "pet_o"),
    ("pet_p", "小兔子", "pet_p"),
]


# 角色分组（顺序即展示顺序），供设置界面分组下拉使用
PET_GROUPS: dict[str, list[str]] = {
    "宝可梦": ["pet_a", "pet_b", "pet_c", "pet_d", "pet_e", "pet_f"],
    "植物大战僵尸": ["pet_g", "pet_h", "pet_j", "pet_q", "pet_r", "pet_s", "pet_t"],
    "奥特曼": ["pet_k", "pet_l", "pet_m"],
    "经典宠物": ["pet_n", "pet_o", "pet_p"],
}


# v1.4.3 方向性角色（默认朝右）：玩家 B 使用水平翻转的镜像资源。
# 生成脚本为这些 stem 额外产出 *_mirror.png / *_mirror_idle.gif /
# anim/*_mirror_{attack,defend,charge}.gif，翻转后光影与轮廓不变形。
DIRECTIONAL_STEMS: frozenset[str] = frozenset({
    "pet_g", "pet_q", "pet_r", "pet_s", "pet_t",
})


def display_stem(stem: str, side: str) -> str:
    """按阵营返回实际资源 stem：B 方方向性角色用镜像版。"""
    if str(side).upper() == "B" and stem.lower() in DIRECTIONAL_STEMS:
        return f"{stem.lower()}_mirror"
    return stem


def custom_dir() -> Path:
    """自定义宠物图存放目录：游戏本体目录下的 assets/custom/。"""
    return app_dir() / "assets" / "custom"


def builtin_pet_image(stem: str, side: str | None = None) -> Path:
    """内置宠物 png 路径。优先 assets/pets/，不存在时回退旧的 assets/。

    v1.4.3：side="B" 时方向性角色返回镜像图 *_mirror.png。
    """
    shown = display_stem(stem, side) if side else stem
    new_path = resource_path(f"assets/pets/{shown}.png")
    if new_path.is_file():
        return new_path
    return resource_path(f"assets/{shown}.png")


def animation_path(action: str, side_or_stem: str, side: str | None = None) -> Path:
    """动作 gif 路径。

    优先按当前宠物 stem（如 pet_c）找 assets/pets/anim/{stem}_{action}.gif，
    找不到再回退旧路径 assets/animations/{action}_{side}.gif（A/B）。
    v1.4.3：side="B" 且为方向性角色时改用镜像 GIF。
    调用方（PetAnimator）据此决定播 gif 还是走程序化动画兜底。
    """
    stem = side_or_stem.lower()
    if side:
        stem = display_stem(stem, side)
    by_pet = resource_path(f"assets/pets/anim/{stem}_{action}.gif")
    if by_pet.is_file():
        return by_pet
    return resource_path(f"assets/animations/{action}_{stem}.gif")


def idle_gif_path(stem: str, side: str | None = None) -> Path:
    """待机循环 GIF 路径：assets/pets/{stem}_idle.gif。

    v1.4.0：内置宠物均有待机动画（呼吸起伏 + 眨眼）。
    v1.4.3：side="B" 且为方向性角色时返回镜像待机 GIF。
    自定义宠物没有对应 GIF，调用方据此跳过待机播放、继续用静态图。
    """
    shown = display_stem(stem, side) if side else stem
    return resource_path(f"assets/pets/{shown.lower()}_idle.gif")


def list_builtin_pets() -> list[PetAsset]:
    """返回内置宠物清单（只列图片存在的，避免选到坏图）。"""
    result: list[PetAsset] = []
    for pet_id, name, stem in BUILTIN_PETS:
        path = builtin_pet_image(stem)
        if path.is_file():
            result.append(PetAsset(pet_id, name, path))
    return result


def list_custom_pets() -> list[PetAsset]:
    """返回已上传的自定义宠物清单。文件名（去扩展名）作为显示名。"""
    result: list[PetAsset] = []
    directory = custom_dir()
    if not directory.is_dir():
        return result
    for image in sorted(directory.glob("*.png")):
        result.append(PetAsset(
            pet_id=f"custom:{image.stem}",
            name=f"（自定义）{image.stem}",
            image_path=image,
            custom=True,
        ))
    return result


def list_all_pets() -> list[PetAsset]:
    return list_builtin_pets() + list_custom_pets()


def find_pet(pet_id: str) -> PetAsset | None:
    """按 pet_id 查找宠物资源，找不到返回 None。"""
    for asset in list_all_pets():
        if asset.pet_id == pet_id:
            return asset
    return None


def pet_group_of(pet_id: str) -> str:
    """返回 pet_id 所属分组名，未分组返回空字符串。"""
    for group, ids in PET_GROUPS.items():
        if pet_id in ids:
            return group
    return ""


def grouped_pets() -> list[tuple[str, list[PetAsset]]]:
    """按 PET_GROUPS 顺序返回 [(组名, [PetAsset...]), ...]，供设置界面分组展示。"""
    by_id = {asset.pet_id: asset for asset in list_builtin_pets()}
    result: list[tuple[str, list[PetAsset]]] = []
    for group, ids in PET_GROUPS.items():
        assets = [by_id[pet_id] for pet_id in ids if pet_id in by_id]
        result.append((group, assets))
    return result


def fit_to_canvas(source: str | Path) -> QPixmap | None:
    """第一层兼容：把任意尺寸图片等比缩放居中贴到 240×240 透明画布。

    用 QPixmap.scaled(..., KeepAspectRatio, SmoothTransformation) 保持宽高比，
    再画到透明 QImage 中央；不拉伸、不裁剪。加载失败返回 None。
    """
    try:
        original = QPixmap(str(source))
    except (OSError, ValueError, TypeError):
        return None
    if original.isNull():
        return None

    # v1.4.3：宠物图已是 240×240 透明画布、4× NEAREST 像素画，
    # 直接返回原图，避免再缩放（SmoothTransformation 会糊掉像素边缘）或留边。
    if original.width() == CANVAS and original.height() == CANVAS:
        return QPixmap(original)

    # 自定义/旧图片：等比缩放到画布内（留 4px 边距，避免贴边）
    margin = 4
    available = CANVAS - 2 * margin
    scaled = original.scaled(
        available, available,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )

    canvas = QImage(CANVAS, CANVAS, QImage.Format.Format_ARGB32)
    canvas.fill(QColor(0, 0, 0, 0))  # 全透明
    painter = QPainter(canvas)
    x = (CANVAS - scaled.width()) // 2
    y = (CANVAS - scaled.height()) // 2
    painter.drawPixmap(x, y, scaled)
    painter.end()
    return QPixmap.fromImage(canvas)


def save_custom_image(src_path: str | Path, display_name: str) -> tuple[PetAsset | None, str]:
    """把用户选择的任意尺寸 png 适配后保存到 assets/custom/，返回资源对象。

    文件名用 display_name（清理非法字符），若重名则覆盖。保存后立即返回
    PetAsset，供界面刷新使用。失败返回 (None, 错误信息)。
    """
    source = Path(src_path)
    if not source.is_file():
        return None, "图片文件不存在。"

    fitted = fit_to_canvas(source)
    if fitted is None:
        return None, "图片无法读取或格式不支持（请选择 PNG/JPG 图片）。"

    # 清理文件名中的非法字符
    safe = "".join(c for c in display_name.strip() if c not in '\\/:*?"<>|').strip()
    if not safe:
        safe = "自定义宠物"
    directory = custom_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{safe}.png"
        if not fitted.save(str(target), "PNG"):
            return None, "图片保存失败。"
    except OSError as exc:
        return None, f"图片保存失败：{exc}"

    return PetAsset(pet_id=f"custom:{safe}", name=f"（自定义）{safe}",
                    image_path=target, custom=True), f"已保存自定义宠物：{safe}"
