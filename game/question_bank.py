"""题库读写：内置题库只读，用户编辑优先写回游戏本体目录。

路径说明：
- builtin_path：内置只读题库。开发时是项目 data/questions.json，
  打包后是 PyInstaller 解压到 sys._MEIPASS 里的那一份。
- app_path：游戏本体目录下的 data/questions.json（开发时等于项目同名文件，
  打包后等于 exe 所在目录/data/questions.json）。用户编辑优先写回这里。
- user_path：备用目录 Path.home()/PetBattle/questions.json。
  当 exe 所在目录不可写（例如装在 C:\\Program Files）时回退到这里。

读取优先级：app_path -> user_path -> builtin_path。
写入优先级：app_path -> （失败则友好提示并回退）user_path。
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from .config import app_dir, resource_path


@dataclass
class Question:
    """一道单项选择题：题干、四个选项、正确答案索引、解析、难度。"""

    stem: str
    options: list[str] = field(default_factory=lambda: ["", "", "", ""])
    correct_index: int = 0          # 0 表示 A，1 表示 B，以此类推
    explanation: str = ""
    difficulty: int = 1             # 难度 1-10；旧题库缺此字段时按 1 处理

    def is_valid(self) -> bool:
        """保存前校验：题干非空、四个选项非空、已选择正确答案。"""
        return (bool(self.stem.strip())
                and len(self.options) >= 4
                and all(bool(o.strip()) for o in self.options[:4])
                and 0 <= self.correct_index < 4)

    def to_dict(self) -> dict:
        return {
            "stem": self.stem,
            "options": self.options[:4],
            "correct_index": self.correct_index,
            "explanation": self.explanation,
            "difficulty": self.difficulty,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Question":
        options = list(data.get("options", []))
        # 选项不足 4 个时用空字符串补齐，保证界面表格不会越界
        while len(options) < 4:
            options.append("")
        # 难度容错：非整数、越界、缺失都回退为 1，避免脏数据导致崩溃
        try:
            difficulty = int(data.get("difficulty", 1))
        except (ValueError, TypeError):
            difficulty = 1
        difficulty = max(1, min(10, difficulty))
        return cls(
            stem=str(data.get("stem", "")),
            options=[str(o) for o in options[:4]],
            correct_index=int(data.get("correct_index", 0)),
            explanation=str(data.get("explanation", "")),
            difficulty=difficulty,
        )


class QuestionBank:
    """题库管理器：负责加载 / 保存 / 导入导出 / 查询题目。"""

    def __init__(self) -> None:
        self.builtin_path: Path = resource_path("data/questions.json")
        self.app_path: Path = app_dir() / "data" / "questions.json"
        self.user_path: Path = Path.home() / "PetBattle" / "questions.json"
        self.using_user_file: bool = False   # 当前是否在使用可写的覆盖题库
        self.used_fallback: bool = False     # 最近一次保存是否回退到了用户目录
        self.active_path: Path = self.builtin_path
        self.questions: list[Question] = []
        self.load()

    # ---------- 加载与保存 ----------

    def load(self) -> None:
        """按 app_path -> user_path -> builtin_path 的顺序读取题库。"""
        for path in (self.app_path, self.user_path, self.builtin_path):
            loaded = self._read_file(path)
            if loaded is not None:
                self.questions = loaded
                self.using_user_file = path in (self.app_path, self.user_path)
                self.active_path = path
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
                return None, f"第 {i} 道题不完整：题干、四个选项都要填，并选择正确答案。"
            questions.append(q)
        return questions, f"校验通过，共 {len(questions)} 道题。"

    def save(self, questions: list[Question]) -> tuple[bool, str]:
        """保存题库：优先写回游戏本体 data/questions.json。

        若本体目录不可写（例如 exe 在只读目录），给出友好提示并回退到用户目录。
        返回 (是否成功, 提示信息)。
        """
        for i, q in enumerate(questions, start=1):
            if not q.is_valid():
                return False, f"第 {i} 道题不完整：题干、四个选项都要填，并选择正确答案。"

        payload = {"questions": [q.to_dict() for q in questions]}
        first_error = ""

        # 1) 优先写回游戏本体目录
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

        # 2) 回退到用户目录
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
            # 开发模式下 app_path 就是 builtin_path，绝不能删除内置文件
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
        """按难度区间 [low, high] 随机抽题。

        返回 (题目, 提示信息)。若该区间没有题目，给出友好提示并降级为
        从全部题目中抽取（题库为空时题目为 None）。绝不抛异常。
        提示信息为空字符串表示正常取到题目。
        """
        if not self.questions:
            return None, "题库为空，无法出题。"

        pool = [q for q in self.questions if low <= q.difficulty <= high]
        if pool:
            return random.choice(pool), ""

        # 降级：区间无题 -> 从全部题目抽取，并给出提示
        hint = (f"题库中没有难度 {low}-{high} 的题目，"
                f"已自动降级为从全部题目中抽取。")
        return random.choice(self.questions), hint
