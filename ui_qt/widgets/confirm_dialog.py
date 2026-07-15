"""确认弹窗 — QDialog 实现，替代 ui/components/confirm_dialog.py"""

from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout,
                                QLabel, QPushButton)
from ui_qt.styles import C


def show_confirm(parent, title: str, msg: str, on_confirm, danger: bool = True):
    """显示确认对话框。

    Args:
        parent: QWidget 父控件
        title: 弹窗标题
        msg: 提示消息
        on_confirm: 确认回调（无参）
        danger: True=红色确认按钮, False=默认样式
    """
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(380)
    dlg.setStyleSheet(f"""
        QDialog {{ background-color: {C['bg']}; }}
        QLabel {{ color: {C['text']}; font-size: 13px; }}
    """)

    layout = QVBoxLayout(dlg)
    layout.setSpacing(16)
    layout.setContentsMargins(20, 20, 20, 16)

    layout.addWidget(QLabel(msg))

    btn_layout = QHBoxLayout()
    btn_layout.addStretch()

    cancel_btn = QPushButton("取消")
    cancel_btn.clicked.connect(dlg.reject)
    btn_layout.addWidget(cancel_btn)

    confirm_btn = QPushButton("确认删除" if danger else "确认")
    if danger:
        confirm_btn.setProperty("danger", True)
        confirm_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #ff5a75; }}"
        )
    confirm_btn.clicked.connect(lambda: (dlg.accept(), on_confirm()))
    btn_layout.addWidget(confirm_btn)

    layout.addLayout(btn_layout)
    dlg.exec()
