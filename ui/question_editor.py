"""题库管理窗口：表格增删改题目、拖拽列宽、导入导出、脱敏显示、双主题。"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from game.question_bank import Question, QuestionBank
from ui.theme import apply_theme

# 表格列：题干 / A / B / C / D / 正确答案 / 解析 / 难度
COLUMNS = ["题干", "A", "B", "C", "D", "正确答案", "解析", "难度"]
DIFFICULTY_COL = 7   # 难度列索引；普通攻击抽 1-5，强力攻击抽 6-10
# 脱敏模式下保留的列（只显示题干）
STEM_ONLY_COLUMNS = {0}


class QuestionEditor(QDialog):
    """题库管理对话框。所有修改只在点击“保存”后才写入文件。

    - 每列列宽可用鼠标拖拽调整（QHeaderView 交互模式）。
    - “导入题库”“导出题库”通过文件对话框选择 JSON，导入前先校验格式。
    - “脱敏模式”勾选后表格只显示题干列，隐藏其余列；不影响实际答题逻辑。
    """

    def __init__(self, bank: QuestionBank, theme: str = "dark", parent=None):
        super().__init__(parent)
        self.setWindowTitle("题库管理")
        self.resize(960, 560)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.bank = bank
        self.theme = theme
        apply_theme(self, theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        src = "用户题库" if bank.using_user_file else "内置题库"
        info = QLabel(f"当前来源：{src}　|　题目数量：{len(bank.questions)}　"
                      f"题库位置：{bank.active_path}")
        info.setObjectName("hintLabel")
        info.setWordWrap(True)
        layout.addWidget(info)

        # ---------- 工具行：脱敏模式勾选框 ----------
        self.desensitize_box = QCheckBox("脱敏模式（表格只显示题干，隐藏选项/答案/解析；不影响答题）")
        self.desensitize_box.setChecked(True)   # 需求：默认开启脱敏，只显示题干
        self.desensitize_box.toggled.connect(self._apply_columns_visibility)
        layout.addWidget(self.desensitize_box)

        # ---------- 表格 ----------
        self.table = QTableWidget()
        self.table.setColumnCount(len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
        self.table.setAlternatingRowColors(True)

        header = self.table.horizontalHeader()
        # 关键：把每一列都设为 Interactive，用户可用鼠标拖拽调整列宽
        for col in range(len(COLUMNS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)  # 最后一列自动填满剩余空间
        layout.addWidget(self.table)

        self._load_rows(bank.questions)
        self._apply_columns_visibility(self.desensitize_box.isChecked())

        # ---------- 按钮区 ----------
        btn_row = QHBoxLayout()
        add_btn = QPushButton("➕ 添加题目")
        del_btn = QPushButton("🗑 删除选中")
        save_btn = QPushButton("💾 保存题库")
        import_btn = QPushButton("📥 导入题库")
        export_btn = QPushButton("📤 导出题库")
        reset_btn = QPushButton("↩ 恢复内置题库")
        close_btn = QPushButton("关闭")
        for b in (add_btn, del_btn, save_btn, import_btn, export_btn, reset_btn, close_btn):
            b.setMinimumHeight(38)
            btn_row.addWidget(b)

        add_btn.clicked.connect(self._add_row)
        del_btn.clicked.connect(self._delete_row)
        save_btn.clicked.connect(self._save)
        import_btn.clicked.connect(self._import)
        export_btn.clicked.connect(self._export)
        reset_btn.clicked.connect(self._reset)
        close_btn.clicked.connect(self.reject)
        layout.addLayout(btn_row)

        hint = QLabel(
            "提示：双击单元格可编辑；“正确答案”列请从下拉框选择 A/B/C/D。"
            "拖拽表头分隔线可调整列宽。"
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

    # ---------- 脱敏显示 ----------

    def _apply_columns_visibility(self, desensitized: bool) -> None:
        """脱敏模式下只显示题干列；隐藏列不影响 _collect() 读取实际数据。"""
        for col in range(len(COLUMNS)):
            if desensitized and col not in STEM_ONLY_COLUMNS:
                self.table.setColumnHidden(col, True)
            else:
                self.table.setColumnHidden(col, False)

    # ---------- 表格操作 ----------

    def _load_rows(self, questions: list[Question]) -> None:
        self.table.setRowCount(0)
        for q in questions:
            self._append_row(q)

    def _append_row(self, q: Question | None = None) -> None:
        """在末尾追加一行。q 为 None 时创建空题。"""
        q = q or Question(stem="", options=["", "", "", ""], correct_index=0)
        row = self.table.rowCount()
        self.table.insertRow(row)

        # 列顺序：0题干 1-A 2-B 3-C 4-D 5-正确答案 6-解析 7-难度
        # 注意：正确答案列(5)是由下拉框占据的 cellWidget，不能塞文本条目；
        # 解析必须写到第 6 列。旧代码把 explanation 拼进 values 导致错位，
        # 解析挤到列5被下拉框覆盖、列6永远为空——这里显式分列写入修正。
        text_values = [q.stem] + q.options[:4] + [q.explanation]
        for col, value in enumerate(text_values):
            target_col = col if col < 5 else 6   # 跳过第5列(正确答案)
            self.table.setItem(row, target_col, QTableWidgetItem(value))

        # “正确答案”用下拉框，学生不容易填错
        combo = QComboBox()
        combo.addItems(["A", "B", "C", "D"])
        combo.setCurrentIndex(q.correct_index)
        self.table.setCellWidget(row, 5, combo)

        # 难度用 1-10 的下拉框，避免手动输入越界
        diff_combo = QComboBox()
        diff_combo.addItems([str(i) for i in range(1, 11)])
        diff_combo.setCurrentIndex(max(0, min(9, q.difficulty - 1)))
        self.table.setCellWidget(row, DIFFICULTY_COL, diff_combo)

    def _add_row(self) -> None:
        self._append_row()
        self.table.scrollToBottom()

    def _delete_row(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, "提示", "请先选中要删除的题目行。")
            return
        self.table.removeRow(row)

    # ---------- 读写 ----------

    def _collect(self) -> list[Question]:
        """从表格读出所有题目（下拉框的答案索引转回数字）。

        注意：即使脱敏模式隐藏了列，这里依然读取全部列的数据，
        因此隐藏列只影响显示，不影响题目内容和答题逻辑。
        """
        questions: list[Question] = []
        for row in range(self.table.rowCount()):
            def cell(col: int) -> str:
                item = self.table.item(row, col)
                return item.text() if item else ""

            combo = self.table.cellWidget(row, 5)
            correct = combo.currentIndex() if isinstance(combo, QComboBox) else 0
            diff_combo = self.table.cellWidget(row, DIFFICULTY_COL)
            difficulty = (diff_combo.currentIndex() + 1
                          if isinstance(diff_combo, QComboBox) else 1)
            questions.append(Question(
                stem=cell(0),
                options=[cell(1), cell(2), cell(3), cell(4)],
                correct_index=correct,
                explanation=cell(6),
                difficulty=difficulty,
            ))
        return questions

    def _save(self) -> None:
        questions = self._collect()
        ok, message = self.bank.save(questions)
        if ok:
            QMessageBox.information(self, "保存成功", message)
            self.accept()
        else:
            QMessageBox.warning(self, "无法保存", message)

    def _import(self) -> None:
        """从 JSON 文件导入题库，导入前先校验格式。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "导入题库", "", "JSON 题库 (*.json);;所有文件 (*)"
        )
        if not path:
            return
        questions, message = QuestionBank.validate_file(Path(path))
        if questions is None:
            QMessageBox.warning(self, "导入失败", message)
            return
        # 校验通过：载入表格（此时还未写盘，点“保存”才真正生效）
        self._load_rows(questions)
        QMessageBox.information(
            self, "导入成功",
            f"{message}\n已载入表格，点击“保存题库”后写入游戏本体目录。",
        )

    def _export(self) -> None:
        """把当前表格里的题库导出为 JSON 文件。"""
        questions = self._collect()
        path, _ = QFileDialog.getSaveFileName(
            self, "导出题库", "questions.json", "JSON 题库 (*.json);;所有文件 (*)"
        )
        if not path:
            return
        ok, message = QuestionBank.export_file(Path(path), questions)
        if ok:
            QMessageBox.information(self, "导出成功", message)
        else:
            QMessageBox.warning(self, "导出失败", message)

    def _reset(self) -> None:
        reply = QMessageBox.question(
            self, "恢复内置题库",
            "这会删除用户修改过的题库，恢复成程序自带的题目。确定继续吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            ok, message = self.bank.reset_to_builtin()
            if ok:
                QMessageBox.information(self, "已恢复", message)
                self._load_rows(self.bank.questions)
                self._apply_columns_visibility(self.desensitize_box.isChecked())
            else:
                QMessageBox.warning(self, "失败", message)
