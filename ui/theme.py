"""双主题：用一个 theme 变量（“dark” / “light”）生成整窗 QSS。

用法：
    apply_theme(main_window, theme)   # 顶层窗口设置一次，样式自动级联到所有子控件
    apply_theme(some_dialog, theme)   # 独立弹窗单独再设置一次

子控件里不要用内联 setStyleSheet 写死颜色，而是设置 objectName，
由这里的 QSS 统一控制，这样切换主题时所有控件会一起变色。
"""
from __future__ import annotations

from PyQt6.QtWidgets import QWidget

DARK = "dark"
LIGHT = "light"

# 每种主题的色板。改这里就能整体换色。
_PALETTES = {
    DARK: {
        "window_bg": "#1e1e2e",
        "panel_bg": "#27293d",
        "card_bg": "#2e3148",
        "input_bg": "#21233a",
        "text": "#e6e6f0",
        "text_muted": "#a6a6c0",
        "border": "#454a6b",
        "accent": "#82aaff",
        "success": "#7ee0a1",
        "warn": "#ffb86c",
        "danger": "#ff6b81",
        "button_bg": "#3a3f63",
        "button_text": "#f0f0ff",
        "button_hover": "#4a5080",
        "button_pressed": "#5a6199",
        "button_disabled_bg": "#33354a",
        "button_disabled_text": "#777a95",
        "table_bg": "#24263c",
        "table_alt": "#2a2d46",
        "table_grid": "#3a3e5c",
        "header_bg": "#3a3f63",
        "header_text": "#e6e6f0",
        "selection_bg": "#5570b0",
        "selection_text": "#ffffff",
        "grass": "#4caf50",
    },
    LIGHT: {
        "window_bg": "#f0f2f8",
        "panel_bg": "#ffffff",
        "card_bg": "#ffffff",
        "input_bg": "#fafafa",
        "text": "#222222",
        "text_muted": "#666666",
        "border": "#cccccc",
        "accent": "#1565c0",
        "success": "#2e7d32",
        "warn": "#e65100",
        "danger": "#c62828",
        "button_bg": "#e3e8f5",
        "button_text": "#1a1a1a",
        "button_hover": "#d2daf0",
        "button_pressed": "#bcc9e8",
        "button_disabled_bg": "#eeeeee",
        "button_disabled_text": "#999999",
        "table_bg": "#ffffff",
        "table_alt": "#f5f7fc",
        "table_grid": "#dcdcdc",
        "header_bg": "#dce4f5",
        "header_text": "#222222",
        "selection_bg": "#a8c4f0",
        "selection_text": "#000000",
        "grass": "#4caf50",
    },
}

