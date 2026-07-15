"""自定义标题栏 — 无边框窗口专用"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton
from PySide6.QtCore import Qt, Signal
from ui_qt.styles import C


class TitleBar(QWidget):
    """自定义标题栏：Logo | 标题 | 最小化 | 最大化/还原 | 关闭"""

    min_clicked = Signal()
    max_clicked = Signal()
    close_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._is_maximized = False

        self.setFixedHeight(32)
        self.setCursor(Qt.ArrowCursor)
        self.setStyleSheet(f"TitleBar {{ background-color: {C['sidebar']}; }}")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 4, 0)
        layout.setSpacing(6)

        # ── Logo ──
        logo = QLabel("🎬")
        logo.setFixedSize(22, 22)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet(
            f"background-color: {C['accent']}; border-radius: 5px; "
            f"font-size: 12px; padding: 2px;")
        layout.addWidget(logo)

        # ── 标题 ──
        title = QLabel("MediaVault")
        title.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {C['text']}; "
            f"background: transparent; border: none;")
        layout.addWidget(title)
        layout.addStretch()

        # ── 窗口控制按钮 ──
        for icon, tooltip, signal in [
            ("─",  "最小化", self.min_clicked),
            ("□",  "最大化", self.max_clicked),
            ("✕",  "关闭",   self.close_clicked),
        ]:
            btn = QPushButton(icon)
            btn.setFixedSize(36, 28)
            btn.setToolTip(tooltip)
            btn.setCursor(Qt.PointingHandCursor)

            if icon == "✕":
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent; border: none;
                        color: {C['muted']}; font-size: 16px;
                        font-weight: bold; border-radius: 5px;
                    }}
                    QPushButton:hover {{
                        background-color: {C['danger']}; color: #fff;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent; border: none;
                        color: {C['muted']}; font-size: 16px;
                        border-radius: 5px;
                    }}
                    QPushButton:hover {{
                        background-color: rgba(255,255,255,0.08);
                        color: {C['text']};
                    }}
                """)

            btn.clicked.connect(signal.emit)
            layout.addWidget(btn)

    def set_maximized_state(self, maximized: bool):
        """更新最大化/还原按钮文字"""
        self._is_maximized = maximized
        lay = self.layout()
        if lay is None:
            return
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if isinstance(w, QPushButton) and w.toolTip() == "最大化":
                w.setText("❐" if maximized else "□")
                break

    def _is_on_button(self, pos) -> bool:
        child = self.childAt(pos)
        while child is not None:
            if isinstance(child, QPushButton):
                return True
            child = child.parent()
        return False

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        if self._is_on_button(event.position().toPoint()):
            return
        win = self.window()
        if win and win.windowHandle():
            win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.max_clicked.emit()
        event.accept()
