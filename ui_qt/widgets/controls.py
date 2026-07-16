"""统一控件 — 深色主题 QComboBox / QLineEdit / QPushButton，全局样式一致"""

from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from ui_qt.styles import C

# 公共基础样式（不覆盖全局 QSS，只补平台差异）
_COMBO_STYLE = f"""
    QComboBox {{
        background-color: #0a0f18; color: #cdd6e0;
        border: 1px solid {C['border']}; border-radius: 4px;
        padding: 4px 8px; font-size: 13px;
    }}
    QComboBox:hover {{ border-color: {C['accent']}; }}
    QComboBox::drop-down {{ border: none; width: 20px; }}
    QComboBox::down-arrow {{ image: none; border: none; }}
    QComboBox QAbstractItemView {{
        background-color: #121826; color: #cdd6e0;
        border: 1px solid {C['border']}; border-radius: 4px;
        selection-background-color: rgba(0,184,148,0.3);
        selection-color: #ffffff;
        outline: none; padding: 4px; font-size: 13px;
    }}
    QComboBox QAbstractItemView::item {{
        padding: 5px 8px; min-height: 20px;
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: rgba(255,255,255,0.05);
    }}
"""

_LINE_STYLE = f"""
    QLineEdit {{
        background-color: #0a0f18; color: #cdd6e0;
        border: 1px solid {C['border']}; border-radius: 4px;
        padding: 5px 10px; font-size: 13px;
    }}
    QLineEdit:focus {{ border-color: {C['accent']}; }}
"""


class StyledComboBox(QComboBox):
    """统一深色主题下拉框"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(_COMBO_STYLE)


class StyledLineEdit(QLineEdit):
    """统一深色主题输入框"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(_LINE_STYLE)


def styled_button(text: str = "", accent: bool = False, danger: bool = False,
                  warn: bool = False, small: bool = False) -> QPushButton:
    """创建样式统一的按钮。

    Args:
        text: 按钮文字
        accent: 绿色强调
        danger: 红色危险
        warn: 橙色警告
        small: 小号按钮
    """
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)

    if accent:
        btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['accent']}; color: #fff; border: none;
                border-radius: 4px; padding: 5px 14px; font-size: 12px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #00d4a8; }}
        """)
    elif danger:
        btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['danger']}; color: #fff; border: none;
                border-radius: 4px; padding: 5px 14px; font-size: 12px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #ff5a75; }}
        """)
    elif warn:
        btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['warn']}; color: #fff; border: none;
                border-radius: 4px; padding: 5px 14px; font-size: 12px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #f0b050; }}
        """)
    elif small:
        btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; border: 1px solid {C['border']};
                color: {C['text']}; border-radius: 3px; padding: 2px 6px; font-size: 10px; }}
            QPushButton:hover {{ background: rgba(255,255,255,0.06); }}
        """)
    return btn
