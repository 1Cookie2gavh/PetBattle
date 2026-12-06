"""结算与复盘界面（v1.3.0）。

ResultDialog：胜负结算，大号胜负文字、胜利方高亮、庆祝动效、双方剩余血量、确定按钮。
ReviewDialog：复盘，双方统计（总题数/答对/答错/正确率/错误率）、本局错题分组、导出TXT。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
)

from .theme import DARK, _PALETTES, apply_theme


def palette(theme: str) -> dict:
    """返回指定主题的色板字典。"""
    return _PALETTES.get(theme, _PALETTES[DARK])


def _fmt_rate(value: float) -> str:
    # Battle.stats_for 返回的比率已是 0-100 的百分数
    return f"{float(value):.1f}%"


def _q_get(question, key: str, default: str = "") -> str:
    """兼容 Question 数据类与 dict 两种错题记录。"""
    if isinstance(question, dict):
        value = question.get(key, default)
    else:
        value = getattr(question, key, default)
    if key == "explanation" and hasattr(question, "explanation_text"):
        value = question.explanation_text
    return str(value) if value is not None else default


class ResultDialog(QDialog):
    """结算界面：展示胜负、剩余血量，点确定进入复盘。"""

    def __init__(
        self,
        winner: str,
        names: dict[str, str],
        hp_a: tuple[int, int],
        hp_b: tuple[int, int],
        theme: str = DARK,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("战斗结算")
        self.setMinimumWidth(420)
        apply_theme(self, theme)
        p = palette(theme)
        self._theme = theme

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(14)

        if winner == "A":
            title, color = "玩家 A 胜利！", p["accent"]
        elif winner == "B":
            title, color = "玩家 B 胜利！", p["accent"]
        else:
            title, color = "平局！", p["warn"]
        self.title_label = QLabel(title)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        f = QFont()
        f.setPointSize(28)
        f.setBold(True)
        self.title_label.setFont(f)
        self.title_label.setStyleSheet(
            f"color:{color};background:transparent;border:none;"
        )
        layout.addWidget(self.title_label)

        self.hp_label = QLabel(
            f"{names.get('A', '玩家A')} 剩余血量：{hp_a[0]}/{hp_a[1]}\n"
            f"{names.get('B', '玩家B')} 剩余血量：{hp_b[0]}/{hp_b[1]}"
        )
        self.hp_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hp_label.setStyleSheet(
            f"color:{p['text']};background:transparent;border:none;font-size:14px;"
        )
        layout.addWidget(self.hp_label)

        # 庆祝动效：胜利方文字周期性闪烁（轻量缩放/高亮），4 秒后自动停止
        self._pulse_count = 0
        self._base_color = color
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(280)

        def _pulse() -> None:
            self._pulse_count += 1
            if self._pulse_count > 14:
                self._pulse_timer.stop()
                self.title_label.setStyleSheet(
                    f"color:{self._base_color};background:transparent;border:none;"
                )
                return
            if self._pulse_count % 2 == 0:
                self.title_label.setStyleSheet(
                    f"color:{self._base_color};background:transparent;border:none;"
                    "text-shadow:0 0 12px rgba(255,255,255,0.8);"
                )
            else:
                self.title_label.setStyleSheet(
                    "color:#ffffff;background:transparent;border:none;"
                )

        self._pulse_timer.timeout.connect(_pulse)
        self._pulse_timer.start()

        ok = QPushButton("确定")
        ok.setMinimumHeight(40)
        ok.clicked.connect(self.accept)
        layout.addWidget(ok)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._pulse_timer.stop()
        super().closeEvent(event)


class ReviewDialog(QDialog):
    """复盘界面：双人统计 + 本局错题分组 + 导出 TXT。"""

    def __init__(
        self,
        stats: dict[str, dict],
        names: dict[str, str],
        theme: str = DARK,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("本局复盘")
        self.setMinimumSize(720, 520)
        apply_theme(self, theme)
        p = palette(theme)
        self._stats = stats
        self._names = names
        self._theme = theme

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        table = QTableWidget(5, 3)
        table.setHorizontalHeaderLabels(["统计项", names.get("A", "玩家A"),
                                         names.get("B", "玩家B")])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        rows = [
            ("总题数", "total"),
            ("答对", "correct"),
            ("答错", "wrong"),
            ("正确率", "correct_rate"),
            ("错误率", "wrong_rate"),
        ]
        for row, (label, key) in enumerate(rows):
            table.setItem(row, 0, QTableWidgetItem(label))
            for col, side in enumerate(("A", "B"), start=1):
                data = stats.get(side, {})
                value = data.get(key, 0)
                text = _fmt_rate(value) if key.endswith("rate") else str(value)
                table.setItem(row, col, QTableWidgetItem(text))
        layout.addWidget(table)

        wrong_group = QGroupBox("本局错题（按玩家分组）")
        wrong_layout = QVBoxLayout(wrong_group)
        self.wrong_text = QTextEdit()
        self.wrong_text.setReadOnly(True)
        self.wrong_text.setMinimumHeight(220)
        lines: list[str] = []
        for side in ("A", "B"):
            lines.append(f"===== {names.get(side, '玩家' + side)} =====")
            wrongs = stats.get(side, {}).get("wrong_questions", [])
            if not wrongs:
                lines.append("（无错题）")
            else:
                for idx, w in enumerate(wrongs, start=1):
                    stem = _q_get(w, "stem")
                    # 正确答案：Question 对象由 correct_index 指向选项
                    answer = _q_get(w, "answer")
                    if not answer:
                        options = _q_get(w, "options")
                        if isinstance(w, dict):
                            opts = w.get("options", [])
                            ci = w.get("correct_index", 0)
                        else:
                            opts = getattr(w, "options", [])
                            ci = getattr(w, "correct_index", 0)
                        try:
                            answer = opts[ci] if 0 <= ci < len(opts) else ""
                        except (TypeError, IndexError):
                            answer = ""
                    explanation = _q_get(w, "explanation") or "暂无解析"
                    lines.append(f"{idx}. 题干：{stem}")
                    lines.append(f"   正确答案：{answer}")
                    lines.append(f"   解析：{explanation}")
            lines.append("")
        self.wrong_text.setPlainText("\n".join(lines))
        self.wrong_text.setStyleSheet(
            f"color:{p['text']};background:{p['input_bg']};border:1px solid {p['border']};"
            "border-radius:6px;padding:8px;"
        )
        wrong_layout.addWidget(self.wrong_text)
        layout.addWidget(wrong_group)

        btn_row = QHBoxLayout()
        export_btn = QPushButton("📤 导出TXT")
        export_btn.clicked.connect(self._export_txt)
        close_btn = QPushButton("关闭 / 返回主界面")
        close_btn.clicked.connect(self.accept)
        btn_row.addStretch(1)
        btn_row.addWidget(export_btn)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _export_txt(self) -> None:
        default = f"PetBattle_复盘_{datetime.now():%Y%m%d_%H%M%S}.txt"
        path, _ = QFileDialog.getSaveFileName(
            self, "导出复盘", default, "文本文件 (*.txt)"
        )
        if not path:
            return
        try:
            Path(path).write_text(self.wrong_text.toPlainText(), encoding="utf-8")
            QMessageBox.information(self, "导出成功", f"已导出到：\n{path}")
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))
