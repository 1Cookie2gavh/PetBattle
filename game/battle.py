"""战斗规则引擎：负责随机先手、伤害计算、状态变化、胜负判定。

这个类完全不依赖 PyQt6，方便单独测试和讲解。
"""
from __future__ import annotations

import random

from .config import GameConfig
from .models import BattleState, Buff, Pet, Side, Skill, SkillType


class Battle:
    """管理一局对战的全部规则。界面只调用它的方法并读取 state。"""

    def __init__(self, pet_a: Pet, pet_b: Pet, config: GameConfig):
        self.config = config
        self.state = BattleState(pet_a=pet_a, pet_b=pet_b)
        # 可编辑的玩家显示名，默认为“玩家A/玩家B”，main 会从设置同步。
        # 战斗日志、胜负提示统一从这里取名，保证改名后所有位置同步。
        self.player_names: dict[str, str] = {"A": "玩家A", "B": "玩家B"}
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
        """随机决定先手，返回先手阵营。重新开始一局时也调用 reset。"""
        first = random.choice(list(Side))
        self.state.current_side = first
        self.state.started = True
        self.state.game_over = False
        self.state.winner = ""
        self.state.logs.append(f"随机先手：{self._player(first.value)} 先手！")
        return first

    def reset(self, pet_a: Pet | None = None, pet_b: Pet | None = None) -> None:
        """重置对战；不传宠物就沿用当前宠物，并把血量/状态全部复原。"""
        a = pet_a or self._fresh_copy(self.state.pet_a)
        b = pet_b or self._fresh_copy(self.state.pet_b)
        self.state = BattleState(pet_a=a, pet_b=b)
        self.state.logs.append("新游戏已准备，请点击“随机先手”开始。")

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
        """按 MVP 规则计算伤害。

        基础伤害 = 技能威力 × 攻击加成；
        答错再 × 0.5；对方防御再 × 0.5；
        四舍五入取整，且不低于最低伤害。
        """
        damage = skill.power * attacker.attack_multiplier()
        if not quiz_correct:
            damage *= self.config.wrong_answer_multiplier
        if defender.defending:
            damage *= self.config.defense_multiplier
        damage = int(round(damage))
        return max(self.config.min_damage, damage)

    def _quiz_detail_log(self, side: str, skill: Skill, question,
                         correct: bool, damage: int) -> str:
        """生成一条完整的答题战斗日志。

        question 使用题库里的原始题目（未打乱），因此四选项顺序、正确答案与
        解析都保留原始顺序，不受答题弹窗选项随机化的影响。
        """
        options = list(getattr(question, "options", []) or [])
        ci = int(getattr(question, "correct_index", 0))
        correct_text = options[ci] if 0 <= ci < len(options) else "?"
        letters = [chr(ord("A") + i) for i in range(len(options))]
        opts_text = " / ".join(f"{letters[i]}.{t}" for i, t in enumerate(options))
        correct_letter = letters[ci] if 0 <= ci < len(letters) else "?"
        result = "答对" if correct else "答错"
        stem = getattr(question, "stem", "")
        explanation = getattr(question, "explanation", "")
        return (f"[回合 {self.state.turn}] {self._player(side)}使用【{skill.name}】，"
                f"题目：{stem}，"
                f"选项：{opts_text}，"
                f"正确答案：{correct_letter}.{correct_text}，"
                f"解析：{explanation}，"
                f"答题结果：{result}，造成伤害：{damage}")

    def apply_skill(self, skill: Skill, quiz_correct: bool | None = None,
                    question=None) -> None:
        """结算当前玩家使用的技能，然后切换回合。

        quiz_correct=None 表示这个技能不触发答题（防御、蓄力）。
        question 为题库原始题目（可选），提供时会写入一条含题干/四选项/
        正确答案/解析的完整答题日志。
        """
        if self.state.game_over or not self.state.started:
            return

        self.state.turn += 1
        actor = self.current_pet()
        target = self.opponent_pet()
        side = self.state.current_side.value
        logs = self.state.logs

        if skill.skill_type == SkillType.DEFEND:
            actor.defending = True
            logs.append(f"[回合 {self.state.turn}] {self._player(side)}的{actor.name}进入防御状态，"
                        f"下次受到的攻击伤害减半。")
            actor.tick_buff()  # 防御也占用一个回合

        elif skill.skill_type == SkillType.CHARGE:
            actor.buff = Buff.from_config(self.config)
            percent = int(round((self.config.charge_multiplier - 1) * 100))
            logs.append(
                f"[回合 {self.state.turn}] {self._player(side)}的{actor.name}开始蓄力，"
                f"攻击力+{percent}%，持续{self.config.charge_turns}回合。"
            )
            # 蓄力这一回合不扣增益回合数，保证后续 2 回合都能加成

        else:  # 普通攻击 / 强力攻击
            correct = True if quiz_correct is None else quiz_correct
            damage = self.calc_damage(skill, actor, target, correct)
            target.hp = max(0, target.hp - damage)

            defending = target.defending
            if question is not None:
                logs.append(self._quiz_detail_log(side, skill, question, correct, damage))
            else:
                logs.append(f"[回合 {self.state.turn}] {self._player(side)}的{actor.name}"
                            f"使用【{skill.name}】，造成 {damage} 点伤害！")
                logs.append("  ├ 答题正确，伤害正常结算。" if correct
                            else "  └ 答题错误，伤害减半。")

            if defending:
                logs.append("  └ 对方防御减伤已生效。")
                target.defending = False  # 防御被这次攻击消耗掉

            actor.tick_buff()  # 攻击后扣减增益回合数

            if target.hp <= 0:
                self.state.game_over = True
                self.state.winner = side
                logs.append(f"🏆 {self._player(side)}获胜！{target.name} 的 HP 归零。")
                return  # 游戏结束，不再切换回合

        # 没结束就切换回合
        self.state.current_side = (Side.B if self.state.current_side == Side.A
                                   else Side.A)
