"""双人同机宠物对战 + 选择题答题游戏 —— 主程序入口。

运行：python main.py
打包后双击 exe 即可，无需安装 Python。
版本号统一从 version.py 读取，不在本文件硬编码。
"""
from __future__ import annotations

import json
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from game.battle import Battle
from game.config import GameConfig, resource_path
from game.models import Pet, Side, Skill, SkillType
from game.question_bank import Question, QuestionBank
from ui.animations import PetAnimator
from ui.pet_widget import PetWidget
from ui.player_panel import PlayerPanel
from ui.quiz_dialog import QuizDialog
from ui.settings_dialog import SettingsDialog
from ui.theme import DARK, LIGHT, apply_theme, restyle
from version import __version__


class MainWindow(QMainWindow):
    """主窗口：搭界面、接信号、驱动回合流程。"""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("宠物对战 v" + __version__)
        self.resize(1200, 800)

        # 1) 读取配置、宠物和题库
        self.config = self._load_config()
        self.pet_templates = self._load_pets()
        self.bank = QuestionBank()

        # 2) 创建一局对战（宠物模板会被复制一份，避免改坏模板）
        self.battle = Battle(
            Battle._fresh_copy(self.pet_templates[0]),
            Battle._fresh_copy(self.pet_templates[1]),
            self.config,
        )
        self._busy = False  # 防止答题/动画/结算期间重复点技能
        self._pending_action: dict | None = None  # 当前正在表演的技能信息

        # 3) 主题状态：默认暗色，一个变量控制全局
        self.theme = DARK
        self.settings_dialog: SettingsDialog | None = None

        self._build_ui()
        apply_theme(self, self.theme)  # 顶层窗口应用一次，级联到所有子控件
        self._build_animators()
        self._refresh()

    # ---------- 读取资源 ----------

    def _load_config(self) -> GameConfig:
        try:
            with resource_path("data/pets.json").open("r", encoding="utf-8") as f:
                data = json.load(f)
            return GameConfig.from_dict(data.get("config", {}))
        except (OSError, ValueError):
            return GameConfig()  # 读不到就用默认数值

    def _load_pets(self) -> list[Pet]:
        try:
            with resource_path("data/pets.json").open("r", encoding="utf-8") as f:
                data = json.load(f)
            pets = [Pet.from_dict(p) for p in data.get("pets", [])]
            if len(pets) >= 2:
                return pets
        except (OSError, ValueError):
            pass
        # 兜底：保证程序一定有宠物可用，不会白屏
        return [Pet(name="宠物A", max_hp=100, skills=[]),
                Pet(name="宠物B", max_hp=100, skills=[])]

    # ---------- 界面 ----------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(12)

        # ===== 顶部：标题 + 一级按钮（随机先手/切换主题/重新开始/设置）=====
        top_bar = QHBoxLayout()
        title = QLabel("🐾 宠物大对决")
        title.setObjectName("titleLabel")
        top_bar.addWidget(title)
        top_bar.addStretch(1)

        self.first_button = QPushButton("🎲 随机先手")
        self.first_button.setMinimumHeight(42)
        self.first_button.clicked.connect(self._on_random_first)

        self.theme_button = QPushButton("🌙 切换主题")
        self.theme_button.setMinimumHeight(42)
        self.theme_button.clicked.connect(self._on_toggle_theme)

        restart_button = QPushButton("🔄 重新开始")
        restart_button.setMinimumHeight(42)
        restart_button.clicked.connect(self._on_restart)

        settings_button = QPushButton("⚙️ 设置")
        settings_button.setMinimumHeight(42)
        settings_button.clicked.connect(self._open_settings)

        for b in (self.first_button, self.theme_button, restart_button, settings_button):
            top_bar.addWidget(b)
        root.addLayout(top_bar)

        # ===== 宠物区：左 A / 中间回合提示 / 右 B =====
        pets_row = QHBoxLayout()
        self.pet_a_widget = PetWidget("玩家 A 的宠物", side="A")
        self.pet_b_widget = PetWidget("玩家 B 的宠物", side="B")
        self.pet_a_widget.update_pet(self.battle.state.pet_a)
        self.pet_b_widget.update_pet(self.battle.state.pet_b)

        center = QVBoxLayout()
        self.turn_label = QLabel("回合")
        self.turn_label.setObjectName("turnLabel")
        self.turn_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vs = QLabel("VS")
        vs.setObjectName("vsLabel")
        vs.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center.addWidget(self.turn_label)
        center.addWidget(vs)

        pets_row.addWidget(self.pet_a_widget, 3)
        pets_row.addLayout(center, 1)
        pets_row.addWidget(self.pet_b_widget, 3)
        root.addLayout(pets_row)

        # ===== 底部：左右玩家面板 + 中间分割线 =====
        bottom = QHBoxLayout()
        self.panel_a = PlayerPanel("A")
        self.panel_b = PlayerPanel("B")
        self.panel_a.skill_clicked.connect(lambda s: self._on_skill(Side.A, s))
        self.panel_b.skill_clicked.connect(lambda s: self._on_skill(Side.B, s))
        self.panel_a.set_pet(self.battle.state.pet_a)
        self.panel_b.set_pet(self.battle.state.pet_b)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.VLine)
        separator.setLineWidth(2)

        bottom.addWidget(self.panel_a, 1)
        bottom.addWidget(separator)
        bottom.addWidget(self.panel_b, 1)
        root.addLayout(bottom)

    def _build_animators(self) -> None:
        """给两只宠物各建一个动画控制器，连接命中与结束信号。"""
        self.animators: dict[Side, PetAnimator] = {
            Side.A: PetAnimator(self.pet_a_widget.image_label, "A", self),
            Side.B: PetAnimator(self.pet_b_widget.image_label, "B", self),
        }
        for side, animator in self.animators.items():
            # 用默认参数锁定 side，避免闭包晚绑定
            animator.impact.connect(lambda _s=side: self._on_impact(_s))
            animator.finished.connect(lambda _s=side: self._on_action_finished(_s))

    # ---------- 主题 ----------

    def _on_toggle_theme(self) -> None:
        """一个变量切换暗色/亮色，主窗口与之后弹出的所有窗口颜色同步。"""
        self.theme = LIGHT if self.theme == DARK else DARK
        apply_theme(self, self.theme)
        # objectName 驱动的控件（回合提示/玩家标题等）要重新 polish 才会刷新
        restyle(self.turn_label)
        self.panel_a.set_active(
            self.battle.state.started
            and self.battle.state.current_side == Side.A
            and not self.battle.state.game_over,
            self.battle.state.game_over,
        )
        self.panel_b.set_active(
            self.battle.state.started
            and self.battle.state.current_side == Side.B
            and not self.battle.state.game_over,
            self.battle.state.game_over,
        )
        self.theme_button.setText("🌙 切换主题" if self.theme == DARK else "☀️ 切换主题")
        # 设置窗若打开，保持同步
        if self.settings_dialog is not None:
            self.settings_dialog.sync_theme(self.theme)

    # ---------- 流程 ----------

    def _on_random_first(self) -> None:
        if self._busy:
            return
        self.battle.roll_first()
        self._refresh()
        QMessageBox.information(
            self, "先手结果",
            f"随机结果是：玩家 {self.battle.state.current_side.value} 先手！"
        )

    def _on_restart(self) -> None:
        # 重新开始是永远可用的“逃生按钮”：即使动画/答题卡在 busy 状态，
        # 也强制停下所有动画并复位，绝不因 _busy 而失效。
        # 先清掉 pending 再 stop，避免 stop() 同步发出的 finished 信号
        # 触发 _on_action_finished 造成误结算或误弹胜负框。
        self._pending_action = None
        for animator in self.animators.values():
            animator.stop()
        self._busy = False
        self.battle.reset(
            Battle._fresh_copy(self.battle.state.pet_a),
            Battle._fresh_copy(self.battle.state.pet_b),
        )
        self.panel_a.set_pet(self.battle.state.pet_a)
        self.panel_b.set_pet(self.battle.state.pet_b)
        self._refresh()

    @staticmethod
    def _action_for(skill: Skill) -> str:
        """把技能类型映射到动画名。"""
        if skill.skill_type in (SkillType.NORMAL_ATTACK, SkillType.POWER_ATTACK):
            return "attack"
        if skill.skill_type == SkillType.DEFEND:
            return "defend"
        return "charge"

    def _opponent_widget(self, side: Side) -> PetWidget:
        return self.pet_b_widget if side == Side.A else self.pet_a_widget

    def _on_skill(self, side: Side, skill: Skill) -> None:
        """玩家点了技能按钮：先答题（如需），再播放动作，命中时结算伤害。"""
        state = self.battle.state
        if self._busy or not state.started or state.game_over:
            return
        if side != state.current_side:
            return  # 不是当前玩家的回合，忽略

        quiz_correct: bool | None = None
        question: Question | None = None
        if skill.triggers_quiz:
            question = self.bank.random_question()
            if question is None:
                QMessageBox.warning(
                    self, "题库为空",
                    "当前题库没有题目，无法出题。请在“设置 → 题库管理”中添加题目。"
                )
                return  # 题库空：友好提示，不崩溃，也不推进回合

            correct, _selected, _answer = QuizDialog.show_question(
                question, skill.name, self, self.theme
            )
            quiz_correct = correct

        # 记录本次表演，等动画命中/结束后再结算，保证“冲过去”与伤害同步
        self._busy = True
        self._pending_action = {
            "side": side,
            "skill": skill,
            "correct": quiz_correct,
            "question": question,
            "applied": False,
        }
        # 表演期间锁住两个面板的按钮
        self.panel_a.set_active(False)
        self.panel_b.set_active(False)

        animator = self.animators[side]
        action = self._action_for(skill)
        target = (self._opponent_widget(side).image_label
                  if action == "attack" else None)
        animator.play(action, target)

    def _on_impact(self, side: Side) -> None:
        """攻击动画冲到对手身边：此刻结算技能与伤害。"""
        pending = self._pending_action
        if pending is None or pending["side"] != side or pending["applied"]:
            return
        self.battle.apply_skill(
            pending["skill"], pending["correct"], pending["question"]
        )
        pending["applied"] = True
        self._refresh()

    def _on_action_finished(self, side: Side) -> None:
        """动画全部结束：补结算（防御/蓄力无命中点）、解锁、刷新并检查胜负。"""
        pending = self._pending_action
        if pending is None or pending["side"] != side:
            return
        if not pending["applied"]:
            # 防御/蓄力原地表演，或动画没有命中点（如素材缺失退化）
            self.battle.apply_skill(
                pending["skill"], pending["correct"], pending["question"]
            )
            pending["applied"] = True

        self._pending_action = None
        self._busy = False
        self._refresh()

        state = self.battle.state
        if state.game_over:
            QMessageBox.information(
                self, "游戏结束",
                f"🏆 玩家 {state.winner} 获胜！\n\n点击“重新开始”再来一局。"
            )

    # ---------- 设置入口 ----------

    def _open_settings(self) -> None:
        if self._busy:
            return
        self.settings_dialog = SettingsDialog(
            self.bank, self.theme, self,
            theme_changed=self._on_theme_changed_from_settings,
        )
        self.settings_dialog.exec()
        self.settings_dialog = None

    def _on_theme_changed_from_settings(self, theme: str) -> None:
        """设置窗里切换主题时，同步主窗口到指定主题。"""
        if theme == self.theme:
            return
        self._on_toggle_theme()

    # ---------- 刷新界面 ----------

    def _refresh(self) -> None:
        state = self.battle.state
        self.pet_a_widget.update_pet(state.pet_a)
        self.pet_b_widget.update_pet(state.pet_b)

        if state.game_over:
            self.turn_label.setText(f"玩家 {state.winner} 获胜！")
            name = "turnWin"
        elif not state.started:
            self.turn_label.setText("请先随机先手")
            name = "turnIdle"
        else:
            self.turn_label.setText(f"轮到玩家 {state.current_side.value}")
            name = "turnLabel"

        if self.turn_label.objectName() != name:
            self.turn_label.setObjectName(name)
            restyle(self.turn_label)

        self.panel_a.set_active(
            state.started and state.current_side == Side.A and not state.game_over,
            state.game_over,
        )
        self.panel_b.set_active(
            state.started and state.current_side == Side.B and not state.game_over,
            state.game_over,
        )

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        """关窗时中止所有动画，避免残留线程/动画导致卡死。"""
        for animator in self.animators.values():
            animator.stop()
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # 跨平台统一外观
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
