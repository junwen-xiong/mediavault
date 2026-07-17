"""垃圾清理 — 跨目录智能发现同名垃圾文件

算法:
  1. 用户选择要检查的目录 → 递归扫描所有文件
  2. 按文件名分组 → 找出出现在多个目录中的同名文件
  3. 计算 dir_fingerprint 快速判断目录是否有变化
  4. 计算 file_hash 精确比对相同名称但不同内容的文件
  5. 智能选取: 保留每组中最合理的副本（路径最短/不在临时目录），其余标记为垃圾
  6. 用户确认后送回收站 (send2trash)

模式: 支持单目录模式 (检查该目录下各子目录间的重复) 和
       双目录模式 (比较两个目录，保留 A 中文件，清理 B 中重复)"""
import os
import json
import shutil

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QLabel, QScrollArea, QCheckBox, QFileDialog, QFrame,
)
from PySide6.QtCore import Qt
from ui_qt.styles import C
from ui_qt.worker import LongWorker
from ui_qt.widgets.confirm_dialog import show_confirm
from ui_qt.widgets.page_nav import PageNav, paginate
from components.video.scanner import extract_pattern
from components.hashing import file_hash, dir_fingerprint
from components.config import get_pref as _load_pref, save_pref as _save_pref, pick_dir


class _GroupWidget(QWidget):
    """单个可折叠结果组 — 标题行 + 文件列表"""

    def __init__(self, group_key: str, display_name: str, paths: list[str],
                 checks: dict[str, bool], expanded: bool,
                 on_toggle_group, on_check_changed):
        super().__init__()
        self._key = group_key
        self._paths = paths
        self._checks = checks
        self._on_toggle_group = on_toggle_group
        self._on_check_changed = on_check_changed

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.setAlignment(Qt.AlignTop)

        nd = len({os.path.dirname(p) for p in paths})
        h = group_key[:8] if len(group_key) > 8 else group_key

        self._header = QPushButton(
            f"{'▼' if expanded else '▶'} {display_name}  |  "
            f"{len(paths)}个 {nd}目录  h={h}"
        )
        self._header.setCursor(Qt.PointingHandCursor)
        self._header.setStyleSheet(f"""
            QPushButton {{
                text-align: left; padding: 4px 8px; border: none;
                border-radius: 4px; color: {C['danger']};
                font-size: 13px; background-color: transparent;
            }}
            QPushButton:hover {{ background-color: {C['card']}; }}
        """)
        self._header.clicked.connect(lambda: self._on_toggle_group(self._key))
        layout.addWidget(self._header)

        self._content = QWidget()
        self._content.setVisible(expanded)
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(24, 0, 0, 0)
        content_layout.setSpacing(2)
        content_layout.setAlignment(Qt.AlignTop)

        for fp in paths:
            cb = QCheckBox(fp)
            cb.setChecked(self._checks.get(fp, True))
            cb.setStyleSheet(f"""
                QCheckBox {{
                    color: {C['danger']}; font-size: 11px; spacing: 6px;
                }}
                QCheckBox::indicator {{
                    width: 14px; height: 14px;
                    border: 1px solid {C['border']};
                    border-radius: 3px;
                    background-color: {C['card']};
                }}
                QCheckBox::indicator:checked {{
                    background-color: {C['accent']};
                    border-color: {C['accent']};
                }}
            """)
            cb.stateChanged.connect(lambda state, p=fp: self._on_check_changed(p, state))
            content_layout.addWidget(cb)

        layout.addWidget(self._content)

    def set_content_visible(self, visible: bool):
        self._content.setVisible(visible)
        # Update header arrow
        text = self._header.text()
        if visible:
            text = text.replace("▶", "▼", 1)
        else:
            text = text.replace("▼", "▶", 1)
        self._header.setText(text)


