"""题库读写：内置题库只读，用户编辑优先写回游戏本体目录。

v1.2.0 起支持多题库：科学常识（默认）/英语单词/Python基础/C++基础，
每个题库有独立 JSON 文件，通过 QuestionBank.switch_bank() 切换。

路径说明：
- builtin_path：内置只读题库（打包后在 sys._MEIPASS 里）。
- app_path：游戏本体目录下的题库文件，用户编辑优先写回这里。
- user_path：备用目录 Path.home()/PetBattle/<文件名>，本体不可写时回退。
读取优先级：app_path -> user_path -> builtin_path。
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from .config import app_dir, resource_path


# 多题库注册表：id -> (显示名, JSON 文件名)
# v1.3.0：按需求固定顺序，共 9 个题库；默认“小学科学实验”。
BANKS: dict[str, tuple[str, str]] = {
    "science_experiment": ("小学科学实验", "questions_science_experiment.json"),
    "science": ("科学常识", "questions_science.json"),
    "math": ("小学数学计算", "questions_math.json"),
    "english": ("小学英语单词", "questions_english.json"),
    "english_phrase": ("小学英语单词、词组", "questions_english_phrase.json"),
    "scratch": ("Scratch题库", "questions_scratch.json"),
    "python_words": ("Python常见英语单词", "questions_python_words.json"),
    "python": ("Python基础", "questions_python.json"),
    "cpp": ("C++基础", "questions_cpp.json"),
}
DEFAULT_BANK = "science_experiment"


@dataclass
class Question:
    """一道单项选择题：题干、2-4 个选项、正确答案索引、解析、难度。"""

    stem: str
    options: list[str] = field(default_factory=lambda: ["", "", "", ""])
    correct_index: int = 0          # 0 表示 A，1 表示 B，以此类推
    explanation: str = ""
    difficulty: int = 1             # 难度 1-10；旧题库缺此字段时按 1 处理

    def is_valid(self) -> bool:
        """保存前校验：题干非空、2-4 个选项非空、正确答案索引在范围内。"""
        opts = [str(o).strip() for o in self.options if str(o).strip()]
        return (bool(self.stem.strip())
                and 2 <= len(opts) <= 4
                and len(opts) == len(self.options)
                and 0 <= self.correct_index < len(self.options))

    def to_dict(self) -> dict:
        return {
            "stem": self.stem,
            "options": list(self.options),
            "correct_index": self.correct_index,
            "explanation": self.explanation,
            "difficulty": self.difficulty,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Question":
        options = [str(o) for o in list(data.get("options", []))]
        if not options:
            options = ["", "", "", ""]
        try:
            difficulty = int(data.get("difficulty", 1))
        except (ValueError, TypeError):
            difficulty = 1
        difficulty = max(1, min(10, difficulty))
        try:
            ci = int(data.get("correct_index", 0))
        except (ValueError, TypeError):
            ci = 0
        if not 0 <= ci < len(options):
            ci = 0
        return cls(
            stem=str(data.get("stem", "")),
            options=options,
            correct_index=ci,
            explanation=str(data.get("explanation", "")),
            difficulty=difficulty,
        )

    @property
    def explanation_text(self) -> str:
        """解析缺失时显示“暂无解析”，界面和日志统一用这个属性。"""
        return self.explanation.strip() or "暂无解析"


class QuestionBank:
    """题库管理器：负责加载 / 保存 / 导入导出 / 查询题目 / 切换题库。"""

    def __init__(self, bank_id: str | None = None) -> None:
        self.current_bank = bank_id if bank_id in BANKS else DEFAULT_BANK
        self.using_user_file: bool = False
        self.used_fallback: bool = False
        self.active_path: Path = self.builtin_path
        self.questions: list[Question] = []
        self.load()

    # ---------- 多题库路径 ----------

    @property
    def bank_name(self) -> str:
        """当前题库的显示名。"""
        return BANKS.get(self.current_bank, (self.current_bank, ""))[0]

    @property
    def filename(self) -> str:
        return BANKS.get(self.current_bank, ("", "questions.json"))[1]

    @property
    def builtin_path(self) -> Path:
        return resource_path("data") / self.filename

    @property
    def app_path(self) -> Path:
        return app_dir() / "data" / self.filename

    @property
    def user_path(self) -> Path:
        return Path.home() / "PetBattle" / self.filename

    def bank_names(self) -> list[tuple[str, str]]:
        """供下拉框使用：[(bank_id, 显示名), ...]（按注册顺序）。"""
        return [(key, value[0]) for key, value in BANKS.items()]

    @staticmethod
    def bank_item_names() -> list[tuple[str, str]]:
        """供题库管理下拉使用：[(bank_id, "显示名：N道题目"), ...]。

        v1.3.0：数量从各题库 JSON 实时统计（优先用户覆盖文件），导入/删除
        后重新打开下拉即可看到更新后的数量。按需求固定顺序排列。
        """
        result: list[tuple[str, str]] = []
        for bank_id, (name, filename) in BANKS.items():
            count = 0
            for base in (app_dir() / "data" / filename,
                         Path.home() / "PetBattle" / filename,
                         resource_path("data") / filename):
                loaded = QuestionBank._read_file(base)
                if loaded is not None:
                    count = len(loaded)
                    break
            result.append((bank_id, f"{name}：{count}道题目"))
        return result

    def switch_bank(self, bank_id: str) -> None:
        """切换题库并重新加载。未知 id 回退到默认题库。"""
        if bank_id not in BANKS:
            bank_id = DEFAULT_BANK
        self.current_bank = bank_id
        self.load()

    # ---------- 加载与保存 ----------

    def load(self) -> None:
        """按 app_path -> user_path -> builtin_path 的顺序读取当前题库。"""
        for path in (self.app_path, self.user_path, self.builtin_path):
            loaded = self._read_file(path)
            if loaded is not None:
                self.questions = loaded
                self.active_path = path
                self.using_user_file = (path == self.app_path
                                        or path == self.user_path)
                if path == self.app_path:
                    # 开发模式下 app_path 与 builtin_path 是同一个文件，不算“覆盖”
                    if path.resolve() != self.builtin_path.resolve():
                        self.using_user_file = True
                return
        self.questions = []
        self.using_user_file = False
        self.active_path = self.builtin_path

    @staticmethod
    def _read_file(path: Path) -> list[Question] | None:
        """读取一个题库 JSON 文件；文件不存在或格式错误返回 None。"""
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError, TypeError):
            return None
        items = data.get("questions", []) if isinstance(data, dict) else data
        if not isinstance(items, list):
            return None
        return [Question.from_dict(item) for item in items if isinstance(item, dict)]

    @staticmethod
    def validate_file(path: str | Path) -> tuple[list[Question] | None, str]:
        """导入前校验 JSON 文件。返回 (题目列表或 None, 提示信息)。"""
        path = Path(path)
        if not path.is_file():
            return None, f"文件不存在：{path}"
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError, TypeError) as exc:
            return None, f"不是合法的 JSON 文件：{exc}"
        items = data.get("questions") if isinstance(data, dict) else data
        if not isinstance(items, list) or not items:
            return None, "题库格式应为 {\"questions\": [...]}，且题目列表不能为空。"
        questions: list[Question] = []
        for i, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                return None, f"第 {i} 个题目不是对象。"
            q = Question.from_dict(item)
            if not q.is_valid():
                return None, (f"第 {i} 道题不完整：题干、2-4个选项都要填，"
                              f"并选择正确答案。")
            questions.append(q)
        return questions, f"校验通过，共 {len(questions)} 道题。"

    def save(self, questions: list[Question]) -> tuple[bool, str]:
        """保存当前题库：优先写回游戏本体目录，失败回退到用户目录。"""
        for i, q in enumerate(questions, start=1):
            if not q.is_valid():
                return False, (f"第 {i} 道题不完整：题干、2-4个选项都要填，"
                               f"并选择正确答案。")

        payload = {"questions": [q.to_dict() for q in questions]}
        first_error = ""
        try:
            self.app_path.parent.mkdir(parents=True, exist_ok=True)
            with self.app_path.open("w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            self.questions = list(questions)
            self.using_user_file = True
            self.used_fallback = False
            self.active_path = self.app_path
            return True, f"题库已保存到游戏本体目录：{self.app_path}"
        except OSError as exc:
            first_error = str(exc)

        try:
            self.user_path.parent.mkdir(parents=True, exist_ok=True)
            with self.user_path.open("w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        except OSError as exc2:
            return False, (f"游戏本体目录不可写（{first_error}），"
                           f"备用目录也保存失败：{exc2}")

        self.questions = list(questions)
        self.using_user_file = True
        self.used_fallback = True
        self.active_path = self.user_path
        return True, (f"游戏本体目录不可写（{first_error}），已自动回退保存到用户目录："
                      f"{self.user_path}。题库修改依然会保留。")

    @staticmethod
    def export_file(path: str | Path, questions: list[Question]) -> tuple[bool, str]:
        """把当前题库导出到用户指定的 JSON 文件。"""
        path = Path(path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8") as f:
                json.dump({"questions": [q.to_dict() for q in questions]},
                          f, ensure_ascii=False, indent=2)
        except OSError as exc:
            return False, f"导出失败：{exc}"
        return True, f"题库已导出到：{path}"

    def reset_to_builtin(self) -> tuple[bool, str]:
        """删除可写覆盖题库，下次启动恢复内置题库。"""
        try:
            if (self.app_path.exists()
                    and self.app_path.resolve() != self.builtin_path.resolve()):
                self.app_path.unlink()
            if self.user_path.exists():
                self.user_path.unlink()
        except OSError as exc:
            return False, f"删除用户题库失败：{exc}"
        self.load()
        return True, "已恢复内置题库（重启程序后生效）。"

    # ---------- 随机出题 ----------

    def random_question(self) -> Question | None:
        """随机抽一道题；题库为空时返回 None，由调用方友好提示。"""
        if not self.questions:
            return None
        return random.choice(self.questions)

    def random_question_by_difficulty(
        self, low: int, high: int
    ) -> tuple[Question | None, str]:
        """按难度区间 [low, high] 随机抽题，区间无题时降级并提示。"""
        if not self.questions:
            return None, f"「{self.bank_name}」题库为空，无法出题。"

        pool = [q for q in self.questions if low <= q.difficulty <= high]
        if pool:
            return random.choice(pool), ""

        hint = (f"「{self.bank_name}」题库中没有难度 {low}-{high} 的题目，"
                f"已自动降级为从全部题目中抽取。")
        return random.choice(self.questions), hint
