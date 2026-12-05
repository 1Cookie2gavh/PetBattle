"""游戏日志弹窗：在游戏设置里点“游戏日志”后弹出，只读展示完整日志，可导出 TXT。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

# v1.2.1：修复点击“游戏日志”崩溃——原代码用了 Qt.WindowType 却漏导入 Qt
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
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
    v1.2.0：新增“导出 TXT”按钮，日志默认不持久化（重开/关闭即清空）。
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

        tip = QLabel("本局完整记录：回合切换、技能、答题、伤害、增益和胜负。\n"
                     "日志默认不保存，重新开始或关闭游戏后会清空。")
        tip.setObjectName("hintLabel")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlainText("\n".join(logs) if logs else "（暂无日志，请先开始游戏）")
        layout.addWidget(self.text, stretch=1)

        btn_row = QHBoxLayout()
        export_btn = QPushButton("📤 导出 TXT")
        export_btn.setObjectName("settingsButton")
        export_btn.clicked.connect(self._export_txt)
        btn_row.addWidget(export_btn)
        btn_row.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        # 自动滚到底部（最新日志）
        self.text.moveCursor(self.text.textCursor().MoveOperation.End)

    def _export_txt(self) -> None:
        """把当前日志导出到本地 TXT 文件。"""
        default = "PetBattle_游戏日志_{}.txt".format(
            datetime.now().strftime("%Y%m%d_%H%M%S"))
        path, _ = QFileDialog.getSaveFileName(
            self, "导出日志", default, "文本文件 (*.txt);;所有文件 (*)")
        if not path:
            return
        try:
            Path(path).write_text(self.text.toPlainText(), encoding="utf-8")
            QMessageBox.information(self, "导出成功", f"日志已保存到：\n{path}")
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    @staticmethod
    def show_logs(logs: list[str], theme: str = "dark",
                  parent: QWidget | None = None) -> None:
        """便捷函数：弹出日志窗口。"""
        dialog = LogDialog(logs, theme, parent)
        dialog.exec()
