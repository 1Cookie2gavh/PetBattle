"""检查更新：后台线程请求 CNB Releases，弹窗展示版本/更新说明并下载安装包。

网络操作放在 QThread 中，检查与下载期间都有等待/进度提示，UI 不卡死。
令牌只在 game.cnnb_api 内部使用，本模块不接触、不打印令牌。
"""
from __future__ import annotations

import webbrowser
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from game import cnb_api
from ui.theme import apply_theme
from version import __version__

# 保持 worker 引用，防止被 GC 导致线程被销毁
_workers: set[QThread] = set()


class CheckWorker(QThread):
    """后台检查最新版本。"""

    ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def run(self) -> None:
        try:
            release = cnb_api.fetch_latest_release()
            self.ok.emit(release)
        except Exception as exc:  # noqa: BLE001 - 统一转成脱敏提示
            self.failed.emit(str(exc))


class DownloadWorker(QThread):
    """后台下载安装包。"""

    progress = pyqtSignal(int, int)   # downloaded, total
    done = pyqtSignal(str)            # 保存路径
    failed = pyqtSignal(str)

    def __init__(self, url: str, dest_dir: Path, filename: str, parent=None):
        super().__init__(parent)
        self.url = url
        self.dest_dir = dest_dir
        self.filename = filename

    def run(self) -> None:
        try:
            path = cnb_api.download_asset(
                self.url, self.dest_dir, self.filename,
                progress_cb=lambda d, t: self.progress.emit(d, t),
            )
            self.done.emit(str(path))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class UpdateDialog(QDialog):
    """展示检查结果：当前版本、最新版本、更新说明，并可下载安装包。"""

    def __init__(self, release: dict, theme: str = "dark", parent=None):
        super().__init__(parent)
        apply_theme(self, theme)
        self.setWindowTitle("检查更新 — v" + __version__)
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.release = release or {}
        self.theme = theme
        self._download_worker: DownloadWorker | None = None
        self._saved_path: str | None = None
        self._dest_dir = Path.home() / "Downloads"

        tag = str(self.release.get("tag_name") or self.release.get("name") or "未知")
        self.has_newer = cnb_api.is_newer(tag)
        notes = (self.release.get("body") or self.release.get("notes")
                 or self.release.get("description") or "（本次发布未提供更新说明）")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel("发现新版本，是否下载安装？" if self.has_newer
                       else "当前已是最新版本")
        title.setObjectName("titleLabel")
        layout.addWidget(title)

        layout.addWidget(QLabel("当前版本：v" + __version__))
        layout.addWidget(QLabel("最新版本：" + tag))

        notes_label = QLabel("更新说明：")
        notes_label.setObjectName("quizTip")
        layout.addWidget(notes_label)
        notes_view = QTextBrowser()
        notes_view.setPlainText(str(notes))
        notes_view.setMinimumHeight(150)
        notes_view.setOpenExternalLinks(True)
        layout.addWidget(notes_view)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.open_dir_button = QPushButton("打开下载目录")
        self.open_dir_button.setVisible(False)
        self.open_dir_button.clicked.connect(self._open_download_dir)
        layout.addWidget(self.open_dir_button)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.download_button = QPushButton("下载并安装")
        self.download_button.setObjectName("submitButton")
        self.download_button.setVisible(self.has_newer)
        self.download_button.clicked.connect(self._on_download)
        btn_row.addWidget(self.download_button)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _on_download(self) -> None:
        name, url = cnb_api.find_asset(self.release)
        if not url:
            QMessageBox.information(self, "检查更新",
                                    "该版本暂未提供可下载的 .exe 或 .zip 安装包。")
            return
        self.download_button.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)   # 先显示忙碌态
        self.status.setText("正在下载 " + (name or "安装包") + "，请稍候…")

        worker = DownloadWorker(url, self._dest_dir, name or "update.bin", self)
        self._download_worker = worker
        worker.progress.connect(self._on_progress)
        worker.done.connect(self._on_done)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda: self._forget(worker))
        _workers.add(worker)
        worker.start()

    def _on_progress(self, downloaded: int, total: int) -> None:
        if total > 0:
            self.progress.setRange(0, 100)
            self.progress.setValue(int(downloaded * 100 / total))
        else:
            self.progress.setRange(0, 0)
        self.status.setText("已下载 {:.1f} MB".format(downloaded / 1024 / 1024))

    def _on_done(self, path: str) -> None:
        self._saved_path = path
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        self.status.setText("安装包已保存到下载目录：" + Path(path).name)
        self.open_dir_button.setVisible(True)
        self.download_button.setText("重新下载")
        self.download_button.setEnabled(True)
        QMessageBox.information(
            self, "检查更新",
            "已保存到下载目录：\n" + path + "\n\n"
            "请关闭游戏后运行该安装包完成更新。",
        )

    def _on_failed(self, msg: str) -> None:
        self.progress.setVisible(False)
        self.download_button.setEnabled(True)
        self.status.setText(msg)
        QMessageBox.warning(self, "检查更新", msg)

    def _forget(self, worker: QThread) -> None:
        _workers.discard(worker)
        if self._download_worker is worker:
            self._download_worker = None

    def _open_download_dir(self) -> None:
        target = self._saved_path or str(self._dest_dir)
        QDesktopServices.openUrl(QUrl.fromLocalFile(
            str(Path(target).parent if self._saved_path else target)))

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        worker = self._download_worker
        if worker is not None and worker.isRunning():
            worker.requestInterruption()
            worker.wait(2000)
        super().closeEvent(event)


def check_update(parent=None, theme: str = "dark") -> None:
    """便利入口：显示"正在检查"等待框，后台检查后弹结果对话框。"""
    progress = QProgressDialog("正在检查更新…", None, 0, 0, parent)
    apply_theme(progress, theme)
    progress.setWindowModality(Qt.WindowModality.ApplicationModal)
    progress.setCancelButton(None)
    progress.setMinimumDuration(0)
    progress.setValue(0)
    progress.show()
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    QApplication.processEvents()

    worker = CheckWorker(parent)

    def on_ok(release: dict) -> None:
        QApplication.restoreOverrideCursor()
        progress.close()
        UpdateDialog(release, theme, parent).exec()

    def on_failed(msg: str) -> None:
        QApplication.restoreOverrideCursor()
        progress.close()
        QMessageBox.warning(parent, "检查更新", msg)

    worker.ok.connect(on_ok)
    worker.failed.connect(on_failed)
    worker.finished.connect(lambda: _workers.discard(worker))
    _workers.add(worker)
    worker.start()
