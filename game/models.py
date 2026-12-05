"""数据模型：用 dataclass 和 Enum 描述宠物、技能、状态，不含界面代码。"""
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
    """技能类型。标注了是否需要答题以及抽题难度区间。"""

    NORMAL_ATTACK = "normal_attack"  # 普通攻击：答题，难度 1-5
    POWER_ATTACK = "power_attack"    # 强力攻击：答题，难度 6-10
    DEFEND = "defend"                # 防御：不答题
    CHARGE = "charge"                # 蓄力：不答题
    HEAL_HEAVEN = "heal_heaven"      # 天降甘露：答题，对40%/错20%回血
    BLOOM = "bloom"                  # 沐浴回春：不答题，3回合每回合回10%血
    LIFESTEAL = "lifesteal"          # 吸血：答题，挂2回合吸血buff
    BERSERK = "berserk"              # 狂暴：不答题，扣20%血并跳过对方一次回合

    @property
    def is_attack(self) -> bool:
        """是不是会造成直接伤害的攻击技能。"""
        return self in (SkillType.NORMAL_ATTACK, SkillType.POWER_ATTACK)

    @property
    def triggers_quiz(self) -> bool:
        """是否触发答题窗口。"""
        return self in QUIZ_SKILLS

    @property
    def difficulty_range(self) -> tuple[int, int]:
        """抽题难度区间；非答题技能返回全区间（不会被用到）。"""
        if self == SkillType.POWER_ATTACK:
            return (6, 10)
        return (1, 5)

    @classmethod
    def parse(cls, value) -> "SkillType":
        """从配置字符串解析技能类型，兼容多种历史写法。"""
        text = str(value).strip()
        aliases = {
            "狂暴": cls.BERSERK,
            "berserk": cls.BERSERK,
            "天降甘露": cls.HEAL_HEAVEN,
            "heal_heaven": cls.HEAL_HEAVEN,
            "沐浴回春": cls.BLOOM,
            "bloom": cls.BLOOM,
            "吸血": cls.LIFESTEAL,
            "lifesteal": cls.LIFESTEAL,
        }
        if text in aliases:
            return aliases[text]
        try:
            return cls(text)
        except ValueError:
            return cls.NORMAL_ATTACK


# 需要答题的技能集合（普通攻击 / 强力攻击 / 天降甘露 / 吸血）
QUIZ_SKILLS = {
    SkillType.NORMAL_ATTACK,
    SkillType.POWER_ATTACK,
    SkillType.HEAL_HEAVEN,
    SkillType.LIFESTEAL,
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
        """是否触发答题窗口。"""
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
    """增益/减益效果。kind 区分：charge 攻击提升 / regen 回春 / lifesteal 吸血。"""

    kind: str = "charge"
    turns_remaining: int = 0
    attack_multiplier: float = 1.0   # charge：攻击倍率
    heal_ratio: float = 0.0          # regen：每回合回复最大血量的比例
    lifesteal_correct: float = 0.0   # lifesteal：答对吸血比例（按造成的伤害）
    lifesteal_wrong: float = 0.0     # lifesteal：答错吸血比例

    @classmethod
    def charge(cls, config: GameConfig) -> "Buff":
        """按配置创建一个蓄力增益。"""
        return cls(kind="charge", attack_multiplier=config.charge_multiplier,
                   turns_remaining=config.charge_turns)

    @classmethod
    def regen(cls, turns: int = 3, heal_ratio: float = 0.10) -> "Buff":
        """沐浴回春：每回合回复最大血量的 heal_ratio。"""
        return cls(kind="regen", turns_remaining=turns, heal_ratio=heal_ratio)

    @classmethod
    def lifesteal(cls, turns: int = 2, correct: float = 0.60,
                  wrong: float = 0.30) -> "Buff":
        """吸血：按造成伤害的比例回血。"""
        return cls(kind="lifesteal", turns_remaining=turns,
                   lifesteal_correct=correct, lifesteal_wrong=wrong)

    @classmethod
    def from_config(cls, config: GameConfig) -> "Buff":
        """兼容旧调用：默认创建蓄力增益。"""
        return cls.charge(config)


@dataclass
class Pet:
    """一只宠物：血量、技能、当前防御和多个可叠加的状态。"""

    name: str
    max_hp: int
    skills: list[Skill]
    hp: int = 0
    defending: bool = False
    buffs: list[Buff] = field(default_factory=list)
    skip_turns: int = 0  # 狂暴造成：跳过接下来 N 次行动

    def __post_init__(self) -> None:
        # 如果 hp 没填或者填错，就默认满血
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

    def attack_multiplier(self) -> float:
        """当前攻击加成；多个蓄力叠加取最大值，没有增益时是 1.0。"""
        mult = 1.0
        for b in self.buffs:
            if b.kind == "charge" and b.turns_remaining > 0:
                mult = max(mult, b.attack_multiplier)
        return mult

    def has_lifesteal(self) -> bool:
        return any(b.kind == "lifesteal" and b.turns_remaining > 0
                   for b in self.buffs)

    def lifesteal_ratio(self, correct: bool) -> float:
        ratio = 0.0
        for b in self.buffs:
            if b.kind != "lifesteal" or b.turns_remaining <= 0:
                continue
            ratio = max(ratio, b.lifesteal_correct if correct
                        else b.lifesteal_wrong)
        return ratio

    def regen_ratio(self) -> float:
        ratio = 0.0
        for b in self.buffs:
            if b.kind == "regen" and b.turns_remaining > 0:
                ratio += b.heal_ratio
        return ratio

    def tick_buff(self) -> None:
        """回合结束时让所有状态剩余回合数减 1，减到 0 就清除。"""
        for b in self.buffs:
            b.turns_remaining -= 1
        self.buffs = [b for b in self.buffs if b.turns_remaining > 0]

    def status_text(self) -> str:
        """给界面显示的状态文字，可同时显示多个状态。"""
        parts: list[str] = []
        if self.defending:
            parts.append("防御中（受伤减半）")
        for b in self.buffs:
            if b.turns_remaining <= 0:
                continue
            if b.kind == "charge":
                percent = int(round((b.attack_multiplier - 1) * 100))
                parts.append(f"蓄力攻击+{percent}%（剩{b.turns_remaining}回合）")
            elif b.kind == "regen":
                parts.append(f"回春每回合+{int(b.heal_ratio*100)}%（剩{b.turns_remaining}回合）")
            elif b.kind == "lifesteal":
                parts.append(f"吸血（剩{b.turns_remaining}回合）")
        if self.skip_turns > 0:
            parts.append(f"将跳过{self.skip_turns}次行动")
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
    """一局游戏的全部状态。界面只读取它，不直接修改它。"""

    pet_a: Pet
    pet_b: Pet
    current_side: Side = Side.A
    started: bool = False       # 是否已经点过“随机先手”（v1.2 起重开自动随机先手）
    game_over: bool = False
    winner: str = ""            # 获胜玩家编号 "A" 或 "B"
    turn: int = 0               # 回合计数（每次技能结算 +1），用于日志标注
    logs: list[str] = field(default_factory=list)
