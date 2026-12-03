# 🐾 宠物大对决（Python + PyQt6 教学项目）

一个给 4-7 年级学生编写的**离线双人同机回合制宠物对战 + 选择题答题**小游戏。
两个孩子在同一台电脑上轮流操作：选技能 → 攻击时答题 → 结算伤害 → 切换回合。

适合学过 Scratch、正在过渡到 Python 的学生阅读和修改。代码注释全部为中文，
数值集中在配置文件里，改一个数就能看到效果。

---

## 1. 项目结构

```
PythonGameDev/
├── main.py                  # 程序入口 + 主窗口（界面与流程在这里接通）
├── version.py               # 全局版本号 __version__（所有窗口标题统一读取）
├── game/                    # 游戏逻辑：完全不依赖 PyQt，可单独测试
│   ├── __init__.py
│   ├── config.py            # 数值配置 + 资源路径（resource_path / app_dir）
│   ├── models.py            # Pet / Skill / Buff / BattleState 数据模型
│   ├── battle.py            # 战斗规则：随机先手、伤害计算、状态、胜负、题目解析日志
│   ├── question_bank.py     # 题库读写（游戏本体目录优先）+ 导入导出/校验
│   └── cnb_api.py           # CNB 远程更新检查 / 下载 / Issue 反馈（标准库 urllib）
├── ui/                      # 界面层：只负责显示和接收操作
│   ├── __init__.py
│   ├── theme.py             # 双主题 QSS（dark / light），一个变量控制全局
│   ├── pet_widget.py        # 顶部宠物卡片（图片 + 名字/HP/状态）
│   ├── animations.py        # 角色动作：QMovie 帧动画 + 攻击位移 QPropertyAnimation
│   ├── player_panel.py      # 底部玩家操作面板（4 个技能大按钮）
│   ├── quiz_dialog.py       # 模态答题窗口（选项随机 + 解析留存 + 手动关闭）
│   ├── question_editor.py   # 题库管理（拖拽列宽/导入导出/默认脱敏显示）
│   ├── log_dialog.py        # 游戏日志弹窗（只读）
│   ├── settings_dialog.py   # 设置弹窗（题库/日志/反馈/检查更新四个入口）
│   ├── update_dialog.py     # 检查更新弹窗（后台检查/下载/打开下载目录）
│   └── feedback_dialog.py   # 功能反馈弹窗（提交 CNB Issue）
├── data/
│   ├── questions.json       # 内置题库（66 道 Python 基础题）
│   └── pets.json            # 宠物、技能与全部战斗数值
├── assets/
│   ├── pet_a.png            # 玩家 A 宠物图片
│   ├── pet_b.png            # 玩家 B 宠物图片
│   ├── app.ico              # exe 图标
│   └── animations/          # 动作帧 GIF：attack/defend/charge × A/B 共 6 个
└── docs/
    └── 游戏初始提示词.txt    # 原始需求文档
```

## 2. 核心设计决策

- **逻辑与界面分离**：`game/` 里没有任何 PyQt 代码，规则可以单独用 Python 测试；
  `ui/` 只显示数据、发出信号。
- **用 dataclass + Enum 表达状态**：`Side.A/B`、`SkillType.NORMAL_ATTACK` 等，
  避免到处写魔法字符串。
- **数值全部外置**：`data/pets.json` 的 `config` 段控制答错减伤、防御减伤、
  蓄力加成与回合数、最低伤害，学生改 JSON 就能调平衡。
- **双主题一个变量控制**：`ui/theme.py` 的 `DARK` / `LIGHT` 两套色板生成整窗 QSS，
  `self.theme` 一个变量控制主窗口及所有弹窗；子控件只设 `objectName` 不写死颜色，
  切换时自动级联变色。
- **题库在游戏本体目录**：读取优先级 `游戏本体/data/questions.json` →
  `用户目录/PetBattle/questions.json` → 内置只读题库；编辑优先写回游戏本体目录，
  若该目录不可写（例如装在 `C:\Program Files`）会友好提示并回退到用户目录，
  保证修改重启后仍在。
