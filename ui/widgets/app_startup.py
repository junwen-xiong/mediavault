"""
应用启动页面 — 选择/新建库 + 启动按钮。

所有入口统一:
- 启动无库 → show_startup_page() → 选择已有/新建库 → 启动
- 启动有库 → 直接跳过，进入主界面
"""

import os
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QMessageBox, QFrame,
)
from PySide6.QtCore import Qt
from ui.styles import C


def check_data_dir(path: str) -> bool:
    """校验目录是否包含有效数据库（含 dbN 子目录 + video.db/image.db）。"""
    if not os.path.isdir(path):
        return False
    for fn in os.listdir(path):
        d = os.path.join(path, fn)
        if fn.startswith("db") and os.path.isdir(d):
            if os.path.exists(os.path.join(d, "video.db")) or \
               os.path.exists(os.path.join(d, "image.db")):
                return True
    return False


class StartupDialog(QDialog):
    """启动页：新建库 / 选择已有库目录 / 启动。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MediaVault")
        self.setFixedSize(440, 320)
        self.setStyleSheet(f"QDialog {{ background-color: #0a0e17; }}")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        layout.setContentsMargins(32, 32, 32, 28)

        # Logo / 标题
        title = QLabel("MediaVault")
        title.setStyleSheet(
            "font-size: 28px; font-weight: bold; color: #60a5fa; background: transparent;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        subtitle = QLabel("本地媒体库管理")
        subtitle.setStyleSheet("color: #667788; font-size: 13px; background: transparent;")
        subtitle.setAlignment(Qt.AlignCenter)
        layout.addWidget(subtitle)

        # 分隔线
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("background-color: #1e2a3a; max-height: 1px;")
        layout.addWidget(sep)

        # 状态提示
        self._status = QLabel("请新建库或选择已有的数据库目录")
        self._status.setStyleSheet("color: #667788; font-size: 12px; background: transparent;")
        self._status.setAlignment(Qt.AlignCenter)
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        # 按钮区
        btn_layout = QVBoxLayout()
        btn_layout.setSpacing(10)

        new_btn = QPushButton("＋ 新建媒体库")
        new_btn.setStyleSheet(
            "QPushButton { background: rgba(233,160,64,0.15); color: #e9a040; "
            "border: 1px solid rgba(233,160,64,0.3); border-radius: 8px; "
            "padding: 12px; font-size: 14px; font-weight: bold; }"
            "QPushButton:hover { background: rgba(233,160,64,0.25); }")
        new_btn.clicked.connect(self._on_new)
        btn_layout.addWidget(new_btn)

        open_btn = QPushButton("📂 选择已有数据库目录")
        open_btn.setStyleSheet(
            "QPushButton { background: rgba(96,165,250,0.12); color: #60a5fa; "
            "border: 1px solid rgba(96,165,250,0.25); border-radius: 8px; "
            "padding: 12px; font-size: 14px; font-weight: bold; }"
            "QPushButton:hover { background: rgba(96,165,250,0.2); }")
        open_btn.clicked.connect(self._on_open)
        btn_layout.addWidget(open_btn)

        layout.addLayout(btn_layout)

        layout.addStretch()

        # 启动按钮
        self._launch_btn = QPushButton("启  动")
        self._launch_btn.setEnabled(False)
        self._launch_btn.setStyleSheet(
            "QPushButton { background: #60a5fa; color: #0a0e17; "
            "border: none; border-radius: 8px; padding: 14px; "
            "font-size: 16px; font-weight: bold; }"
            "QPushButton:hover { background: #93c5fd; }"
            "QPushButton:disabled { background: #1e2a3a; color: #445566; }")
        self._launch_btn.clicked.connect(self._on_launch)
        layout.addWidget(self._launch_btn)

    def _on_launch(self):
        """启动前校验当前库是否有效。"""
        from components.library import current, DATA_DIR
        cur = current()
        lib_dir = os.path.join(DATA_DIR, cur.get("id", ""))
        if not check_data_dir(DATA_DIR):
            QMessageBox.warning(
                self, "库无效",
                f"当前数据库目录不包含有效数据库文件。\n\n"
                f"数据目录: {DATA_DIR}\n\n请重新选择或新建库。")
            self._status.setText("库无效，请重新选择或新建库")
            self._status.setStyleSheet("color: #e94560; font-size: 12px; background: transparent;")
            self._launch_btn.setEnabled(False)
            return
        self.accept()

    def _activate(self, info: str):
        self._status.setText(info)
        self._status.setStyleSheet("color: #34d399; font-size: 12px; background: transparent;")
        self._launch_btn.setEnabled(True)

    def _on_new(self):
        from ui.widgets.create_library_dialog import CreateLibraryDialog
        wizard = CreateLibraryDialog(self)
        if wizard.exec() == QDialog.DialogCode.Accepted:
            from components import library
            cur = library.current()
            self._activate(f"已创建: {cur['name']}（{cur['path']}）")

    def _on_open(self):
        from components.library import DATA_DIR, save_data_dir

        path = QFileDialog.getExistingDirectory(
            self, "选择数据存储目录（需包含 dbN 子目录）", DATA_DIR)
        if not path:
            return

        if not check_data_dir(path):
            QMessageBox.warning(
                self, "无效目录",
                "所选目录不包含数据库文件（dbN/video.db 或 dbN/image.db）\n\n"
                "请选择正确的目录。")
            return

        save_data_dir(path)
        from components import library
        cur = library.current()
        self._activate(f"已选择: {cur['name']}（数据: {path}）")
