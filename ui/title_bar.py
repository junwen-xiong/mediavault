"""自定义标题栏 — 无边框窗口专用，虹彩渐变 Logo"""

from typing import Optional

from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton
from PySide6.QtCore import Qt, Signal, QTimer, QPoint, QRect, QSize
from PySide6.QtGui import QPainter, QLinearGradient, QColor, QFont, QPixmap, QPen
from ui.styles import C, RGBA
from ui.icons import get_icon


class GradientLabel(QLabel):
    """渐变文字标签 — QLinearGradient 8 色对角渐变 + 流动动画（低频 + 缓存）"""

    # 8 色渐变停靠点（与 Web 端 logoShimmer 同款）
    _STOPS = [
        (0.00, "#ffffff"),
        (0.10, "#e0c0ff"),
        (0.22, "#b0c8ff"),
        (0.34, "#a0ffe0"),
        (0.46, "#fff0b0"),
        (0.58, "#ffb0cc"),
        (0.70, "#d0b8ff"),
        (0.82, "#a8d8ff"),
        (1.00, "#ffffff"),
    ]

    def __init__(self, text: str, font_size: int = 13, parent=None):
        super().__init__(text, parent)
        self._font_size = font_size
        self._offset = 0.0  # 动画偏移 (0.0 ~ 1.0)
        self._cache = None  # QPixmap 缓存
        self.setStyleSheet("background: transparent; border: none;")

        # 预创建字体（避免 paintEvent 反复创建）
        self._font = QFont("Microsoft YaHei", self._font_size)
        self._font.setWeight(QFont.Bold)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(200)  # ~5fps（降低 5 倍 CPU 消耗，渐变流动仍然流畅）

    def _tick(self):
        self._offset = (self._offset + 0.012) % 1.0
        self._cache = None  # 使缓存失效
        self.update()

    def paintEvent(self, event):
        w = self.width()
        h = self.height()
        if w <= 0 or h <= 0:
            return

        # 使用缓存 pixmap，避免重复渲染
        if self._cache is None or self._cache.size() != self.size():
            self._cache = QPixmap(self.size())
            self._cache.fill(Qt.transparent)
            p = QPainter(self._cache)
            p.setRenderHint(QPainter.Antialiasing)
            p.setFont(self._font)

            grad = QLinearGradient(-w * 0.3, -h * 0.3, w * 1.3, h * 1.3)
            grad.setSpread(QLinearGradient.RepeatSpread)
            for pos, color in self._STOPS:
                grad.setColorAt((pos + self._offset) % 1.0, QColor(color))

            pen = QPen()
            pen.setBrush(grad)
            p.setPen(pen)
            p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, self.text())
            p.end()

        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._cache)
        painter.end()

    def stop(self):
        self._timer.stop()


class TitleBar(QWidget):
    """自定义标题栏：Logo | 渐变标题 | 最小化 | 最大化/还原 | 关闭"""

    min_clicked = Signal()
    max_clicked = Signal()
    close_clicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._is_maximized = False

        self.setFixedHeight(36)
        self.setCursor(Qt.ArrowCursor)
        self.setStyleSheet(f"TitleBar {{ background-color: {C['sidebar']}; }}")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 4, 0)
        layout.setSpacing(8)

        # ── Logo 图标 ──
        self._logo_icon = QLabel()
        self._logo_icon.setFixedSize(24, 24)
        self._logo_icon.setAlignment(Qt.AlignCenter)
        self._logo_icon.setPixmap(get_icon("video", C["accent"], 18))
        self._logo_icon.setStyleSheet(
            f"background-color: {C['accent']}; border-radius: 5px; padding: 2px;")
        layout.addWidget(self._logo_icon)

        # ── 渐变标题 ──
        self._title = GradientLabel("MediaVault", 13)
        self._title.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(self._title)

        layout.addStretch()

        # ── 窗口控制按钮（SVG 图标） ──
        btn_data = [
            ("minimize",  "最小化", self.min_clicked),
            ("maximize",  "最大化", self.max_clicked),
            ("close-win", "关闭",   self.close_clicked),
        ]

        self._max_btn = None
        for icon_key, tooltip, signal in btn_data:
            btn = QPushButton()
            btn.setFixedSize(38, 28)
            btn.setToolTip(tooltip)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIconSize(QSize(16, 16))

            if icon_key == "close-win":
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent; border: none;
                        border-radius: 5px; padding: 4px;
                    }}
                    QPushButton:hover {{
                        background-color: {C['danger']};
                    }}
                """)
                # 关闭按钮：hover 时图标变白
                btn.setIcon(get_icon(icon_key, C["muted"], 14))
                # 用 property 动态切图标太复杂，用 paintEvent 替代
                btn._icon_key = icon_key
                btn._icon_color = C["muted"]
                btn._icon_color_hover = C["white"]
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent; border: none;
                        border-radius: 5px; padding: 4px;
                    }}
                    QPushButton:hover {{
                        background-color: {RGBA['white_08']};
                    }}
                """)
                btn.setIcon(get_icon(icon_key, C["muted"], 14))
                btn._icon_key = icon_key
                btn._icon_color = C["muted"]
                btn._icon_color_hover = C["text"]

            if icon_key == "maximize":
                self._max_btn = btn

            # 重写 enterEvent/leaveEvent 来切换图标颜色
            btn.enterEvent = lambda e, b=btn: self._on_btn_hover(b, True)
            btn.leaveEvent = lambda e, b=btn: self._on_btn_hover(b, False)
            btn.clicked.connect(signal.emit)
            layout.addWidget(btn)

    def _on_btn_hover(self, btn: QPushButton, hover: bool):
        color = btn._icon_color_hover if hover else btn._icon_color
        btn.setIcon(get_icon(btn._icon_key, color, 14))

    def set_maximized_state(self, maximized: bool):
        """更新最大化/还原按钮图标"""
        self._is_maximized = maximized
        if self._max_btn:
            key = "restore" if maximized else "maximize"
            self._max_btn._icon_key = key
            self._max_btn.setIcon(get_icon(key, C["muted"], 14))
            self._max_btn.setToolTip("还原" if maximized else "最大化")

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

    def closeEvent(self, event):
        self._title.stop()
        super().closeEvent(event)
