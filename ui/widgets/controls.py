"""统一控件 — 深色主题 QComboBox / QLineEdit / QPushButton / GlassFrame

与 Web 端设计系统对齐：场景色、毛玻璃风格、发光阴影。
"""

from PySide6.QtWidgets import (QComboBox, QLineEdit, QPushButton, QFrame,
                                QGraphicsDropShadowEffect)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont, QColor
from ui.styles import C, RGBA


# ═══════════════════════════════════════════════════════════════
# StyledComboBox
# ═══════════════════════════════════════════════════════════════

_COMBO_BASE = f"""
    QComboBox {{
        background-color: {C['card']}; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 6px;
        padding: 5px 10px; font-size: 13px; min-height: 22px;
    }}
    QComboBox:hover {{ border-color: {C['muted']}; }}
    QComboBox::drop-down {{ border: none; width: 22px; subcontrol-origin: padding; subcontrol-position: right; }}
    QComboBox::down-arrow {{
        image: none;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 6px solid {C['muted']};
        margin-right: 6px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {C['card']}; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 6px;
        selection-background-color: {RGBA['accent_25']};
        selection-color: {C['white']};
        outline: none; padding: 4px; font-size: 13px;
    }}
    QComboBox QAbstractItemView::item {{
        padding: 5px 8px; min-height: 22px; border-radius: 3px;
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {RGBA['white_06']};
    }}
    QComboBox QAbstractItemView::item:selected {{
        background-color: {RGBA['accent_25']};
        color: {C['white']};
    }}
"""

_LINE_BASE = f"""
    QLineEdit {{
        background-color: {C['card']}; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 6px;
        padding: 6px 12px; font-size: 13px;
    }}
    QLineEdit:focus {{ border-color: {C['accent']}; }}
"""


class StyledComboBox(QComboBox):
    """统一深色主题下拉框"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(_COMBO_BASE)
        self.setCursor(Qt.PointingHandCursor)


class StyledLineEdit(QLineEdit):
    """统一深色主题输入框"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(_LINE_BASE)


# ═══════════════════════════════════════════════════════════════
# GlassFrame — 毛玻璃风格卡片
# ═══════════════════════════════════════════════════════════════

class GlassFrame(QFrame):
    """毛玻璃风格容器卡片。

    Usage:
        card = GlassFrame()
        card.setup_ui()  # 应用默认玻璃样式
        # 或
        card = GlassFrame(border_color=C["scene_video"])
    """
    def __init__(self, border_color: str = "", parent=None):
        super().__init__(parent)
        self._border_color = border_color or C["border"]
        self.setup_ui()

    def setup_ui(self):
        bc = self._border_color
        self.setStyleSheet(f"""
            GlassFrame {{
                background-color: {RGBA['card_glass']};
                border: 1px solid {bc};
                border-radius: 12px;
                padding: 16px;
            }}
        """)

    def set_border_color(self, color: str):
        """动态更换边框色"""
        self._border_color = color
        self.setup_ui()


# ═══════════════════════════════════════════════════════════════
# styled_button — 预设风格按钮工厂
# ═══════════════════════════════════════════════════════════════

def _add_glow(btn: QPushButton, color: str, radius: int = 8):
    """给按钮添加发光阴影"""
    glow = QGraphicsDropShadowEffect(btn)
    glow.setBlurRadius(radius)
    glow.setColor(QColor(color))
    glow.setOffset(0, 0)
    btn.setGraphicsEffect(glow)


