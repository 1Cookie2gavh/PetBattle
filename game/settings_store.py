"""本地设置持久化：玩家名、宠物名、双方选用的宠物。

数据保存在游戏本体目录下的 data/settings.json（开发时就是项目 data/settings.json）。
本体目录不可写时（例如 exe 装在 Program Files）自动回退到用户目录
Path.home()/PetBattle/settings.json，保证修改不丢。

对外提供 get_*/set_* 接口：set_* 会同时更新内存并写盘，这就是“持久化接口”。
"""
from __future__ import annotations

import json
from pathlib import Path

from .config import app_dir


class SettingsStore:
    """管理可编辑的显示名称与宠物选择，并持久化到 JSON。"""

    DEFAULTS: dict = {
        "players": {"A": "玩家A", "B": "玩家B"},
        "pet_names": {"A": "", "B": ""},      # 空串表示跟随所选宠物的默认名
        "pet_ids": {"A": "pet_a", "B": "pet_b"},
        "max_hp": 100,                        # 血量上限（可设 200/300+）
        "bank_id": "science",                 # 当前题库：默认科学常识
        "desensitize": True,                  # 题库管理默认脱敏（只显题干列）
    }

    def __init__(self, path: Path | None = None) -> None:
        self.app_path = path or (app_dir() / "data" / "settings.json")
        self.user_path = Path.home() / "PetBattle" / "settings.json"
        self.active_path = self.app_path
        self.data = json.loads(json.dumps(self.DEFAULTS))  # 深拷贝默认值
        self.load()

    # ---------- 读写 ----------

    def load(self) -> None:
        for path in (self.app_path, self.user_path):
            try:
                with path.open("r", encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError, TypeError):
                continue
            if not isinstance(data, dict):
                continue
            # 逐段合并，缺字段时保留默认值，避免旧设置文件缺键导致崩溃
            for key in ("players", "pet_names", "pet_ids"):
                section = data.get(key)
                if isinstance(section, dict):
                    self.data[key].update({k: str(v) for k, v in section.items()})
            if "max_hp" in data:
                try:
                    self.data["max_hp"] = max(1, int(data["max_hp"]))
                except (ValueError, TypeError):
                    pass
            if "bank_id" in data:
                self.data["bank_id"] = str(data["bank_id"])
            if "desensitize" in data:
                self.data["desensitize"] = bool(data["desensitize"])
            self.active_path = path
            return
        self.active_path = self.app_path

    def save(self) -> tuple[bool, str]:
        """持久化到本体目录，失败回退用户目录。返回 (成功, 说明)。"""
        for path in (self.app_path, self.user_path):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("w", encoding="utf-8") as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
                self.active_path = path
                return True, str(path)
            except OSError:
                continue
        return False, "无法写入设置文件（本体目录与用户目录均不可写）。"

    # ---------- 玩家名 ----------

    def get_player(self, side: str) -> str:
        return self.data["players"].get(str(side).upper(), f"玩家{side}")

    def set_player(self, side: str, name: str) -> tuple[bool, str]:
        name = str(name).strip()
        if not name:
            return False, "玩家名不能为空。"
        self.data["players"][str(side).upper()] = name
        return self.save()

    # ---------- 宠物名 ----------

    def get_pet_name(self, side: str) -> str:
        return self.data["pet_names"].get(str(side).upper(), "")

    def set_pet_name(self, side: str, name: str) -> tuple[bool, str]:
        name = str(name).strip()
        if not name:
            return False, "宠物名不能为空。"
        self.data["pet_names"][str(side).upper()] = name
        return self.save()

    # ---------- 宠物选择 ----------

    def get_pet_id(self, side: str) -> str:
        return self.data["pet_ids"].get(str(side).upper(), "pet_a")

    def set_pet_id(self, side: str, pet_id: str) -> tuple[bool, str]:
        self.data["pet_ids"][str(side).upper()] = str(pet_id)
        return self.save()

    # ---------- 血量上限 ----------

    def get_max_hp(self) -> int:
        """血量上限，缺省 100。"""
        try:
            return max(1, int(self.data.get("max_hp", 100)))
        except (ValueError, TypeError):
            return 100

    def set_max_hp(self, value: int | str) -> tuple[bool, str]:
        try:
            hp = int(value)
        except (ValueError, TypeError):
            return False, "血量上限必须是整数。"
        if hp < 1:
            return False, "血量上限必须大于 0。"
        self.data["max_hp"] = hp
        return self.save()

    # ---------- 题库选择 / 脱敏 ----------

    def get_bank_id(self) -> str:
        return str(self.data.get("bank_id", "science"))

    def set_bank_id(self, bank_id: str) -> tuple[bool, str]:
        self.data["bank_id"] = str(bank_id)
        return self.save()

    def get_desensitize(self) -> bool:
        return bool(self.data.get("desensitize", True))

    def set_desensitize(self, enabled: bool) -> tuple[bool, str]:
        self.data["desensitize"] = bool(enabled)
        return self.save()
