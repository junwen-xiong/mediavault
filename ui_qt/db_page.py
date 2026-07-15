"""数据库管理页面 — QWidget 实现，替代 ui/db_page.py"""

import os, json, shutil, threading, logging
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                                QPushButton, QCheckBox, QLineEdit, QScrollArea,
                                QFrame, QDialog, QFileDialog, QMessageBox)
from PySide6.QtCore import Qt, Signal, QTimer, QThread
from ui_qt.styles import C
from ui_qt.widgets.page_nav import PageNav, paginate
from ui_qt.widgets.confirm_dialog import show_confirm
from ui_qt.widgets.progress_dialog import ProgressDialog
from ui_qt.worker import LongWorker

_log = logging.getLogger("db_mgr")
from components.database.video import _connect, add_batch, hashes_exist
from components import library
from components.video.ingest import ingest_files

PAGE_SIZE = 100


class DbPage(QWidget):
    """数据库管理页面 — 查看/删除/手动录入/修复"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._root = library.current()["path"]
        self._entries: list[dict] = []
        self._checks: dict[str, bool] = {}
        self._page = 0

        self._build()
        QTimer.singleShot(50, self._start_async_load)

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignTop)

        title = QLabel("数据库管理")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['danger']};")
        layout.addWidget(title)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)

        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索文件名...")
        self._search.setFixedWidth(250)
        self._search.textChanged.connect(self._on_search)
        toolbar.addWidget(self._search)

        for text, slot in [("全选", lambda: self._tg(True)),
                           ("取消", lambda: self._tg(False)),
                           ("全选失效", self._sel_broken),
                           ("筛选不全", self._filter_incomplete)]:
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            toolbar.addWidget(btn)

        batch_fix_btn = QPushButton("批量修复")
        batch_fix_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        batch_fix_btn.clicked.connect(self._repair_all)
        toolbar.addWidget(batch_fix_btn)

        check_btn = QPushButton("检查无效")
        check_btn.setStyleSheet(
            f"QPushButton {{ background-color: #e08040; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        check_btn.clicked.connect(self._check_all)
        toolbar.addWidget(check_btn)

        manual_btn = QPushButton("手动录入")
        manual_btn.clicked.connect(self._manual_add)
        toolbar.addWidget(manual_btn)

        repair_btn = QPushButton("修复库")
        repair_btn.setStyleSheet(
            f"QPushButton {{ background-color: #e08040; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        repair_btn.clicked.connect(self._repair)
        toolbar.addWidget(repair_btn)

        delete_btn = QPushButton("删除勾选")
        delete_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        delete_btn.clicked.connect(self._del_checked)
        toolbar.addWidget(delete_btn)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(f"QScrollArea {{ background-color: {C['card']}; border: none; border-radius: 8px; }}")
        self._list_widget = QWidget()
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(8, 8, 8, 8)
        self._list_layout.setSpacing(2)
        self._list_layout.setAlignment(Qt.AlignTop)
        self._list_layout.addStretch()
        self._scroll.setWidget(self._list_widget)
        layout.addWidget(self._scroll, 1)

        bottom = QHBoxLayout()
        self._page_nav = PageNav()
        self._page_nav.page_changed.connect(self._go)
        bottom.addWidget(self._page_nav)
        self._st = QLabel("")
        self._st.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
        bottom.addWidget(self._st)
        bottom.addStretch()
        layout.addLayout(bottom)

    def _start_async_load(self):
        self._st.setText("加载中...")
        class _Loader(QThread):
            loaded = Signal(list)
            def run(self):
                try:
                    conn = _connect()
                    rows = conn.execute(
                        "SELECT id, path, hash, quick_hash, tags, tag1, tag2, tag3, tag4, "
                        "duration_min, file_size, thumb FROM videos ORDER BY id"
                    ).fetchall()
                    conn.close()
                    self.loaded.emit([dict(r) for r in rows])
                except Exception as e:
                    self.loaded.emit(e)
        self._loader = _Loader(self)
        self._loader.loaded.connect(self._on_data_loaded)
        self._loader.start()

    def _on_data_loaded(self, rows):
        if isinstance(rows, Exception):
            self._st.setText(f"加载失败: {rows}")
            return
        self._entries = rows
        for e in self._entries:
            if e["id"] not in self._checks:
                self._checks[e["id"]] = False
        total = len(self._entries)
        broken = sum(1 for e in self._entries if not os.path.exists(e["path"]))
        self._st.setText(f"共 {total} 条, 失效 {broken} 条")
        self._show()

    def _load(self):
        self._start_async_load()

    def _filter_incomplete(self):
        self._incomplete_only = not getattr(self, '_incomplete_only', False)
        btn = self.sender()
        if btn:
            btn.setText("显示全部" if self._incomplete_only else "筛选不全")
        self._page = 0; self._show()

    def _filtered(self) -> list:
        entries = self._entries
        kw = self._search.text().strip().lower()
        if kw: entries = [e for e in entries if kw in os.path.basename(e["path"]).lower()]
        if getattr(self, '_incomplete_only', False):
            entries = [e for e in entries if not e.get("hash") or not e.get("duration_min")
                      or not e.get("file_size") or not e.get("thumb")
                      or not os.path.exists(e.get("thumb", ""))]
        if getattr(self, '_check_filter_ids', None):
            entries = [e for e in entries if e["id"] in self._check_filter_ids]
        return entries

    def _on_search(self):
        self._page = 0; self._show()

    def _tg(self, st: bool):
        for e in self._entries: self._checks[e["id"]] = st
        self._show()

    def _sel_broken(self):
        for e in self._entries: self._checks[e["id"]] = not os.path.exists(e["path"])
        self._show()

    def _show(self):
        self._scroll.setVisible(False)
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()

        entries = self._filtered()
        total = len(entries)
        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        if self._page >= total_pages: self._page = total_pages - 1
        page_entries, _ = paginate(entries, self._page)

        header = QLabel(f"共 {len(self._entries)} 条 | 搜索 {total} 条 | 第{self._page+1}/{total_pages}页")
        header.setStyleSheet("color: #8899aa; font-size: 12px;")
        self._list_layout.insertWidget(self._list_layout.count() - 1, header)

        for e in page_entries:
            self._list_layout.insertWidget(self._list_layout.count() - 1, self._build_row(e))

        self._page_nav.update_state(self._page, total_pages)
        self._scroll.setVisible(True)

    def _build_row(self, e: dict) -> QFrame:
        fn = os.path.basename(e["path"])
        exists = os.path.exists(e["path"])
        tags = json.loads(e.get("tags") or "[]")
        tags_str = "/".join(tags) if tags else ""
        dur = f"{e.get('duration_min', 0):.1f}min" if e.get("duration_min") else "?"
        sz = f"{e.get('file_size', 0) / 1024 / 1024:.1f}MB" if e.get("file_size") else "?"
        has_thumb = bool(e.get("thumb") and os.path.exists(e["thumb"]))
        color = C['text'] if exists else C['danger']

        row = QFrame()
        row.setMinimumHeight(62)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(6, 4, 6, 4)
        row_layout.setSpacing(8)

        thumb = QLabel()
        thumb.setFixedSize(100, 60)
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setStyleSheet(f"QLabel {{ background-color: {C['card']}; border: 1px solid {C['border']}; border-radius: 4px; font-size: 22px; }}")
        if has_thumb:
            from PySide6.QtGui import QPixmap
            pix = QPixmap(e["thumb"])
            if not pix.isNull(): thumb.setPixmap(pix.scaled(100, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else: thumb.setText("🎬")
        else:
            thumb.setText("🎬")
        row_layout.addWidget(thumb)

        cb = QCheckBox()
        cb.setChecked(self._checks.get(e["id"], False))
        cb.toggled.connect(lambda v, eid=e["id"]: self._checks.__setitem__(eid, v))
        row_layout.addWidget(cb)

        info = QWidget()
        info.setStyleSheet("background: transparent;")
        il = QVBoxLayout(info)
        il.setContentsMargins(0, 0, 0, 0); il.setSpacing(1)
        fnl = QLabel(fn)
        fnl.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 500; background: transparent;")
        il.addWidget(fnl)
        ml = QLabel(f"{tags_str}  |  {dur}  {sz}")
        ml.setStyleSheet(f"color: {C['muted']}; font-size: 11px; background: transparent;")
        il.addWidget(ml)
        row_layout.addWidget(info, 1)

        sl = QLabel("✅" if exists else "❌")
        sl.setStyleSheet(f"color: {color}; font-size: 12px;")
        sl.setToolTip("文件正常" if exists else "文件丢失")
        row_layout.addWidget(sl)

        for text, slot, tip, clr in [
            ("详情", lambda _, eid=e: self._show_detail(eid), "查看字段", C['server']),
            ("改名", lambda _, eid=e["id"]: self._rename_file(eid), "重命名文件", C['text']),
            ("修复", lambda _, eid=e["id"]: self._repair_one(eid), "检查并修复缺失字段", C['warn']),
        ]:
            if text == "修复" and not exists: continue
            btn = QPushButton(text)
            btn.setFixedWidth(38)
            btn.setToolTip(tip)
            btn.setStyleSheet(f"""
                QPushButton {{ background: transparent; border: 1px solid {C['border']};
                    color: {clr}; font-size: 10px; border-radius: 3px; padding: 2px 4px; }}
                QPushButton:hover {{ background: rgba(255,255,255,0.06); }}
            """)
            btn.clicked.connect(slot)
            row_layout.addWidget(btn)

        return row

    def _go(self, p: int): self._page = p; self._show()

    def _del_checked(self):
        to_del = [e for e in self._entries if self._checks.get(e["id"])]
        if not to_del: self._st.setText("请勾选要删除的记录!"); return
        show_confirm(self, "删除记录", f"将删除 {len(to_del)} 条数据库记录\n文件不会被删除\n\n确认？",
                     on_confirm=lambda: self._do_del(to_del))

    def _do_del(self, to_del: list):
        conn = _connect()
        for e in to_del:
            thumb = e.get("thumb", "")
            if thumb and os.path.isfile(thumb):
                try: os.remove(thumb)
                except OSError: pass
            conn.execute("DELETE FROM videos WHERE id=?", (e["id"],))
        conn.commit(); conn.close()
        self._st.setText(f"已删除 {len(to_del)} 条记录"); self._load()

    def _repair(self):
        video_dir = os.path.join(self._root, "视频")
        if not os.path.isdir(video_dir): self._st.setText("视频目录不存在!"); return
        reply = QMessageBox.question(self, "确认修复", "将扫描库目录，根据路径反推标签并更新数据库。", QMessageBox.Yes | QMessageBox.No)
        if reply != QMessageBox.Yes: return
        pd = ProgressDialog(self, "修复中..."); pd.show()
        from components.video.repair import repair_library
        def task(report):
            def progress(msg):
                report(0, 1, msg)  # repair 只传 msg，补上 done/total
            return repair_library(on_progress=progress)
        self._repair_worker = LongWorker(task)
        self._repair_worker.signals.progress.connect(lambda d, t, m: pd.update_progress(d, t, str(m)))
        self._repair_worker.signals.finished.connect(lambda r: self._repair_done(pd, r))
        self._repair_worker.start()

    def _repair_done(self, pd, result):
        if isinstance(result, dict):
            pd.finish(f"扫描 {result.get('total',0)} 文件\n更新 {result.get('updated',0)} 条\n新增 {result.get('inserted',0)} 条\n删除失效 {result.get('deleted',0)} 条")
        else: pd.finish(f"修复出错: {result}")
        self._load()

    def _manual_add(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择要录入的视频文件（可多选）",
                                                  filter="视频文件 (*.mp4 *.mov *.mkv *.avi *.flv *.wmv *.ts *.rmvb *.webm);;所有文件 (*)")
        if not files: return
        files = [os.path.normpath(f) for f in files]
        self._show_manual_tag_picker(files)

    def _show_manual_tag_picker(self, files: list):
        from ui_qt.widgets.tag_picker import TagPicker
        dlg = QDialog(self)
        dlg.setWindowTitle(f"录入标签 ({len(files)}个文件)")
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        dl = QVBoxLayout(dlg)
        picker = TagPicker(); dl.addWidget(picker)
        bl = QHBoxLayout()
        skip = QPushButton("跳过"); skip.clicked.connect(lambda: self._start_manual_import(files, [], dlg)); bl.addWidget(skip)
        imp = QPushButton("录入"); imp.setProperty("accent", True); imp.clicked.connect(lambda: self._start_manual_import(files, picker.values(), dlg)); bl.addWidget(imp)
        dl.addLayout(bl); dlg.exec()

    def _start_manual_import(self, files, tags, dlg):
        dlg.accept(); total = len(files)
        self._st.setText(f"录入中... 0/{total}")
        pd = ProgressDialog(self, "录入中..."); pd.show()
        file_infos = [{"path": fp, "tags": list(tags)} for fp in files]
        def task(report):
            def on_file(done, total_t, info): report(done, total_t, f"[{done}/{total_t}] {info['status']}: {info['filename']}")
            return ingest_files(file_infos, on_file=on_file)
        self._import_worker = LongWorker(task)
        self._import_worker.signals.progress.connect(lambda d, t, m: (pd.update_progress(d, t, str(m)), self._st.setText(f"录入中... {d}/{t}")))
        self._import_worker.signals.finished.connect(lambda r: self._import_done(pd, r))
        self._import_worker.start()

    def _import_done(self, pd, result):
        if isinstance(result, dict):
            msg = f"录入: {result.get('ok',0)}成功 {result.get('dup',0)}重复 {result.get('error',0)}失败"; pd.finish(msg); self._st.setText(msg)
        else: pd.finish(f"录入失败: {result}"); self._st.setText(f"录入失败: {result}")
        self._load()

    def _show_detail(self, entry: dict):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"详情 — {os.path.basename(entry['path'])}")
        dlg.setMinimumWidth(520)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        layout = QVBoxLayout(dlg); layout.setContentsMargins(16, 16, 16, 16); layout.setSpacing(4)
        fields = [
            ("ID", entry.get("id","")), ("路径", entry.get("path","")),
            ("Hash", entry.get("hash","") or "❌缺失"), ("QuickHash", entry.get("quick_hash","") or "❌缺失"),
            ("文件大小", f"{entry.get('file_size',0)/1024/1024:.1f}MB" if entry.get("file_size") else "❌缺失"),
            ("时长", f"{entry.get('duration_min',0):.1f}分钟" if entry.get("duration_min") else "❌缺失"),
            ("标签", "/".join(json.loads(entry["tags"])) if entry.get("tags") else "无"),
            ("喜好", entry.get("tag1","")), ("类型", entry.get("tag2","")),
            ("制作", entry.get("tag3","")), ("时长标签", entry.get("tag4","")),
            ("封面", entry.get("thumb","") or "❌缺失"), ("入库时间", entry.get("added_at","")),
            ("文件存在", "是" if os.path.exists(entry["path"]) else "否"),
            ("封面存在", "是" if entry.get("thumb") and os.path.exists(entry["thumb"]) else "否"),
        ]
        for label, value in fields:
            rw = QWidget(); rw.setStyleSheet("background: transparent;")
            rl = QHBoxLayout(rw); rl.setContentsMargins(0,0,0,0); rl.setSpacing(8)
            lb = QLabel(label); lb.setFixedWidth(80)
            lb.setStyleSheet(f"color: {C['muted']}; font-size: 11px; font-weight: bold; background: transparent;")
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter); rl.addWidget(lb)
            vl = QLabel(str(value)); vl.setStyleSheet(f"color: {C['text']}; font-size: 11px; background: transparent;")
            vl.setWordWrap(True); vl.setTextInteractionFlags(Qt.TextSelectableByMouse); rl.addWidget(vl, 1)
            layout.addWidget(rw)
        thumb = entry.get("thumb","")
        if thumb and os.path.exists(thumb):
            from PySide6.QtGui import QPixmap
            pix = QPixmap(thumb)
            if not pix.isNull():
                pv = QLabel(); pv.setPixmap(pix.scaledToWidth(480, Qt.SmoothTransformation))
                pv.setAlignment(Qt.AlignCenter); layout.addWidget(pv)
        close = QPushButton("关闭"); close.clicked.connect(dlg.accept); layout.addWidget(close, alignment=Qt.AlignRight)
        dlg.exec()

    def _rename_file(self, vid: str):
        entry = next((e for e in self._entries if e["id"] == vid), None)
        if not entry or not os.path.exists(entry["path"]): return
        old_path = entry["path"]; old_dir = os.path.dirname(old_path)
        old_name = os.path.basename(old_path); name_noext, ext = os.path.splitext(old_name)
        from PySide6.QtWidgets import QInputDialog
        new_name, ok = QInputDialog.getText(self, "重命名", f"当前: {old_name}\n新文件名（不含扩展名）:", text=name_noext)
        if not ok or not new_name.strip(): return
        new_name = new_name.strip(); new_path = os.path.join(old_dir, new_name + ext)
        if new_path == old_path: return
        if os.path.exists(new_path): QMessageBox.warning(self, "错误", "目标文件已存在!"); return
        try:
            os.rename(old_path, new_path)
            conn = _connect(); conn.execute("UPDATE videos SET path=? WHERE id=?", (new_path, vid)); conn.commit(); conn.close()
            self._st.setText(f"已重命名: {new_name + ext}"); self._st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;"); self._load()
        except OSError as ex: QMessageBox.critical(self, "失败", str(ex))

    def _repair_all(self):
        """后台批量修复所有记录"""
        from components.database.video import repair_all_records
        self._st.setText("批量修复中...")
        self._st.setStyleSheet(f"color: {C['warn']}; font-size: 12px;")
        pd = ProgressDialog(self, "批量修复中..."); pd.show()
        def task(report): return repair_all_records(on_progress=report)
        w = LongWorker(task); w.signals.progress.connect(lambda d, t, m: pd.update_progress(d, t, str(m)))
        w.signals.finished.connect(lambda r: pd.finish(f"共{r['total']}条\n修复{r['fixed']}条\n跳过{r['skipped']}条\n失败{r['errors']}条"))
        w.start()

    def _check_all(self):
        """后台全量检查所有记录"""
        from components.database.video import check_all_records
        self._st.setText("全量检查中...")
        self._st.setStyleSheet(f"color: {C['warn']}; font-size: 12px;")
        pd = ProgressDialog(self, "全量检查中..."); pd.show()

        def task(report):
            return check_all_records(on_progress=report)
        self._check_worker = LongWorker(task)
        self._check_worker.signals.progress.connect(lambda d, t, m: pd.update_progress(d, t, str(m)))
        self._check_worker.signals.finished.connect(lambda r: self._on_check_done(pd, r))
        self._check_worker.start()

    def _on_check_done(self, pd, result: dict):
        lines = [
            f"总记录: {result['total']}",
            f"正常: {result['ok']}",
            f"文件丢失: {len(result['missing_file'])}",
            f"可找回: {len(result['try_find'])}",
            f"文件损坏: {len(result['corrupted'])}",
            f"缺hash: {len(result['missing_hash'])}",
            f"缺时长: {len(result['missing_duration'])}",
            f"缺封面: {len(result['missing_thumb'])}",
            f"缺大小: {len(result['missing_size'])}",
        ]
        pd.finish("\n".join(lines))
        # 自动筛选：只显示有问题的记录
        broken_ids = set()
        for cat in ['missing_file', 'corrupted']:
            for item in result[cat]:
                broken_ids.add(item["id"])
        self._check_filter_ids = broken_ids
        self._st.setText(f"已筛选 {len(broken_ids)} 条问题记录")
        self._st.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")
        self._show()

    def _repair_one(self, vid: str):
        from components.database.video import repair_record
        self._st.setText("修复中..."); self._st.setStyleSheet(f"color: {C['warn']}; font-size: 12px;")
        class _RW(QThread):
            done = Signal(object)
            def run(self): self.done.emit(repair_record(vid))
        w = _RW(self); w.done.connect(self._on_repair_done); w.finished.connect(w.deleteLater); w.start()
        self._repair_worker = w

    def _on_repair_done(self, result: dict):
        if not result["file_exists"]: self._st.setText(result["errors"][0]); self._st.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")
        elif not result["file_valid"]: self._st.setText(result["errors"][0]); self._st.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")
        elif result["fixed"]: self._st.setText(f"已修复: {', '.join(result['fixed'])}"); self._st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;"); self._load()
        elif result["errors"]: self._st.setText(f"失败: {result['errors'][0]}"); self._st.setStyleSheet(f"color: {C['warn']}; font-size: 12px;"); self._load()
        else: self._st.setText("无需修复"); self._st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")

    def _on_lib_change(self, index: int): pass