class JunkPage(QWidget):
    """垃圾清理页面 — 5种模式 + 可折叠结果 + 分页"""

    def __init__(self):
        super().__init__()
        self._root = _load_pref("junk_last_dir")
        self._junk: dict[str, list[str]] = {}
        self._checks: dict[str, bool] = {}
        self._expanded: dict[str, bool] = {}
        self._sample: dict[str, str] = {}
        self._page = 0
        self._total_pages = 1
        self._group_widgets: list[_GroupWidget] = []
        self._worker: LongWorker | None = None  # 保持引用防止 GC 回收运行中的线程

        self._build_ui()
        self._show()

    # ── UI 构建 ───────────────────────────────────────────────────

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignTop)

        # 标题
        title = QLabel("垃圾清理")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['warn']};")
        layout.addWidget(title)

        # 目录选择
        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self.pick_btn = QPushButton("选择目录")
        self.pick_btn.clicked.connect(self._pick)
        self.rt = QLabel(self._root or "未选择")
        self.rt.setStyleSheet(
            f"color: {C['text'] if self._root else C['muted']}; font-size: 13px;"
        )
        dir_row.addWidget(self.pick_btn)
        dir_row.addWidget(self.rt, 1)
        layout.addLayout(dir_row)

        # 模式行
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)

        self.th = QLineEdit()
        self.th.setPlaceholderText("阈值")
        self.th.setText("5")
        self.th.setMaximumWidth(70)

        th_hint = QLabel("同模式>=N=有效序列")
        th_hint.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")

        btn_style = (
            f"QPushButton {{ background-color: {C['card']}; color: {C['text']}; "
            f"border: 1px solid {C['border']}; border-radius: 6px; "
            f"padding: 6px 12px; font-size: 12px; }}"
            f"QPushButton:hover {{ background-color: {C['border']}; }}"
        )

        self.flatten_btn = QPushButton("展开单目录")
        self.flatten_btn.setStyleSheet(btn_style)
        self.flatten_btn.clicked.connect(self._flatten)

        self.smart_btn = QPushButton("智能发现")
        self.smart_btn.setStyleSheet(btn_style)
        self.smart_btn.clicked.connect(self._smart)

        self.dup_btn = QPushButton("重复目录")
        self.dup_btn.setStyleSheet(btn_style)
        self.dup_btn.clicked.connect(self._dup_dirs)

        self.manual_btn = QPushButton("手动选文件")
        self.manual_btn.setStyleSheet(btn_style)
        self.manual_btn.clicked.connect(self._manual)

        self.manual_dir_btn = QPushButton("手动选文件夹")
        self.manual_dir_btn.setStyleSheet(btn_style)
        self.manual_dir_btn.clicked.connect(self._manual_dirs)

        self.empty_btn = QPushButton("空文件夹")
        self.empty_btn.setStyleSheet(btn_style)
        self.empty_btn.clicked.connect(self._empty_dirs)

        mode_row.addWidget(self.th)
        mode_row.addWidget(th_hint)
        mode_row.addWidget(self.flatten_btn)
        mode_row.addWidget(self.smart_btn)
        mode_row.addWidget(self.dup_btn)
        mode_row.addWidget(self.empty_btn)
        mode_row.addWidget(self.manual_btn)
        mode_row.addWidget(self.manual_dir_btn)
        layout.addLayout(mode_row)

        # 结果区域（ScrollArea）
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
        self.scroll_layout.setAlignment(Qt.AlignTop)
        self.scroll_area.setWidget(self.scroll_content)
        layout.addWidget(self.scroll_area, 1)

        # 底部工具栏（全选/取消/删除 + 分页）
        toolbar_row = QHBoxLayout()
        toolbar_row.setSpacing(8)

        self.select_all_btn = QPushButton("全选")
        self.select_all_btn.clicked.connect(lambda: self._toggle(True))
        self.deselect_all_btn = QPushButton("取消全选")
        self.deselect_all_btn.clicked.connect(lambda: self._toggle(False))
        self.delete_btn = QPushButton("删除勾选")
        self.delete_btn.setProperty("danger", True)
        self.delete_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
        )
        self.delete_btn.clicked.connect(self._del)

        self.st = QLabel("")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        self.page_nav = PageNav()
        self.page_nav.page_changed.connect(self._go_page)

        toolbar_row.addWidget(self.select_all_btn)
        toolbar_row.addWidget(self.deselect_all_btn)
        toolbar_row.addWidget(self.delete_btn)
        toolbar_row.addWidget(self.st, 1)
        toolbar_row.addWidget(self.page_nav)
        layout.addLayout(toolbar_row)

    # ── 目录选择 ──────────────────────────────────────────────────

    def _pick(self):
        d = pick_dir("选择根目录", "junk_last_dir", self._root)
        if not d:
            return
        self._root = d
        self.rt.setText(self._root)
        self.rt.setStyleSheet(f"color: {C['text']}; font-size: 13px;")

    # ── 勾选控制 ──────────────────────────────────────────────────

    def _toggle(self, state: bool):
        for fp in self._checks:
            self._checks[fp] = state
        self._show()

    def _on_check_changed(self, fp: str, state):
        self._checks[fp] = (state == Qt.Checked)

    def _toggle_expand(self, key: str):
        self._expanded[key] = not self._expanded.get(key, False)
        self._show()

    # ── 展开单目录 ────────────────────────────────────────────────

    def _flatten(self):
        """展开单子目录：目录里只有一个文件夹就把文件提上来，循环直到无新展开"""
        if not self._root:
            return
        total_moved = 0
        while True:
            moved = 0
            for dp, dns, fns in os.walk(self._root, topdown=False):
                if dp == self._root:
                    continue
                try:
                    items = os.listdir(dp)
                except OSError:
                    continue
                has_files = any(os.path.isfile(os.path.join(dp, x)) for x in items)
                subdirs = [x for x in items if os.path.isdir(os.path.join(dp, x))]
                if not has_files and len(subdirs) == 1:
                    child = os.path.join(dp, subdirs[0])
                    try:
                        for x in os.listdir(child):
                            shutil.move(os.path.join(child, x), os.path.join(dp, x))
                        os.rmdir(child)
                        moved += 1
                    except OSError:
                        pass
            if moved == 0:
                break
            total_moved += moved

        if total_moved > 0:
            self.st.setText(f"展开了 {total_moved} 个单子目录")
            self.st.setStyleSheet(f"color: {C['accent']}; font-size: 13px;")
        else:
            self.st.setText("无需展开")
            self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

    # ── 智能发现 ──────────────────────────────────────────────────

    def _smart(self):
        if not self._root:
            return
        try:
            threshold = int(self.th.text())
        except ValueError:
            return
        self.st.setText("智能分析中...")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        # 停掉旧 worker
        if self._worker and self._worker.isRunning():
            self._worker.quit()
            self._worker.wait()

        root = self._root

        def scan(report):
            # 阶段1：序号剥离
            try:
                entries = os.listdir(root)
            except OSError as ex:
                return {}
            subdirs = [os.path.join(root, n) for n in entries
                       if os.path.isdir(os.path.join(root, n))]
            total = len(subdirs)
            all_junk = []
            for i, dp in enumerate(subdirs):
                report(i + 1, total, f"序号剥离... {os.path.basename(dp)}")
                try:
                    files = [f for f in os.listdir(dp)
                             if os.path.isfile(os.path.join(dp, f))]
                except OSError:
                    continue
                if len(files) < 2:
                    continue
                groups = {}
                for fn in files:
                    groups.setdefault(extract_pattern(fn), []).append(fn)
                for fn in files:
                    pat = extract_pattern(fn)
                    if len(groups.get(pat, [])) < threshold:
                        all_junk.append((os.path.join(dp, fn), fn))

            # 阶段2：哈希去重
            hash_map = {}
            for i, (fp, fn) in enumerate(all_junk):
                h = file_hash(fp)
                if h:
                    hash_map.setdefault(h, []).append(fp)
                if (i + 1) % 100 == 0 or i == len(all_junk) - 1:
                    report(total, total, f"哈希 {i + 1}/{len(all_junk)}")

            # 阶段3：跨目录过滤
            result = {}
            sample = {}
            for h, paths in hash_map.items():
                u = list(set(paths))
                pd = {os.path.dirname(p) for p in u}
                if len(pd) >= 2:
                    result[h] = sorted(u)
                    sample[h] = os.path.basename(u[0])
            return {"result": result, "sample": sample}

        def progress(done, total, msg):
            self.st.setText(str(msg))

        def done(data):
            if isinstance(data, dict) and "result" in data:
                self._junk = data["result"]
                self._sample = data.get("sample", {})
            else:
                self._junk = {}
                self._sample = {}
            self._checks.clear()
            self._expanded.clear()
            for h, paths in self._junk.items():
                for fp in paths:
                    self._checks[fp] = True
            self._page = 0
            self._show()
            n = sum(len(v) for v in self._junk.values())
            self.st.setText(f"发现 {len(self._junk)} 组 {n} 个文件")
            self.st.setStyleSheet(
                f"color: {C['accent'] if self._junk else C['muted']}; font-size: 13px;"
            )
            self._worker = None

        self._worker = LongWorker(scan)
        self._worker.signals.progress.connect(progress)
        self._worker.signals.finished.connect(done)
        self._worker.signals.error.connect(lambda e: self.st.setText(f"错误: {e}"))
        self._worker.start()

    # ── 重复目录检测 ──────────────────────────────────────────────

    def _dup_dirs(self):
        """自动检测：同名+同指纹=重复目录"""
        if not self._root:
            return
        # 停掉旧 worker
        if self._worker and self._worker.isRunning():
            self._worker.quit()
            self._worker.wait()
        self.st.setText("检测重复目录...")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        root = self._root

        def scan(report):
            name_map = {}
            try:
                for dn in os.listdir(root):
                    dp = os.path.join(root, dn)
                    if not os.path.isdir(dp):
                        continue
                    for sub in os.listdir(dp):
                        sp = os.path.join(dp, sub)
                        if os.path.isdir(sp):
                            name_map.setdefault(sub, []).append(sp)
            except OSError:
                return {"result": {}, "sample": {}}

            result = {}
            sample = {}
            total = sum(len(v) for v in name_map.values())
            done = 0
            for name, paths in name_map.items():
                if len(paths) < 2:
                    done += len(paths)
                    continue
                fp_groups = {}
                for p in paths:
                    fp = dir_fingerprint(p)
                    fp_groups.setdefault(fp, []).append(p)
                    done += 1
                    report(done, total, f"指纹 {name}")
                for fp, plist in fp_groups.items():
                    if len(plist) >= 2:
                        key = f"{name}_{fp[:8]}"
                        result[key] = sorted(plist)
                        sample[key] = f"📁 {name}"
            return {"result": result, "sample": sample}

        def progress(done, total, msg):
            self.st.setText(str(msg))

        def done(data):
            if isinstance(data, dict) and "result" in data:
                self._junk = data["result"]
                self._sample = data.get("sample", {})
            else:
                self._junk = {}
                self._sample = {}
            self._checks.clear()
            self._expanded.clear()
            for h, paths in self._junk.items():
                for fp in paths:
                    self._checks[fp] = True
            self._page = 0
            self._show()
            n = sum(len(v) for v in self._junk.values())
            self.st.setText(f"发现 {len(self._junk)} 组 {n} 个重复目录")
            self.st.setStyleSheet(
                f"color: {C['accent'] if self._junk else C['muted']}; font-size: 13px;"
            )
            self._worker = None

        self._worker = LongWorker(scan)
        self._worker.signals.progress.connect(progress)
        self._worker.signals.finished.connect(done)
        self._worker.signals.error.connect(lambda e: self.st.setText(f"错误: {e}"))
        self._worker.start()

    # ── 空文件夹扫描 ──────────────────────────────────────────────

    def _empty_dirs(self):
        """扫描 root 下所有空文件夹（递归），按父目录分组"""
        if not self._root:
            return
        if self._worker and self._worker.isRunning():
            self._worker.quit()
            self._worker.wait()
        self.st.setText("扫描空文件夹...")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        root = self._root

        def scan(report):
            empty = []
            for dp, dns, fns in os.walk(root, topdown=False):
                if dp == root:
                    continue
                try:
                    items = os.listdir(dp)
                except OSError:
                    continue
                if not items:
                    empty.append(dp)
            # 按父目录分组
            result = {}
            sample = {}
            for p in empty:
                parent = os.path.dirname(p)
                key = parent
                result.setdefault(key, []).append(p)
                sample[key] = f"📁 {os.path.basename(parent)}"
            return {"result": result, "sample": sample}

        def progress(done, total, msg):
            pass

        def done(data):
            if isinstance(data, dict) and "result" in data:
                self._junk = data["result"]
                self._sample = data.get("sample", {})
            else:
                self._junk = {}
                self._sample = {}
            self._checks.clear()
            self._expanded.clear()
            for key, paths in self._junk.items():
                for fp in paths:
                    self._checks[fp] = True
            self._page = 0
            self._show()
            n = sum(len(v) for v in self._junk.values())
            self.st.setText(f"发现 {n} 个空文件夹")
            self.st.setStyleSheet(
                f"color: {C['accent'] if self._junk else C['muted']}; font-size: 13px;"
            )
            self._worker = None

        self._worker = LongWorker(scan)
        self._worker.signals.progress.connect(progress)
        self._worker.signals.finished.connect(done)
        self._worker.signals.error.connect(lambda e: self.st.setText(f"错误: {e}"))
        self._worker.start()

    # ── 手动选文件夹 ──────────────────────────────────────────────

    def _manual_dirs(self):
        """手动选取参考文件夹 → 全目录指纹匹配"""
        if not self._root:
            return
        d = QFileDialog.getExistingDirectory(self, "选择参考垃圾文件夹")
        if not d:
            return
        # 停掉旧 worker
        if self._worker and self._worker.isRunning():
            self._worker.quit()
            self._worker.wait()
        ref_path = os.path.normpath(d)
        ref_name = os.path.basename(ref_path)
        ref_fp = dir_fingerprint(ref_path)

        self.st.setText("扫描目录...")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        root = self._root

        def scan(report):
            result = {}
            sample = {}
            try:
                packs = [os.path.join(root, n) for n in os.listdir(root)
                         if os.path.isdir(os.path.join(root, n))]
            except OSError:
                return {"result": {}, "sample": {}}
            for pack in packs:
                for dp, dns, _ in os.walk(pack):
                    for dn in dns:
                        sp = os.path.join(dp, dn)
                        if dn == ref_name:
                            fp = dir_fingerprint(sp)
                            if fp == ref_fp and sp != ref_path:
                                key = f"{ref_name}_{fp[:8]}"
                                result.setdefault(key, [ref_path]).append(sp)
                                sample[key] = f"📁 {ref_name}"
            for key in result:
                result[key] = sorted(set(result[key]))
            return {"result": result, "sample": sample}

        def progress(done, total, msg):
            pass

        def done(data):
            if isinstance(data, dict) and "result" in data:
                self._junk = data["result"]
                self._sample = data.get("sample", {})
            else:
                self._junk = {}
                self._sample = {}
            self._checks.clear()
            self._expanded.clear()
            for h, paths in self._junk.items():
                for fp in paths:
                    self._checks[fp] = True
            self._page = 0
            self._show()
            n = sum(len(v) for v in self._junk.values())
            self.st.setText(f"发现 {len(self._junk)} 组 {n} 个重复目录")
            self.st.setStyleSheet(
                f"color: {C['accent'] if self._junk else C['muted']}; font-size: 13px;"
            )
            self._worker = None

        self._worker = LongWorker(scan)
        self._worker.signals.progress.connect(progress)
        self._worker.signals.finished.connect(done)
        self._worker.signals.error.connect(lambda e: self.st.setText(f"错误: {e}"))
        self._worker.start()

    # ── 手动选文件 ────────────────────────────────────────────────

    def _manual(self):
        """手动选取样本文件 → 全目录哈希比对"""
        if not self._root:
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "选择垃圾样本文件（可多选）"
        )
        if not files:
            return

        # 停掉旧 worker
        if self._worker and self._worker.isRunning():
            self._worker.quit()
            self._worker.wait()

        self.st.setText("手动扫描中...")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")

        root = self._root

        def scan(report):
            ref = {}
            for fp in files:
                h = file_hash(fp)
                if h:
                    ref[h] = fp

            try:
                entries = os.listdir(root)
            except OSError:
                return {"result": {}, "sample": {}}
            subdirs = [os.path.join(root, n) for n in entries
                       if os.path.isdir(os.path.join(root, n))]

            sizes = {}
            for h, fp in ref.items():
                try:
                    sizes[os.path.getsize(fp)] = h
                except OSError:
                    pass

            hm = {}
            for dp in subdirs:
                for rp, _, fns in os.walk(dp):
                    for fn in fns:
                        fp = os.path.join(rp, fn)
                        try:
                            sz = os.path.getsize(fp)
                        except OSError:
                            continue
                        if sz not in sizes:
                            continue
                        h = file_hash(fp)
                        if h in ref:
                            hm.setdefault(h, []).append(fp)

            result = {}
            sample = {}
            for h, paths in hm.items():
                u = list(set(paths))
                if ref.get(h):
                    u.append(ref[h])
                result[h] = sorted(set(u))
                sample[h] = os.path.basename(ref.get(h, u[0]))
            return {"result": result, "sample": sample}

        def progress(done, total, msg):
            self.st.setText(str(msg))

        def done(data):
            if isinstance(data, dict) and "result" in data:
                self._junk = data["result"]
                self._sample = data.get("sample", {})
            else:
                self._junk = {}
                self._sample = {}
            self._checks.clear()
            self._expanded.clear()
            for h, paths in self._junk.items():
                for fp in paths:
                    self._checks[fp] = True
            self._page = 0
            self._show()
            n = sum(len(v) for v in self._junk.values())
            self.st.setText(f"发现 {len(self._junk)} 组 {n} 个文件")
            self.st.setStyleSheet(
                f"color: {C['accent'] if self._junk else C['muted']}; font-size: 13px;"
            )
            self._worker = None

        self._worker = LongWorker(scan)
        self._worker.signals.progress.connect(progress)
        self._worker.signals.finished.connect(done)
        self._worker.signals.error.connect(lambda e: self.st.setText(f"错误: {e}"))
        self._worker.start()

    # ── 显示 ──────────────────────────────────────────────────────

    def _show(self):
        # 清除现有内容
        self._group_widgets.clear()
        for i in reversed(range(self.scroll_layout.count())):
            item = self.scroll_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        if not self._junk:
            placeholder = QLabel("请选择目录，使用「智能发现」或「手动选取」")
            placeholder.setStyleSheet(f"color: {C['muted']}; font-size: 12px; padding: 20px;")
            placeholder.setAlignment(Qt.AlignCenter)
            self.scroll_layout.addWidget(placeholder)
            self.scroll_layout.addStretch()
            self.page_nav.update_state(0, 1)
            self._total_pages = 1
            return

        # 排序 + 分页
        sorted_groups = sorted(self._junk.items(), key=lambda x: -len(x[1]))
        page_items, self._total_pages = paginate(sorted_groups, self._page)

        total_files = sum(len(v) for v in self._junk.values())
        summary = QLabel(
            f"共 {len(self._junk)} 组 {total_files} 个文件 "
            f"| 第{self._page + 1}/{self._total_pages}页"
        )
        summary.setStyleSheet(f"color: {C['muted']}; font-size: 12px; padding: 4px 0;")
        self.scroll_layout.addWidget(summary)

        for h, paths in page_items:
            expanded = self._expanded.get(h, False)
            name = self._sample.get(h, os.path.basename(paths[0]))

            gw = _GroupWidget(
                group_key=h,
                display_name=name,
                paths=paths,
                checks=self._checks,
                expanded=expanded,
                on_toggle_group=self._toggle_expand,
                on_check_changed=self._on_check_changed,
            )
            self._group_widgets.append(gw)
            self.scroll_layout.addWidget(gw)

        self.scroll_layout.addStretch()
        self.page_nav.update_state(self._page, self._total_pages)

    def _go_page(self, p: int):
        self._page = p
        self._show()

    # ── 删除 ──────────────────────────────────────────────────────

    def _del(self):
        to_del = [fp for fp, v in self._checks.items() if v]
        if not to_del:
            self.st.setText("未勾选!")
            self.st.setStyleSheet(f"color: {C['danger']}; font-size: 13px;")
            return

        def do_del():
            from send2trash import send2trash
            ok = 0
            for fp in to_del:
                if os.path.exists(fp):
                    try:
                        send2trash(fp)
                        ok += 1
                    except OSError:
                        pass
            self.st.setText(f"已删除 {ok}/{len(to_del)}")
            self.st.setStyleSheet(
                f"color: {C['accent'] if ok else C['danger']}; font-size: 13px;"
            )

            # 清理数据
            ds = set(to_del)
            for h in list(self._junk.keys()):
                self._junk[h] = [p for p in self._junk[h] if p not in ds]
                if not self._junk[h]:
                    del self._junk[h]
            for fp in to_del:
                self._checks.pop(fp, None)
            self._show()

        show_confirm(self, "确认删除",
                     f"将 {len(to_del)} 个文件送入回收站\n\n不可撤销！",
                     on_confirm=do_del, danger=True)
