"""功能反馈：填写标题与内容，后台提交到 CNB Issue。

版本号自动从 version.py 读取并只读展示；提交期间按钮禁用，不卡死 UI。
令牌只在 game.cnnb_api 内部使用，本模块不接触、不打印令牌。
"""
from __future__ import annotations

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from game import cnb_api
from ui.theme import apply_theme, restyle
from version import __version__

_workers: set[QThread] = set()


class SubmitWorker(QThread):
    """后台提交反馈。"""

    ok = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, title: str, content: str, parent=None):
        super().__init__(parent)
        self.title = title
        self.content = content

    def run(self) -> None:
        try:
            cnb_api.submit_feedback(self.title, self.content)
            self.ok.emit()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class FeedbackDialog(QDialog):
    """反馈编辑与提交窗口。"""

    def __init__(self, theme: str = "dark", parent=None):
        super().__init__(parent)
        apply_theme(self, theme)
        self.theme = theme
        self.setWindowTitle("功能反馈 — v" + __version__)
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self._worker: SubmitWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        layout.addWidget(QLabel("请描述你遇到的问题或希望增加的功能："))

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("反馈标题（必填）")
        layout.addWidget(self.title_edit)

        self.body_edit = QTextEdit()
        self.body_edit.setPlaceholderText("详细内容（必填）")
        self.body_edit.setMinimumHeight(180)
        layout.addWidget(self.body_edit)

        ver = QLabel("游戏版本：v" + __version__ + "（提交时自动附带）")
        ver.setObjectName("feedbackWarn")
        ver.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        layout.addWidget(ver)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        row = QVBoxLayout()
        self.submit_button = QPushButton("提交反馈")
        self.submit_button.setObjectName("submitButton")
        self.submit_button.clicked.connect(self._on_submit)
        row.addWidget(self.submit_button)
        layout.addLayout(row)

    def _on_submit(self) -> None:
        title = self.title_edit.text().strip()
        content = self.body_edit.toPlainText().strip()
        if not title or not content:
            self.status.setText("⚠ 标题和内容都不能为空。")
            self.status.setObjectName("feedbackWarn")
            restyle(self.status)
            return

        self.submit_button.setEnabled(False)
        self.status.setText("正在提交…")
        worker = SubmitWorker(title, content, self)
        self._worker = worker
        worker.ok.connect(self._on_ok)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda: self._forget(worker))
        _workers.add(worker)
        worker.start()

    def _on_ok(self) -> None:
        self.status.setText("✅ 提交成功，感谢你的反馈！")
        self.status.setObjectName("feedbackOk")
        restyle(self.status)
        self.submit_button.setEnabled(True)
        self.title_edit.clear()
        self.body_edit.clear()
        QMessageBox.information(self, "功能反馈", "提交成功，感谢你的反馈！")

    def _on_failed(self, msg: str) -> None:
        self.status.setText(msg)
        self.status.setObjectName("feedbackBad")
        restyle(self.status)
        self.submit_button.setEnabled(True)
        QMessageBox.warning(self, "功能反馈", msg)

    def _forget(self, worker: QThread) -> None:
        _workers.discard(worker)
        if self._worker is worker:
            self._worker = None

    def closeEvent(self, event) -> None:  # noqa: N802
        worker = self._worker
        if worker is not None and worker.isRunning():
            worker.requestInterruption()
            worker.wait(1000)
        super().closeEvent(event)


def open_feedback(parent=None, theme: str = "dark") -> None:
    """便利入口：打开反馈窗口。"""
    FeedbackDialog(theme, parent).exec()
