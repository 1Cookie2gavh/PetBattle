"""宠物展示卡片：显示宠物图片、名字、HP 血条和当前状态。

图片按第一层兼容规则等比缩放居中贴到 240×240 透明画布（不拉伸、不裁剪）；
宠物名与阵营标题都是可点击原地编辑的 EditableLabel。
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
)

from game.models import Pet
from game.pet_assets import fit_to_canvas
from ui.editable_label import EditableLabel


class PetWidget(QFrame):
    """一个宠物信息卡片：图片 + 可编辑标题/宠物名 + 血条 + 状态。

    信号：
        title_committed(str)：玩家名（如“玩家A”）被改成新文本。
        name_committed(str)：宠物名被改成新文本。
    """

    title_committed = pyqtSignal(str)
    name_committed = pyqtSignal(str)

    FALLBACK_TEXT = {"A": "🐱 A", "B": "🐢 B"}

    def __init__(self, title: str, side: str = "A", parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setObjectName("petCard")
        self.side = str(side).upper()
        self._image_path: Path | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        # 阵营标题（可编辑）：如“玩家 A 的宠物”
        self.title_label = EditableLabel(title, self)
        self.title_label.setObjectName("petTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.text_committed.connect(self.title_committed.emit)

        # 宠物图片（第一层兼容：240×240 透明画布）
        self.image_label = QLabel()
        self.image_label.setObjectName("petImage")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumHeight(180)
        layout.addWidget(self.image_label)

        # 宠物名（可编辑）
        self.name_label = EditableLabel("宠物名", self)
        self.name_label.setObjectName("petName")
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_label.text_committed.connect(self.name_committed.emit)

        # v1.2.0：只保留血条，不再单独显示数值文本；格式“当前血量：40%：80/200”
        # 直接居中画在血条内部（%p%=百分比，%v=当前值，%m=上限）。
        self.hp_bar = QProgressBar()
        self.hp_bar.setRange(0, 100)
        self.hp_bar.setValue(100)
        self.hp_bar.setTextVisible(True)
        self.hp_bar.setFormat("当前血量：%p%：%v/%m")
        self.hp_bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hp_bar.setFixedHeight(28)

        self.status_label = QLabel("状态：正常")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)

        layout.addWidget(self.title_label)
        layout.addWidget(self.name_label)
        layout.addWidget(self.hp_bar)
        layout.addWidget(self.status_label)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    # ---------- 图片 ----------

    def set_image(self, image_path: str | Path | None) -> None:
        """设置宠物图片路径，立即按第一层适配规则刷新显示。"""
        self._image_path = Path(image_path) if image_path else None
        self._load_image()

    def _load_image(self) -> None:
        """按 240×240 透明画布等比居中加载；失败退化为文字占位。"""
        pixmap = fit_to_canvas(self._image_path) if self._image_path else None
        if pixmap is not None and not pixmap.isNull():
            self.image_label.setPixmap(pixmap)
            return
        self.image_label.setPixmap(QPixmap())
        self.image_label.setText(self.FALLBACK_TEXT.get(self.side, "🐾 ?"))

    # ---------- 名称 ----------

    def set_title(self, text: str) -> None:
        self.title_label.setText(text)

    def set_pet_name(self, text: str) -> None:
        self.name_label.setText(text)

    def update_pet(self, pet: Pet) -> None:
        """根据宠物数据刷新显示（不覆盖用户正在编辑的名称）。"""
        if self.name_label._editor is None:
            self.name_label.setText(pet.name)
        percent = int(round(pet.hp / pet.max_hp * 100)) if pet.max_hp else 0
        self.hp_bar.setRange(0, pet.max_hp)
        self.hp_bar.setValue(pet.hp)
        # %p% 已按 range 自动换算为百分比；%v/%m 显示当前值/上限
        self.hp_bar.setFormat("当前血量：%p%：%v/%m")
        self.status_label.setText(f"状态：{pet.status_text()}")

        if percent > 50:
            color = "#4caf50"
        elif percent > 20:
            color = "#ff9800"
        else:
            color = "#e53935"
        self.hp_bar.setStyleSheet(
            f"QProgressBar::chunk {{ background-color: {color}; }}"
        )
