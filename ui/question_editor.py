"""题库管理窗口：多题库切换、表格增删改、多选批量删除、导入导出、脱敏显示、双主题。"""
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

    - 顶部“题库选择”下拉可在内置/科学/英语/Python/C++ 题库间切换。
    - 表格支持多选（Ctrl/Shift 点选），点“删除选中”可一次删多行。
    - 每列列宽可用鼠标拖拽调整（QHeaderView 交互模式）。
    - “导入题库”“导出题库”通过文件对话框选择 JSON，导入前先校验格式。
    - “脱敏模式”默认勾选，表格只显示题干列，隐藏其余列；不影响答题逻辑。
    """

    def __init__(self, bank: QuestionBank, theme: str = "dark", parent=None):
        super().__init__(parent)
        self.setWindowTitle("题库管理")
        self.resize(1000, 580)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.bank = bank
        self.theme = theme
        apply_theme(self, theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # ---------- 题库选择 ----------
        bank_row = QHBoxLayout()
        bank_row.addWidget(QLabel("题库选择："))
        self.bank_combo = QComboBox()
        # v1.3.0：下拉按固定顺序显示“题库名：N道题目”，数量从 JSON 实时统计
        for bank_id, name in bank.bank_item_names():
            self.bank_combo.addItem(name, bank_id)
        current_index = self.bank_combo.findData(bank.current_bank)
        if current_index >= 0:
            self.bank_combo.setCurrentIndex(current_index)
        self.bank_combo.currentIndexChanged.connect(self._on_bank_changed)
        bank_row.addWidget(self.bank_combo, 1)

        # ---------- 工具行：脱敏模式勾选框 ----------
        self.desensitize_box = QCheckBox("脱敏模式（只显示题干；不影响答题）")
        self.desensitize_box.setChecked(True)   # 需求：默认开启脱敏，只显示题干
        self.desensitize_box.toggled.connect(self._apply_columns_visibility)
        bank_row.addWidget(self.desensitize_box)
        layout.addLayout(bank_row)

        self.info = QLabel("")
        self.info.setObjectName("hintLabel")
        self.info.setWordWrap(True)
        layout.addWidget(self.info)

        # ---------- 表格 ----------
        self.table = QTableWidget()
        self.table.setColumnCount(len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
        self.table.setAlternatingRowColors(True)

        header = self.table.horizontalHeader()
        for col in range(len(COLUMNS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        layout.addWidget(self.table)

        self._refresh_info()
        self._load_rows(bank.questions)
        self._apply_columns_visibility(self.desensitize_box.isChecked())

        # ---------- 按钮区 ----------
        btn_row = QHBoxLayout()
        add_btn = QPushButton("➕ 添加题目")
        del_btn = QPushButton("🗑 删除选中（可多选）")
        save_btn = QPushButton("💾 保存题库")
        import_btn = QPushButton("📥 导入题库")
        export_btn = QPushButton("📤 导出题库")
        reset_btn = QPushButton("↩ 恢复内置题库")
        close_btn = QPushButton("关闭")
        for b in (add_btn, del_btn, save_btn, import_btn, export_btn, reset_btn, close_btn):
            b.setMinimumHeight(38)
            btn_row.addWidget(b)

        add_btn.clicked.connect(self._add_row)
        del_btn.clicked.connect(self._delete_rows)
        save_btn.clicked.connect(self._save)
        import_btn.clicked.connect(self._import)
        export_btn.clicked.connect(self._export)
        reset_btn.clicked.connect(self._reset)
        close_btn.clicked.connect(self.reject)
        layout.addLayout(btn_row)

        hint = QLabel(
            "提示：双击单元格可编辑；“正确答案/难度”列从下拉框选择。"
            "按住 Ctrl/Shift 可多选行后批量删除；拖拽表头可调整列宽。"
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

    # ---------- 题库切换 ----------

    def _refresh_info(self) -> None:
        src = "用户题库" if self.bank.using_user_file else "内置题库"
        self.info.setText(
            f"当前题库：「{self.bank.bank_name}」　来源：{src}　|　"
            f"题目数量：{len(self.bank.questions)}　|　位置：{self.bank.active_path}"
        )

    def _on_bank_changed(self) -> None:
        """切换题库：先丢弃未保存的表格改动（提示确认），再载入新题库。"""
        bank_id = self.bank_combo.currentData()
        if not bank_id:
            return
        if self.bank.current_bank == bank_id:
            return
        reply = QMessageBox.question(
            self, "切换题库",
            "切换题库将丢弃当前未保存的表格修改，确定继续吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            # 还原下拉框到当前题库
            idx = self.bank_combo.findData(self.bank.current_bank)
            if idx >= 0:
                self.bank_combo.blockSignals(True)
                self.bank_combo.setCurrentIndex(idx)
                self.bank_combo.blockSignals(False)
            return
        self.bank.switch_bank(bank_id)
        self._refresh_info()
        self._load_rows(self.bank.questions)
        self._apply_columns_visibility(self.desensitize_box.isChecked())

    # ---------- 脱敏显示 ----------

    def _apply_columns_visibility(self, desensitized: bool) -> None:
        """脱敏模式下只显示题干列；隐藏列不影响 _collect() 读取实际数据。"""
        for col in range(len(COLUMNS)):
            self.table.setColumnHidden(col, desensitized and col not in STEM_ONLY_COLUMNS)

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

        text_values = [q.stem] + (q.options[:4] + [""] * 4)[:4] + [q.explanation]
        for col, value in enumerate(text_values):
            target_col = col if col < 5 else 6   # 跳过第5列(正确答案)
            self.table.setItem(row, target_col, QTableWidgetItem(value))

        combo = QComboBox()
        combo.addItems(["A", "B", "C", "D"])
        combo.setCurrentIndex(max(0, min(3, q.correct_index)))
        self.table.setCellWidget(row, 5, combo)

        diff_combo = QComboBox()
        diff_combo.addItems([str(i) for i in range(1, 11)])
        diff_combo.setCurrentIndex(max(0, min(9, q.difficulty - 1)))
        self.table.setCellWidget(row, DIFFICULTY_COL, diff_combo)

    def _add_row(self) -> None:
        self._append_row()
        self.table.scrollToBottom()

    def _delete_rows(self) -> None:
        """删除所有选中行（支持多选，从后往前删避免索引错乱）。"""
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not rows:
            QMessageBox.information(self, "提示", "请先选中要删除的题目行（可多选）。")
            return
        for row in reversed(rows):
            self.table.removeRow(row)

    # ---------- 读写 ----------

    def _collect(self) -> list[Question]:
        """从表格读出所有题目，空选项会被剔除（兼容 2-4 个选项）。"""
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
            options = [cell(1), cell(2), cell(3), cell(4)]
            options = [o for o in options if o.strip()]  # 保留实际非空选项
            # correct 被裁剪后可能越界：回退到 0
            if correct >= len(options):
                correct = 0
            questions.append(Question(
                stem=cell(0),
                options=options if options else ["", ""],
                correct_index=correct,
                explanation=cell(6),
                difficulty=difficulty,
            ))
        return questions

    def _save(self) -> None:
        questions = self._collect()
        ok, message = self.bank.save(questions)
        if ok:
            self._refresh_info()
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
        self._load_rows(questions)
        QMessageBox.information(
            self, "导入成功",
            f"{message}\n已载入表格，点击“保存题库”后写入当前题库。",
        )

    def _export(self) -> None:
        """把当前表格里的题库导出为 JSON 文件。"""
        questions = self._collect()
        path, _ = QFileDialog.getSaveFileName(
            self, "导出题库", f"{self.bank.filename}", "JSON 题库 (*.json);;所有文件 (*)"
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
            "这会删除当前题库的用户修改，恢复成程序自带的题目。确定继续吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            ok, message = self.bank.reset_to_builtin()
            if ok:
                QMessageBox.information(self, "已恢复", message)
                self._refresh_info()
                self._load_rows(self.bank.questions)
                self._apply_columns_visibility(self.desensitize_box.isChecked())
            else:
                QMessageBox.warning(self, "失败", message)
