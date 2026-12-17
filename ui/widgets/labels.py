"""统一 Label 工厂 — 替代页面中重复的 inline QLabel 样式。

用法:
    from ui.widgets.labels import page_title, status_label
    header.addWidget(page_title("媒体管理", C["scene_video"]))
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from ui.styles import C


def page_title(text: str, color: str = "") -> QLabel:
    """页面标题 — font-size:22px bold，场景色。

    替代 8 处重复的:
        title = QLabel("xxx")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['xxx']};")
    """
    c = color or C["accent"]
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: 22px; font-weight: bold; color: {c}; background: transparent;")
    return label


def section_title(text: str) -> QLabel:
    """分组标题 — font-size:15px bold"""
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: 15px; font-weight: bold; color: {C['text']}; background: transparent;")
    return label


def status_label(text: str = "", color: str = "") -> QLabel:
    """状态文字 — font-size:12px，灰色/彩色。

    替代 6+ 处重复的:
        self._st = QLabel("")
        self._st.setStyleSheet(f"font-size:12px; color:{C['muted']};")
    """
    c = color or C["muted"]
    label = QLabel(text)
    label.setStyleSheet(f"font-size: 12px; color: {c}; background: transparent;")
    return label


def muted_label(text: str) -> QLabel:
    """次要说明文字 — font-size:12px muted"""
    label = QLabel(text)
    label.setStyleSheet(
        f"color: {C['muted']}; font-size: 12px; background: transparent;")
    return label


def section_header(text: str) -> QLabel:
    """分隔标题 — 居中灰色文字，如 "── 或使用规则 ──" """
    label = QLabel(text)
    label.setStyleSheet(
        f"color: {C['muted']}; font-size: 11px; padding: 2px 0; background: transparent;")
    label.setAlignment(Qt.AlignCenter)
    return label
