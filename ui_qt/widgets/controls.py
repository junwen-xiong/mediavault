"""统一控件 — 深色主题 QComboBox / QLineEdit / QPushButton，全局样式一致"""

from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from ui_qt.styles import C

# 公共基础样式（不覆盖全局 QSS，只补平台差异）
_COMBO_STYLE = f"""
    QComboBox {{
        background-color: {C['card']}; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 4px;
        padding: 3px 6px; font-size: 12px;
    }}
    QComboBox:hover {{ border-color: {C['muted']}; }}
    QComboBox::drop-down {{ border: none; width: 18px; }}
    QComboBox QAbstractItemView {{
        background-color: {C['card']}; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 4px;
        selection-background-color: rgba(0,184,148,0.25);
        selection-color: {C['white']}; outline: none;
        padding: 3px; font-size: 12px;
    }}
"""

_LINE_STYLE = f"""
    QLineEdit {{
        background-color: {C['card']}; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 4px;
        padding: 4px 8px; font-size: 12px;
    }}
    QLineEdit:focus {{ border-color: {C['accent']}; }}
"""


class StyledComboBox(QComboBox):
    """统一深色主题下拉框，所有页面共用"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(_COMBO_STYLE)
        self.view().setStyleSheet("")  # 清掉 view 继承的局部样式，走 QSS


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
