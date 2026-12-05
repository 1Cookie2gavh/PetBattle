"""玩家操作面板：8 个技能按钮（4 行 2 列）+ 回合状态提示。

v1.2.1：移除面板内重复的玩家名/宠物名/血量显示（宠物卡片已展示），
技能说明按钮上移到主窗口右上角（全局只保留一个）。
颜色全部由主题 QSS 通过 objectName 控制，不在代码里写死。
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from game.models import Pet, Skill
from ui.theme import restyle


class PlayerPanel(QFrame):
    """底部左侧（玩家 A）或右侧（玩家 B）的操作区。

    通过 skill_clicked 信号把“用户按了哪个技能”告诉主窗口。
    只保留技能按钮区与一行回合状态提示，避免与顶部宠物卡片信息重复。
    """

    skill_clicked = pyqtSignal(object)  # 参数是 Skill 对象

    def __init__(self, player_name: str = "", parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        # 回合状态提示（“▶ 当前回合”/“等待中”），替代原来的玩家名/血量行
        self.status_label = QLabel("等待中")
        self.status_label.setObjectName("playerIdle")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status_label)

        self._skill_buttons: list[tuple[QPushButton, Skill | None]] = []
        self._build_skills_layout(layout)
        self._current_pet: Pet | None = None

    def _build_skills_layout(self, layout: QVBoxLayout) -> None:
        """创建 8 个大按钮，按 4 行 2 列排布。技能内容由 set_pet() 填入。"""
        grid = QGridLayout()
        grid.setSpacing(8)
        for index in range(8):
            button = QPushButton("技能")
            button.setObjectName("skillButton")
            button.setMinimumHeight(44)
            button.clicked.connect(lambda _checked=False, b=button: self._on_button(b))
            row, col = divmod(index, 2)
            grid.addWidget(button, row, col)
            self._skill_buttons.append((button, None))
        layout.addLayout(grid)

    def _on_button(self, button: QPushButton) -> None:
        """按钮被点击时，找到它对应的技能并发信号。"""
        for btn, skill in self._skill_buttons:
            if btn is button and skill is not None:
                self.skill_clicked.emit(skill)
                return

    def skill_list(self) -> list[Skill]:
        """返回当前宠物的技能列表（供主窗口的“技能说明”弹窗使用）。"""
        return [skill for _btn, skill in self._skill_buttons if skill is not None]

    def set_pet(self, pet: Pet) -> None:
        """把某只宠物的技能填到按钮上。"""
        for index, (button, _old_skill) in enumerate(self._skill_buttons):
            if index < len(pet.skills):
                skill = pet.skills[index]
                # v1.2.1：分隔符统一为全角冒号，格式“普通攻击：威力20，需答题（难度1-5）”
                button.setText(f"{skill.name}：{skill.description}")
                button.setVisible(True)
                self._skill_buttons[index] = (button, skill)
            else:
                button.setVisible(False)  # 技能不足 8 个就隐藏多余按钮
        self._current_pet = pet

    def set_active(self, active: bool, game_over: bool = False) -> None:
        """当前回合的玩家面板才能操作；其余时候全部禁用，防止重复点击。"""
        for button, _ in self._skill_buttons:
            button.setEnabled(active and not game_over)

        if game_over:
            name, text = "playerOver", "本局结束"
        elif active:
            name, text = "playerActive", "▶ 当前回合"
        else:
            name, text = "playerIdle", "等待中"

        if self.status_label.objectName() != name:
            self.status_label.setObjectName(name)
            restyle(self.status_label)
        self.status_label.setText(text)
