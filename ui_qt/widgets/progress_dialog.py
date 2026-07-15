"""进度弹窗 — QDialog 实现，替代 ui/components/progress_dialog.py"""

from PySide6.QtWidgets import (QDialog, QVBoxLayout, QLabel,
                                QProgressBar, QPushButton)
from PySide6.QtCore import Qt
from ui_qt.styles import C


class ProgressDialog(QDialog):
    """后台任务进度对话框"""

    def __init__(self, parent, title: str = "处理中..."):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(360)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 16)

        self._title_label = QLabel(title)
        self._title_label.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {C['text']};")
        layout.addWidget(self._title_label)

        self._msg = QLabel("")
        self._msg.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
        layout.addWidget(self._msg)

        self._bar = QProgressBar()
        self._bar.setMinimum(0)
        self._bar.setMaximum(100)
        layout.addWidget(self._bar)

        self._close_btn = QPushButton("关闭")
        self._close_btn.clicked.connect(self.accept)
        self._close_btn.setVisible(False)
        layout.addWidget(self._close_btn)

    def update_progress(self, done: int, total: int, msg: str = ""):
        """更新进度（从后台线程通过 signal 调用）"""
        pct = int(done / max(1, total) * 100)
        self._bar.setValue(pct)
        self._msg.setText(msg or f"{done}/{total}")

    def finish(self, msg = "完成"):
        """标记完成（不能叫 done，会和 QDialog.done(int) 冲突）"""
        self._title_label.setText("完成")
        self._msg.setText(str(msg))
        self._bar.setValue(100)
        self._close_btn.setVisible(True)
