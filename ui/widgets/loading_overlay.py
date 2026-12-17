"""
加载遮罩 — 覆盖目标 widget，显示加载提示，禁止用户操作。

用法:
    overlay = LoadingOverlay(parent_widget)
    overlay.show()
    ... do work ...
    overlay.hide()
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ui.styles import C


class LoadingOverlay(QWidget):
    """半透明遮罩 + 居中加载文字。覆盖 parent 整个区域。"""

    def __init__(self, parent: QWidget, text: str = "加载中..."):
        super().__init__(parent)
        self.setStyleSheet(
            "background-color: rgba(10, 14, 23, 0.85);")
        self.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)

        self._text = QLabel(text)
        self._text.setStyleSheet(
            f"color: {C['accent']}; font-size: 18px; font-weight: bold;"
            "background: transparent;")
        self._text.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._text)

        self._hint = QLabel("请稍候...")
        self._hint.setStyleSheet(
            f"color: {C['muted']}; font-size: 12px; background: transparent;")
        self._hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._hint)

    def set_text(self, text: str, hint: str = ""):
        self._text.setText(text)
        if hint:
            self._hint.setText(hint)

    def show(self):
        self.setGeometry(self.parent().rect())
        self.setVisible(True)
        self.raise_()

    def hide(self):
        self.setVisible(False)