_TEMPLATE = """
QWidget {{
    background: {window_bg};
    color: {text};
    font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
}}
QMainWindow, QDialog {{ background: {window_bg}; }}

/* 普通标签 */
QLabel {{ color: {text}; }}
QLabel#hintLabel {{ color: {text_muted}; font-size: 12px; }}
QLabel#titleLabel {{ color: {accent}; font-size: 26px; font-weight: bold; }}
QLabel#turnLabel {{ color: {danger}; font-size: 22px; font-weight: bold; }}
QLabel#turnWin {{ color: {success}; font-size: 22px; font-weight: bold; }}
QLabel#turnIdle {{ color: {warn}; font-size: 22px; font-weight: bold; }}
QLabel#vsLabel {{ color: {text_muted}; font-size: 40px; font-weight: bold; }}
QLabel#petTitle {{ color: {text_muted}; font-size: 18px; font-weight: bold; }}
QLabel#petName {{ color: {text}; font-size: 22px; font-weight: bold; }}
QLabel#petImage {{ color: {text_muted}; font-size: 40px; }}
QLabel#hpLabel {{ color: {text}; font-size: 16px; }}
QLabel#statusLabel {{ color: {text_muted}; }}
QLabel#playerTitle {{ color: {accent}; font-size: 20px; font-weight: bold; }}
QLabel#playerActive {{ color: {success}; font-size: 20px; font-weight: bold; }}
QLabel#playerIdle {{ color: {text_muted}; font-size: 20px; font-weight: bold; }}
QLabel#playerOver {{ color: {text_muted}; font-size: 20px; font-weight: bold; }}
QLabel#quizTip {{ color: {accent}; font-size: 13px; }}
QLabel#stemLabel {{ color: {text}; font-size: 18px; font-weight: bold; }}
QLabel#feedbackOk {{ color: {success}; font-size: 15px; font-weight: bold; }}
QLabel#feedbackBad {{ color: {danger}; font-size: 15px; font-weight: bold; }}
QLabel#feedbackWarn {{ color: {warn}; font-size: 14px; }}
QLabel#difficultyLabel {{ color: {warn}; font-size: 14px; font-weight: bold; }}
QRadioButton#quizOption {{ color: {text}; font-size: 15px; padding: 4px; }}

/* 可编辑名称标签：鼠标悬停提示可点击 */
QLabel#petName, QLabel#petTitle, QLabel#playerActive, QLabel#playerIdle, QLabel#playerOver {{
    text-decoration: underline;
    text-decoration-color: {border};
}}
QComboBox#petCombo {{
    background: {input_bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 4px;
    padding: 6px 8px;
    font-size: 14px;
    min-height: 32px;
}}
QGroupBox {{
    color: {accent};
    border: 1px solid {border};
    border-radius: 6px;
    margin-top: 8px;
    font-size: 15px;
    font-weight: bold;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}

/* 按钮 */
QPushButton {{
    background: {button_bg};
    color: {button_text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 15px;
    font-weight: bold;
}}
QPushButton:hover {{ background: {button_hover}; }}
QPushButton:pressed {{ background: {button_pressed}; }}
QPushButton:disabled {{
    background: {button_disabled_bg};
    color: {button_disabled_text};
}}
QPushButton#skillButton {{ text-align: left; padding-left: 12px; font-size: 16px; }}
QPushButton#submitButton {{ font-size: 16px; min-height: 44px; }}
QPushButton#closeButton {{ font-size: 15px; min-height: 40px; }}
QPushButton#settingsButton {{ text-align: left; padding-left: 16px; font-size: 16px; min-height: 40px; }}

/* 卡片 / 分隔线 */
QFrame#petCard {{
    background: {card_bg};
    border: 1px solid {border};
    border-radius: 8px;
}}
QFrame#panelFrame {{ background: {panel_bg}; border: 1px solid {border}; border-radius: 8px; }}

/* 血条 */
QProgressBar {{
    background: {input_bg};
    border: 1px solid {border};
    border-radius: 6px;
    text-align: center;
    height: 26px;
    color: {text};
}}

/* 日志 / 只读文本 */
QTextEdit, QTextBrowser {{
    background: {input_bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    font-size: 15px;
    padding: 8px;
}}

/* 单行输入框（反馈标题等） */
QLineEdit {{
    background: {input_bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 4px;
    padding: 6px 8px;
    font-size: 14px;
    selection-background-color: {selection_bg};
    selection-color: {selection_text};
}}

/* 表格（题库管理） */
QTableWidget {{
    background: {table_bg};
    alternate-background-color: {table_alt};
    gridline-color: {table_grid};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    selection-background-color: {selection_bg};
    selection-color: {selection_text};
}}
QHeaderView::section {{
    background: {header_bg};
    color: {header_text};
    border: 1px solid {table_grid};
    padding: 4px;
    font-weight: bold;
}}
QTableWidget::item {{ padding: 2px; }}

/* 下拉框 / 复选框 / 单选按钮 */
QComboBox {{
    background: {input_bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 4px;
    padding: 2px 6px;
}}
QComboBox QAbstractItemView {{
    background: {input_bg};
    color: {text};
    selection-background-color: {selection_bg};
    selection-color: {selection_text};
}}
QCheckBox, QRadioButton {{ color: {text}; font-size: 14px; }}
"""


def build_qss(theme: str) -> str:
    """按主题名生成 QSS 字符串。未知主题名一律回退到暗色。"""
    palette = _PALETTES.get(theme, _PALETTES[DARK])
    return _TEMPLATE.format(**palette)


def apply_theme(widget: QWidget, theme: str) -> None:
    """把某个主题的 QSS 应用到控件；QSS 会自动级联到它的所有子控件。"""
    widget.setStyleSheet(build_qss(theme))


def restyle(widget: QWidget) -> None:
    """控件的 objectName 变化后调用，强制它重新匹配一遍 QSS。

    例如回合提示会在“普通 / 获胜 / 未开始”三种颜色间切换，只改 objectName
    不会自动刷新样式，必须 unpolish + polish 才会生效。
    """
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()
