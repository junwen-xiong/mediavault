"""单文件重命名对话框 — 从 import_page.py 抽离。

用法:
    dlg = RenameFileDialog(parent, old_path="/path/to/file.jpg", on_rename=callback)
    if dlg.exec() == QDialog.Accepted: ...
"""

import os
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton,
    QLineEdit, QLabel, QMessageBox,
)
from PySide6.QtCore import Qt
from ui.styles import C
from components.fileops import rename_file


class RenameFileDialog(QDialog):
    """单文件重命名对话框"""

    def __init__(self, parent, old_path: str, on_rename):
        super().__init__(parent)
        self._old_path = old_path
        self._on_rename = on_rename
        self.setWindowTitle("重命名")
        self.setMinimumWidth(360)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; }}
        """)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        d = os.path.dirname(old_path)
        name_noext, ext = os.path.splitext(os.path.basename(old_path))

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        cur_label = QLabel(f"当前: {name_noext}{ext}")
        cur_label.setStyleSheet("color: #5a6a7e; font-size: 12px;")
        layout.addWidget(cur_label)

        self._name_input = QLineEdit()
        self._name_input.setText(name_noext)
        self._name_input.setPlaceholderText("新文件名（扩展名保留）")
        layout.addWidget(self._name_input)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        ok_btn = QPushButton("确定")
        ok_btn.setProperty("accent", True)
        ok_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}"
        )
        ok_btn.clicked.connect(self._do_rename)
        btn_layout.addWidget(ok_btn)
        layout.addLayout(btn_layout)

        self._name_input.setFocus()
        self._name_input.selectAll()

    def _do_rename(self):
        new_name = self._name_input.text().strip()
        if not new_name:
            return
        d = os.path.dirname(self._old_path)
        name_noext, ext = os.path.splitext(os.path.basename(self._old_path))
        new_path = os.path.join(d, new_name + ext)
        if os.path.exists(new_path):
            QMessageBox.warning(self, "错误", "目标文件已存在!")
            return
        # 走 fileops.rename_file（目标已存在 / 文件被占用等失败返回 False）
        if rename_file(self._old_path, new_path):
            self._on_rename(new_path)
            self.accept()
        else:
            QMessageBox.critical(self, "失败", "重命名失败（目标已存在或文件被占用）")
