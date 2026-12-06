"""数据模型：用 dataclass 和 Enum 描述宠物、技能、状态，不含界面代码。

v1.3.0 技能最终规则对应的模型：
- 技能：普攻(1-5)/强力(6-10)/天降甘露(6-10)/蓄力(需答题)/沐浴回春/防御/灼烧/狂暴。
- 灼烧(BURN) 取代旧版吸血(LIFESTEAL)：真伤、可叠 3 层、每层 3 回合。
- 蓄力分“强(×1.5)”“弱(×1.25)”，持续 2 个自己的回合，不可叠加。
- 沐浴回春/防御/灼烧最多 3 层，UI 显示层数与剩余回合。
- 狂暴按全局回合冷却，额外行动也算自己的回合（消耗蓄力持续回合）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from .config import GameConfig


class Side(str, Enum):
    """玩家阵营，用 Enum 避免到处写魔法字符串 "A" / "B"。"""

    A = "A"
    B = "B"


class SkillType(Enum):
    """技能类型，标注是否答题、抽题难度区间。"""

    NORMAL_ATTACK = "normal_attack"  # 普通攻击：答题 1-5，威力20
    POWER_ATTACK = "power_attack"    # 强力攻击：答题 6-10，威力35
    DEFEND = "defend"                # 防御：不答题，受伤减半1次，最多3层
    CHARGE = "charge"                # 蓄力：需答题，答对×1.5/答错×1.25，持续2回合
    HEAL_HEAVEN = "heal_heaven"      # 天降甘露：答题 6-10，答对回40/答错回20
    BLOOM = "bloom"                  # 沐浴回春：不答题，3回合每回合回10，最多3层
    BURN = "burn"                    # 灼烧：不答题，每层每回合15真伤，3回合，最多3层
    BERSERK = "berserk"              # 狂暴：扣20%血，本回合额外行动1次，5回合冷却

    @property
    def is_attack(self) -> bool:
        """是否会造成直接伤害的攻击技能。"""
        return self in (SkillType.NORMAL_ATTACK, SkillType.POWER_ATTACK)

    @property
    def triggers_quiz(self) -> bool:
        """是否触发答题窗口。"""
        return self in QUIZ_SKILLS

    @property
    def difficulty_range(self) -> tuple[int, int]:
        """抽题难度区间。强力攻击与天降甘露 6-10，其余答题技能 1-5。"""
        if self in (SkillType.POWER_ATTACK, SkillType.HEAL_HEAVEN):
            return (6, 10)
        return (1, 5)

    @classmethod
    def parse(cls, value) -> "SkillType":
        """从配置字符串解析技能类型，兼容中文与旧写法。"""
        text = str(value).strip()
        aliases = {
            "普通攻击": cls.NORMAL_ATTACK, "normal_attack": cls.NORMAL_ATTACK,
            "强力攻击": cls.POWER_ATTACK, "power_attack": cls.POWER_ATTACK,
            "防御": cls.DEFEND, "defend": cls.DEFEND,
            "蓄力": cls.CHARGE, "charge": cls.CHARGE,
            "天降甘露": cls.HEAL_HEAVEN, "heal_heaven": cls.HEAL_HEAVEN,
            "沐浴回春": cls.BLOOM, "bloom": cls.BLOOM,
            "灼烧": cls.BURN, "burn": cls.BURN,
            # 旧版吸血配置平滑迁移到灼烧，避免老存档解析失败
            "吸血": cls.BURN, "lifesteal": cls.BURN,
            "狂暴": cls.BERSERK, "berserk": cls.BERSERK,
        }
        if text in aliases:
            return aliases[text]
        try:
            return cls(text)
        except ValueError:
            return cls.NORMAL_ATTACK


# 需要答题的技能集合。v1.3.0：蓄力改为需答题；灼烧不答题。
QUIZ_SKILLS = {
    SkillType.NORMAL_ATTACK,
    SkillType.POWER_ATTACK,
    SkillType.HEAL_HEAVEN,
    SkillType.CHARGE,
}


@dataclass
class Skill:
    """一个技能：名字、类型、威力、说明文字。"""

    name: str
    skill_type: SkillType
    power: int = 0
    description: str = ""

    @property
    def triggers_quiz(self) -> bool:
        return self.skill_type.triggers_quiz

    @property
    def difficulty_range(self) -> tuple[int, int]:
        return self.skill_type.difficulty_range

    @classmethod
    def from_dict(cls, data: dict) -> "Skill":
        return cls(
            name=data.get("name", "未命名技能"),
            skill_type=SkillType.parse(data.get("type", "normal_attack")),
            power=int(data.get("power", 0)),
            description=data.get("description", ""),
        )


@dataclass
class Buff:
    """一个增益/减益效果。

    kind 取值：
      - charge：蓄力，attack_multiplier 为 1.5(强)/1.25(弱)，按“自己的回合”计时；
      - regen：沐浴回春，每回合固定回 heal_per_turn 点，按全局回合计时；
      - burn：灼烧，每回合固定扣 burn_damage 点真伤，按全局回合计时；
      - defend：防御，一层抵挡一次伤害减半，turns_remaining=1。
    just_applied 用于让蓄力“施加当回合不递减”（从下个自己的回合开始计）。
    """

    kind: str = "charge"
    turns_remaining: int = 0
    attack_multiplier: float = 1.0
    charge_strong: bool = True
    heal_per_turn: int = 10
    burn_damage: int = 15
    just_applied: bool = True

    @classmethod
    def charge(cls, config: GameConfig, strong: bool = True) -> "Buff":
        """蓄力：答对强(×1.5)/答错弱(×1.25)，持续 config.charge_turns 个自己的回合。"""
        multiplier = config.charge_multiplier if strong else 1.25
        return cls(kind="charge", attack_multiplier=multiplier,
                   charge_strong=strong, turns_remaining=config.charge_turns)

    @classmethod
    def regen(cls, turns: int = 3, heal: int = 10) -> "Buff":
        """沐浴回春：每回合固定回血。"""
        return cls(kind="regen", turns_remaining=turns, heal_per_turn=heal)

    @classmethod
    def burn(cls, turns: int = 3, damage: int = 15) -> "Buff":
        """灼烧：每回合固定真伤。"""
        return cls(kind="burn", turns_remaining=turns, burn_damage=damage)

    @classmethod
    def defend(cls) -> "Buff":
        """防御：一层抵挡一次伤害减半。"""
        return cls(kind="defend", turns_remaining=1)

    @classmethod
    def from_config(cls, config: GameConfig) -> "Buff":
        """兼容旧调用：默认创建蓄力增益。"""
        return cls.charge(config)


@dataclass
class Pet:
    """一只宠物：血量、技能与多个可叠加状态。"""

    name: str
    max_hp: int
    skills: list[Skill]
    hp: int = 0
    buffs: list[Buff] = field(default_factory=list)
    skip_turns: int = 0  # 预留：v1.3.0 狂暴不再跳过对方，恒为 0

    def __post_init__(self) -> None:
        if self.hp <= 0:
            self.hp = self.max_hp

    @property
    def is_alive(self) -> bool:
        return self.hp > 0

    @property
    def buff(self) -> Optional[Buff]:
        """兼容旧接口：返回第一个蓄力增益（没有则 None）。"""
        for b in self.buffs:
            if b.kind == "charge" and b.turns_remaining > 0:
                return b
        return None

    # ---------- 防御 ----------
    @property
    def defending(self) -> bool:
        """当前是否还有防御层（有任意一层即减伤）。"""
        return self.defend_stacks() > 0

    def defend_stacks(self) -> int:
        return sum(1 for b in self.buffs if b.kind == "defend")

    def consume_defend(self) -> bool:
        """消耗一层防御；成功返回 True。"""
        for i, b in enumerate(self.buffs):
            if b.kind == "defend":
                self.buffs.pop(i)
                return True
        return False

    # ---------- 蓄力 ----------
    def has_charge(self) -> bool:
        return any(b.kind == "charge" and b.turns_remaining > 0
                   for b in self.buffs)

    def charge_multiplier(self) -> float:
        """当前攻击加成倍率；多个蓄力不可叠加，取最大。"""
        mult = 1.0
        for b in self.buffs:
            if b.kind == "charge" and b.turns_remaining > 0:
                mult = max(mult, b.attack_multiplier)
        return mult

    # 旧接口别名，保持 calc_damage 等调用兼容
    def attack_multiplier(self) -> float:
        return self.charge_multiplier()

    # ---------- 沐浴回春 / 灼烧 ----------
    def regen_layers(self) -> list[Buff]:
        return [b for b in self.buffs if b.kind == "regen"]

    def burn_layers(self) -> list[Buff]:
        return [b for b in self.buffs if b.kind == "burn"]

    # ---------- 计时 ----------
    def tick_own_turn(self) -> None:
        """自己的回合结束：蓄力持续回合 -1（施加当回合不减）。"""
        remaining: list[Buff] = []
        for b in self.buffs:
            if b.kind != "charge":
                remaining.append(b)
                continue
            if b.just_applied:
                b.just_applied = False
                remaining.append(b)
                continue
            b.turns_remaining -= 1
            if b.turns_remaining > 0:
                remaining.append(b)
        self.buffs = remaining

    def tick_global(self) -> None:
        """全局回合结束：沐浴回春/灼烧/防御计时 -1（施加当回合即计入）。"""
        remaining: list[Buff] = []
        for b in self.buffs:
            if b.kind == "charge":
                remaining.append(b)
                continue
            b.turns_remaining -= 1
            if b.turns_remaining > 0:
                remaining.append(b)
        self.buffs = remaining

    def status_text(self) -> str:
        """界面状态文字：同时显示多层状态及剩余回合。"""
        parts: list[str] = []
        defend = self.defend_stacks()
        if defend:
            parts.append(f"防御×{defend}（减伤{defend}次）")
        for b in self.buffs:
            if b.kind == "charge" and b.turns_remaining > 0:
                label = "蓄力·强" if b.charge_strong else "蓄力·弱"
                parts.append(f"{label}(×{b.attack_multiplier:g}，剩{b.turns_remaining}回合)")
        # v1.3.1：回春/灼烧是"独立状态"，逐个显示各自的剩余回合，
        # 不再用某个状态的剩余回合代表全部，也不显示"×2 回复15"这类合并数值。
        regen = self.regen_layers()
        if regen:
            lefts = "、".join(f"{b.turns_remaining}" for b in regen)
            parts.append(f"回春×{len(regen)}（剩余{lefts}回合，"
                         f"每个每回合+{regen[0].heal_per_turn}点）")
        burn = self.burn_layers()
        if burn:
            lefts = "、".join(f"{b.turns_remaining}" for b in burn)
            parts.append(f"灼烧×{len(burn)}（剩余{lefts}回合，"
                         f"每个每回合-{burn[0].burn_damage}点真伤）")
        return "、".join(parts) if parts else "正常"

    @classmethod
    def from_dict(cls, data: dict) -> "Pet":
        skills = [Skill.from_dict(item) for item in data.get("skills", [])]
        return cls(
            name=data.get("name", "神秘宠物"),
            max_hp=int(data.get("max_hp", 100)),
            skills=skills,
        )


@dataclass
class BattleState:
    """一局游戏的全部状态，界面只读不写。"""

    pet_a: Pet
    pet_b: Pet
    current_side: Side = Side.A
    started: bool = False
    game_over: bool = False
    winner: str = ""            # 获胜玩家编号 "A" / "B"，平局为空
    turn: int = 0               # 全局回合计数（每次行动 +1，含狂暴额外行动）
    extra_action_side: Side | None = None  # 狂暴产生的额外行动归属方
    logs: list[str] = field(default_factory=list)
