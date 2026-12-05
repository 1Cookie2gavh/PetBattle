"""战斗规则引擎：负责随机先手、伤害计算、状态变化、胜负判定。

这个类完全不依赖 PyQt6，方便单独测试和讲解。
v1.2.0 扩展：8 种技能、可叠加状态（蓄力/回春/吸血）、狂暴跳过回合、
分行战斗日志、以及供界面播放伤害飘字的 last_effects 事件。
"""
from __future__ import annotations

import random

from .config import GameConfig
from .models import BattleState, Buff, Pet, Side, Skill, SkillType


class Battle:
    """管理一局对战的全部规则。界面只调用它的方法并读取 state。"""

    HEAL_HEAVEN_CORRECT = 0.40   # 天降甘露答对回复最大血量比例
    HEAL_HEAVEN_WRONG = 0.20     # 天降甘露答错回复最大血量比例
    REGEN_RATIO = 0.10           # 沐浴回春每回合回复比例
    REGEN_TURNS = 3              # 沐浴回春持续回合
    LIFESTEAL_TURNS = 2          # 吸血持续回合
    LIFESTEAL_CORRECT = 0.60     # 吸血答对吸血比例
    LIFESTEAL_WRONG = 0.30       # 吸血答错吸血比例
    BERSERK_SELF_RATIO = 0.20    # 狂暴自扣血比例

    def __init__(self, pet_a: Pet, pet_b: Pet, config: GameConfig):
        self.config = config
        self.state = BattleState(pet_a=pet_a, pet_b=pet_b)
        # 可编辑的玩家显示名，默认为“玩家A/玩家B”，main 会从设置同步。
        self.player_names: dict[str, str] = {"A": "玩家A", "B": "玩家B"}
        # 每次技能结算写入的视觉事件，界面据此播放伤害飘字/闪烁。
        self.last_effects: list[dict] = []
        self.state.logs.append("新游戏已准备，请点击“随机先手”开始。")

    def set_player_name(self, side: str, name: str) -> None:
        """同步可编辑的玩家名（空字符串忽略）。"""
        name = str(name).strip()
        if name:
            self.player_names[str(side).upper()] = name

    def _player(self, side: str) -> str:
        """取玩家显示名，缺省回退为“玩家X”。"""
        return self.player_names.get(str(side).upper(), f"玩家{side}")

    # ---------- 基础查询 ----------

    def current_pet(self) -> Pet:
        """当前行动玩家的宠物。"""
        return (self.state.pet_a if self.state.current_side == Side.A
                else self.state.pet_b)

    def opponent_pet(self) -> Pet:
        """对手的宠物。"""
        return (self.state.pet_b if self.state.current_side == Side.A
                else self.state.pet_a)

    def pet_of(self, side: Side) -> Pet:
        """按阵营取宠物。"""
        return self.state.pet_a if side == Side.A else self.state.pet_b

    # ---------- 流程控制 ----------

    def roll_first(self) -> Side:
        """随机决定先手，返回先手阵营。"""
        first = random.choice(list(Side))
        self.state.current_side = first
        self.state.started = True
        self.state.game_over = False
        self.state.winner = ""
        self.state.logs.append("")
        self.state.logs.append(f"随机先手：{self._player(first.value)} 先手！")
        return first

    def reset(self, pet_a: Pet | None = None, pet_b: Pet | None = None) -> None:
        """重置对战；不传宠物就沿用当前宠物，并把血量/状态全部复原。

        v1.2 起“重新开始”直接满血并随机先手，不再需要单独点“随机先手”。
        """
        a = pet_a or self._fresh_copy(self.state.pet_a)
        b = pet_b or self._fresh_copy(self.state.pet_b)
        self.state = BattleState(pet_a=a, pet_b=b)
        self.last_effects = []
        self.roll_first()

    @staticmethod
    def _fresh_copy(pet: Pet) -> Pet:
        """复制一只满血、无状态的宠物（保留名字、技能等配置）。"""
        return Pet(name=pet.name, max_hp=pet.max_hp,
                   skills=[Skill.from_dict({"name": s.name,
                                            "type": s.skill_type.value,
                                            "power": s.power,
                                            "description": s.description})
                           for s in pet.skills])

    # ---------- 核心结算 ----------

    def calc_damage(self, skill: Skill, attacker: Pet, defender: Pet,
                    quiz_correct: bool) -> int:
        """基础伤害 = 威力 × 攻击加成 × (答错0.5?) × (防御0.5?)，不低于最低值。"""
        damage = skill.power * attacker.attack_multiplier()
        if not quiz_correct:
            damage *= self.config.wrong_answer_multiplier
        if defender.defending:
            damage *= self.config.defense_multiplier
        damage = int(round(damage))
        return max(self.config.min_damage, damage)

    def _heal(self, pet: Pet, amount: int) -> int:
        """给宠物回血，返回实际回复量（不超过上限）。"""
        before = pet.hp
        pet.hp = min(pet.max_hp, pet.hp + max(0, amount))
        return pet.hp - before

    def _effect(self, kind: str, side: Side, amount: int,
                correct: bool | None = None, defended: bool = False) -> None:
        """记录一条界面可播放的视觉效果。"""
        self.last_effects.append({
            "kind": kind,        # damage / selfdamage / heal
            "side": side.value,  # 承受/接受效果的宠物阵营
            "amount": amount,
            "correct": correct,
            "defended": defended,
        })

    def _quiz_detail_log(self, side: str, skill: Skill, question,
                         correct: bool, damage: int) -> list[str]:
        """生成多行答题战斗日志（题干/选项/正确答案/解析/结果各自一行）。

        question 使用题库里的原始题目（未打乱），因此选项顺序、正确答案与
        解析都保留原始顺序，不受答题弹窗选项随机化的影响。解析缺失显示
        “暂无解析”，避免空行或崩溃。
        """
        lines: list[str] = []
        options = [str(t) for t in (getattr(question, "options", []) or []) if str(t)]
        ci = int(getattr(question, "correct_index", 0))
        letters = [chr(ord("A") + i) for i in range(len(options))]
        correct_letter = letters[ci] if 0 <= ci < len(letters) else "?"
        correct_text = options[ci] if 0 <= ci < len(options) else "?"

        lines.append(f"[回合 {self.state.turn}] {self._player(side)}"
                     f"的{getattr(self, '_actor_name', '')}使用【{skill.name}】")
        lines.append(f"  ├ 题目：{getattr(question, 'stem', '')}")
        lines.append("  ├ 选项：")
        for i, text in enumerate(options):
            lines.append(f"  │   {letters[i]}. {text}")
        lines.append(f"  ├ 正确答案：{correct_letter}. {correct_text}")
        explanation = str(getattr(question, "explanation", "") or "").strip()
        lines.append(f"  ├ 解析：{explanation if explanation else '暂无解析'}")
        lines.append(f"  └ 答题结果：{'答对' if correct else '答错'}，"
                     f"造成伤害：{damage}")
        return lines

    def _start_of_turn_effects(self, pet: Pet, side: Side) -> None:
        """回合开始时的持续性效果：回春回血。"""
        ratio = pet.regen_ratio()
        if ratio > 0:
            amount = int(round(pet.max_hp * ratio))
            healed = self._heal(pet, amount)
            self.state.logs.append(
                f"  ├ 沐浴回春：{pet.name} 回复 {healed} 点生命（{int(ratio*100)}%）。"
            )
            self._effect("heal", side, healed)

    def _advance_turn(self) -> None:
        """切换回合，并自动跳过被狂暴影响的玩家（有上限防止死循环）。"""
        self.state.current_side = (Side.B if self.state.current_side == Side.A
                                   else Side.A)
        guard = 0
        while guard < 32:
            guard += 1
            actor = self.current_pet()
            if actor.skip_turns <= 0:
                return
            actor.skip_turns -= 1
            side = self.state.current_side.value
            self.state.logs.append(
                f"[回合 {self.state.turn}] {self._player(side)}的{actor.name}"
                f"受狂暴冲击，跳过本次行动。"
            )
            self.state.current_side = (Side.B if self.state.current_side == Side.A
                                       else Side.A)

    def apply_skill(self, skill: Skill, quiz_correct: bool | None = None,
                    question=None) -> None:
        """结算当前玩家使用的技能，然后推进回合。

        quiz_correct=None 表示技能不触发答题。
        question 为题库原始题目（可选），提供时写入完整多行答题日志。
        """
        if self.state.game_over or not self.state.started:
            return

        self.state.turn += 1
        self.last_effects = []
        actor = self.current_pet()
        target = self.opponent_pet()
        side = self.state.current_side
        side_key = side.value
        logs = self.state.logs
        self._actor_name = actor.name

        # 回合之间空一行，日志更清晰
        logs.append("")
        # 回合开始持续效果（回春）
        self._start_of_turn_effects(actor, side)
        if actor.hp <= 0:
            self.state.game_over = True
            self.state.winner = (Side.B if side == Side.A else Side.A).value
            logs.append(f"🏆 {self._player(self.state.winner)}获胜！")
            return

        if skill.skill_type == SkillType.DEFEND:
            actor.defending = True
            logs.append(
                f"[回合 {self.state.turn}] {self._player(side_key)}的{actor.name}"
                f"进入防御状态，下次受伤减半。"
            )
            actor.tick_buff()

        elif skill.skill_type == SkillType.CHARGE:
            buff = Buff.charge(self.config)
            actor.buffs.append(buff)
            percent = int(round((self.config.charge_multiplier - 1) * 100))
            logs.append(
                f"[回合 {self.state.turn}] {self._player(side_key)}的{actor.name}"
                f"开始蓄力，攻击+{percent}%，持续{self.config.charge_turns}回合。"
            )
            # 蓄力当回合不递减，保证后续回合都有加成

        elif skill.skill_type == SkillType.BLOOM:
            # 沐浴回春：不答题，挂 3 回合回春状态（每回合开始回 10%）
            actor.buffs.append(Buff.regen(self.REGEN_TURNS, self.REGEN_RATIO))
            logs.append(
                f"[回合 {self.state.turn}] {self._player(side_key)}的{actor.name}"
                f"使用【沐浴回春】，接下来{self.REGEN_TURNS}回合每回合回复"
                f"{int(self.REGEN_RATIO*100)}%生命。"
            )
            # 新挂的状态当回合不递减

        elif skill.skill_type == SkillType.BERSERK:
            # 狂暴：扣自身 20% 血（至少保留 1 点），让对手跳过一个回合
            self_cost = max(1, int(round(actor.max_hp * self.BERSERK_SELF_RATIO)))
            actor.hp = max(1, actor.hp - self_cost)
            target.skip_turns += 1
            self._effect("selfdamage", side, self_cost)
            logs.append(
                f"[回合 {self.state.turn}] {self._player(side_key)}的{actor.name}"
                f"进入狂暴！消耗 {self_cost} 点生命，"
                f"{target.name} 将跳过下一次行动。"
            )
            actor.tick_buff()

        elif skill.skill_type == SkillType.HEAL_HEAVEN:
            # 天降甘露：答题，对 40% / 错 20% 回复最大血量
            correct = bool(quiz_correct)
            ratio = self.HEAL_HEAVEN_CORRECT if correct else self.HEAL_HEAVEN_WRONG
            amount = int(round(actor.max_hp * ratio))
            healed = self._heal(actor, amount)
            self._effect("heal", side, healed)
            lines = [f"[回合 {self.state.turn}] {self._player(side_key)}的{actor.name}"
                     f"使用【天降甘露】"]
            if question is not None:
                # [1:] 跳过详情里的标题行，避免与上面技能名重复
                lines.extend(self._quiz_detail_log(side_key, skill, question,
                                                   correct, 0)[1:])
            else:
                lines.append(f"  └ {'答对' if correct else '答错'}")
            lines.append(f"  └ 回复 {healed} 点生命（{int(ratio*100)}%最大生命）。")
            logs.extend(lines)
            actor.tick_buff()

        elif skill.skill_type == SkillType.LIFESTEAL:
            # 吸血：答题，挂 2 回合吸血状态；当次也造成一次伤害并吸血
            correct = bool(quiz_correct)
            actor.buffs.append(Buff.lifesteal(
                self.LIFESTEAL_TURNS,
                self.LIFESTEAL_CORRECT, self.LIFESTEAL_WRONG))
            damage = self.calc_damage(skill, actor, target, correct)
            target.hp = max(0, target.hp - damage)
            defended = target.defending
            self._effect("damage", (Side.B if side == Side.A else Side.A),
                         damage, correct, defended)
            ratio = self.LIFESTEAL_CORRECT if correct else self.LIFESTEAL_WRONG
            healed = self._heal(actor, int(round(damage * ratio)))
            self._effect("heal", side, healed)
            lines = [f"[回合 {self.state.turn}] {self._player(side_key)}的{actor.name}"
                     f"使用【吸血】，造成 {damage} 点伤害，回复 {healed} 点生命"]
            if question is not None:
                detail = self._quiz_detail_log(side_key, skill, question,
                                               correct, damage)
                lines = [lines[0]] + detail[1:]
            if defended:
                lines.append("  └ 对方防御减伤已生效。")
                target.defending = False
            logs.extend(lines)
            actor.tick_buff()

        else:  # 普通攻击 / 强力攻击
            correct = True if quiz_correct is None else quiz_correct
            damage = self.calc_damage(skill, actor, target, correct)
            target.hp = max(0, target.hp - damage)
            target_side = Side.B if side == Side.A else Side.A
            defended = target.defending
            self._effect("damage", target_side, damage, correct, defended)

            # 吸血状态：按本次造成伤害的比例回血
            ls_ratio = actor.lifesteal_ratio(correct)
            if ls_ratio > 0:
                healed = self._heal(actor, int(round(damage * ls_ratio)))
                self._effect("heal", side, healed)

            if question is not None:
                logs.extend(self._quiz_detail_log(side_key, skill, question,
                                                  correct, damage))
            else:
                logs.append(
                    f"[回合 {self.state.turn}] {self._player(side_key)}的{actor.name}"
                    f"使用【{skill.name}】，造成 {damage} 点伤害！"
                )
                logs.append("  ├ 答题正确，伤害正常结算。" if correct
                            else "  └ 答题错误，伤害减半。")

            if defended:
                logs.append("  └ 对方防御减伤已生效。")
                target.defending = False

            actor.tick_buff()

        # 胜负判定
        if not target.is_alive or not actor.is_alive:
            if not target.is_alive and not actor.is_alive:
                self.state.game_over = True
                self.state.winner = ""  # 同归于尽
                logs.append("💥 双方同时倒下，平局！")
            elif not target.is_alive:
                self.state.game_over = True
                self.state.winner = side_key
                logs.append(
                    f"🏆 {self._player(side_key)}获胜！{target.name} 的 HP 归零。"
                )
            else:
                self.state.game_over = True
                self.state.winner = (Side.B if side == Side.A else Side.A).value
                logs.append(
                    f"🏆 {self._player(self.state.winner)}获胜！"
                    f"{actor.name} 力竭倒下。"
                )
            return

        self._advance_turn()
