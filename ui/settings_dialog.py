"""设置弹窗：把题库管理、游戏日志、功能反馈、检查更新集中到二级入口。

支持双主题切换（与主窗口同步），标题带版本号。所有版本号统一来自 version.py。
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.log_dialog import LogDialog
from ui.theme import DARK, LIGHT, apply_theme, restyle
from version import __version__


class SettingsDialog(QDialog):
    """设置中心：二级功能入口 + 主题切换。

    回调参数：
        bank:        题库管理用的 QuestionBank 实例
        theme:       当前主题（DARK/LIGHT）
        theme_changed: 切换主题时回调 new_theme 字符串
    """

    def __init__(self, bank, theme: str = DARK, parent: QWidget | None = None,
                 theme_changed=None):
        super().__init__(parent)
        self.theme = theme
        self.bank = bank
        self._theme_changed = theme_changed
        self.setWindowTitle("设置 — v" + __version__)
        self.setModal(True)
        self.resize(460, 420)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        apply_theme(self, theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("设置 — v" + __version__)
        title.setObjectName("titleLabel")
        layout.addWidget(title)

        hint = QLabel("题库、日志、反馈与更新都在这里管理。")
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

    # ---------- 二级入口 ----------

    def _open_editor(self) -> None:
        from ui.question_editor import QuestionEditor
        QuestionEditor(self.bank, self.theme, self).exec()

    def _open_log(self) -> None:
        logs = list(getattr(self.parent(), "state", None).logs) \
            if getattr(self.parent(), "state", None) is not None else []
        # 兼容：父窗口没有 state 时回退到 battle.state.logs
        if not logs and getattr(self.parent(), "battle", None) is not None:
            logs = list(self.parent().battle.state.logs)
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
