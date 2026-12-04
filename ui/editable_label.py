"""可点击原地编辑的 QLabel。

点击标签 → 在标签上方覆盖一个 QLineEdit → 回车/失焦保存，Esc 取消。
名称不能为空：为空时恢复原文并通过 QMessageBox 提示。

编辑器是标签的**子控件**，几何用 ``self.rect()``，因此不需要手动做
父窗口坐标映射；编辑期间不隐藏标签（只清空文字），布局不会跳动。
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QLabel, QLineEdit, QMessageBox, QWidget


class _InlineEditor(QLineEdit):
    """内部编辑器：Esc 取消，回车/失焦由 editingFinished 处理。"""

    cancelled = pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            event.accept()
            self.cancelled.emit()
            return
        super().keyPressEvent(event)


class EditableLabel(QLabel):
    """点击后原地编辑文本的标签。

    信号 ``text_committed(new_text)``：回车或失焦且文本非空时发出。
    """

    text_committed = pyqtSignal(str)

    def __init__(self, text: str = "", parent: QWidget | None = None,
                 empty_message: str = "名称不能为空，已恢复原值。"):
        super().__init__(text, parent)
        self.empty_message = empty_message
        self._editor: _InlineEditor | None = None
        self._original = text
        self.setToolTip("点击可编辑名称")
        self.setCursor(Qt.CursorShape.IBeamCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._editor is None and event.button() == Qt.MouseButton.LeftButton:
            self._begin_edit()
        # 不调用 super，避免编辑框刚显示就被标签抢焦点

    def _begin_edit(self) -> None:
        self._original = self.text()
        editor = _InlineEditor(self._original, self)
        editor.setObjectName("editableField")
        editor.setGeometry(self.rect())
        editor.setAlignment(self.alignment())
        editor.setFocus()
        editor.selectAll()
        editor.editingFinished.connect(lambda: self._commit(editor))
        editor.cancelled.connect(lambda: self._cancel(editor))
        self._editor = editor
        # 清空标签文字，防止编辑框半透明时文字透出；不隐藏标签以保持布局稳定
        super().setText("")
        editor.show()
        editor.raise_()

    def _detach(self, editor: QLineEdit) -> bool:
        if self._editor is not editor:
            return False
        self._editor = None
        editor.hide()
        editor.deleteLater()
        return True

    def _cancel(self, editor: QLineEdit) -> None:
        if not self._detach(editor):
            return
        super().setText(self._original)
        self.setFocus()

    def _commit(self, editor: QLineEdit) -> None:
        if not self._detach(editor):
            return
        text = editor.text().strip()
        if not text:
            QMessageBox.information(self, "提示", self.empty_message)
            super().setText(self._original)
            return
        if text == self._original:
            super().setText(text)
            return
        super().setText(text)
        self._original = text
        self.text_committed.emit(text)

    def setText(self, text: str) -> None:  # noqa: N802
        """外部更新文本；同时更新取消时恢复的原文。"""
        self._original = text
        super().setText(text)
