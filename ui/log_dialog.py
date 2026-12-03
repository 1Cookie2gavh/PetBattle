"""游戏日志弹窗：在主窗口点“游戏日志”按钮后弹出，只读展示完整日志。"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.theme import apply_theme


class LogDialog(QDialog):
    """只读显示整局战斗日志，打开时自动滚动到最新一条。

    参数 logs 是一行行日志文本（可传完整列表，不截断）。
    theme 用于给弹窗单独应用主题，和主窗口颜色保持一致。
    """

    def __init__(self, logs: list[str], theme: str = "dark", parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("游戏日志")
        self.resize(720, 520)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        apply_theme(self, theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        tip = QLabel("本局完整记录：回合切换、技能、答题、伤害、增益和胜负。")
        tip.setObjectName("hintLabel")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlainText("\n".join(logs) if logs else "（暂无日志，请先开始游戏）")
        layout.addWidget(self.text, stretch=1)

        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

        # 自动滚到底部（最新日志）
        self.text.moveCursor(self.text.textCursor().MoveOperation.End)

    @staticmethod
    def show_logs(logs: list[str], theme: str = "dark",
                  parent: QWidget | None = None) -> None:
        """便捷函数：弹出日志窗口。"""
        dialog = LogDialog(logs, theme, parent)
        dialog.exec()
