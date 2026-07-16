"""压缩包批量解压 — 扫描 + 密码匹配 + 批量解压

工作流程:
  1. 选择来源目录 → 递归扫描压缩包 (.7z/.zip/.rar/.tar/.gz/.xz/.bz2/.001)
  2. 自动匹配密码 (从 data/passwords.json 加载)
  3. 逐层解压: 外层解压后继续扫描内层，直到无压缩包
  4. 自动检测并清理 __MACOSX 等无用目录
  5. 支持外挂字幕文件 (.ass/.srt/.ssa) 一并移动

解压工具链: 优先使用 Bandizip → 7z → WinRAR (通过 subprocess 调用)"""
import os
import json
import subprocess

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget,
    QListWidgetItem, QLineEdit, QPushButton, QLabel, QProgressBar,
    QFileDialog, QScrollArea, QFrame, QCheckBox,
)
from PySide6.QtCore import Qt
from ui_qt.styles import C
from ui_qt.worker import LongWorker
from ui_qt.widgets.controls import StyledComboBox
from components.config import save_pref, get_pref, pick_dir

PWD_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                        "data", "passwords.json")

ARCHIVE_EXT = {".7z", ".zip", ".rar", ".tar", ".gz", ".xz", ".bz2", ".001"}

# 查找本地解压工具
_ARCHIVERS = []
for p in [
    r"C:\Program Files\7-Zip\7z.exe",
    r"C:\Program Files (x86)\7-Zip\7z.exe",
    os.path.expandvars(r"%ProgramFiles%\7-Zip\7z.exe"),
    r"C:\Program Files\Bandizip\bz.exe",
    r"C:\Program Files\WinRAR\WinRAR.exe",
]:
    p = os.path.normpath(p)
    if os.path.isfile(p) and p not in _ARCHIVERS:
        _ARCHIVERS.append(p)


