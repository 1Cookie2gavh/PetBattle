"""答题窗口：攻击技能触发的模态对话框。

选项每次弹窗都会随机打乱：只在界面层重排选项并记录“显示索引 -> 原索引”
的映射，提交时把打乱后的索引映射回原题库索引再判断对错。
题库里的 correct_index 永远不被修改。

提交后窗口不会自动关闭：无论对错都在反馈区显示正确答案和解析，由玩家
点击“关闭”按钮手动关闭，确保解析能被完整阅读。
"""
from __future__ import annotations

import random

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from game.question_bank import Question
from ui.theme import apply_theme, restyle


class QuizDialog(QDialog):
    """模态答题窗口。

    提交答案后显示对/错反馈、正确答案与解析，窗口保持打开直到用户点击
    “关闭”。关闭前主界面被模态锁住，不会重复点击技能（exec() 本身阻塞主窗）。
    """

    # 参数是 (是否正确, 所选的原索引, 正确答案的原索引)
    # 发出的索引都映射回题库原始顺序，方便调用方使用；界面显示的顺序是打乱后的。
    answer_ready = pyqtSignal(bool, int, int)

    def __init__(self, question: Question, skill_name: str, parent=None,
                 theme: str = "dark"):
        super().__init__(parent)
        # 独立弹窗单独应用主题；有 parent 时样式也会级联，但显式设置更稳妥
        apply_theme(self, theme)
        self.setWindowTitle("答对才能打出全额伤害！")
        self.setModal(True)          # 模态：答题期间不能操作其他窗口
        self.setMinimumWidth(480)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        self.question = question
        self._submitted = False      # 防止重复提交

        # 每次弹窗都重新打乱选项，并记录映射关系
        self.display_options, self.display_correct, self._order = self.build_shuffle(question)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        tip = QLabel(f"【{skill_name}】—— 请仔细作答，答题结果将影响技能效果")
        tip.setObjectName("quizTip")
        layout.addWidget(tip)

        stem = QLabel(question.stem)
        stem.setObjectName("stemLabel")
        stem.setWordWrap(True)
        layout.addWidget(stem)

        # 难度显示：星级 + 数值（难度 1-10）
        difficulty = max(1, min(10, question.difficulty))
        stars = "★" * difficulty + "☆" * (10 - difficulty)
        diff_label = QLabel(f"难度：{difficulty}/10  {stars}")
        diff_label.setObjectName("difficultyLabel")
        layout.addWidget(diff_label)

        # 单选按钮按实际选项数动态生成（v1.2.0 支持 2-4 个选项）
        self.radio_group = QButtonGroup(self)
        for i, option in enumerate(self.display_options):
            letter = "ABCD"[i] if i < 4 else str(i + 1)
            radio = QRadioButton(f"{letter}. {option}")
            radio.setObjectName("quizOption")
            self.radio_group.addButton(radio, i)
            layout.addWidget(radio)

        self.feedback = QLabel("")
        self.feedback.setObjectName("feedbackWarn")
        self.feedback.setWordWrap(True)
        self.feedback.setMinimumHeight(24)
        layout.addWidget(self.feedback)

        # 提交与关闭分开：提交后不自动关，由用户点“关闭”读取解析后再关
        self.submit_button = QPushButton("提交答案")
        self.submit_button.setObjectName("submitButton")
        self.submit_button.clicked.connect(self._on_submit)
        layout.addWidget(self.submit_button)

        self.close_button = QPushButton("关闭")
        self.close_button.setObjectName("closeButton")
        self.close_button.setEnabled(False)   # 未提交前不可关闭，避免跳过结算
        self.close_button.clicked.connect(self.accept)
        layout.addWidget(self.close_button)

    @staticmethod
    def build_shuffle(question: Question) -> tuple[list[str], int, list[int]]:
        """打乱选项，返回 (打乱后选项, 正确答案的显示索引, 显示索引->原索引 映射)。

        纯逻辑方法（不依赖 GUI），方便单元测试验证。每次调用都会重新随机；
        返回的 order[i] 表示显示位置 i 对应原题库 options 中的下标，
        提交时据此把显示索引映射回原索引，题库的 correct_index 始终不动。
        """
        options = list(question.options[:4])
        order = list(range(len(options)))
        random.shuffle(order)
        shuffled = [options[i] for i in order]
        display_correct = (order.index(question.correct_index)
                           if question.correct_index in order else 0)
        return shuffled, display_correct, order

    def _correct_answer_text(self) -> str:
        """正确答案文本（题库原文 + 显示字母），不随选项打乱改变。"""
        ci = self.question.correct_index
        content = ""
        if 0 <= ci < len(self.question.options):
            content = self.question.options[ci]
        return f"{'ABCD'[self.display_correct] if 0 <= self.display_correct < 4 else ci}. {content}"

    def _on_submit(self) -> None:
        """提交答案：检查是否选中，显示对/错反馈与解析，等待用户手动关闭。"""
        if self._submitted:
            return
        selected = self.radio_group.checkedId()
        if selected < 0:
            self.feedback.setText("⚠ 请先选择一个答案再提交！")
            self.feedback.setObjectName("feedbackWarn")
            restyle(self.feedback)
            return

        self._submitted = True
        correct = selected == self.display_correct

        # 映射回题库原始索引：信号里发的都是原索引
        selected_original = self._order[selected] if selected < len(self._order) else selected
        correct_original = self.question.correct_index
        answer_text = self._correct_answer_text()
        explanation = f"\n解析：{self.question.explanation_text}"

        if correct:
            self.feedback.setText(
                f"✅ 回答正确！正确答案是 {answer_text}。伤害正常结算。{explanation}"
            )
            self.feedback.setObjectName("feedbackOk")
        else:
            self.feedback.setText(
                f"❌ 回答错误。正确答案是 {answer_text}。伤害减半！{explanation}"
            )
            self.feedback.setObjectName("feedbackBad")
        restyle(self.feedback)

        self.answer_ready.emit(correct, selected_original, correct_original)

        # 锁住选项和提交按钮，仅开放“关闭”，防止改答案或重复提交
        for button in self.radio_group.buttons():
            button.setEnabled(False)
        self.submit_button.setEnabled(False)
        self.close_button.setEnabled(True)
        self.close_button.setFocus()

    @staticmethod
    def show_question(question: Question, skill_name: str,
                      parent: QWidget | None = None,
                      theme: str = "dark") -> tuple[bool, int, int]:
        """便捷函数：弹窗并返回 (是否正确, 所选原索引, 正确答案原索引)。

        题库为空时调用方不应进入这里；这里仍做保护，返回“答错”避免崩溃。
        """
        dialog = QuizDialog(question, skill_name, parent, theme)
        result: list[tuple[bool, int, int]] = []
        dialog.answer_ready.connect(lambda c, s, a: result.append((c, s, a)))
        dialog.exec()
        if result:
            return result[0]
        return False, -1, question.correct_index
