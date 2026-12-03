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
    """技能类型。只有攻击类技能需要答题。"""

    NORMAL_ATTACK = "normal_attack"  # 普通攻击：触发答题
    POWER_ATTACK = "power_attack"    # 强力攻击：触发答题
    DEFEND = "defend"                # 防御：不答题
    CHARGE = "charge"                # 蓄力：不答题

    @property
    def is_attack(self) -> bool:
        """是不是攻击技能（攻击技能才需要答题）。"""
        return self in (SkillType.NORMAL_ATTACK, SkillType.POWER_ATTACK)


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
        return self.skill_type.is_attack

    @classmethod
    def from_dict(cls, data: dict) -> "Skill":
        return cls(
            name=data.get("name", "未命名技能"),
            skill_type=SkillType(data.get("type", "normal_attack")),
            power=int(data.get("power", 0)),
            description=data.get("description", ""),
        )


@dataclass
class Buff:
    """增益效果：目前只有“攻击力提升”。"""

    attack_multiplier: float
    turns_remaining: int

    @classmethod
    def from_config(cls, config: GameConfig) -> "Buff":
        """按配置创建一个蓄力增益。"""
        return cls(attack_multiplier=config.charge_multiplier,
                   turns_remaining=config.charge_turns)


@dataclass
class Pet:
    """一只宠物：血量、技能、当前防御和增益状态。"""

    name: str
    max_hp: int
    skills: list[Skill]
    hp: int = 0
    defending: bool = False
    buff: Optional[Buff] = None

    def __post_init__(self) -> None:
        # 如果 hp 没填或者填错，就默认满血
        if self.hp <= 0:
            self.hp = self.max_hp

    @property
    def is_alive(self) -> bool:
        return self.hp > 0

    def attack_multiplier(self) -> float:
        """当前攻击加成；没有增益时是 1.0（不增强）。"""
        if self.buff and self.buff.turns_remaining > 0:
            return self.buff.attack_multiplier
        return 1.0

    def tick_buff(self) -> None:
        """回合结束时让增益剩余回合数减 1，减到 0 就清除。"""
        if self.buff is not None:
            self.buff.turns_remaining -= 1
            if self.buff.turns_remaining <= 0:
                self.buff = None

    def status_text(self) -> str:
        """给界面显示的状态文字，例如“防御中、攻击+50%（剩2回合）”。"""
        parts: list[str] = []
        if self.defending:
            parts.append("防御中（受伤减半）")
        if self.buff and self.buff.turns_remaining > 0:
            percent = int(round((self.buff.attack_multiplier - 1) * 100))
            parts.append(f"攻击+{percent}%（剩{self.buff.turns_remaining}回合）")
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
    started: bool = False       # 是否已经点过“随机先手”
    game_over: bool = False
    winner: str = ""            # 获胜玩家编号 "A" 或 "B"
    turn: int = 0               # 回合计数（每次技能结算 +1），用于日志标注
    logs: list[str] = field(default_factory=list)
