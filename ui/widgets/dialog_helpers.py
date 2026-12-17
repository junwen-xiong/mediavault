"""对话框辅助 — 统一 QDialog 创建 + 按钮行布局。

替代各页面中重复 10+ 次的:
    dlg.setWindowTitle(...)
    dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
    dlg.setWindowFlags(dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint)

    btn_layout = QHBoxLayout()
    btn_layout.addStretch()
    cancel_btn = QPushButton("取消")
    cancel_btn.clicked.connect(dlg.reject)
    btn_layout.addWidget(cancel_btn)
    ...
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton

from ui.styles import C


def setup_dialog(dlg: QDialog, title: str, min_width: int = 360):
    """统一设置对话框基础属性：标题、背景色、去掉问号按钮。

    用法:
        dlg = QDialog(parent)
        setup_dialog(dlg, "批量重命名", 640)
    """
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(min_width)
    dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
    dlg.setWindowFlags(dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint)


def dialog_button_row(cancel_text: str = "取消",
                       confirm_text: str = "确定",
                       confirm_danger: bool = False,
                       on_cancel=None,
                       on_confirm=None) -> QHBoxLayout:
    """创建「取消 + 确认」按钮行布局。

    用法:
        btn_row = dialog_button_row(
            confirm_text="确认删除", confirm_danger=True,
            on_cancel=dlg.reject, on_confirm=lambda: (dlg.accept(), do_it()))
        layout.addLayout(btn_row)

    Returns:
        QHBoxLayout，已包含 stretch | cancel_btn | confirm_btn
    """
    layout = QHBoxLayout()
    layout.addStretch()

    cancel_btn = QPushButton(cancel_text)
    cancel_btn.clicked.connect(on_cancel or (lambda: None))
    layout.addWidget(cancel_btn)

    confirm_btn = QPushButton(confirm_text)
    if confirm_danger:
        confirm_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 8px 20px; font-size: 13px; }}"
            f"QPushButton:hover {{ background-color: #ff5a75; }}"
        )
    else:
        confirm_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 8px 20px; font-size: 13px; }}"
            f"QPushButton:hover {{ background-color: #00d4a8; }}"
        )
    confirm_btn.clicked.connect(on_confirm or (lambda: None))
    layout.addWidget(confirm_btn)

    return layout
