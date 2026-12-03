"""全局配置：数值集中放在这里，方便学生修改后快速看到效果。"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path


def resource_path(relative_path: str) -> Path:
    """获取“只读内置资源”路径。

    开发时：读取项目根目录下的文件（例如 data/questions.json）。
    打包后：PyInstaller 会把资源解压到 sys._MEIPASS 指定的临时目录。
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path
    return Path(__file__).resolve().parent.parent / relative_path


def app_dir() -> Path:
    """获取“游戏本体目录”（可写侧）。

    开发时：项目根目录（源码所在目录）。
    打包后：exe 所在的目录，题库会优先写回这里的 data/questions.json。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


@dataclass
class GameConfig:
    """战斗数值配置。默认值与 data/pets.json 中的 config 一致。"""

    wrong_answer_multiplier: float = 0.5   # 答错时伤害乘数
    defense_multiplier: float = 0.5        # 对方防御时伤害乘数
    charge_multiplier: float = 1.5         # 蓄力后的攻击加成
    charge_turns: int = 2                  # 蓄力持续几个回合
    min_damage: int = 1                    # 最低伤害

    @classmethod
    def from_dict(cls, data: dict) -> "GameConfig":
        """从字典读取数值；缺了就用默认值，避免配置写错导致崩溃。"""
        data = data or {}
        return cls(
            wrong_answer_multiplier=float(data.get("wrong_answer_multiplier", 0.5)),
            defense_multiplier=float(data.get("defense_multiplier", 0.5)),
            charge_multiplier=float(data.get("charge_multiplier", 1.5)),
            charge_turns=int(data.get("charge_turns", 2)),
            min_damage=int(data.get("min_damage", 1)),
        )
