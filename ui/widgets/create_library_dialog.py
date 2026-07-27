"""
新建库向导 — 三步：选媒体目录 → 选数据库目录 → 输库名。
欢迎页和设置弹窗共用。
"""

import os
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QInputDialog, QMessageBox,
)
from PySide6.QtCore import Qt
from ui.styles import C


class CreateLibraryDialog(QDialog):
    """新建库三步向导弹窗。返回 True 表示创建成功。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新建媒体库")
        self.setFixedSize(460, 280)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 20)

        title = QLabel("新建媒体库")
        title.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {C['text']};")
        layout.addWidget(title)

        steps = QLabel(
            "第1步：选择媒体文件存放目录（HDD）\n"
            "第2步：选择数据库存放目录（SSD）\n"
            "第3步：输入库名")
        steps.setStyleSheet(f"color: {C['muted']}; font-size: 12px; line-height: 1.6;")
        layout.addWidget(steps)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        start_btn = QPushButton("开始")
        start_btn.setStyleSheet(
            f"QPushButton {{ background: rgba(233,160,64,0.2); color: {C['warn']}; "
            "border: 1px solid rgba(233,160,64,0.4); border-radius: 6px; "
            "padding: 8px 24px; font-weight: bold; }}"
            "QPushButton:hover { background: rgba(233,160,64,0.3); }")
        start_btn.clicked.connect(self._do_create)
        btn_layout.addWidget(start_btn)
        layout.addLayout(btn_layout)

    def _do_create(self):
        """执行三步向导，成功则 accept()。"""
        from components.library import DATA_DIR, save_data_dir

        # 第1步
        media_dir = QFileDialog.getExistingDirectory(
            self, "第1步：选择媒体存放目录（HDD，原始文件存储位置）")
        if not media_dir:
            return

        # 第2步
        data_dir = QFileDialog.getExistingDirectory(
            self, "第2步：选择数据库存放目录（SSD，用于.db/缩略图/日志）",
            DATA_DIR)
        if not data_dir:
            return

        # 第3步
        name, ok = QInputDialog.getText(
            self, "新建库", "库名：",
            text=os.path.basename(media_dir.rstrip("/\\")))
        if not ok or not name.strip():
            return

        try:
            if os.path.normpath(data_dir) != os.path.normpath(DATA_DIR):
                save_data_dir(data_dir)
            from components import library
            library.create(name.strip(), media_dir)
            self.accept()
        except ValueError as ex:
            QMessageBox.warning(self, "创建失败", str(ex))