def styled_button(text: str = "", accent: bool = False, danger: bool = False,
                  warn: bool = False, small: bool = False,
                  scene: str = "", glow: bool = False) -> QPushButton:
    """创建样式统一的按钮。

    Args:
        text: 按钮文字
        accent: 绿色强调（青绿）
        danger: 红色危险
        warn: 橙色警告
        small: 小号按钮
        scene: 场景色 ('video'→蓝, 'image'→琥珀, 'music'→青绿)
        glow: 是否添加发光阴影
    """
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)

    if scene:
        sc = {"video": C["scene_video"], "image": C["scene_image"],
              "music": C["scene_music"]}.get(scene, C["accent"])
        btn.setStyleSheet(f"""
            QPushButton {{ background-color: {sc}; color: #fff; border: none;
                border-radius: 6px; padding: 6px 16px; font-size: 13px; font-weight: 600; }}
        """)
    elif accent:
        btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['accent']}; color: #fff; border: none;
                border-radius: 6px; padding: 6px 16px; font-size: 13px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #00d4a8; }}
        """)
    elif danger:
        btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['danger']}; color: #fff; border: none;
                border-radius: 6px; padding: 6px 16px; font-size: 13px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #ff5a75; }}
        """)
    elif warn:
        btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['warn']}; color: #fff; border: none;
                border-radius: 6px; padding: 6px 16px; font-size: 13px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #f0b050; }}
        """)
    elif small:
        btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; border: 1px solid {C['border']};
                color: {C['text']}; border-radius: 4px; padding: 3px 8px; font-size: 11px; }}
            QPushButton:hover {{ background: {RGBA['white_06']}; border-color: {C['muted']}; }}
        """)

    if glow:
        color = C["accent"]
        if accent:
            color = C["accent"]
        elif danger:
            color = C["danger"]
        elif warn:
            color = C["warn"]
        elif scene:
            color = {"video": C["scene_video"], "image": C["scene_image"],
                     "music": C["scene_music"]}.get(scene, C["accent"])
        _add_glow(btn, color, 12)

    return btn


# ═══════════════════════════════════════════════════════════════
# glow_effect — 给任意 widget 添加发光
# ═══════════════════════════════════════════════════════════════

def glow_effect(widget, color: str, radius: int = 10, offset: tuple = (0, 0)):
    """给任意 widget 添加发光阴影效果"""
    glow = QGraphicsDropShadowEffect(widget)
    glow.setBlurRadius(radius)
    glow.setColor(QColor(color))
    glow.setOffset(offset[0], offset[1])
    widget.setGraphicsEffect(glow)
    return glow


# ═══════════════════════════════════════════════════════════════
# outline_button — 列表行中的透明边框按钮（"播放"/"改"等）
# ═══════════════════════════════════════════════════════════════

def outline_button(text: str, accent_color: str = "",
                   small: bool = False) -> QPushButton:
    """透明背景 + 边框按钮，适用于列表行内的紧凑操作按钮。

    替代 media_page / db_page / import_page 中 4+ 处重复的
    "播放"/"改"/"浏览" 按钮 inline QSS。
    """
    ac = accent_color or C["accent"]
    if small:
        return _small_outline_btn(text, ac)

    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setStyleSheet(f"""
        QPushButton {{
            background: transparent; color: {C['text_dim']};
            border: 1px solid {C['border']}; border-radius: 4px;
            padding: 3px 10px; font-size: 12px;
        }}
        QPushButton:hover {{
            color: {C['white']}; border-color: {ac};
            background-color: {RGBA['white_04']};
        }}
    """)
    return btn


def _small_outline_btn(text: str, accent_color: str) -> QPushButton:
    """更紧凑的 outline 按钮（3px 8px padding, 11px 字体）"""
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setStyleSheet(f"""
        QPushButton {{
            background: transparent; border: 1px solid {C['border']};
            color: {C['text']}; border-radius: 4px;
            padding: 3px 8px; font-size: 11px;
        }}
        QPushButton:hover {{
            background: {RGBA['white_06']}; border-color: {accent_color};
        }}
    """)
    return btn


def icon_text_button(icon: str, text: str, color: str = "") -> QPushButton:
    """图标+文字按钮 — 替代 import_page 内 3 处重复的 ▶/🗑/📋 按钮。

    icon: emoji 或 Unicode 字符（如 "▶"、"🗑"）
    """
    c = color or C["accent"]
    btn = QPushButton(f"{icon} {text}")
    btn.setCursor(Qt.PointingHandCursor)
    btn.setStyleSheet(f"""
        QPushButton {{
            background: transparent; color: {c};
            border: none; font-size: 13px; padding: 2px 6px;
        }}
        QPushButton:hover {{
            color: {C['white']};
        }}
    """)
    return btn
