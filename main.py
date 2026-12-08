"""双人同机宠物对战 + 选择题答题游戏 —— 主程序入口。

运行：python main.py
打包后双击 exe 即可，无需安装 Python。
版本号统一从 version.py 读取，不在本文件硬编码。
"""
from __future__ import annotations

import json
import sys

from PyQt6.QtCore import Qt, QTimer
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
from game.pet_assets import builtin_pet_image, find_pet
from game.question_bank import Question, QuestionBank
from game.settings_store import SettingsStore
from ui.animations import PetAnimator, effect_style, flash_label, show_damage_float
from ui.pet_widget import PetWidget
from ui.player_panel import PlayerPanel
from ui.quiz_dialog import QuizDialog
from ui.result_dialog import ResultDialog, ReviewDialog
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

        # 1b) 本地设置（玩家名/宠物名/宠物选择/血量上限/题库/脱敏）
        self.store = SettingsStore()
        self.pet_ids: dict[str, str] = {
            "A": self.store.get_pet_id("A"),
            "B": self.store.get_pet_id("B"),
        }
        self.max_hp = self.store.get_max_hp()
        # 应用持久化题库选择（默认科学常识）
        bank_id = self.store.get_bank_id()
        if bank_id and bank_id != self.bank.current_bank:
            self.bank.switch_bank(bank_id)

        # 2) 创建一局对战（宠物模板会被复制一份，避免改坏模板）
        pet_a = self._fresh_with_max_hp(self.pet_templates[0])
        pet_b = self._fresh_with_max_hp(self.pet_templates[1])
        self.battle = Battle(pet_a, pet_b, self.config)
        # 2b) 恢复持久化的玩家名与宠物名（启动与重开共用同一逻辑）
        self._apply_names_to_battle()
        self._busy = False  # 防止答题/动画/结算期间重复点技能
        self._pending_action: dict | None = None  # 当前正在表演的技能信息

        # 2c) 倒计时（v1.3.0）：默认10分钟，设置可改但不持久化，重启恢复10分钟
        self.countdown_total = 600  # 总时长（秒），设置里可改
        self.countdown_left = 600  # 剩余秒数
        self.countdown_timer = QTimer(self)
        self.countdown_timer.setInterval(1000)
        self.countdown_timer.timeout.connect(self._on_countdown_tick)

        # 3) 主题状态：默认暗色，一个变量控制全局
        self.theme = DARK
        self.settings_dialog: SettingsDialog | None = None

        self._build_ui()
        apply_theme(self, self.theme)  # 顶层窗口应用一次，级联到所有子控件
        self._build_animators()
        # v1.2.0：启动即随机先手，无需再点“随机先手”按钮
        self.battle.roll_first()
        # v1.3.0：点过“重新开始”后才启动倒计时（见 _on_restart）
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

    def _fresh_with_max_hp(self, template: Pet) -> Pet:
        """复制宠物模板，并把血量上限应用为设置里的值。"""
        pet = Battle._fresh_copy(template)
        pet.max_hp = self.max_hp
        pet.hp = self.max_hp
        return pet

    def _pet_name_for(self, side_value: str) -> str:
        """返回某侧应显示的宠物名：持久化自定义名优先，否则取当前所选宠物资源名。

        v1.2.1 修复：换宠物时若用户没单独改过名，会把资源名（如“喷火龙”）
        立即写入持久化；因此这里总能拿到与图标匹配的名字，重启不再回退默认。
        """
        custom = self.store.get_pet_name(side_value)
        if custom:
            return custom
        asset = find_pet(self.pet_ids.get(side_value, ""))
        if asset:
            return asset.name
        pet = (self.battle.state.pet_a if side_value == "A"
               else self.battle.state.pet_b)
        return pet.name

    def _apply_names_to_battle(self) -> None:
        """把持久化的玩家名 / 宠物名同步到当前战斗对象（启动与重开共用）。"""
        for side in ("A", "B"):
            self.battle.set_player_name(side, self.store.get_player(side))
            pet = (self.battle.state.pet_a if side == "A"
                   else self.battle.state.pet_b)
            pet.name = self._pet_name_for(side)

    # ---------- 界面 ----------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(12)

        # ===== 顶部：标题 + 一级按钮（重新开始 / 切换主题 / 设置）=====
        # v1.2.0：移除“随机先手”按钮，重开时自动随机先手。
        top_bar = QHBoxLayout()
        title = QLabel("🐾 宠物大对决")
        title.setObjectName("titleLabel")
        top_bar.addWidget(title)
        # v1.3.1：倒计时移到左上角标题右边，字体大小与右上角按钮一致（见 theme.py）
        self.countdown_label = QLabel("⏱ 未开始")
        self.countdown_label.setObjectName("countdownLabel")
        self.countdown_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        # v1.3.1：字体大小与右上角按钮一致（theme.py QPushButton font-size:15px）
        self.countdown_label.setStyleSheet("font-size:15px; font-weight:bold;")
        top_bar.addWidget(self.countdown_label)
        top_bar.addStretch(1)

        self.theme_button = QPushButton("🌙 切换主题")
        self.theme_button.setMinimumHeight(42)
        self.theme_button.clicked.connect(self._on_toggle_theme)

        restart_button = QPushButton("🔄 重新开始")
        restart_button.setMinimumHeight(42)
        restart_button.clicked.connect(self._on_restart)

        settings_button = QPushButton("⚙️ 设置")
        settings_button.setMinimumHeight(42)
        settings_button.clicked.connect(self._open_settings)

        # v1.2.1：技能说明按钮全局只保留一个，放在主窗口右上角“设置”后面
        help_button = QPushButton("📖 技能说明")
        help_button.setMinimumHeight(42)
        help_button.clicked.connect(self._show_skill_help)

        for b in (self.theme_button, restart_button, settings_button, help_button):
            top_bar.addWidget(b)
        root.addLayout(top_bar)

        # ===== 宠物区：左 A / 中间回合提示 / 右 B =====
        pets_row = QHBoxLayout()
        self.pet_a_widget = PetWidget(
            f"{self.store.get_player('A')} 的宠物", side="A")
        self.pet_b_widget = PetWidget(
            f"{self.store.get_player('B')} 的宠物", side="B")
        self.pet_a_widget.update_pet(self.battle.state.pet_a)
        self.pet_b_widget.update_pet(self.battle.state.pet_b)
        # 可编辑名称：回车/失焦保存，同步到设置、日志、面板标题
        self.pet_a_widget.name_committed.connect(
            lambda text: self._on_pet_name_changed(Side.A, text))
        self.pet_b_widget.name_committed.connect(
            lambda text: self._on_pet_name_changed(Side.B, text))
        self.pet_a_widget.title_committed.connect(
            lambda text: self._on_player_title_changed(Side.A, text))
        self.pet_b_widget.title_committed.connect(
            lambda text: self._on_player_title_changed(Side.B, text))
        # 按当前选择加载宠物图（240×240 画布适配）
        self._refresh_pet_images()

        center = QVBoxLayout()
        self.turn_label = QLabel("回合")
        self.turn_label.setObjectName("turnLabel")
        self.turn_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vs = QLabel("VS")
        vs.setObjectName("vsLabel")
        vs.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # v1.3.1：倒计时已移至左上角标题右侧，中间只保留回合提示与 VS
        center.addWidget(self.turn_label)
        center.addWidget(vs)

        pets_row.addWidget(self.pet_a_widget, 3)
        pets_row.addLayout(center, 1)
        pets_row.addWidget(self.pet_b_widget, 3)
        root.addLayout(pets_row)

        # ===== 底部：左右玩家面板 + 中间分割线 =====
        bottom = QHBoxLayout()
        self.panel_a = PlayerPanel(self.store.get_player("A"))
        self.panel_b = PlayerPanel(self.store.get_player("B"))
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
        # 告诉动画控制器当前宠物，便于按 stem 找对应 GIF（缺失则程序化兜底）
        self._sync_animator_stems()

    # ---------- 名称编辑 / 宠物图 ----------

    def _on_pet_name_changed(self, side: Side, text: str) -> None:
        """宠物名被用户编辑：同步到战斗对象、面板与本地设置。"""
        text = text.strip()
        if not text:
            QMessageBox.warning(self, "名称无效", "宠物名不能为空，已恢复原值。")
            return
        pet = (self.battle.state.pet_a if side == Side.A
               else self.battle.state.pet_b)
        pet.name = text
        ok, _ = self.store.set_pet_name(side.value, text)
        if not ok:
            QMessageBox.warning(self, "保存失败", "宠物名仅本次会话生效。")
        self._refresh()

    def _on_player_title_changed(self, side: Side, text: str) -> None:
        """玩家名被用户编辑：同步到战斗日志、回合提示、答题窗、面板标题。"""
        # EditableLabel 传回的是完整标题（如“玩家A 的宠物”或“玩家 A”）,
        # 这里统一按“玩家名”处理：去掉可能存在的“ 的宠物”后缀。
        name = text.strip()
        if name.endswith(" 的宠物"):
            name = name[:-len(" 的宠物")].strip()
        if not name:
            QMessageBox.warning(self, "名称无效", "玩家名不能为空，已恢复原值。")
            return
        ok, _ = self.store.set_player(side.value, name)
        if not ok:
            QMessageBox.warning(self, "保存失败", "玩家名仅本次会话生效。")
            return
        self.battle.set_player_name(side.value, name)
        self._sync_player_titles()
        self._refresh()

    def _sync_player_titles(self) -> None:
        """把当前玩家名刷新到两个宠物卡片标题。

        v1.2.1：玩家名/宠物名/血量只在顶部宠物卡片展示，底部技能面板不再重复显示，
        因此这里只更新卡片标题（面板已无 set_title）。
        """
        name_a = self.battle._player("A")
        name_b = self.battle._player("B")
        self.pet_a_widget.set_title(f"{name_a} 的宠物")
        self.pet_b_widget.set_title(f"{name_b} 的宠物")

    def _refresh_pet_images(self) -> None:
        """按当前 pet_ids 加载双方宠物图（找不到则文字占位）。

        v1.4.3：内置方向性角色（豌豆/寒冰/玉米/西瓜/仙人掌）玩家 B 用
        水平翻转的镜像 PNG，玩家 A 用原图，使双方都朝向对方。
        """
        for side, widget in ((Side.A, self.pet_a_widget),
                             (Side.B, self.pet_b_widget)):
            pet_id = self.pet_ids.get(side.value, "")
            asset = find_pet(pet_id) if pet_id else None
            if not asset:
                widget.set_image(None)
                continue
            if asset.custom:
                path = asset.image_path
            else:
                # 内置宠物：按阵营解析（B 方方向性角色 → *_mirror.png）
                stem = asset.image_path.stem
                path = builtin_pet_image(stem, side.value)
            widget.set_image(path)

    def _sync_animator_stems(self) -> None:
        """把当前宠物 ID 传给动画控制器，并刷新静态图缓存。"""
        for side, animator in self.animators.items():
            pet_id = self.pet_ids.get(side.value, "")
            stem = None
            if pet_id and not pet_id.startswith("custom:"):
                stem = pet_id  # 如 pet_a，用于找 assets/pets/anim/{stem}_*.gif
            animator.set_pet_stem(stem)

    def _on_pet_changed(self, side_value: str, pet_id: str) -> None:
        """设置窗里更换/上传宠物后回调：立即生效并持久化。

        v1.2.1 修复：换宠物时把资源名（如“喷火龙/皮卡丘”）写进持久化宠物名，
        保证图标与名字在重启后仍一致；之后用户若编辑名字，set_pet_name 会覆盖它。
        """
        self.pet_ids[side_value] = pet_id
        self.store.set_pet_id(side_value, pet_id)
        side = Side(side_value)
        asset = find_pet(pet_id)
        widget = self.pet_a_widget if side == Side.A else self.pet_b_widget
        if asset:
            pet = (self.battle.state.pet_a if side == Side.A
                   else self.battle.state.pet_b)
            # 换宠物即采用该宠物的资源名，并立即持久化（图标/名字一致）
            pet.name = asset.name
            widget.set_pet_name(asset.name)
            self.store.set_pet_name(side_value, asset.name)
        self._refresh_pet_images()
        self._sync_animator_stems()
        self._refresh()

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

    def _on_restart(self) -> None:
        """重新开始：满血、清空 buff、随机先手、写日志。

        这是永远可用的“逃生按钮”：即使动画/答题卡在 busy 状态，
        也强制停下所有动画并复位，绝不因 _busy 而失效。
        先清掉 pending 再 stop，避免 stop() 同步发出的 finished 信号
        触发 _on_action_finished 造成误结算或误弹胜负框。
        """
        self._pending_action = None
        for animator in self.animators.values():
            animator.stop()
        self._busy = False

        # 应用当前血量上限：双方满血、清空所有 buff/状态
        pet_a = self._fresh_with_max_hp(self.pet_templates[0])
        pet_b = self._fresh_with_max_hp(self.pet_templates[1])
        self.battle.reset(pet_a, pet_b)  # reset 内部会随机先手并写日志
        # 重开后恢复持久化的玩家名与宠物名（与启动共用同一逻辑）
        self._apply_names_to_battle()
        self.panel_a.set_pet(self.battle.state.pet_a)
        self.panel_b.set_pet(self.battle.state.pet_b)
        self._sync_player_titles()
        # v1.3.0：重开清空本局复盘数据（battle.reset 已清 quiz_stats），启动倒计时
        self.countdown_left = self.countdown_total
        self._update_countdown_label()
        self.countdown_timer.start()
        self._refresh()

    # ---------- 倒计时（v1.3.0） ----------

    def _update_countdown_label(self) -> None:
        """刷新倒计时显示（mm:ss），未开始时显示提示。"""
        if not self.countdown_timer.isActive() and self.countdown_left == self.countdown_total:
            self.countdown_label.setText("⏱ 点击重新开始计时")
            return
        minutes, seconds = divmod(max(0, self.countdown_left), 60)
        self.countdown_label.setText(f"⏱ {minutes:02d}:{seconds:02d}")

    def _on_countdown_tick(self) -> None:
        """每秒递减；答题弹窗打开时也不暂停（全局计时）。"""
        self.countdown_left -= 1
        self._update_countdown_label()
        if self.countdown_left <= 0:
            self.countdown_timer.stop()
            self.countdown_left = 0
            self._update_countdown_label()
            self._on_time_up()

    def _on_time_up(self) -> None:
        """倒计时结束：停止一切操作，按血量判定胜负并进入结算。"""
        if self.battle.state.game_over:
            return
        self._pending_action = None
        for animator in self.animators.values():
            animator.stop()
        self._busy = False
        self.battle.finish_by_timeout()
        self._refresh()
        self._show_result()

    def _on_countdown_changed(self, seconds: int) -> None:
        """设置窗改倒计时时长：不持久化，下局重开生效。"""
        seconds = max(30, min(3600, int(seconds)))
        self.countdown_total = seconds

    def _on_max_hp_changed(self, value: int) -> None:
        """设置窗修改血量上限后立即持久化；下局重开生效。"""
        value = max(10, min(9999, int(value)))
        if value == self.max_hp:
            return
        self.max_hp = value
        self.store.set_max_hp(value)

    @staticmethod
    def _action_for(skill: Skill) -> str:
        """把技能类型映射到动画名。"""
        if skill.skill_type == SkillType.HEAL_HEAVEN:
            return "heal"
        if skill.skill_type == SkillType.BLOOM:
            return "bloom"
        if skill.skill_type == SkillType.BURN:
            return "burn"
        if skill.skill_type == SkillType.BERSERK:
            return "berserk"
        if skill.skill_type in (SkillType.NORMAL_ATTACK, SkillType.POWER_ATTACK):
            return "attack"
        if skill.skill_type == SkillType.DEFEND:
            return "defend"
        return "charge"

    def _opponent_widget(self, side: Side) -> PetWidget:
        return self.pet_b_widget if side == Side.A else self.pet_a_widget

    def _widget_of(self, side: Side) -> PetWidget:
        return self.pet_a_widget if side == Side.A else self.pet_b_widget

    def _on_skill(self, side: Side, skill: Skill) -> None:
        """玩家点了技能按钮：先答题（如需），再播放动作，命中时结算伤害。"""
        state = self.battle.state
        if self._busy or not state.started or state.game_over:
            return
        if side != state.current_side:
            return  # 不是当前玩家的回合，忽略
        # v1.3.0：蓄力（已有蓄力buff）/狂暴（冷却中）按钮禁用判定
        if not self.battle.can_use_skill(side, skill):
            if skill.skill_type == SkillType.BERSERK:
                cd = self.battle.berserk_cooldown_remaining()
                QMessageBox.information(self, "狂暴冷却中", f"还需等待 {cd} 个全局回合。")
            elif skill.skill_type == SkillType.CHARGE:
                QMessageBox.information(self, "无法蓄力", "已有蓄力状态，不能叠加。")
            return

        quiz_correct: bool | None = None
        question: Question | None = None
        if skill.triggers_quiz:
            # 按技能自身的难度区间抽题（普通/天降甘露/吸血 1-5，强力攻击 6-10）。
            # 区间无题时 random_question_by_difficulty 会友好提示并降级到全部题。
            low, high = skill.difficulty_range
            question, fallback_hint = self.bank.random_question_by_difficulty(low, high)
            if fallback_hint:
                QMessageBox.information(self, "难度提示", fallback_hint)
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
                  if action in ("attack", "burn") else None)
        animator.play(action, target)

    def _play_effects(self) -> None:
        """把 battle.last_effects 里的视觉事件播放成飘字/闪烁。"""
        for effect in self.battle.last_effects:
            kind = effect.get("kind", "damage")
            side_str = effect.get("side", "A")
            text, color = effect_style(
                kind, effect.get("amount", 0),
                effect.get("correct"), effect.get("defended", False),
            )
            try:
                side = Side(side_str)
            except ValueError:
                continue
            widget = self._widget_of(side)
            show_damage_float(widget.image_label, text, color, self)
            if kind in ("damage", "selfdamage"):
                flash_label(widget.image_label)

    def _on_impact(self, side: Side) -> None:
        """攻击动画冲到对手身边：此刻结算技能与伤害。"""
        pending = self._pending_action
        if pending is None or pending["side"] != side or pending["applied"]:
            return
        self.battle.apply_skill(
            pending["skill"], pending["correct"], pending["question"]
        )
        pending["applied"] = True
        self._play_effects()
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
            self._play_effects()

        self._pending_action = None
        self._busy = False
        self._refresh()

        # v1.3.0：胜负已分 → 停计时、弹结算界面（确定后进复盘）
        state = self.battle.state
        if state.game_over:
            self.countdown_timer.stop()
            self._show_result()

    # ---------- 结算与复盘（v1.3.0） ----------

    def _show_result(self) -> None:
        """弹出结算界面：胜负大字 + 双方血量，点确定进入复盘。"""
        state = self.battle.state
        names = {
            "A": self.battle._player("A"),
            "B": self.battle._player("B"),
        }
        pa, pb = state.pet_a, state.pet_b
        dlg = ResultDialog(
            winner=state.winner,
            names=names,
            hp_a=(pa.hp, pa.max_hp),
            hp_b=(pb.hp, pb.max_hp),
            theme=self.theme,
            parent=self,
        )
        dlg.exec()
        self._show_review()

    def _show_review(self) -> None:
        """弹出复盘：双方统计 + 本局错题分组 + 导出TXT。"""
        names = {
            "A": self.battle._player("A"),
            "B": self.battle._player("B"),
        }
        stats = {
            "A": self.battle.stats_for("A"),
            "B": self.battle.stats_for("B"),
        }
        dlg = ReviewDialog(stats, names, theme=self.theme, parent=self)
        dlg.exec()

    # ---------- 技能说明（全局唯一） ----------

    def _show_skill_help(self) -> None:
        """右上角唯一的“技能说明”按钮：只显示一份完整规则说明。

        v1.3.1：不再按玩家 A/B 分别列两份，改为统一的八技能规则文本；
        蓄力明确写“提高50%（×1.5）”“提高25%（×1.25）”，避免歧义。
        """
        text = (
            "● 普通攻击：威力 20，需答题，难度 1-5；答对正常伤害，答错伤害减半。\n"
            "● 强力攻击：威力 35，需答题，难度 6-10；答对正常伤害，答错伤害减半。\n"
            "● 天降甘露：需答题，难度 6-10；答对回复 40点血量，答错回复 20点血量；"
            "回血不得超过血量上限。\n"
            "● 沐浴回春：不答题；从当前回合开始，连续 3回合每回合回复 10点血量；"
            "可叠加次数，最多 3 层。\n"
            "● 防御：不答题；受伤减半 1次；可叠加次数，最多 3层。\n"
            "● 蓄力：需答题，答对提高50%（×1.5），答错提高25%（×1.25），"
            "效果持续2个自己的回合，不可叠加。\n"
            "● 灼烧：不需要答题；给对方添加灼烧 debuff：从当前回合开始，"
            "每回合扣除对方 15点血量，累计 3回合。灼烧伤害为真伤，"
            "不受防御减伤影响，不受蓄力加成影响。可叠加次数，最多 3层。\n"
            "● 狂暴：扣除自身 20% 最大血量获得本回合额外行动1次，"
            "每 5 个全局回合最多使用 1次。"
        )
        QMessageBox.information(self, "技能说明", text)

    # ---------- 设置入口 ----------

    def _open_settings(self) -> None:
        if self._busy:
            return
        self.settings_dialog = SettingsDialog(
            self.bank, self.theme, self,
            theme_changed=self._on_theme_changed_from_settings,
            pet_ids=dict(self.pet_ids),
            pet_changed=self._on_pet_changed,
            max_hp=self.max_hp,
            max_hp_changed=self._on_max_hp_changed,
            countdown_seconds=self.countdown_total,
            countdown_changed=self._on_countdown_changed,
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
            winner = self.battle._player(state.winner)
            self.turn_label.setText(f"{winner} 获胜！")
            name = "turnWin"
        elif not state.started:
            self.turn_label.setText("游戏准备中…")
            name = "turnIdle"
        else:
            current = self.battle._player(state.current_side.value)
            self.turn_label.setText(f"轮到 {current}")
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
        """关窗时中止动画与倒计时，清空本局复盘数据（不持久化）。"""
        self.countdown_timer.stop()
        for animator in self.animators.values():
            animator.stop()
        # v1.3.0：关闭软件清空本局统计/复盘数据，下次启动全新一局
        self.battle.reset_quiz_stats()
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # 跨平台统一外观
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