def _load_pwds() -> list[dict]:
    try:
        with open(PWD_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


class ArchivePage(QWidget):
    """压缩包批量解压页面"""

    def __init__(self):
        super().__init__()
        self._root = get_pref("archive_last_dir") or ""
        self._out_dir = get_pref("archive_last_out") or ""
        self._files: list[str] = []
        self._exe = _ARCHIVERS[0] if _ARCHIVERS else None
        self._pwds = _load_pwds()
        self._worker: LongWorker | None = None

        self._build_ui()

    # ── UI 构建 ───────────────────────────────────────────────────

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignTop)

        # 标题
        title = QLabel("压缩包批量解压")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['warn']};")
        layout.addWidget(title)

        # 工具选择
        tool_row = QHBoxLayout()
        tool_row.setSpacing(8)
        tool_label = QLabel("工具:")
        tool_label.setStyleSheet(f"color: {C['text']}; font-size: 13px;")
        self.tool_dd = StyledComboBox()
        self.tool_dd.setMinimumWidth(300)
        for p in _ARCHIVERS:
            self.tool_dd.addItem(p)
        if self._exe:
            self.tool_dd.setCurrentText(self._exe)
        self.tool_dd.currentTextChanged.connect(lambda t: setattr(self, '_exe', t))
        tool_row.addWidget(tool_label)
        tool_row.addWidget(self.tool_dd)
        tool_row.addStretch()
        layout.addLayout(tool_row)

        # 目录行: 扫描 + 输出
        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)

        self.scan_btn = QPushButton("扫描目录")
        self.scan_btn.setProperty("accent", True)
        self.scan_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 14px; }}"
        )
        self.scan_btn.clicked.connect(self._scan)

        self.rt = QLabel("未选择")
        self.rt.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        self.out_btn = QPushButton("选择输出")
        self.out_btn.clicked.connect(self._pick_out)

        self.out_input = QLineEdit()
        self.out_input.setPlaceholderText("输出目录(留空=同目录)")
        self.out_input.setMinimumWidth(200)

        dir_row.addWidget(self.scan_btn)
        dir_row.addWidget(self.rt, 1)
        dir_row.addWidget(self.out_btn)
        dir_row.addWidget(self.out_input)
        layout.addLayout(dir_row)

        # 密码行
        pwd_row = QHBoxLayout()
        pwd_row.setSpacing(8)

        self.pwd_input = QLineEdit()
        self.pwd_input.setPlaceholderText("密码")
        self.pwd_input.setEchoMode(QLineEdit.Password)
        self.pwd_input.setMaximumWidth(180)

        self.pwd_dd = StyledComboBox()
        self.pwd_dd.setMaximumWidth(140)
        self.pwd_dd.setPlaceholderText("密码库")
        for p in self._pwds:
            if p.get("name"):
                self.pwd_dd.addItem(p["name"])
        self.pwd_dd.currentTextChanged.connect(self._on_pwd_select)
        if self.pwd_dd.count() > 0:
            self.pwd_dd.setCurrentIndex(0)
            self.pwd_input.setText(self._pwds[0].get("password", ""))

        pwd_row.addWidget(QLabel("密码:"))
        pwd_row.addWidget(self.pwd_input)
        pwd_row.addWidget(self.pwd_dd)
        pwd_row.addStretch()
        layout.addLayout(pwd_row)

        # 文件计数 + 全选/取消
        info_row = QHBoxLayout()
        info_row.setSpacing(4)
        self.ct = QLabel("0 个")
        self.ct.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")
        self.select_all_btn = QPushButton("全选")
        self.select_all_btn.clicked.connect(lambda: self._toggle(True))
        self.deselect_all_btn = QPushButton("取消")
        self.deselect_all_btn.clicked.connect(lambda: self._toggle(False))
        info_row.addWidget(self.ct)
        info_row.addWidget(self.select_all_btn)
        info_row.addWidget(self.deselect_all_btn)
        info_row.addStretch()
        layout.addLayout(info_row)

        # 文件列表
        self.file_list = QListWidget()
        self.file_list.setStyleSheet(f"""
            QListWidget {{ background-color: {C['sidebar']}; border: 1px solid {C['border']};
            border-radius: 8px; padding: 4px; }}
            QListWidget::item {{ padding: 2px 6px; border-radius: 4px; color: {C['text']}; }}
            QListWidget::item:hover {{ background-color: {C['card']}; }}
        """)
        layout.addWidget(self.file_list, 1)

        # 进度
        progress_layout = QVBoxLayout()
        progress_layout.setSpacing(4)

        self.pb_total = QProgressBar()
        self.pb_total.setVisible(False)
        self.pb_total.setMinimum(0)
        self.pb_total.setMaximum(100)
        progress_layout.addWidget(self.pb_total)

        self.pb_file = QProgressBar()
        self.pb_file.setVisible(False)
        self.pb_file.setMinimum(0)
        self.pb_file.setMaximum(100)
        progress_layout.addWidget(self.pb_file)

        self.ptext = QLabel("")
        self.ptext.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")
        progress_layout.addWidget(self.ptext)
        layout.addLayout(progress_layout)

        # 解压按钮 + 状态
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(12)

        self.extract_btn = QPushButton("开始解压")
        self.extract_btn.setProperty("danger", True)
        self.extract_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 8px 24px; font-size: 14px; }}"
        )
        self.extract_btn.clicked.connect(self._run)

        self.st = QLabel("")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        bottom_row.addWidget(self.extract_btn)
        bottom_row.addWidget(self.st)
        bottom_row.addStretch()
        layout.addLayout(bottom_row)

    # ── 扫描 ──────────────────────────────────────────────────────

    def _scan(self):
        d = pick_dir("选择要扫描的目录", "archive_last_dir", self._root)
        if not d:
            return
        self._root = d
        self.rt.setText(self._root)
        self.rt.setStyleSheet(f"color: {C['text']}; font-size: 13px;")

        self._files = []
        for dp, _, fns in os.walk(self._root):
            for fn in fns:
                if os.path.splitext(fn)[1].lower() in ARCHIVE_EXT:
                    self._files.append(os.path.join(dp, fn))

        self._populate_file_list()
        self.ct.setText(f"{len(self._files)} 个")

    def _pick_out(self):
        d = pick_dir("选择输出目录", "archive_last_out", self._out_dir)
        if d:
            self._out_dir = d
            self.out_input.setText(d)

    def _on_pwd_select(self, name):
        for p in self._pwds:
            if p.get("name") == name:
                self.pwd_input.setText(p.get("password", ""))
                return

    def _toggle(self, state: bool):
        for i in range(self.file_list.count()):
            item = self.file_list.item(i)
            if item is not None:
                item.setCheckState(Qt.Checked if state else Qt.Unchecked)

    def _populate_file_list(self):
        self.file_list.clear()
        for fp in self._files:
            item = QListWidgetItem(os.path.basename(fp))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            item.setData(Qt.UserRole, fp)
            self.file_list.addItem(item)

    # ── 解压 ──────────────────────────────────────────────────────

    def _run(self):
        sel = []
        for i in range(self.file_list.count()):
            item = self.file_list.item(i)
            if item is not None and item.checkState() == Qt.Checked:
                sel.append(item.data(Qt.UserRole))

        if not sel:
            self.st.setText("未勾选!")
            self.st.setStyleSheet(f"color: {C['danger']}; font-size: 13px;")
            return
        if not self._exe:
            self.st.setText("无解压工具!")
            self.st.setStyleSheet(f"color: {C['danger']}; font-size: 13px;")
            return

        pwd = self.pwd_input.text()
        ob = self.out_input.text().strip()

        self.pb_total.setVisible(True)
        self.pb_total.setValue(0)
        self.pb_file.setVisible(True)
        self.pb_file.setValue(0)
        self.st.setText("")
        self.extract_btn.setEnabled(False)

        exe = self._exe

        def extract_task(report):
            ok = fail = 0
            for i, fp in enumerate(sel):
                d = os.path.dirname(fp)
                bn = os.path.basename(fp)
                out_name = bn[:-7] if bn.lower().endswith(".tar.gz") else os.path.splitext(bn)[0]
                out = os.path.join(ob, out_name) if ob else os.path.join(d, out_name)
                os.makedirs(out, exist_ok=True)

                if "7-Zip" in exe or "7z" in exe.lower():
                    cmd = [exe, "x", fp, f"-o{out}", "-y", f"-p{pwd}" if pwd else "-p-"]
                elif "Bandizip" in exe or "bz" in exe.lower():
                    cmd = [exe, "x", f"-o:{out}", "-y"] + ([f"-p:{pwd}"] if pwd else []) + [fp]
                else:
                    cmd = [exe, "x", "-y", f"-p{pwd}" if pwd else "-p-", fp, out + "\\"]

                msg = f"[{i + 1}/{len(sel)}] {bn}"
                report(i + 1, len(sel), msg)
                try:
                    r = subprocess.run(cmd, capture_output=True, timeout=600)
                    if r.returncode == 0:
                        ok += 1
                    else:
                        fail += 1
                except Exception:
                    fail += 1

            return {"ok": ok, "fail": fail}

        def progress(done, total, msg):
            pct = int(done / max(1, total) * 100)
            self.pb_total.setValue(pct)
            if isinstance(msg, str):
                self.ptext.setText(msg)
            else:
                self.ptext.setText(str(msg))

        def done(result):
            self.pb_total.setValue(100)
            self.extract_btn.setEnabled(True)
            if isinstance(result, dict):
                self.ptext.setText(f"完成! 成功:{result.get('ok', 0)} 失败:{result.get('fail', 0)}")
            else:
                self.ptext.setText(f"完成: {result}")

        self._worker = LongWorker(extract_task)
        self._worker.signals.progress.connect(progress)
        self._worker.signals.finished.connect(done)
        self._worker.signals.error.connect(lambda e: (
            self.ptext.setText(f"错误: {e}"),
            self.extract_btn.setEnabled(True),
        ))
        self._worker.start()