- **选项随机化只在界面层**：`QuizDialog.build_shuffle()` 打乱四选项并记录
  “显示索引 → 原索引”的映射，提交时映射回题库原始索引判断，题库 `correct_index`
  永远不被修改；每次弹窗都重新随机，同一题不同回合顺序都可能不同。
- **资源路径兼容打包**：`resource_path()` 开发时读项目目录，PyInstaller 打包后
  自动读 `sys._MEIPASS` 临时目录（内置题库、图片、动作 GIF）；`app_dir()` 打包后
  指向 exe 所在目录（可写题库）。
- **版本号只定义一次**：`version.py` 的 `__version__`（当前 `1.0.0`）是唯一真源，
  主窗口「宠物对战 v…」、设置窗、反馈窗、更新窗标题都从这里读取，不硬编码。
- **角色动作系统**：`ui/animations.py` 的 `PetAnimator` 用 `QMovie` 播放
  `assets/animations/` 下的 GIF（攻击 13 帧、防御 5 帧、蓄力 7 帧）；攻击时用
  `QPropertyAnimation` + `QEasingCurve.OutCubic` 把宠物图片移到对方身边，命中回调
  `impact` 才结算伤害，随后归位；表演期间锁操作面板，结束发 `finished` 恢复。
  素材缺失或加载失败会退化为静态图闪烁，不会崩溃；关闭窗口时 `closeEvent` 停动画。
- **答题解析留存**：答题后窗口不自动关闭，显示正确答案与解析，由用户点「关闭」；
  无论对错都把「题干 + 四选项原文（题库原始顺序，不受随机化影响）+ 正确答案 +
  解析 + 答题结果 + 伤害」写进 `[回合 N]` 日志。
- **远程更新与反馈**：`game/cnb_api.py` 用标准库 `urllib` 访问 CNB，检查 releases
  并与本地版本语义化比较；有更新弹窗显示版本号与 release notes，下载 `.exe`/`.zip`
  到下载目录；功能反馈通过 CNB Issue 提交，自动附游戏版本与时间。令牌只在
  `game/cnb_api.py` 内部使用，绝不打印到界面或日志。网络操作都在 `QThread` 后台执行，
  UI 有等待提示不卡死。

## 3. 回合流程

```
点「随机先手」→ random 决定 A 或 B 先手
         ↓
当前玩家点技能按钮
         ↓
是攻击技能？ ──是──→ 弹出模态答题窗（选项随机打乱）→ 用户答完点「关闭」
         │              ↓
         │         播放攻击动作（宠物移到对方身边再归位）→ 到达时结算伤害
         │          答对正常伤害 / 答错伤害 ×0.5
         否（防御/蓄力）→ 不答题，原地播放防御/蓄力动作帧 → 直接进入结算
         ↓
结算伤害与状态（防御再 ×0.5，蓄力攻击 ×1.5，最低 1 点，四舍五入）
         ↓
检查 HP ≤ 0？ ──是──→ 显示胜利方，等待「重新开始」
         ↓否
切换回合，回到当前玩家点技能
```

答题窗口是**模态**的（打开时主界面被锁住），答完不自动关闭，用户点「关闭」后
才继续；配合 `_busy` 标志彻底防止重复点击。完整战斗过程会写入日志（含题目原文、
四选项、正确答案、解析），点「⚙ 设置」→「📜 游戏日志」可在只读弹窗中查看回合切换、
技能、答题、伤害、增益与胜负。

伤害公式：

```
基础伤害 = 技能威力 × 攻击加成（蓄力时 1.5）
若答错        → ×0.5
若对方防御中  → ×0.5
结果四舍五入取整，且不低于最低伤害 1
```

## 4. 运行

需要 Python 3.10+ 和 PyQt6 + Pillow。

```bash
pip install PyQt6 Pillow
python main.py
```

## 5. PyInstaller 打包（Windows）

先安装打包工具：

```bash
pip install pyinstaller
```

推荐直接用项目自带的 `.spec` 文件打包（已配置好 data、assets、图标，
且 `console=False` 不弹 CMD 窗口）：

```bash
pyinstaller --onefile --windowed --noconfirm --clean "宠物大对决.spec"
```

或用命令行手动指定（注意 `--add-data` 要把 `assets` 整个带上，内含 `animations/`）：

