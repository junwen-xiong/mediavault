"""批量重命名对话框 — 从 import_page.py 抽离。

支持两种模式:
  1) 全部重命名: 统一名称 + 序号（如 demo-1.jpg, demo-2.jpg）
  2) 规则重命名: 5 条规则（添加/删除 前缀/后缀 + 改扩展名）

用法:
    dlg = BatchRenameDialog(parent, fps=[(idx, path), ...],
                            on_apply=callback, folder_name="demo")
    if dlg.exec() == QDialog.Accepted: ...
"""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from components.fileops import compute_name
from ui.styles import C


class BatchRenameDialog(QDialog):
    """批量重命名对话框"""

    def __init__(self, parent, fps: list, on_apply, folder_name: str = ""):
        """
        Args:
            parent: 父控件
            fps: [(索引, 路径), ...]
            on_apply: 回调(fps, rules, rename_all, base_name, start_num)
            folder_name: 文件夹名，作为"全部重命名"的推荐名称
        """
        super().__init__(parent)
        self._fps = fps
        self._on_apply = on_apply
        self._folder_name = folder_name
        self._rename_all = bool(folder_name)
        self.setWindowTitle(f"批量重命名（{len(fps)} 个文件）")
        self.setMinimumWidth(640)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; }}
        """)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        # ── 全部重命名行 ──
        rename_all_row = QHBoxLayout()
        rename_all_row.setSpacing(8)

        self._rename_all_cb = QCheckBox("全部重命名")
        self._rename_all_cb.setChecked(self._rename_all)
        self._rename_all_cb.setToolTip(
            "以统一名称+序号重命名所有文件，如 demo-1.jpg, demo-2.jpg")
        self._rename_all_cb.setStyleSheet(f"""
            QCheckBox {{ color: {C['accent']}; font-size: 13px; font-weight: 600;
            spacing: 6px; }}
        """)
        self._rename_all_cb.clicked.connect(self._on_rename_all_toggled)
        rename_all_row.addWidget(self._rename_all_cb)

        base_label = QLabel("名称:")
        base_label.setStyleSheet(f"color: {C['text']}; font-size: 12px;")
        rename_all_row.addWidget(base_label)

        self._base_name_input = QLineEdit()
        self._base_name_input.setText(folder_name)
        self._base_name_input.setPlaceholderText("如 demo → demo-1.jpg")
        self._base_name_input.setMinimumWidth(400)
        self._base_name_input.setMaximumWidth(800)
        self._base_name_input.textChanged.connect(self._update_preview)
        rename_all_row.addWidget(self._base_name_input)

        start_label = QLabel("起始:")
        start_label.setStyleSheet(f"color: {C['text']}; font-size: 12px;")
        rename_all_row.addWidget(start_label)

        self._start_num = QLineEdit()
        self._start_num.setText("1")
        self._start_num.setFixedWidth(50)
        self._start_num.textChanged.connect(self._update_preview)
        rename_all_row.addWidget(self._start_num)

        rename_all_row.addStretch()
        layout.addLayout(rename_all_row)

        # ── 分隔线 ──
        sep = QLabel("── 或使用规则 ──")
        sep.setStyleSheet(f"color: {C['muted']}; font-size: 11px; padding: 2px 0;")
        layout.addWidget(sep)

        # ── 规则输入行 ──
        rule_layout = QHBoxLayout()
        rule_layout.setSpacing(4)
        rule_keys = ["添加前缀", "删除前缀", "添加后缀", "删除后缀", "改扩展名"]
        self._rule_inputs = {}
        for k in rule_keys:
            inp = QLineEdit()
            inp.setPlaceholderText(k)
            inp.setFixedWidth(100)
            inp.textChanged.connect(self._update_preview)
            rule_layout.addWidget(inp)
            label = QLabel(k)
            label.setStyleSheet("color: #5a6a7e; font-size: 11px;")
            vbox = QVBoxLayout()
            vbox.setSpacing(2)
            vbox.addWidget(label)
            vbox.addWidget(inp)
            rule_layout.addLayout(vbox)
            self._rule_inputs[k] = inp

        layout.addLayout(rule_layout)

        # ── 预览区域 ──
        preview_label = QLabel("预览:")
        preview_label.setStyleSheet("color: #667788; font-size: 12px;")
        layout.addWidget(preview_label)

        self._preview_area = QTextEdit()
        self._preview_area.setReadOnly(True)
        self._preview_area.setMaximumHeight(200)
        self._preview_area.setFont(QFont("Consolas", 10))
        self._preview_area.setStyleSheet(f"""
            QTextEdit {{
                background-color: #0a0f18;
                color: {C['text']};
                border: 1px solid {C['border']};
                border-radius: 6px;
                padding: 6px;
            }}
        """)
        layout.addWidget(self._preview_area)

        # ── 按钮 ──
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        apply_btn = QPushButton("应用")
        apply_btn.setProperty("accent", True)
        apply_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}"
        )
        apply_btn.clicked.connect(self._apply)
        btn_layout.addWidget(apply_btn)
        layout.addLayout(btn_layout)

        self._on_rename_all_toggled()
        self._update_preview()

    def _on_rename_all_toggled(self):
        self._rename_all = self._rename_all_cb.isChecked()
        enabled = not self._rename_all
        self._base_name_input.setEnabled(self._rename_all)
        self._start_num.setEnabled(self._rename_all)
        for inp in self._rule_inputs.values():
            inp.setEnabled(enabled)
        self._update_preview()

    def _update_preview(self):
        self._preview_area.clear()
        if self._rename_all:
            base = self._base_name_input.text().strip() or self._folder_name or "file"
            try:
                start = int(self._start_num.text())
            except ValueError:
                start = 1
            for idx, (_i, fp) in enumerate(self._fps[:100]):
                old = os.path.basename(fp)
                ext = os.path.splitext(old)[1]
                new = f"{base}-{start + idx}{ext}"
                color = "#00b894" if old != new else "#5a6a7e"
                line = f'<span style="color:{color};">{old}  →  {new}</span>'
                self._preview_area.append(line)
        else:
            ap = self._rule_inputs["添加前缀"].text()
            dp = self._rule_inputs["删除前缀"].text()
            as_ = self._rule_inputs["添加后缀"].text()
            ds = self._rule_inputs["删除后缀"].text()
            ne = self._rule_inputs["改扩展名"].text()
            for _i, fp in self._fps[:100]:
                old = os.path.basename(fp)
                new = compute_name(old, ap, dp, as_, ds, ne)
                color = "#00b894" if old != new else "#5a6a7e"
                line = f'<span style="color:{color};">{old}  →  {new}</span>'
                self._preview_area.append(line)
        if len(self._fps) > 100:
            self._preview_area.append(
                f'<span style="color:#667788;">... 还有 {len(self._fps) - 100} 个文件</span>')

    def _apply(self):
        rules = {k: inp.text() for k, inp in self._rule_inputs.items()}
        base_name = self._base_name_input.text().strip() or self._folder_name or "file"
        try:
            start_num = int(self._start_num.text())
        except ValueError:
            start_num = 1
        self._on_apply(self._fps, rules, self._rename_all, base_name, start_num)
        self.accept()
