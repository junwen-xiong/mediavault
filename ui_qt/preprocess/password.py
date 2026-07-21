"""密码管理 — 解压密码的增删改查，数据持久化到 data/passwords.json

用于解压工具（archive.py）调用，存储格式:
  [{name: "来源名称", password: "密码", source: "来源说明", notes: "备注",
    created_at: "ISO时间", updated_at: "ISO时间"}, ...]

页面功能: 列表展示 / 添加 / 编辑 / 删除 / 搜索"""
import os
import json
from datetime import datetime

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QLineEdit, QTextEdit, QPushButton, QLabel, QSplitter, QFrame,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QClipboard
from PySide6.QtWidgets import QApplication

from ui_qt.styles import C
from ui_qt.widgets.confirm_dialog import show_confirm

def _data_path():
    from components.library import DATA_DIR, current
    lid = current().get("id", "")
    if lid:
        return os.path.join(DATA_DIR, lid, "passwords.json")
    return os.path.join(DATA_DIR, "passwords.json")


def _load() -> list[dict]:
    try:
        with open(_data_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save(data: list[dict]):
    fp = _data_path()
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class PasswordPage(QWidget):
    """密码管理页面 — 左侧列表 + 右侧编辑区"""

    def __init__(self):
        super().__init__()
        self._data = _load()
        self._current: int | None = None

        self._build_ui()
        self._refresh_list()
        if self._data:
            self._select(0)

    # ── UI 构建 ───────────────────────────────────────────────────

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)

        # ── 左侧面板 ─────────────────────────────────────────────
        left = QWidget()
        left.setStyleSheet(f"background-color: {C['sidebar']}; border-radius: 12px;")
        left.setMinimumWidth(200)
        left.setMaximumWidth(260)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(6)

        title = QLabel("已存密码")
        title.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {C['text']};")
        left_layout.addWidget(title)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet(f"background-color: {C['border']}; max-height: 1px;")
        left_layout.addWidget(sep)

        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet(f"""
            QListWidget {{ background-color: {C['sidebar']}; border: none; }}
            QListWidget::item {{
                padding: 6px 10px; border-radius: 6px; color: {C['text']};
            }}
            QListWidget::item:hover {{ background-color: {C['card']}; }}
            QListWidget::item:selected {{ background-color: {C['border']}; }}
        """)
        self.list_widget.currentRowChanged.connect(self._select)
        left_layout.addWidget(self.list_widget, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)
        self.add_btn = QPushButton("+ 新增")
        self.add_btn.setProperty("accent", True)
        self.add_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 14px; }}"
        )
        self.add_btn.clicked.connect(self._add)

        self.del_btn = QPushButton("删除")
        self.del_btn.setProperty("danger", True)
        self.del_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 14px; }}"
        )
        self.del_btn.clicked.connect(self._del)

        btn_row.addWidget(self.add_btn)
        btn_row.addWidget(self.del_btn)
        left_layout.addLayout(btn_row)

        splitter.addWidget(left)

        # ── 右侧面板 ─────────────────────────────────────────────
        right = QWidget()
        right.setMinimumWidth(300)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(16, 0, 0, 0)
        right_layout.setSpacing(8)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("名称")
        self.name_input.setStyleSheet(f"""
            QLineEdit {{ background-color: {C['card']}; color: {C['text']};
            border: 1px solid {C['border']}; border-radius: 6px; padding: 5px 8px;
            font-size: 14px; }}
        """)

        pwd_row = QHBoxLayout()
        pwd_row.setSpacing(4)
        self.pwd_input = QLineEdit()
        self.pwd_input.setPlaceholderText("密码")
        self.pwd_input.setEchoMode(QLineEdit.Password)
        self.pwd_input.setStyleSheet(self.name_input.styleSheet())

        self.reveal_btn = QPushButton("显示")
        self.reveal_btn.setFixedWidth(50)
        self.reveal_btn.setCheckable(True)
        self.reveal_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['card']}; color: {C['text']}; "
            f"border: 1px solid {C['border']}; border-radius: 6px; padding: 4px 8px; }}"
            f"QPushButton:hover {{ background-color: {C['border']}; }}"
        )
        self.reveal_btn.toggled.connect(self._toggle_reveal)

        self.copy_btn = QPushButton("复制")
        self.copy_btn.setFixedWidth(50)
        self.copy_btn.setStyleSheet(self.reveal_btn.styleSheet())
        self.copy_btn.clicked.connect(self._copy)

        pwd_row.addWidget(self.pwd_input, 1)
        pwd_row.addWidget(self.reveal_btn)
        pwd_row.addWidget(self.copy_btn)

        self.src_input = QLineEdit()
        self.src_input.setPlaceholderText("来源")
        self.src_input.setStyleSheet(self.name_input.styleSheet())

        self.desc_input = QTextEdit()
        self.desc_input.setPlaceholderText("说明")
        self.desc_input.setMaximumHeight(100)
        self.desc_input.setStyleSheet(f"""
            QTextEdit {{ background-color: {C['card']}; color: {C['text']};
            border: 1px solid {C['border']}; border-radius: 6px; padding: 5px 8px;
            font-size: 14px; }}
        """)

        action_row = QHBoxLayout()
        action_row.setSpacing(12)
        self.save_btn = QPushButton("保存")
        self.save_btn.setProperty("accent", True)
        self.save_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 20px; font-size: 14px; }}"
        )
        self.save_btn.clicked.connect(self._save_click)

        self.st = QLabel("")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        action_row.addWidget(self.save_btn)
        action_row.addWidget(self.st)
        action_row.addStretch()

        right_layout.addWidget(self.name_input)
        right_layout.addLayout(pwd_row)
        right_layout.addWidget(self.src_input)
        right_layout.addWidget(self.desc_input)
        right_layout.addLayout(action_row)
        right_layout.addStretch()

        splitter.addWidget(right)
        splitter.setSizes([220, 500])

        layout.addWidget(splitter)

    # ── 列表刷新 ───────────────────────────────────────────────────

    def _refresh_list(self):
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for entry in self._data:
            item = QListWidgetItem(entry.get("name", "未命名"))
            item.setData(Qt.UserRole, self._data.index(entry))
            self.list_widget.addItem(item)
        self.list_widget.blockSignals(False)

    def _select(self, idx):
        if idx < 0 or idx >= len(self._data):
            return
        self._current = idx
        e = self._data[idx]
        self.name_input.setText(e.get("name", ""))
        self.pwd_input.setText(e.get("password", ""))
        self.src_input.setText(e.get("source", ""))
        self.desc_input.setPlainText(e.get("description", ""))

    def _toggle_reveal(self, checked):
        self.pwd_input.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self.reveal_btn.setText("隐藏" if checked else "显示")

    # ── CRUD ──────────────────────────────────────────────────────

    def _add(self):
        entry = {
            "id": datetime.now().strftime("%Y%m%d%H%M%S"),
            "name": "新密码",
            "password": "",
            "source": "",
            "description": "",
            "created": datetime.now().strftime("%Y-%m-%d"),
        }
        self._data.append(entry)
        _save(self._data)
        self._refresh_list()
        self.list_widget.setCurrentRow(len(self._data) - 1)
        self.name_input.setFocus()

    def _del(self):
        if self._current is None:
            return
        entry = self._data[self._current]
        name = entry.get("name", "未命名")

        def do_del():
            self._data.pop(self._current)
            _save(self._data)
            self._current = None
            self.name_input.clear()
            self.pwd_input.clear()
            self.src_input.clear()
            self.desc_input.clear()
            self._refresh_list()
            self.st.setText("已删除")
            self.st.setStyleSheet(f"color: {C['accent']}; font-size: 13px;")

        show_confirm(self, "确认删除",
                     f"确定删除密码「{name}」？",
                     on_confirm=do_del, danger=True)

    def _save_click(self):
        if self._current is None:
            return
        entry = self._data[self._current]
        entry["name"] = self.name_input.text() or "未命名"
        entry["password"] = self.pwd_input.text()
        entry["source"] = self.src_input.text()
        entry["description"] = self.desc_input.toPlainText()
        entry["updated"] = datetime.now().strftime("%Y-%m-%d")
        _save(self._data)
        self._refresh_list()
        self.list_widget.blockSignals(True)
        self.list_widget.setCurrentRow(self._current)
        self.list_widget.blockSignals(False)
        self.st.setText("已保存!")
        self.st.setStyleSheet(f"color: {C['accent']}; font-size: 13px;")

    def _copy(self):
        pwd = self.pwd_input.text()
        if pwd:
            QApplication.clipboard().setText(pwd)
            self.st.setText("已复制!")
            self.st.setStyleSheet(f"color: {C['accent']}; font-size: 13px;")
