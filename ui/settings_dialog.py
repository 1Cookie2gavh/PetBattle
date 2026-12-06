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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from game.pet_assets import (grouped_pets, list_all_pets, pet_group_of,
                             save_custom_image)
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
                 pet_changed=None, max_hp: int = 100, max_hp_changed=None,
                 countdown_seconds: int = 600, countdown_changed=None):
        super().__init__(parent)
        self.theme = theme
        self.bank = bank
        self._theme_changed = theme_changed
        self._pet_changed = pet_changed
        self._pet_ids = dict(pet_ids or {"A": "pet_a", "B": "pet_b"})
        self._max_hp_changed = max_hp_changed
        self._countdown_changed = countdown_changed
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

        # 血量上限（v1.2.0）：默认 100，可设 200/300 等
        hp_box = QGroupBox("战斗设置")
        hp_outer = QVBoxLayout(hp_box)
        hp_layout = QHBoxLayout()
        hp_layout.addWidget(QLabel("血量上限："))
        self.max_hp_spin = QSpinBox()
        self.max_hp_spin.setRange(10, 9999)
        self.max_hp_spin.setSingleStep(50)
        self.max_hp_spin.setValue(max(10, min(9999, max_hp)))
        hp_layout.addWidget(self.max_hp_spin)
        hp_layout.addWidget(QLabel("（重开后双方满血按此上限）"))
        hp_layout.addStretch(1)
        # v1.3.0：倒计时时长（不持久化，重启恢复10分钟）
        self.countdown_spin = QSpinBox()
        self.countdown_spin.setRange(30, 3600)
        self.countdown_spin.setSingleStep(30)
        self.countdown_spin.setValue(max(30, min(3600, countdown_seconds)))
        self.countdown_spin.setSuffix(" 秒")
        cd_row = QHBoxLayout()
        cd_row.addWidget(QLabel("倒计时："))
        cd_row.addWidget(self.countdown_spin)
        cd_row.addWidget(QLabel("（点击重新开始后计时，不持久化）"))
        cd_row.addStretch(1)
        hp_outer.addLayout(hp_layout)
        hp_outer.addLayout(cd_row)
        layout.addWidget(hp_box)

        layout.addStretch(1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self._on_close)
        close_row.addWidget(close_btn)
        layout.addLayout(close_row)

    def _on_close(self) -> None:
        """关闭时应用血量上限和倒计时时长（下一局生效）。"""
        value = self.max_hp_spin.value()
        if self._max_hp_changed:
            self._max_hp_changed(value)
        seconds = self.countdown_spin.value()
        if self._countdown_changed:
            self._countdown_changed(seconds)
        self.accept()

    # ---------- 宠物选择 ----------

    def _reload_pets(self) -> None:
        """刷新两个下拉框，按角色分组展示（宝可梦/植物大战僵尸/奥特曼/经典宠物）。

        v1.3.0：组内为可选宠物，组名为不可选的分隔项；尽量恢复当前选中。
        """
        from PyQt6.QtGui import QFont
        groups = grouped_pets()
        for combo, side in ((self.combo_a, "A"), (self.combo_b, "B")):
            combo.blockSignals(True)
            combo.clear()
            current = self._pet_ids.get(side)
            selected_index = 0
            for group_name, assets in groups:
                if not assets:
                    continue
                header_item = f"━━ {group_name} ━━"
                idx = combo.count()
                combo.addItem(header_item, "")
                header_font = QFont()
                header_font.setBold(True)
                combo.setItemData(idx, header_font, Qt.ItemDataRole.FontRole)
                # 分组标题不可选
                model = combo.model()
                item = model.item(idx, 0)
                if item is not None:
                    from PyQt6.QtCore import Qt as _Qt
                    item.setFlags(item.flags() & ~_Qt.ItemFlag.ItemIsEnabled)
                for asset in assets:
                    combo.addItem("    " + asset.name, asset.pet_id)
                    if asset.pet_id == current:
                        selected_index = combo.count() - 1
            combo.setCurrentIndex(selected_index)
            combo.blockSignals(False)
            if combo.count() > 0:
                self._pet_ids[side] = combo.currentData()

    def _on_pet_selected(self, side: str, combo: QComboBox) -> None:
        pet_id = combo.currentData()
        if not pet_id:  # 选中了分组标题（不可选项）
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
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

    def sync_theme(self, theme: str) -> None:
        """主窗口主题变化时由外部调用，保持设置窗样式同步。"""
        if theme == self.theme:
            return
        self.theme = theme
        apply_theme(self, theme)
