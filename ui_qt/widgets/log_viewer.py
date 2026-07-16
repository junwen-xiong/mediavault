"""日志查看器 — QWidget 实现，替代 ui/components/log_viewer.py"""

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                                QTextEdit, QPushButton, QLabel)
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QTextCharFormat, QColor, QTextCursor
from log.handler import read_logs
from ui_qt.styles import C
from ui_qt.widgets.controls import StyledComboBox

LEVEL_COLORS = {
    "INFO": "#00b894", "WARNING": "#e9a040",
    "ERROR": "#e94560", "CRITICAL": "#e94560", "DEBUG": "#667788",
}


class LogViewer(QWidget):
    """嵌入式日志查看器，支持等级筛选和自动刷新"""

    def __init__(self, max_lines: int = 300, parent=None):
        super().__init__(parent)
        self._max_lines = max_lines
        self._level = "all"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # ── 工具栏 ──
        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)

        title = QLabel("📋 日志")
        title.setStyleSheet(f"color: #8899aa; font-weight: bold; font-size: 13px;")
        toolbar.addWidget(title)

        self._filter = StyledComboBox()
        self._filter.addItems(["all", "info", "warning", "error"])
        self._filter.setCurrentText("all")
        self._filter.setFixedWidth(100)
        self._filter.currentTextChanged.connect(self._on_filter)
        toolbar.addWidget(self._filter)

        self._auto_btn = QPushButton("▶ 自动")
        self._auto_btn.setFixedWidth(70)
        self._auto_btn.clicked.connect(self._toggle_auto)
        toolbar.addWidget(self._auto_btn)

        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.refresh)
        toolbar.addWidget(refresh_btn)

        clear_btn = QPushButton("清空")
        clear_btn.clicked.connect(self._clear)
        toolbar.addWidget(clear_btn)

        self._count = QLabel("")
        self._count.setStyleSheet(f"color: #667788; font-size: 11px;")
        toolbar.addWidget(self._count)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        # ── 日志内容 ──
        self._text = QTextEdit()
        self._text.setReadOnly(True)
        self._text.setFont(QFont("Consolas", 10))
        self._text.setStyleSheet(f"""
            QTextEdit {{
                background-color: #0a0f18;
                color: {C['text']};
                border: 1px solid {C['border']};
                border-radius: 6px;
                padding: 6px;
            }}
        """)
        layout.addWidget(self._text)

        # ── 自动刷新定时器 ──
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._auto = False

    def refresh(self):
        entries = read_logs(self._level, self._max_lines)
        self._text.clear()

        if not entries:
            self._text.append("暂无日志记录")
        else:
            for e in entries:
                color = LEVEL_COLORS.get(e["level"], "#667788")
                line = (
                    f'<span style="color:#3a4a5a;">{e["time"]}</span> '
                    f'<span style="background-color:{color};color:#fff;padding:1px 4px;'
                    f'border-radius:3px;font-size:10px;">{e["level"]}</span> '
                    f'<span style="color:#5a6a7e;">{e["module"]}:</span> '
                    f'<span style="color:#cdd6e0;">{e["msg"]}</span>'
                )
                self._text.append(line)

        self._count.setText(f"共 {len(entries)} 条")

    def _toggle_auto(self):
        self._auto = not self._auto
        if self._auto:
            self._auto_btn.setText("⏸ 停止")
            self._timer.start(2000)
        else:
            self._auto_btn.setText("▶ 自动")
            self._timer.stop()

    def _on_filter(self, level: str):
        self._level = level
        self.refresh()

    def _clear(self):
        self._text.clear()
        self._text.append("已清空显示（日志文件未删除）")
        self._count.setText("共 0 条")
