"""设置弹窗：题库管理、游戏日志、功能反馈、检查更新 + 宠物选择。

支持双主题切换（与主窗口同步），标题带版本号。所有版本号统一来自 version.py。
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from game.pet_assets import list_all_pets, save_custom_image
from ui.log_dialog import LogDialog
from ui.theme import DARK, LIGHT, apply_theme, restyle
from version import __version__


class SettingsDialog(QDialog):
    """设置中心：二级功能入口 + 宠物选择 + 主题切换。

    回调参数：
        bank:         题库管理用的 QuestionBank 实例
        theme:        当前主题（DARK/LIGHT）
        theme_changed: 切换主题时回调 new_theme 字符串
        pet_ids:       {"A": "pet_a", "B": "pet_b"} 当前双方宠物 ID
        pet_changed:   (side, pet_id) 用户更换/上传宠物时回调，用于立即生效
    """

    def __init__(self, bank, theme: str = DARK, parent: QWidget | None = None,
                 theme_changed=None, pet_ids: dict | None = None,
                 pet_changed=None):
        super().__init__(parent)
        self.theme = theme
        self.bank = bank
        self._theme_changed = theme_changed
        self._pet_changed = pet_changed
        self._pet_ids = dict(pet_ids or {"A": "pet_a", "B": "pet_b"})
        self.setWindowTitle("设置 — v" + __version__)
        self.setModal(True)
        self.resize(480, 560)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        apply_theme(self, theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("设置 — v" + __version__)
        title.setObjectName("titleLabel")
        layout.addWidget(title)

        hint = QLabel("题库、日志、反馈、更新与宠物都在这里管理。")
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # 二级功能入口
        self.editor_btn = QPushButton("题库管理")
        self.editor_btn.setObjectName("settingsButton")
        self.editor_btn.clicked.connect(self._open_editor)
        layout.addWidget(self.editor_btn)

        self.log_btn = QPushButton("游戏日志")
        self.log_btn.setObjectName("settingsButton")
        self.log_btn.clicked.connect(self._open_log)
        layout.addWidget(self.log_btn)

        self.feedback_btn = QPushButton("功能反馈")
        self.feedback_btn.setObjectName("settingsButton")
        self.feedback_btn.clicked.connect(self._open_feedback)
        layout.addWidget(self.feedback_btn)

        self.update_btn = QPushButton("检查更新")
        self.update_btn.setObjectName("settingsButton")
        self.update_btn.clicked.connect(self._check_update)
        layout.addWidget(self.update_btn)

        # 宠物选择（A / B 分别选）
        pet_box = QGroupBox("宠物选择")
        pet_layout = QVBoxLayout(pet_box)
        self.combo_a = QComboBox()
        self.combo_b = QComboBox()
        self.combo_a.setObjectName("petCombo")
        self.combo_b.setObjectName("petCombo")
        row_a = QHBoxLayout()
        row_a.addWidget(QLabel("玩家 A："))
        row_a.addWidget(self.combo_a, 1)
        row_b = QHBoxLayout()
        row_b.addWidget(QLabel("玩家 B："))
        row_b.addWidget(self.combo_b, 1)
        pet_layout.addLayout(row_a)
        pet_layout.addLayout(row_b)

        upload_btn = QPushButton("上传自定义宠物图（任意尺寸 PNG）")
        upload_btn.setObjectName("settingsButton")
        upload_btn.clicked.connect(self._upload_custom)
        pet_layout.addWidget(upload_btn)
        layout.addWidget(pet_box)

        self._reload_pets()
        self.combo_a.currentIndexChanged.connect(
            lambda: self._on_pet_selected("A", self.combo_a))
        self.combo_b.currentIndexChanged.connect(
            lambda: self._on_pet_selected("B", self.combo_b))

        # 主题切换（与主窗口同步）
        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("界面主题："))
        self.theme_button = QPushButton(
            "🌙 切换到亮色" if theme == DARK else "☀️ 切换到暗色")
        self.theme_button.setObjectName("settingsButton")
        self.theme_button.clicked.connect(self._toggle_theme)
        theme_row.addWidget(self.theme_button)
        theme_row.addStretch(1)
        layout.addLayout(theme_row)

        layout.addStretch(1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        layout.addLayout(close_row)

    # ---------- 宠物选择 ----------

    def _reload_pets(self) -> None:
        """刷新两个下拉框，并尽量恢复当前选中的宠物。"""
        pets = list_all_pets()
        for combo, side in ((self.combo_a, "A"), (self.combo_b, "B")):
            combo.blockSignals(True)
            combo.clear()
            current = self._pet_ids.get(side)
            selected_index = 0
            for i, asset in enumerate(pets):
                combo.addItem(asset.name, asset.pet_id)
                if asset.pet_id == current:
                    selected_index = i
            combo.setCurrentIndex(selected_index)
            combo.blockSignals(False)
            if pets:
                self._pet_ids[side] = combo.currentData()

    def _on_pet_selected(self, side: str, combo: QComboBox) -> None:
        pet_id = combo.currentData()
        if not pet_id:
            return
        self._pet_ids[side] = pet_id
        if self._pet_changed:
            self._pet_changed(side, pet_id)

    def _upload_custom(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择自定义宠物图", "", "图片文件 (*.png *.jpg *.jpeg)")
        if not path:
            return
        from pathlib import Path
        display = Path(path).stem or "自定义宠物"
        asset, message = save_custom_image(path, display)
        if asset is None:
            QMessageBox.warning(self, "上传失败", message)
            return
        self._reload_pets()
        QMessageBox.information(self, "上传成功", message)

    # ---------- 二级入口 ----------

    def _open_editor(self) -> None:
        from ui.question_editor import QuestionEditor
        QuestionEditor(self.bank, self.theme, self).exec()

    def _open_log(self) -> None:
        battle = getattr(self.parent(), "battle", None)
        logs = list(battle.state.logs) if battle is not None else []
        LogDialog.show_logs(logs, self.theme, self)

    def _open_feedback(self) -> None:
        from ui.feedback_dialog import open_feedback
        open_feedback(self, self.theme)

    def _check_update(self) -> None:
        from ui.update_dialog import check_update
        check_update(self, self.theme)

    def _toggle_theme(self) -> None:
        self.theme = LIGHT if self.theme == DARK else DARK
        apply_theme(self, self.theme)
        self.theme_button.setText(
            "🌙 切换到亮色" if self.theme == DARK else "☀️ 切换到暗色")
        restyle(self.theme_button)
        if self._theme_changed:
            self._theme_changed(self.theme)

    def sync_theme(self, theme: str) -> None:
        """主窗口主题变化时由外部调用，保持设置窗同步。"""
        if theme == self.theme:
            return
        self.theme = theme
        apply_theme(self, theme)
        self.theme_button.setText(
            "🌙 切换到亮色" if theme == DARK else "☀️ 切换到暗色")
        restyle(self.theme_button)
