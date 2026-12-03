"""宠物展示卡片：显示宠物图片、名字、HP 血条和当前状态。"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
)

from game.config import resource_path
from game.models import Pet


class PetWidget(QFrame):
    """一个只读的宠物信息卡片，顶部左右各放一个。

    卡片顶部显示宠物图片（assets/pet_a.png / assets/pet_b.png），
    图片加载失败时退化为文字占位（例如“🐱 A”），不会导致程序崩溃。
    """

    # 图片文件与文字占位的一一对应
    IMAGE_FILES = {
        "A": "assets/pet_a.png",
        "B": "assets/pet_b.png",
    }
    FALLBACK_TEXT = {
        "A": "🐱 A",
        "B": "🐢 B",
    }

    def __init__(self, title: str, side: str = "A", parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setObjectName("petCard")
        self.side = side

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        # 阵营标题：如“玩家 A 的宠物”
        self.title_label = QLabel(title)
        self.title_label.setObjectName("petTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 宠物图片：优先显示 PNG，失败则退化为文字占位
        self.image_label = QLabel()
        self.image_label.setObjectName("petImage")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumHeight(150)
        self._load_image(side)
        layout.addWidget(self.image_label)

        self.name_label = QLabel("宠物名")
        self.name_label.setObjectName("petName")
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # HP 血条 + 文本
        self.hp_bar = QProgressBar()
        self.hp_bar.setRange(0, 100)
        self.hp_bar.setValue(100)
        self.hp_bar.setTextVisible(True)
        self.hp_bar.setFixedHeight(26)

        self.hp_label = QLabel("HP: 100 / 100")
        self.hp_label.setObjectName("hpLabel")
        self.hp_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.status_label = QLabel("状态：正常")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)

        layout.addWidget(self.title_label)
        layout.addWidget(self.name_label)
        layout.addWidget(self.hp_bar)
        layout.addWidget(self.hp_label)
        layout.addWidget(self.status_label)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _load_image(self, side: str) -> None:
        """加载宠物图片；任何异常都退化成文字占位，不崩溃。"""
        fallback = self.FALLBACK_TEXT.get(side, "🐾 ?")
        try:
            path = resource_path(self.IMAGE_FILES.get(side, ""))
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self.image_label.setPixmap(
                    pixmap.scaledToHeight(150, Qt.TransformationMode.SmoothTransformation)
                )
                return
        except (OSError, ValueError, TypeError):
            pass
        # 加载失败：文字占位
        self.image_label.setText(fallback)

    def update_pet(self, pet: Pet) -> None:
        """根据宠物数据刷新显示。"""
        self.name_label.setText(pet.name)
        percent = int(round(pet.hp / pet.max_hp * 100)) if pet.max_hp else 0
        self.hp_bar.setRange(0, pet.max_hp)
        self.hp_bar.setValue(pet.hp)
        self.hp_label.setText(f"HP: {pet.hp} / {pet.max_hp}")
        self.status_label.setText(f"状态：{pet.status_text()}")

        # 血少时血条变色，给孩子更直观的提示
        if percent > 50:
            color = "#4caf50"
        elif percent > 20:
            color = "#ff9800"
        else:
            color = "#e53935"
        self.hp_bar.setStyleSheet(
            f"QProgressBar::chunk {{ background-color: {color}; }}"
        )
