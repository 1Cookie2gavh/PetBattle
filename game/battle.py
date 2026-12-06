"""战斗规则引擎：先手、伤害计算、状态变化、狂暴冷却、复盘统计、胜负判定。

v1.3.0 最终规则：
- 伤害顺序：基础威力 → 蓄力(×1.5/×1.25) → 答错×0.5 → 防御×0.5 → 四舍五入最低1。
- 灼烧为真伤，每回合固定每层 15 点，最多 3 层，不走伤害公式。
- 狂暴扣 20% 最大血，本回合额外行动 1 次，按全局回合冷却 5 回合。
- 蓄力只影响普攻/强力攻击，按“自己的回合”计时，不可叠加。
- 记录本局答题统计与错题，供结算复盘使用。

这个类完全不依赖 PyQt6，方便单独测试。
"""
from __future__ import annotations

import random

from .config import GameConfig
from .models import BattleState, Buff, Pet, Side, Skill, SkillType


class Battle:
    """管理一局对战的全部规则。界面只调用它的方法并读取 state。"""

    HEAL_HEAVEN_CORRECT = 40   # 天降甘露答对回复固定点数
    HEAL_HEAVEN_WRONG = 20     # 天降甘露答错回复固定点数
    REGEN_HEAL = 10            # 沐浴回春每回合固定回血
    REGEN_TURNS = 3            # 沐浴回春持续回合
    BURN_DAMAGE = 15           # 灼烧每层每回合真伤
    BURN_TURNS = 3             # 灼烧每层持续回合
    MAX_STACKS = 3             # 回春/防御/灼烧最多层数
    BERSERK_SELF_RATIO = 0.20  # 狂暴自扣血比例
    BERSERK_COOLDOWN = 5       # 狂暴冷却全局回合数

    def __init__(self, pet_a: Pet, pet_b: Pet, config: GameConfig):
        self.config = config
        self.state = BattleState(pet_a=pet_a, pet_b=pet_b)
        self.player_names: dict[str, str] = {"A": "玩家A", "B": "玩家B"}
        self.last_effects: list[dict] = []
        self._berserk_last_turn = -99      # 上次使用狂暴的全局回合序号
        self.quiz_stats = self._blank_stats()
        self.state.logs.append("新游戏已准备，请点击“重新开始”开始对战。")

    # ---------- 复盘统计 ----------

    @staticmethod
    def _blank_stats() -> dict:
        return {
            "A": {"total": 0, "correct": 0, "wrong": 0, "wrong_questions": []},
            "B": {"total": 0, "correct": 0, "wrong": 0, "wrong_questions": []},
        }

    def reset_quiz_stats(self) -> None:
        self.quiz_stats = self._blank_stats()

    def record_quiz(self, side: str, question, correct: bool) -> None:
        """记录一次答题。question 为题库原始题，错题保存供复盘展示。"""
        key = str(side).upper()
        if key not in self.quiz_stats:
            return
        stat = self.quiz_stats[key]
        stat["total"] += 1
        if correct:
            stat["correct"] += 1
        else:
            stat["wrong"] += 1
            stat["wrong_questions"].append(question)

    def stats_for(self, side: str) -> dict:
        stat = self.quiz_stats.get(str(side).upper(), self._blank_stats()["A"])
        total = stat["total"]
        correct = stat["correct"]
        wrong = stat["wrong"]
        return {
            "total": total,
            "correct": correct,
            "wrong": wrong,
            "correct_rate": (correct / total * 100) if total else 0.0,
            "wrong_rate": (wrong / total * 100) if total else 0.0,
            "wrong_questions": list(stat["wrong_questions"]),
        }

    def set_player_name(self, side: str, name: str) -> None:
        name = str(name).strip()
        if name:
            self.player_names[str(side).upper()] = name

    def _player(self, side: str) -> str:
        return self.player_names.get(str(side).upper(), f"玩家{side}")

    # ---------- 基础查询 ----------

    def current_pet(self) -> Pet:
        return (self.state.pet_a if self.state.current_side == Side.A
                else self.state.pet_b)

    def opponent_pet(self) -> Pet:
        return (self.state.pet_b if self.state.current_side == Side.A
                else self.state.pet_a)

    def pet_of(self, side: Side) -> Pet:
        return self.state.pet_a if side == Side.A else self.state.pet_b

    # ---------- 狂暴冷却 ----------

    def berserk_cooldown_remaining(self) -> int:
        """当前还剩几个全局回合不能使用狂暴；0 表示可用。"""
        if self._berserk_last_turn < 0:
            return 0
        current_turn_no = self.state.turn + 1
        elapsed = current_turn_no - self._berserk_last_turn
        return max(0, self.BERSERK_COOLDOWN - elapsed)

    def can_use_skill(self, side: Side, skill: Skill) -> bool:
        """UI 用：该玩家现在能否使用某技能（蓄力/狂暴禁用判定）。"""
        state = self.state
        if state.game_over or not state.started or side != state.current_side:
            return False
        pet = self.current_pet()
        if skill.skill_type == SkillType.CHARGE and pet.has_charge():
            return False
        if skill.skill_type == SkillType.BERSERK and self.berserk_cooldown_remaining() > 0:
            return False
        return True

    # ---------- 流程控制 ----------

    def roll_first(self) -> Side:
        """随机决定先手。"""
        first = random.choice(list(Side))
        self.state.current_side = first
        self.state.started = True
        self.state.game_over = False
        self.state.winner = ""
        self.state.logs.append("")
        self.state.logs.append(f"随机先手：{self._player(first.value)} 先手！")
        return first

    def reset(self, pet_a: Pet | None = None, pet_b: Pet | None = None) -> None:
        """重置对战：满血、清空状态、随机先手、清空复盘统计与狂暴冷却。"""
        a = pet_a or self._fresh_copy(self.state.pet_a)
        b = pet_b or self._fresh_copy(self.state.pet_b)
        self.state = BattleState(pet_a=a, pet_b=b)
        self.last_effects = []
        self._berserk_last_turn = -99
        self.quiz_stats = self._blank_stats()
        self.roll_first()

    @staticmethod
    def _fresh_copy(pet: Pet) -> Pet:
        """复制一只满血、无状态的宠物。"""
        return Pet(name=pet.name, max_hp=pet.max_hp,
                   skills=[Skill.from_dict({"name": s.name,
                                            "type": s.skill_type.value,
                                            "power": s.power,
                                            "description": s.description})
                           for s in pet.skills])

    # ---------- 伤害与效果 ----------

    def calc_damage(self, skill: Skill, attacker: Pet, defender: Pet,
                    quiz_correct: bool) -> int:
        """普攻/强力攻击伤害：威力→蓄力→答错减半→防御减半→取整最低1。"""
        damage = float(skill.power)
        damage *= attacker.charge_multiplier()
        if not quiz_correct:
            damage *= self.config.wrong_answer_multiplier
        if defender.defending:
            damage *= self.config.defense_multiplier
        return max(self.config.min_damage, int(round(damage)))

    def _heal(self, pet: Pet, amount: int) -> int:
        before = pet.hp
        pet.hp = min(pet.max_hp, pet.hp + max(0, amount))
        return pet.hp - before

    def _hurt_true(self, pet: Pet, amount: int) -> int:
        """真伤：直接扣血，最低 0，不受防御影响。返回实际扣血量。"""
        before = pet.hp
        pet.hp = max(0, pet.hp - max(0, amount))
        return before - pet.hp

    def _effect(self, kind: str, side: Side, amount: int,
                correct: bool | None = None, defended: bool = False) -> None:
        self.last_effects.append({
            "kind": kind, "side": side.value, "amount": amount,
            "correct": correct, "defended": defended,
        })

    def _quiz_detail_log(self, side: str, skill: Skill, question,
                         correct: bool, damage: int) -> list[str]:
        """生成多行答题日志（题干/选项/正确/解析/结果各一行）。"""
        lines: list[str] = []
        options = [str(t) for t in (getattr(question, "options", []) or []) if str(t)]
        ci = int(getattr(question, "correct_index", 0))
        letters = [chr(ord("A") + i) for i in range(len(options))]
        correct_letter = letters[ci] if 0 <= ci < len(letters) else "?"
        correct_text = options[ci] if 0 <= ci < len(options) else "?"
        lines.append(f"[回合 {self.state.turn}] {self._player(side)}"
                     f"的{self._actor_name}使用【{skill.name}】")
        lines.append(f"  ├ 题目：{getattr(question, 'stem', '')}")
        lines.append("  ├ 选项：")
        for i, text in enumerate(options):
            lines.append(f"  │   {letters[i]}. {text}")
        lines.append(f"  ├ 正确答案：{correct_letter}. {correct_text}")
        explanation = str(getattr(question, "explanation", "") or "").strip()
        lines.append(f"  ├ 解析：{explanation if explanation else '暂无解析'}")
        lines.append(f"  └ 答题结果：{'答对' if correct else '答错'}，伤害 {damage}")
        return lines

    # ---------- 回合开始/结束的持续效果 ----------

    def _start_of_turn_effects(self, pet: Pet, side: Side, logs: list[str]) -> None:
        """自己回合开始：每个回春/灼烧状态独立结算、各自分行记录、各自递减。

        v1.3.1 修正：回春/灼烧是"独立状态"而非可合并的层数。
        - 每个状态固定每回合回 10 / 扣 15 真伤，各自持续 3 回合；
        - 连续使用 2 次 = 2 个独立状态，每回合合计回 20 / 扣 30，
          但日志按状态逐条显示，不写"×2 回复15"这类合并数值；
        - 满血时回春显示"已满血，未回复"，避免"回复0点"误导。
        """
        total_heal = 0
        total_burn = 0
        remain: list[Buff] = []

        for b in pet.buffs:
            if b.kind == "regen":
                actual = self._heal(pet, b.heal_per_turn)
                total_heal += actual
                b.turns_remaining -= 1
                if actual > 0:
                    logs.append(f"  ├ 沐浴回春（剩余{max(0, b.turns_remaining)}回合）："
                                f"回复 {actual} 点生命。")
                else:
                    logs.append(f"  ├ 沐浴回春（剩余{max(0, b.turns_remaining)}回合）："
                                f"已满血，未回复。")
                if b.turns_remaining > 0:
                    remain.append(b)
            elif b.kind == "burn":
                actual = self._hurt_true(pet, b.burn_damage)
                total_burn += actual
                b.turns_remaining -= 1
                logs.append(f"  ├ 灼烧（剩余{max(0, b.turns_remaining)}回合）："
                            f"受到 {actual} 点真伤。")
                if b.turns_remaining > 0:
                    remain.append(b)
            else:
                # 蓄力/防御：不在这里结算，原样保留
                remain.append(b)

        pet.buffs = remain
        if total_heal > 0:
            self._effect("heal", side, total_heal)
        if total_burn > 0:
            self._effect("selfdamage", side, total_burn)

    # ---------- 核心结算 ----------

    def apply_skill(self, skill: Skill, quiz_correct: bool | None = None,
                    question=None) -> None:
        """结算当前玩家使用的技能，然后推进回合。"""
        if self.state.game_over or not self.state.started:
            return

        side = self.state.current_side
        side_key = side.value
        actor = self.current_pet()
        target = self.opponent_pet()
        logs = self.state.logs
        self._actor_name = actor.name

        # 全局回合计数：每次行动 +1（含狂暴额外行动）
        current_turn_no = self.state.turn + 1
        self.state.turn += 1
        self.last_effects = []
        logs.append("")

        # 回合开始持续效果（回春/灼烧）
        self._start_of_turn_effects(actor, side, logs)
        if actor.hp <= 0:
            self._finish_by_hp(actor, side, logs)
            return

        # 记录答题统计（复盘用）
        if quiz_correct is not None and question is not None:
            self.record_quiz(side_key, question, bool(quiz_correct))

        st = skill.skill_type

        if st == SkillType.DEFEND:
            if actor.defend_stacks() < self.MAX_STACKS:
                actor.buffs.append(Buff.defend())
                logs.append(f"[回合 {self.state.turn}] {self._player(side_key)}"
                            f"的{actor.name}防御×{actor.defend_stacks()}，受伤减半1次。")
            else:
                logs.append(f"[回合 {self.state.turn}] 防御已达上限3层。")

        elif st == SkillType.BLOOM:
            if len(actor.regen_layers()) < self.MAX_STACKS:
                actor.buffs.append(Buff.regen(self.REGEN_TURNS, self.REGEN_HEAL))
                lefts = "、".join(str(b.turns_remaining)
                                 for b in actor.regen_layers())
                logs.append(f"[回合 {self.state.turn}] {self._player(side_key)}"
                            f"的{actor.name}添加一个沐浴回春状态"
                            f"（现有{len(actor.regen_layers())}个，剩余{lefts}回合，"
                            f"每个每回合回{self.REGEN_HEAL}点）。")
            else:
                logs.append(f"[回合 {self.state.turn}] 沐浴回春已达上限3个状态。")

        elif st == SkillType.CHARGE:
            strong = bool(quiz_correct)
            # 蓄力不可叠加：先清掉已有蓄力
            actor.buffs = [b for b in actor.buffs if b.kind != "charge"]
            buff = Buff.charge(self.config, strong=strong)
            actor.buffs.append(buff)
            label = "强" if strong else "弱"
            logs.append(f"[回合 {self.state.turn}] {self._player(side_key)}"
                        f"的{actor.name}获得蓄力·{label}（×{buff.attack_multiplier:g}，"
                        f"提高{int(round((buff.attack_multiplier-1)*100))}%），"
                        f"持续{self.config.charge_turns}个自己的回合。")
            if question is not None:
                logs.extend(self._quiz_detail_log(side_key, skill, question,
                                                   strong, 0)[1:])

        elif st == SkillType.BURN:
            if len(target.burn_layers()) < self.MAX_STACKS:
                target.buffs.append(Buff.burn(self.BURN_TURNS, self.BURN_DAMAGE))
                lefts = "、".join(str(b.turns_remaining)
                                 for b in target.burn_layers())
                logs.append(f"[回合 {self.state.turn}] {self._player(side_key)}"
                            f"的{actor.name}对{target.name}施加一个灼烧状态"
                            f"（现有{len(target.burn_layers())}个，剩余{lefts}回合，"
                            f"每个每回合{self.BURN_DAMAGE}点真伤）。")
            else:
                logs.append(f"[回合 {self.state.turn}] {target.name}灼烧已达上限3个状态。")

        elif st == SkillType.HEAL_HEAVEN:
            correct = bool(quiz_correct)
            amount = self.HEAL_HEAVEN_CORRECT if correct else self.HEAL_HEAVEN_WRONG
            healed = self._heal(actor, amount)
            self._effect("heal", side, healed)
            lines = [f"[回合 {self.state.turn}] {self._player(side_key)}"
                     f"的{actor.name}使用【天降甘露】"]
            if question is not None:
                lines.extend(self._quiz_detail_log(side_key, skill, question,
                                                   correct, 0)[1:])
            else:
                lines.append(f"  └ {'答对' if correct else '答错'}")
            lines.append(f"  └ 回复 {healed} 点生命（{'答对40' if correct else '答错20'}点）。")
            logs.extend(lines)

        elif st == SkillType.BERSERK:
            cost = max(1, int(round(actor.max_hp * self.BERSERK_SELF_RATIO)))
            actor.hp = max(1, actor.hp - cost)
            self._berserk_last_turn = current_turn_no
            self.state.extra_action_side = side  # 本回合额外行动
            self._effect("selfdamage", side, cost)
            cd = self.berserk_cooldown_remaining()
            logs.append(f"[回合 {self.state.turn}] {self._player(side_key)}"
                        f"的{actor.name}进入狂暴！消耗 {cost} 点生命，"
                        f"本回合额外行动1次；冷却剩余 {cd} 个全局回合。")

        else:  # 普通攻击 / 强力攻击
            correct = True if quiz_correct is None else quiz_correct
            defended = target.defending
            damage = self.calc_damage(skill, actor, target, correct)
            if defended:
                target.consume_defend()
            target.hp = max(0, target.hp - damage)
            target_side = Side.B if side == Side.A else Side.A
            self._effect("damage", target_side, damage, correct, defended)
            if question is not None:
                logs.extend(self._quiz_detail_log(side_key, skill, question,
                                                   correct, damage))
            else:
                logs.append(f"[回合 {self.state.turn}] {self._player(side_key)}"
                            f"的{actor.name}使用【{skill.name}】，造成 {damage} 点伤害！")
            if defended:
                logs.append("  └ 对方防御减伤已生效（消耗1层）。")

        # 自己的回合结束：蓄力持续回合 -1（施加当回合不减）
        actor.tick_own_turn()

        # 胜负判定
        if not target.is_alive or not actor.is_alive:
            self._finish_by_hp(actor, side, logs)
            return

        self._advance_turn()

    def _finish_by_hp(self, actor: Pet, side: Side, logs: list[str]) -> None:
        """血量归零时判定胜负；血量相等视为平局。"""
        target = self.opponent_pet()
        self.state.game_over = True
        self.state.extra_action_side = None
        # 先按“谁先归零”判定，血量相等（同归于尽）为平局
        if actor.hp <= 0 and target.hp <= 0:
            self.state.winner = ""
            logs.append("💥 双方同时倒下，平局！")
        elif actor.hp <= 0:
            opposite = Side.B if side == Side.A else Side.A
            self.state.winner = opposite.value
            logs.append(f"🏆 {self._player(opposite.value)}获胜！"
                        f"{actor.name} 的 HP 归零。")
        else:
            self.state.winner = side.value
            logs.append(f"🏆 {self._player(side.value)}获胜！"
                        f"{target.name} 的 HP 归零。")

    def finish_by_timeout(self) -> None:
        """倒计时结束：比较双方血量判定胜负，相等为平局。"""
        if self.state.game_over:
            return
        logs = self.state.logs
        logs.append("")
        logs.append("⏰ 倒计时结束，进入结算！")
        a_hp = self.state.pet_a.hp
        b_hp = self.state.pet_b.hp
        self.state.game_over = True
        self.state.extra_action_side = None
        if a_hp > b_hp:
            self.state.winner = "A"
            logs.append(f"🏆 {self._player('A')}获胜！剩余血量 {a_hp} > {b_hp}。")
        elif b_hp > a_hp:
            self.state.winner = "B"
            logs.append(f"🏆 {self._player('B')}获胜！剩余血量 {b_hp} > {a_hp}。")
        else:
            self.state.winner = ""
            logs.append(f"🤝 双方剩余血量均为 {a_hp}，平局！")

    def _advance_turn(self) -> None:
        """推进回合：狂暴额外行动保持当前玩家，否则正常切换。"""
        if self.state.extra_action_side is not None:
            self.state.extra_action_side = None
            return
        self.state.current_side = (Side.B if self.state.current_side == Side.A
                                   else Side.A)
