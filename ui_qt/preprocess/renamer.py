"""文件批量重命名 — 前缀/后缀/扩展名"""
import os

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QLabel, QScrollArea, QFileDialog, QFrame,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from ui_qt.styles import C
from ui_qt.widgets.confirm_dialog import show_confirm
from components.config import save_pref, get_pref, pick_files


def _compute(fname: str, ap: str, dp: str, as_: str, ds: str, ne: str) -> str:
    """计算重命名后的文件名"""
    name, ext = os.path.splitext(fname)
    if dp and name.startswith(dp):
        name = name[len(dp):]
    if ds and name.endswith(ds):
        name = name[:-len(ds)]
    name = ap + name + as_
    if ne:
        ext = f".{ne.lstrip('.')}"
    return name + ext


class RenamerFileRow(QWidget):
    """单个文件预览行 — 旧名 → 新名 + 目录 + 移除按钮"""

    def __init__(self, filepath: str, old_name: str, new_name: str,
                 on_remove):
        super().__init__()
        self.filepath = filepath
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(8)

        changed = old_name != new_name

        self.name_label = QLabel()
        if changed:
            full = f"{old_name}  →  {new_name}"
            self.name_label.setText(full)
            self.name_label.setStyleSheet(f"color: {C['accent']}; font-size: 11px;")
        else:
            self.name_label.setText(old_name)
            self.name_label.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        self.name_label.setWordWrap(True)

        dir_label = QLabel(os.path.dirname(filepath))
        dir_label.setStyleSheet(f"color: #555; font-size: 9px;")
        dir_label.setMaximumWidth(140)
        dir_label.setMinimumWidth(100)

        remove_btn = QPushButton("×")
        remove_btn.setFixedSize(20, 20)
        remove_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {C['danger']}; "
            f"border: none; font-size: 14px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: #ff5a75; }}"
        )
        remove_btn.clicked.connect(on_remove)

        layout.addWidget(self.name_label, 1)
        layout.addWidget(dir_label)
        layout.addWidget(remove_btn)


class RenamerPage(QWidget):
    """文件批量重命名页面 — 5种规则 + 实时预览"""

    def __init__(self):
        super().__init__()
        self._files: list[str] = []

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignTop)

        # 标题
        title = QLabel("文件批量重命名")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['warn']};")
        layout.addWidget(title)

        # 文件选择行
        pick_row = QHBoxLayout()
        pick_row.setSpacing(8)

        self.pick_btn = QPushButton("选择文件(可多选)")
        self.pick_btn.clicked.connect(self._pick)
        self.clear_btn = QPushButton("清除")
        self.clear_btn.clicked.connect(self._clear)

        self.dt = QLabel("未选择")
        self.dt.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        pick_row.addWidget(self.pick_btn)
        pick_row.addWidget(self.clear_btn)
        pick_row.addWidget(self.dt, 1)
        layout.addLayout(pick_row)

        # 规则行
        rule_labels = ["添加前缀", "删除前缀", "添加后缀", "删除后缀", "改扩展名"]
        self.rules: list[QLineEdit] = []
        rule_row = QHBoxLayout()
        rule_row.setSpacing(4)
        for label in rule_labels:
            le = QLineEdit()
            le.setPlaceholderText(label)
            le.setMaximumWidth(130)
            le.textChanged.connect(self._preview)
            self.rules.append(le)
            rule_row.addWidget(le)
        rule_row.addStretch()
        layout.addLayout(rule_row)

        # 预览列表
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet(f"""
            QScrollArea {{ background-color: {C['sidebar']};
            border: 1px solid {C['border']}; border-radius: 8px; }}
        """)
        self.scroll_content = QWidget()
        self.scroll_layout = QVBoxLayout(self.scroll_content)
        self.scroll_layout.setContentsMargins(8, 8, 8, 8)
        self.scroll_layout.setSpacing(2)
        self.scroll_area.setWidget(self.scroll_content)
        layout.addWidget(self.scroll_area, 1)

        # 底部: 计数 + 重命名按钮 + 状态
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(12)

        self.ct = QLabel("")
        self.ct.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")

        self.run_btn = QPushButton("开始重命名")
        self.run_btn.setProperty("danger", True)
        self.run_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 8px 24px; font-size: 14px; }}"
        )
        self.run_btn.clicked.connect(self._run)

        self.st = QLabel("")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        bottom_row.addWidget(self.ct, 1)
        bottom_row.addWidget(self.run_btn)
        bottom_row.addWidget(self.st)
        layout.addLayout(bottom_row)

    # ── 文件选择 ──────────────────────────────────────────────────

    def _pick(self):
        files = pick_files("选择文件（可多选）", "renamer_last_dir",
                           filter_str="所有文件 (*)")
        if not files:
            return
        for fp in files:
            if fp not in self._files:
                self._files.append(fp)
        self.dt.setText(f"已选 {len(self._files)} 个")
        self.dt.setStyleSheet(f"color: {C['text']}; font-size: 13px;")
        self._preview()

    def _clear(self):
        self._files.clear()
        for i in reversed(range(self.scroll_layout.count())):
            item = self.scroll_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()
        self.dt.setText("未选择")
        self.dt.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")
        self.ct.setText("")
        self.st.setText("")

    def _remove(self, fp: str):
        if fp in self._files:
            self._files.remove(fp)
        self.dt.setText(f"已选 {len(self._files)} 个")
        self._preview()

    # ── 实时预览 ──────────────────────────────────────────────────

    def _preview(self):
        # 清除现有预览行
        for i in reversed(range(self.scroll_layout.count())):
            item = self.scroll_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        ap = self.rules[0].text()
        dp = self.rules[1].text()
        as_ = self.rules[2].text()
        ds = self.rules[3].text()
        ne = self.rules[4].text()

        changed = 0
        for fp in self._files[:200]:
            old = os.path.basename(fp)
            new_name = _compute(old, ap, dp, as_, ds, ne)
            if old != new_name:
                changed += 1

            row = RenamerFileRow(
                filepath=fp,
                old_name=old,
                new_name=new_name,
                on_remove=lambda f=fp: self._remove(f),
            )
            self.scroll_layout.addWidget(row)

        self.scroll_layout.addStretch()
        self.ct.setText(f"{len(self._files)}文件, {changed}将改名")

    # ── 执行重命名 ────────────────────────────────────────────────

    def _run(self):
        if not self._files:
            return

        ap = self.rules[0].text()
        dp = self.rules[1].text()
        as_ = self.rules[2].text()
        ds = self.rules[3].text()
        ne = self.rules[4].text()

        changes = []
        for fp in self._files:
            old = os.path.basename(fp)
            new_name = _compute(old, ap, dp, as_, ds, ne)
            if old != new_name:
                dst = os.path.join(os.path.dirname(fp), new_name)
                if not os.path.exists(dst):
                    changes.append((fp, dst))

        if not changes:
            self.st.setText("无需重命名")
            self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")
            return

        def do_rename():
            ok = fail = 0
            for src, dst in changes:
                try:
                    os.rename(src, dst)
                    idx = self._files.index(src)
                    self._files[idx] = dst
                    ok += 1
                except OSError:
                    fail += 1
            self._preview()
            self.st.setText(f"完成: {ok}成功, {fail}失败")
            self.st.setStyleSheet(
                f"color: {C['accent'] if fail == 0 else C['warn']}; font-size: 13px;"
            )

        show_confirm(self, "确认重命名",
                     f"将重命名 {len(changes)} 个文件\n不可撤销！",
                     on_confirm=do_rename, danger=True)