```bash
pyinstaller --onefile --windowed --noconfirm --clean ^
  --add-data "data;data" ^
  --add-data "assets;assets" ^
  --add-data "game;game" ^
  --add-data "ui;ui" ^
  --icon "assets/app.ico" ^
  --name "宠物大对决" ^
  main.py
```

> `--windowed`（等价 `-w`）让程序以 GUI 方式启动，不显示黑色 CMD 窗口；
> 关闭 exe 窗口后不会残留 Python 后台进程。

> **Windows 下 `--add-data` 的写法**：源路径和目标路径之间用**分号 `;`** 分隔
> （Linux/macOS 用冒号 `:`）。例如 `"assets;assets"` 表示把项目里的 `assets` 文件夹
> 打包到 exe 内部的 `assets` 目录。路径含空格时要加引号。

生成的 exe 在 `dist/宠物大对决.exe`。单文件（`--onefile`）版把整个程序解压到
临时目录运行，**首次启动会慢几秒**（解压内置题库、图片和动作 GIF），属正常现象；
之后会快一些。程序不写注册表，题库修改优先保存在 exe 同目录的
`data/questions.json`；若该目录不可写（例如装在 `C:\Program Files`）则回退到
`C:\Users\<用户名>\PetBattle\questions.json`，重启后仍在。把单个 exe 拷到没装
Python 的 Windows 电脑即可运行（仅支持 Windows）。

## 6. 验收测试清单

- [ ] **版本号统一**：主窗标题「宠物对战 v1.0.0」；设置/反馈/更新窗标题都带同一个版本号（都从 `version.py` 读）。
- [ ] **角色动作**：攻击时宠物播放 13 帧 GIF 并移动到对方身边、命中后归位（表演期间按钮被锁）；防御/蓄力原地播放 5/7 帧不位移；删掉 GIF 后退化为静态闪烁不崩溃；动画中关窗口能正常退出。
- [ ] **答题解析留存**：答完不自动关窗，反馈区显示正确答案+解析，需点「关闭」；日志含「题干+四选项原文（原始顺序）+正确答案+解析+答题结果+伤害」并带 `[回合 N]`。
- [ ] **先手随机**：多次点击「随机先手」，A/B 都可能出现，日志显示结果。
- [ ] **选项随机**：同一题多次弹窗顺序可能不同；判断仍按题库 `correct_index`，反馈显示正确答案内容。
- [ ] **答错伤害减半 / 防御减伤 / buff 持续 / 回合切换 / 胜负判定**：规则与旧版一致，日志可核对。
- [ ] **题库默认脱敏**：打开「设置 → 题库管理」，脱敏复选框默认勾选、表格只显示题干列；取消勾选恢复，答题逻辑不受影响。
- [ ] **题库列宽拖拽 / 导入导出**：拖拽表头分隔线可调列宽；导出 JSON 再导入回来，格式错误文件被拒绝并提示。
- [ ] **题库游戏本体目录**：打包后修改题库写回 exe 同目录 `data/questions.json`；不可写时回退用户目录，重启后仍在。
- [ ] **双主题**：点「切换主题」，主窗口及所有弹窗颜色同步在暗/亮之间变化。
- [ ] **宠物图片**：顶部显示 pet_a.png / pet_b.png；删掉图片显示文字占位不崩溃。
- [ ] **主界面按钮**：主窗只有「随机先手/切换主题/重新开始/设置」四个一级按钮；题库管理/游戏日志/功能反馈/检查更新都在「设置」窗里。
- [ ] **检查更新**：「设置 → 检查更新」能识别更高 tag、显示更新说明、下载 `.exe`/`.zip` 到下载目录并提供「打开下载目录」；网络检查期间 UI 不卡死。
- [ ] **功能反馈**：「设置 → 功能反馈」填标题和内容提交后能创建 CNB Issue，版本号自动填入；失败提示不含令牌。
- [ ] **无 CMD 窗口**：双击 exe 不弹黑色命令行窗口，关闭后无残留 Python 进程。
- [ ] **首次启动慢**：单文件 exe 首次启动需解压资源，慢几秒属正常。
- [ ] **题库为空不崩溃**：删光题目后攻击，弹出友好提示而不是报错。
