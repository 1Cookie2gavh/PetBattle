"""玩家操作面板：显示宠物名、HP 和 4 个技能按钮。"""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from game.models import Pet, Skill
from ui.editable_label import EditableLabel
from ui.theme import restyle


class PlayerPanel(QFrame):
    """底部左侧（玩家 A）或右侧（玩家 B）的操作区。

    通过 skill_clicked 信号把“用户按了哪个技能”告诉主窗口。
    玩家名标题可点击编辑（player_name_committed 信号）。
    颜色全部由主题 QSS 通过 objectName 控制，不在代码里写死。
    """

    skill_clicked = pyqtSignal(object)  # 参数是 Skill 对象
    player_name_committed = pyqtSignal(str)  # 编辑后的玩家名

    def __init__(self, player_name: str, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        self.title_label = EditableLabel(f"玩家 {player_name}", self)
        self.title_label.setObjectName("playerIdle")  # idle / active / over
        self.title_label.text_committed.connect(self.player_name_committed.emit)
        layout.addWidget(self.title_label)

        self.hp_label = QLabel("HP: 100 / 100")
        self.hp_label.setObjectName("hpLabel")
        layout.addWidget(self.hp_label)

        self._skill_buttons: list[tuple[QPushButton, Skill | None]] = []
        self._build_skills_layout(layout)

    def _build_skills_layout(self, layout: QVBoxLayout) -> None:
        """创建 4 个大按钮。技能具体内容由 set_pet() 填入。"""
        for _ in range(4):
            button = QPushButton("技能")
            button.setObjectName("skillButton")
            button.setMinimumHeight(48)
            button.clicked.connect(lambda _checked=False, b=button: self._on_button(b))
            layout.addWidget(button)
            self._skill_buttons.append((button, None))

    def _on_button(self, button: QPushButton) -> None:
        """按钮被点击时，找到它对应的技能并发信号。"""
        for btn, skill in self._skill_buttons:
            if btn is button and skill is not None:
                self.skill_clicked.emit(skill)
                return

    def set_title(self, text: str) -> None:
        """外部同步玩家名（编辑期间不覆盖用户正在输入的内容）。"""
        if self.title_label._editor is None:
            self.title_label.setText(text)

    def set_pet(self, pet: Pet) -> None:
        """把某只宠物的技能填到按钮上。"""
        self.hp_label.setText(f"{pet.name}  HP: {pet.hp} / {pet.max_hp}")
        for index, (button, _old_skill) in enumerate(self._skill_buttons):
            if index < len(pet.skills):
                skill = pet.skills[index]
                button.setText(f"{skill.name}  ·  {skill.description}")
                button.setVisible(True)
                self._skill_buttons[index] = (button, skill)
            else:
                button.setVisible(False)  # 技能不足 4 个就隐藏多余按钮

    def set_active(self, active: bool, game_over: bool = False) -> None:
        """当前回合的玩家面板才能操作；其余时候全部禁用，防止重复点击。"""
        for button, _ in self._skill_buttons:
            button.setEnabled(active and not game_over)

        if game_over:
            name = "playerOver"
        elif active:
            name = "playerActive"
        else:
            name = "playerIdle"

        if self.title_label.objectName() != name:
            self.title_label.setObjectName(name)
            restyle(self.title_label)
