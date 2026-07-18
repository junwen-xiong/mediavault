"""入库进度对话框 — 视频和图集入库共用

逐条显示入库日志的模态对话框。入库过程中实时追加日志行，
完成后显示统计摘要并出现关闭按钮。

使用场景:
    视频入库进度、图集入库进度

API:
    ImportProgressDialog(parent, total, title="入库中...")
        .append_log(done, total, info)   — 追加一条日志
        .set_done(result)               — 标记完成，显示摘要

info 格式:
    {"status": "ok"|"dup"|"invalid"|"error",
     "filename": str, "match": str|None, "error": str|None, "tags": str}

result 格式:
    {"ok": N, "dup": N, "error": N, "total": N}
"""

from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout,
                                QPushButton, QLabel, QTextEdit)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from ui_qt.styles import C


class ImportProgressDialog(QDialog):
    """入库进度对话框 — 逐条显示日志，完成后显示摘要。"""

    def __init__(self, parent, total: int, title: str = "入库中..."):
        """创建进度对话框。

        Args:
            parent: 父控件。
            total: 总文件/图集数量。
            title: 窗口标题和内部标题文本。
        """
        super().__init__(parent)
        self._import_active = False  # 入库进行中标记，_do_import 设置
        self.setWindowTitle(title)
        self.setMinimumWidth(700)
        self.setMinimumHeight(460)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
        """)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        # ── 标题行 ──
        title_row = QHBoxLayout()
        self._title = QLabel(title)
        self._title.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {C['accent']};")
        title_row.addWidget(self._title)

        self._count = QLabel(f"0/{total}")
        self._count.setStyleSheet("font-size: 13px; color: #8899aa;")
        title_row.addWidget(self._count)
        title_row.addStretch()
        layout.addLayout(title_row)

        # ── 日志区域 ──
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setFont(QFont("Consolas", 10))
        self._log.setStyleSheet(f"""
            QTextEdit {{
                background-color: #0a0f18;
                color: {C['text']};
                border: 1px solid {C['border']};
                border-radius: 8px;
                padding: 8px;
            }}
        """)
        layout.addWidget(self._log)

        # ── 关闭按钮（完成后显示） ──
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self._close_btn = QPushButton("关闭")
        self._close_btn.setVisible(False)
        self._close_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self._close_btn)
        layout.addLayout(btn_layout)

    def closeEvent(self, event):
        """入库进行中禁止关闭对话框，防止 worker 写入已销毁 widget。"""
        if self._import_active:
            event.ignore()
        else:
            super().closeEvent(event)

    def append_log(self, done: int, total: int, info: dict):
        """追加一条日志行。

        根据 status 自动着色：
          - ok → 绿色
          - dup → 橙色
          - invalid/error → 红色

        Args:
            done: 已完成数量。
            total: 总数量。
            info: {"status", "filename", "match", "error", "tags"}
        """
        fn = info.get("filename", "?")
        status = info.get("status", "?")
        tags = info.get("tags", "")

        if status == "ok":
            color = "#00b894"
            line = f"[{done}/{total}]  {fn}  →  {tags}"
        elif status == "dup":
            color = "#e9a040"
            line = f"[{done}/{total}]  {fn}  ←→  {info.get('match', '?')}"
        else:
            color = "#e94560"
            line = f"[{done}/{total}]  {fn}  —  {info.get('error', '?')}"

        self._log.append(f'<span style="color:{color};">{line}</span>')
        # 自动滚动到底部
        sb = self._log.verticalScrollBar()
        sb.setValue(sb.maximum())

        self._count.setText(f"{done}/{total}")

    def set_done(self, result: dict):
        """标记入库完成，显示统计摘要。

        Args:
            result: {"ok": N, "dup": N, "error": N, "total": N, ...}
        """
        total = result.get("total", 0)
        ok = result.get("ok", 0)
        dup = result.get("dup", 0)
        err = result.get("error", 0)
        self._title.setText(
            f"完成: {ok}成功  {dup}重复  {err}失败")
        self._title.setStyleSheet(
            f"font-size: 16px; font-weight: bold; "
            f"color: {C['accent'] if ok > 0 else C['warn']};")
        self._close_btn.setVisible(True)
