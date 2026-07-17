"""分页导航控件 — QWidget 实现，替代 ui/components/page_nav.py"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QLabel, QLineEdit
from PySide6.QtCore import Signal
from components.config import PAGE_SIZE
from ui_qt.styles import C, RGBA


def paginate(items: list, page: int) -> tuple:
    """分页切片"""
    total_pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * PAGE_SIZE
    return items[start:start + PAGE_SIZE], total_pages


class PageNav(QWidget):
    """分页导航栏：◀ 上一页 | 第1/10页 | 下一页 ▶ | 跳转 [___] GO"""
    page_changed = Signal(int)

    def __init__(self, parent=None, accent_color: str = ""):
        super().__init__(parent)
        self._page = 0
        self._total = 1
        self._accent = accent_color or C["accent"]

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(8)

        self._prev = QPushButton("◀ 上一页")
        self._prev.setMinimumWidth(80)
        self._prev.setStyleSheet(f"""
            QPushButton {{
                font-size: 12px; padding: 5px 14px;
                background-color: transparent; color: {C['text']};
                border: 1px solid {C['border']}; border-radius: 6px;
            }}
            QPushButton:hover {{
                border-color: {self._accent}; color: {self._accent};
                background-color: {RGBA['white_04']};
            }}
            QPushButton:disabled {{
                color: {C['border']}; border-color: transparent;
                background-color: transparent;
            }}
        """)
        self._prev.clicked.connect(lambda: self._go(-1))

        self._label = QLabel("第 1 / 1 页")
        self._label.setStyleSheet(
            f"color: {C['text_dim']}; font-size: 13px; font-weight: 500; background: transparent;")

        self._next = QPushButton("下一页 ▶")
        self._next.setMinimumWidth(80)
        self._next.setStyleSheet(self._prev.styleSheet())
        self._next.clicked.connect(lambda: self._go(1))

        jump_label = QLabel("跳转")
        jump_label.setStyleSheet(f"color: {C['text_dim']}; font-size: 12px; background: transparent;")

        self._jump = QLineEdit()
        self._jump.setFixedWidth(55)
        self._jump.setPlaceholderText("1-1")
        self._jump.setStyleSheet(f"""
            QLineEdit {{
                font-size: 12px; padding: 5px 8px;
                background-color: {C['card']}; color: {C['text']};
                border: 1px solid {C['border']}; border-radius: 6px;
            }}
            QLineEdit:focus {{ border-color: {self._accent}; }}
        """)
        self._jump.returnPressed.connect(self._jump_to)

        self._go_btn = QPushButton("GO")
        self._go_btn.setFixedWidth(40)
        self._go_btn.setStyleSheet(f"""
            QPushButton {{
                font-size: 12px; padding: 5px 10px; font-weight: bold;
                background-color: transparent; color: {self._accent};
                border: 1px solid {self._accent}; border-radius: 6px;
            }}
            QPushButton:hover {{
                background-color: {self._accent}; color: #fff;
            }}
        """)
        self._go_btn.clicked.connect(self._jump_to)

        layout.addStretch()
        layout.addWidget(self._prev)
        layout.addWidget(self._label)
        layout.addWidget(self._next)
        layout.addWidget(jump_label)
        layout.addWidget(self._jump)
        layout.addWidget(self._go_btn)
        layout.addStretch()

    def update_state(self, page: int, total_pages: int):
        self._page = max(0, min(page, total_pages - 1)) if total_pages > 0 else 0
        self._total = max(1, total_pages)
        self._label.setText(f"第 {self._page + 1} / {self._total} 页")
        self._jump.setPlaceholderText(f"1-{self._total}")
        self._prev.setEnabled(self._page > 0)
        self._next.setEnabled(self._page < self._total - 1)

    def reset(self):
        self.update_state(0, self._total)

    def _go(self, delta: int):
        target = max(0, min(self._total - 1, self._page + delta))
        self.page_changed.emit(target)

    def _jump_to(self):
        try:
            p = int(self._jump.text()) - 1
            target = max(0, min(self._total - 1, p))
            self.page_changed.emit(target)
        except ValueError:
            pass
