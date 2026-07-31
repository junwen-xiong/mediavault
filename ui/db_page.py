"""数据库管理页面 — 支持视频库和图集库双模式"""

import os, json, shutil, logging
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                                QPushButton, QCheckBox, QLineEdit, QScrollArea,
                                QFrame, QDialog, QFileDialog, QMessageBox)
from PySide6.QtCore import Qt, Signal, QTimer, QThread
from ui.styles import C, RGBA
from ui.widgets.page_nav import PageNav, paginate
from ui.widgets.confirm_dialog import show_confirm
from ui.widgets.progress_dialog import ProgressDialog
from ui.widgets.selection_bar import CheckManager, SelectionBar, CheckCell
from ui.worker import LongWorker

_log = logging.getLogger("db_mgr")

PAGE_SIZE = 100


class RepairOptionsDialog(QDialog):
    """修复选项弹窗 — 勾选需要修复的项目。"""

    def __init__(self, parent, media_type: str, saved: dict = None):
        super().__init__(parent)
        self._media_type = media_type
        self._saved = saved or {}
        self._options = {}
        self._build()

    def options(self) -> dict:
        return dict(self._options)

    def _val(self, key: str, default: bool = True) -> bool:
        return self._saved.get(key, default)

    def _cb(self, text, key: str, default: bool = True):
        cb = QCheckBox(text)
        cb.setChecked(self._val(key, default))
        return cb

    def _hint(self, text):
        h = QLabel(text)
        h.setStyleSheet(f"color: {C['muted']}; font-size: 11px; padding: 0 0 0 26px;")
        return h

    def _sep(self, text):
        s = QLabel(f"─ {text} ─")
        s.setStyleSheet(f"color: {C['muted']}; font-size: 11px; padding: 6px 0 0 0;")
        s.setAlignment(Qt.AlignCenter)
        return s

    def _build(self):
        self.setWindowTitle("修复选项")
        self.setMinimumWidth(380)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QCheckBox {{ color: {C['text']}; font-size: 13px; spacing: 8px; }}
            QCheckBox::indicator {{ width: 18px; height: 18px; }}
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(24, 20, 24, 16)

        if self._media_type == "video":
            self._cb_path = self._cb("文件路径（移动后同步新路径）", "path")
            layout.addWidget(self._cb_path)
            self._cb_hash = self._cb("MD5 / 文件大小 / 时长", "hash")
            layout.addWidget(self._cb_hash)

            self._cb_codec = self._cb("编码信息（vcodec / acodec / 分辨率 / 码率）", "codec")
            layout.addWidget(self._cb_codec)
            self._cb_tags = self._cb("技术标签（h264 / 1080p / 横竖屏 / 无音频…）", "tags")
            layout.addWidget(self._cb_tags)
            layout.addWidget(self._hint("基于 probe 结果自动追加编码/分辨率/特征标签"))

            self._cb_thumb = self._cb("截图封面", "thumb")
            layout.addWidget(self._cb_thumb)

            layout.addWidget(self._sep("耗时"))
            self._cb_hls = self._cb("HLS切片 + GPU转码", "hls", default=False)
            layout.addWidget(self._cb_hls)
            layout.addWidget(self._hint("不兼容编码先GPU转码再切片，处理一个视频数秒~数分钟"))
        else:
            self._cb_album = self._cb("图集名称 / 张数 / 大小", "album_info")
            layout.addWidget(self._cb_album)
            self._cb_sync = self._cb("图片明细同步（新增 / 标记缺失）", "image_sync")
            layout.addWidget(self._cb_sync)
            self._cb_cover = self._cb("封面图", "cover")
            layout.addWidget(self._cb_cover)

            layout.addWidget(self._sep("耗时"))
            self._cb_thumb = self._cb("缩略图（WebP）", "thumb")
            layout.addWidget(self._cb_thumb)
            layout.addWidget(self._hint("逐张解码+编码 WebP，大图集耗时较长"))

        layout.addSpacing(8)

        # 按钮
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        start_btn = QPushButton("确定")
        start_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 8px 20px; font-size: 13px; }}"
            f"QPushButton:hover {{ background-color: #7ab8fd; }}"
        )
        start_btn.clicked.connect(self._on_start)
        btn_layout.addWidget(start_btn)
        layout.addLayout(btn_layout)

    def _on_start(self):
        if self._media_type == "video":
            self._options = {
                "path": self._cb_path.isChecked(),
                "hash": self._cb_hash.isChecked(),
                "codec": self._cb_codec.isChecked(),
                "tags": self._cb_tags.isChecked(),
                "thumb": self._cb_thumb.isChecked(),
                "hls": self._cb_hls.isChecked(),
            }
        else:
            self._options = {
                "album_info": self._cb_album.isChecked(),
                "image_sync": self._cb_sync.isChecked(),
                "cover": self._cb_cover.isChecked(),
                "thumb": self._cb_thumb.isChecked(),
            }
        self.accept()


class DbPage(QWidget):
    """数据库管理页面 — 查看/删除/手动录入/修复，支持视频和图集"""

    def __init__(self, parent=None):
        super().__init__(parent)
        from components import library
        self._root = library.current()["path"]
        self._entries: list[dict] = []
        self._page = 0
        self._mgr = CheckManager()
        self._media_type = "video"  # "video" | "image"

        self._build()
        # 搜索防抖：输入停止 200ms 后才触发查询
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(self._on_search)
        QTimer.singleShot(50, self._start_async_load)

    # ══════════════════════════════════════════════════════════════
    # UI 构建
    # ══════════════════════════════════════════════════════════════

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignTop)

        # ── 标题行 + 媒体类型切换 ──
        header = QHBoxLayout()
        title = QLabel("数据库管理")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['scene_video']};")
        header.addWidget(title)
        header.addStretch()

        from ui.widgets.controls import StyledComboBox
        self._type_switcher = StyledComboBox()
        self._type_switcher.addItems(["视频数据库", "图集数据库"])
        self._type_switcher.setFixedWidth(140)
        self._type_switcher.currentIndexChanged.connect(self._on_type_switch)
        header.addWidget(self._type_switcher)
        layout.addLayout(header)

        # ── 工具栏 ──
        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)

        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索...")
        self._search.setFixedWidth(250)
        self._search.textChanged.connect(self._on_search_text_changed)
        toolbar.addWidget(self._search)

        self._sel_bar = SelectionBar(self._mgr)
        self._sel_bar.selection_changed.connect(self._show)
        toolbar.addWidget(self._sel_bar)

        batch_fix_btn = QPushButton("批量修复")
        batch_fix_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        batch_fix_btn.clicked.connect(self._repair_all)
        toolbar.addWidget(batch_fix_btn)

        check_btn = QPushButton("检查无效")
        check_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['warn']}; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        check_btn.clicked.connect(self._check_all)
        toolbar.addWidget(check_btn)

        manual_btn = QPushButton("手动录入")
        manual_btn.clicked.connect(self._manual_add)
        toolbar.addWidget(manual_btn)

        repair_btn = QPushButton("修复库")
        repair_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['warn']}; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        repair_btn.clicked.connect(self._repair)
        toolbar.addWidget(repair_btn)

        opts_btn = QPushButton("修复选项")
        opts_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        opts_btn.clicked.connect(self._repair_options)
        toolbar.addWidget(opts_btn)

        delete_btn = QPushButton("删除勾选")
        delete_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; border: none; border-radius: 6px; padding: 6px 14px; }}")
        delete_btn.clicked.connect(self._del_checked)
        toolbar.addWidget(delete_btn)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        # ── 列表滚动区 ──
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

        # ── 底部分页 ──
        bottom = QHBoxLayout()
        self._page_nav = PageNav()
        self._page_nav.page_changed.connect(self._go)
        bottom.addWidget(self._page_nav)
        self._st = QLabel("")
        self._st.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
        bottom.addWidget(self._st)
        bottom.addStretch()
        layout.addLayout(bottom)

    # ══════════════════════════════════════════════════════════════
    # 媒体类型切换
    # ══════════════════════════════════════════════════════════════

    def _on_type_switch(self, index: int):
        self._media_type = "video" if index == 0 else "image"
        self._entries = []
        self._mgr.clear()
        self._page = 0
        self._update_placeholder()
        self._start_async_load()

    def _update_placeholder(self):
        if self._media_type == "video":
            self._search.setPlaceholderText("搜索文件名...")
        else:
            self._search.setPlaceholderText("搜索图集名...")

    # ══════════════════════════════════════════════════════════════
    # 数据加载
    # ══════════════════════════════════════════════════════════════

    def _start_async_load(self):
        self._load_stats()
        self._show()

    def _load_stats(self):
        """后台查总数+失效数（轻量查询）。"""
        # 停止旧的加载线程，防止信号竞争
        old = getattr(self, '_loader', None)
        if old is not None and old.isRunning():
            old.loaded.disconnect()
            old.quit()
            old.wait(1000)

        media_type = self._media_type

        class _L(QThread):
            loaded = Signal(int, int)
            def run(self):
                from components.database.session import get_session
                from sqlmodel import select, func
                if media_type == "video":
                    from components.models import Video
                    with get_session("video") as session:
                        total = session.exec(select(func.count()).select_from(Video)).one()
                        paths = session.exec(select(Video.path)).all()
                        broken = sum(1 for p in paths if not os.path.exists(p))
                else:
                    from components.models import Album
                    with get_session("image") as session:
                        total = session.exec(select(func.count()).select_from(Album)).one()
                        paths = session.exec(select(Album.path)).all()
                        broken = sum(1 for p in paths if not os.path.isdir(p))
                self.loaded.emit(total, broken)

        self._loader = _L(self)
        self._loader.loaded.connect(lambda t, b: self._st.setText(f"共 {t} 条, 失效 {b} 条"))
        self._loader.finished.connect(self._loader.deleteLater)
        self._loader.start()

    def _load(self):
        self._show()

    # ══════════════════════════════════════════════════════════════
    # 渲染
    # ══════════════════════════════════════════════════════════════

    def _show(self):
        self._scroll.setVisible(False)
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        from PySide6.QtWidgets import QApplication
        QApplication.instance().processEvents()

        # 检查筛选模式
        check_ids = getattr(self, '_check_filter_ids', None)

        if check_ids is not None and not check_ids:
            # 没有问题记录
            header = QLabel("未发现问题记录")
            header.setStyleSheet(f"color: {C['text_dim']}; font-size: 12px;")
            self._list_layout.insertWidget(self._list_layout.count() - 1, header)
            self._page_nav.update_state(0, 1)
            self._scroll.setVisible(True)
            return

        page = self._page + 1
        kw = self._search.text().strip()

        if self._media_type == "video":
            from components.database.video import find
            if check_ids:
                entries, total = find(page=page, limit=PAGE_SIZE, sort="newest")
                entries = [e for e in entries if e["id"] in check_ids]
            else:
                entries, total = find(page=page, limit=PAGE_SIZE, search=kw, sort="newest")
        else:
            from components.database.image import find_albums
            if check_ids:
                entries, total = find_albums(page=page, limit=PAGE_SIZE, sort="newest")
                entries = [e for e in entries if e["id"] in check_ids]
            else:
                entries, total = find_albums(page=page, limit=PAGE_SIZE, search=kw, sort="newest")

        self._sel_bar.set_filtered_ids([e["id"] for e in entries])
        tp = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

        label_text = f"共 {total} 条 | 第{self._page+1}/{tp}页"
        header = QLabel(label_text)
        header.setStyleSheet(f"color: {C['text_dim']}; font-size: 12px;")
        self._list_layout.insertWidget(self._list_layout.count() - 1, header)

        # 批量检查文件是否存在
        missing = set()
        for e in entries:
            p = e.get("path", "")
            if p and not os.path.exists(p):
                missing.add(p)

        for e in entries:
            p = e.get("path", "")
            if self._media_type == "video":
                self._list_layout.insertWidget(self._list_layout.count() - 1, self._build_video_row(e, p in missing))
            else:
                self._list_layout.insertWidget(self._list_layout.count() - 1, self._build_image_row(e, p in missing))

        self._page_nav.update_state(self._page, tp)
        self._scroll.setVisible(True)

    def _on_search_text_changed(self):
        """输入变化时重启防抖定时器，避免每次按键都查库。"""
        self._search_timer.start()

    def _on_search(self):
        """防抖定时器触发 / 手动触发查询。"""
        self._mgr.clear()
        self._page = 0
        self._show()

    def _build_video_row(self, e: dict, missing: bool = False) -> QFrame:
        fn = os.path.basename(e["path"])
        exists = not missing
        dur = f"{e.get('duration_min', 0):.1f}min" if e.get("duration_min") else "?"
        sz = f"{e.get('file_size', 0) / 1024 / 1024:.1f}MB" if e.get("file_size") else "?"
        has_thumb = bool(e.get("thumb") and not missing and os.path.exists(e["thumb"]))
        color = C['text'] if exists else C['danger']

        row = QFrame()
        row.setMinimumHeight(62)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(6, 4, 6, 4)
        row_layout.setSpacing(8)

        # 缩略图
        thumb = QLabel()
        thumb.setFixedSize(100, 60)
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setStyleSheet(f"QLabel {{ background-color: {C['card']}; border: 1px solid {C['border']}; border-radius: 4px; font-size: 22px; }}")
        if has_thumb:
            from PySide6.QtGui import QPixmap
            pix = QPixmap(e["thumb"])
            if not pix.isNull():
                thumb.setPixmap(pix.scaled(100, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                thumb.setText("🎬")
        else:
            thumb.setText("🎬")
        row_layout.addWidget(thumb)

        # 勾选
        cb = CheckCell(self._mgr, e["id"])
        cb.setStyleSheet(f"QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {C['border']}; border-radius: 3px; background: {C['card']}; }} QCheckBox::indicator:checked {{ background: {C['accent']}; border-color: {C['accent']}; }}")
        row_layout.addWidget(cb)

        # 信息
        info = QWidget()
        info.setStyleSheet("background: transparent;")
        il = QVBoxLayout(info)
        il.setContentsMargins(0, 0, 0, 0); il.setSpacing(1)
        fnl = QLabel(fn)
        fnl.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 500; background: transparent;")
        il.addWidget(fnl)
        hash_str = e.get("md5", "")[:8] + "..." if e.get("md5") else "无hash"
        ml = QLabel(f"{hash_str}  |  {dur}  {sz}")
        ml.setStyleSheet(f"color: {C['muted']}; font-size: 11px; background: transparent;")
        il.addWidget(ml)
        row_layout.addWidget(info, 1)

        # 状态图标
        sl = QLabel("✅" if exists else "❌")
        sl.setStyleSheet(f"color: {color}; font-size: 12px;")
        sl.setToolTip("文件正常" if exists else "文件丢失")
        row_layout.addWidget(sl)

        # 操作按钮
        for text, slot, tip, clr in [
            ("详情", lambda _, eid=e: self._show_detail(eid), "查看字段", C['server']),
            ("改名", lambda _, eid=e["id"]: self._rename_file(eid), "重命名文件", C['text']),
            ("容器", lambda _, eid=e["id"]: self._fix_container(eid), "修复损坏的容器元数据", C['accent']),
            ("修复", lambda _, eid=e["id"]: self._repair_one(eid), "检查并修复缺失字段", C['warn']),
        ]:
            if text == "修复" and not exists:
                continue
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

    def _build_image_row(self, e: dict, missing: bool = False) -> QFrame:
        name = e.get("name") or os.path.basename(e["path"])
        exists = not missing
        cnt = e.get("image_count") or 0
        sz = f"{e.get('file_size', 0) / 1024 / 1024:.1f}MB" if e.get("file_size") else "?"
        color = C['text'] if exists else C['danger']

        # 封面路径：优先 cover_image_id → SSD WebP，fallback 旧 cover
        cover_path = ""
        cover_id = e.get("cover_image_id")
        if cover_id:
            try:
                from components.database.session import get_session
                from components.models import ImageFile
                with get_session("image") as session:
                    img = session.get(ImageFile, cover_id)
                    if img and img.thumb_path and os.path.exists(img.thumb_path):
                        cover_path = img.thumb_path
            except Exception:
                pass
        if not cover_path:
            cover_path = e.get("cover", "")
        has_cover = bool(cover_path and os.path.exists(cover_path))

        row = QFrame()
        row.setMinimumHeight(62)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(6, 4, 6, 4)
        row_layout.setSpacing(8)

        # 封面缩略图
        thumb_label = QLabel()
        thumb_label.setFixedSize(100, 60)
        thumb_label.setAlignment(Qt.AlignCenter)
        thumb_label.setStyleSheet(f"QLabel {{ background-color: {C['card']}; border: 1px solid {C['border']}; border-radius: 4px; font-size: 22px; }}")
        if has_cover:
            from PySide6.QtGui import QPixmap
            pix = QPixmap(cover_path)
            if not pix.isNull():
                thumb_label.setPixmap(pix.scaled(100, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                thumb_label.setText("🖼")
        else:
            thumb_label.setText("🖼")
        row_layout.addWidget(thumb_label)

        # 勾选
        cb = CheckCell(self._mgr, e["id"])
        cb.setStyleSheet(f"QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {C['border']}; border-radius: 3px; background: {C['card']}; }} QCheckBox::indicator:checked {{ background: {C['accent']}; border-color: {C['accent']}; }}")
        row_layout.addWidget(cb)

        # 信息
        info = QWidget()
        info.setStyleSheet("background: transparent;")
        il = QVBoxLayout(info)
        il.setContentsMargins(0, 0, 0, 0); il.setSpacing(1)
        fnl = QLabel(name)
        fnl.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 500; background: transparent;")
        il.addWidget(fnl)
        fp_str = e.get("fingerprint", "")[:8] + "..." if e.get("fingerprint") else "无指纹"
        ml = QLabel(f"{fp_str}  |  {cnt}张  {sz}")
        ml.setStyleSheet(f"color: {C['muted']}; font-size: 11px; background: transparent;")
        il.addWidget(ml)
        row_layout.addWidget(info, 1)

        # 状态图标
        sl = QLabel("✅" if exists else "❌")
        sl.setStyleSheet(f"color: {color}; font-size: 12px;")
        sl.setToolTip("文件夹正常" if exists else "文件夹丢失")
        row_layout.addWidget(sl)

        # 操作按钮
        for text, slot, tip, clr in [
            ("详情", lambda _, eid=e: self._show_detail(eid), "查看字段", C['server']),
            ("改名", lambda _, eid=e["id"]: self._rename_file(eid), "重命名文件夹", C['text']),
            ("修复", lambda _, eid=e["id"]: self._repair_one(eid), "检查并修复缺失字段", C['warn']),
        ]:
            if text == "修复" and not exists:
                continue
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

    def _go(self, p: int):
        self._page = p
        self._show()

    # ══════════════════════════════════════════════════════════════
    # 删除勾选
    # ══════════════════════════════════════════════════════════════

    def _del_checked(self):
        checked_ids = self._mgr.checked_ids()
        if not checked_ids:
            self._st.setText("请勾选要删除的记录!")
            return
        to_del = []
        if self._media_type == "video":
            from components.database.video import get_one
            for vid in checked_ids:
                e = get_one(vid)
                if e: to_del.append(e)
        else:
            from components.database.image import get_album
            for aid in checked_ids:
                e = get_album(aid)
                if e: to_del.append(e)
        if not to_del:
            self._st.setText("请勾选要删除的记录!")
            return
        show_confirm(self, "删除记录", f"将删除 {len(to_del)} 条数据库记录\n文件不会被删除\n\n确认？",
                     on_confirm=lambda: self._do_del(to_del))

    def _do_del(self, to_del: list):
        from components.database.session import get_session
        from components.models import Video, Album
        if self._media_type == "video":
            from components.database.video import delete_one
            for e in to_del:
                delete_one(e["id"])
        else:
            from components.database.image import delete_one as img_delete_one
            for e in to_del:
                img_delete_one(e["id"])
        self._st.setText(f"已删除 {len(to_del)} 条记录")
        self._load()

    # ══════════════════════════════════════════════════════════════
    # 修复库（按 hash/fingerprint 匹配，清理失效 + 去重 + 补录）
    # ══════════════════════════════════════════════════════════════

    def _repair(self):
        """启动修复 — 使用已保存的选项。"""
        from components.config import load_prefs
        prefs = load_prefs()
        if self._media_type == "video":
            opts = prefs.get("repair_video_opts", None)
            if opts is None:
                opts = {"path": True, "hash": True, "codec": True, "tags": True,
                        "thumb": True, "hls": False}
        else:
            opts = prefs.get("repair_image_opts", None)
            if opts is None:
                opts = {"album_info": True, "image_sync": True, "cover": True, "thumb": True}
        self._start_repair(opts)

    def _repair_options(self):
        """修复选项 — 弹窗勾选，保存到库 prefs.json。"""
        from components.config import load_prefs
        prefs = load_prefs()
        key = "repair_video_opts" if self._media_type == "video" else "repair_image_opts"
        saved = prefs.get(key, None)

        opt_dlg = RepairOptionsDialog(self, self._media_type, saved)
        if opt_dlg.exec() != QDialog.Accepted:
            return

        from components.config import save_pref
        opts = opt_dlg.options()
        save_pref(key, opts)
        self._st.setText("选项已保存")
        self._st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")

    def _repair_confirm_msg(self, opts: dict) -> str:
        """根据勾选的选项生成确认提示。"""
        if self._media_type == "video":
            items = []
            if opts.get("path"):   items.append("同步文件路径")
            if opts.get("hash"):   items.append("补MD5/大小/时长")
            if opts.get("codec"):  items.append("补编码信息")
            if opts.get("tags"):   items.append("补技术标签")
            if opts.get("thumb"):  items.append("补截图封面")
            if opts.get("hls"):    items.append("HLS切片+GPU转码")
        else:
            items = []
            if opts.get("album_info"): items.append("图集名称/张数/大小")
            if opts.get("image_sync"): items.append("图片明细同步")
            if opts.get("cover"):      items.append("封面图")
            if opts.get("thumb"):      items.append("缩略图(WebP)")
        if not items:
            items.append("（无选中项）")
        msg = "将扫描库目录，清理失效+去重后，补修以下项目：\n\n" + "\n".join(f"  • {x}" for x in items)
        msg += "\n\n确认开始？"
        return msg

    def _start_repair(self, opts: dict):
        """启动修复工作线程。"""
        # 防止重复启动（用户双击修复按钮等场景）
        if hasattr(self, '_repair_worker') and self._repair_worker is not None:
            if self._repair_worker.isRunning():
                self._st.setText("修复已在运行中，请等待完成")
                return
        if self._media_type == "video":
            video_dir = os.path.join(self._root, "video")
            if not os.path.isdir(video_dir):
                self._st.setText("视频目录不存在!")
                return

            resume_v = True
            from components.app.video_repair import _vcp_path, _load_vcp
            if os.path.exists(_vcp_path()):
                ckp = _load_vcp()
                box = QMessageBox(self)
                box.setWindowTitle("发现上次修复进度")
                box.setText(f"上次修复中断于 {ckp['index']}/{ckp['total']} 个文件。\n是否继续上次进度？")
                resume_btn = box.addButton("继续上次", QMessageBox.YesRole)
                restart_btn = box.addButton("全部重扫", QMessageBox.NoRole)
                cancel_btn = box.addButton("取消", QMessageBox.RejectRole)
                box.exec()
                if box.clickedButton() == cancel_btn:
                    return
                resume_v = (box.clickedButton() == resume_btn)
            else:
                reply = QMessageBox.question(self, "确认修复",
                    self._repair_confirm_msg(opts),
                    QMessageBox.Yes | QMessageBox.No)
                if reply != QMessageBox.Yes:
                    return
                resume_v = False

            pd = ProgressDialog(self, "修复中..."); pd.show()
            from components.app import video_repair
            _resume = resume_v
            _opts = opts
            def task(report):
                def progress(pct, msg):
                    report(pct, 100, str(msg))
                return video_repair(on_progress=progress, resume=_resume, options=_opts)
            self._repair_worker = LongWorker(task)
            self._repair_worker.signals.progress.connect(lambda d, t, m: pd.update_progress(d, t, str(m)))
            self._repair_worker.signals.error.connect(lambda e: pd.finish(f"修复出错: {e}"))
            self._repair_worker.signals.finished.connect(lambda r: self._repair_done(pd, r))
            self._repair_worker.start()
        else:
            image_dir = os.path.join(self._root, "image")
            if not os.path.isdir(image_dir):
                self._st.setText("图集目录不存在!")
                return

            resume_i = True
            from components.app.image_repair import _checkpoint_path, _load_checkpoint
            if os.path.exists(_checkpoint_path()):
                ckp = _load_checkpoint()
                box = QMessageBox(self)
                box.setWindowTitle("发现上次修复进度")
                box.setText(f"上次修复中断于 {ckp['index']}/{ckp['total']} 个图集。\n是否继续上次进度？")
                resume_btn = box.addButton("继续上次", QMessageBox.YesRole)
                restart_btn = box.addButton("全部重扫", QMessageBox.NoRole)
                cancel_btn = box.addButton("取消", QMessageBox.RejectRole)
                box.exec()
                if box.clickedButton() == cancel_btn:
                    return
                resume_i = (box.clickedButton() == resume_btn)
            else:
                reply = QMessageBox.question(self, "确认修复",
                    self._repair_confirm_msg(opts),
                    QMessageBox.Yes | QMessageBox.No)
                if reply != QMessageBox.Yes:
                    return
                resume_i = False

            pd = ProgressDialog(self, "修复中..."); pd.show()
            from components.app import image_repair
            _resume = resume_i
            _opts = opts
            def task(report):
                def progress(pct, msg):
                    report(pct, 100, str(msg))
                return image_repair(on_progress=progress, resume=_resume, options=_opts)
            self._repair_worker = LongWorker(task)
            self._repair_worker.signals.progress.connect(lambda d, t, m: pd.update_progress(d, t, str(m)))
            self._repair_worker.signals.error.connect(lambda e: pd.finish(f"修复出错: {e}"))
            self._repair_worker.signals.finished.connect(lambda r: self._repair_done(pd, r))
            self._repair_worker.start()

    def _repair_done(self, pd, result):
        if isinstance(result, dict):
            parts = [f"扫描 {result.get('total',0)} 文件"]
            if result.get("updated"):
                parts.append(f"更新 {result['updated']} 条")
            if result.get("inserted"):
                parts.append(f"新增 {result['inserted']} 条")
            if result.get("deleted"):
                parts.append(f"删除失效 {result['deleted']} 条")
            if result.get("dup_deleted"):
                parts.append(f"去重 {result['dup_deleted']} 条")
            pd.finish("\n".join(parts))
        else:
            pd.finish(f"修复出错: {result}")
        self._repair_worker = None
        self._load()

    # ══════════════════════════════════════════════════════════════
    # 手动录入
    # ══════════════════════════════════════════════════════════════

    def _manual_add(self):
        if self._media_type == "video":
            self._manual_add_video()
        else:
            self._manual_add_image()

    def _manual_add_video(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择要录入的视频文件（可多选）",
                                                  filter="视频文件 (*.mp4 *.mov *.mkv *.avi *.flv *.wmv *.ts *.rmvb *.webm);;所有文件 (*)")
        if not files:
            return
        files = [os.path.normpath(f) for f in files]
        self._show_manual_tag_picker(files)

    def _manual_add_image(self):
        folder = QFileDialog.getExistingDirectory(self, "选择要录入的图集文件夹")
        if not folder:
            return
        folder = os.path.normpath(folder)
        name = os.path.basename(folder)

        # 弹标签选择器
        from ui.widgets.tag_picker import TagPicker
        dlg = QDialog(self)
        dlg.setWindowTitle(f"录入标签 - {name}")
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        dl = QVBoxLayout(dlg)
        picker = TagPicker(levels=3)
        dl.addWidget(picker)
        bl = QHBoxLayout()
        skip = QPushButton("跳过")
        skip.clicked.connect(lambda: self._start_manual_image_import(folder, name, [], dlg))
        bl.addWidget(skip)
        imp = QPushButton("录入")
        imp.setProperty("accent", True)
        imp.clicked.connect(lambda: self._start_manual_image_import(folder, name, picker.values(), dlg))
        bl.addWidget(imp)
        dl.addLayout(bl)
        dlg.exec()

    def _show_manual_tag_picker(self, files: list):
        from ui.widgets.tag_picker import TagPicker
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
        from components.app import ingest_files
        file_infos = [{"path": fp, "tags": list(tags)} for fp in files]
        def task(report):
            def on_file(done, total_t, info): report(done, total_t, f"[{done}/{total_t}] {info['status']}: {info.get('filename', info.get('name', '?'))}")
            return ingest_files(file_infos, on_file=on_file)
        self._import_worker = LongWorker(task)
        self._import_worker.signals.progress.connect(lambda d, t, m: (pd.update_progress(d, t, str(m)), self._st.setText(f"录入中... {d}/{t}")))
        self._import_worker.signals.finished.connect(lambda r: self._import_done(pd, r))
        self._import_worker.start()

    def _start_manual_image_import(self, folder, name, tags, dlg):
        dlg.accept()
        self._st.setText("录入中...")
        pd = ProgressDialog(self, "录入中..."); pd.show()
        from components.app import ingest_albums
        album = [{"path": folder, "name": name, "tags": list(tags)}]
        def task(report):
            def on_album(done, total_t, info): report(done, total_t, f"[{done}/{total_t}] {info['status']}: {info['name']}")
            return ingest_albums(album, on_album=on_album)
        self._import_worker = LongWorker(task)
        self._import_worker.signals.progress.connect(lambda d, t, m: (pd.update_progress(d, t, str(m)), self._st.setText(f"录入中... {d}/{t}")))
        self._import_worker.signals.finished.connect(lambda r: self._import_done(pd, r))
        self._import_worker.start()

    def _import_done(self, pd, result):
        if isinstance(result, dict):
            msg = f"录入: {result.get('ok',0)}成功 {result.get('dup',0)}重复 {result.get('error',0)}失败"
            pd.finish(msg); self._st.setText(msg)
        else:
            pd.finish(f"录入失败: {result}"); self._st.setText(f"录入失败: {result}")
        self._load()

    # ══════════════════════════════════════════════════════════════
    # 详情弹窗
    # ══════════════════════════════════════════════════════════════

    def _show_detail(self, entry: dict):
        if self._media_type == "video":
            self._show_video_detail(entry)
        else:
            self._show_image_detail(entry)

    def _show_video_detail(self, entry: dict):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"详情 — {os.path.basename(entry['path'])}")
        dlg.setMinimumWidth(520)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        layout = QVBoxLayout(dlg); layout.setContentsMargins(16, 16, 16, 16); layout.setSpacing(4)

        fields = [
            ("ID", entry.get("id","")),
            ("路径", entry.get("path","")),
            ("Hash", entry.get("md5","")[:16]+"..." if entry.get("md5") else "❌缺失"),
            ("QuickHash", entry.get("quick_hash","")[:12]+"..." if entry.get("quick_hash") else "❌缺失"),
            ("文件大小", f"{entry.get('file_size',0)/1024/1024:.1f}MB" if entry.get("file_size") else "❌缺失"),
            ("时长", f"{entry.get('duration_min',0):.1f}分钟" if entry.get("duration_min") else "❌缺失"),
            ("视频编码", entry.get("vcodec") or "❌缺失"),
            ("音频编码", entry.get("acodec") or "❌缺失"),
            ("分辨率", f"{entry.get('width',0)}x{entry.get('height',0)}" if entry.get("width") else "❌缺失"),
            ("码率", f"{entry.get('bitrate',0)/1000:.0f}kbps" if entry.get("bitrate") else "❌缺失"),
            ("音频轨", "有" if entry.get("has_audio", 1) else "❌无音频"),
            ("字幕", "有" if entry.get("has_subtitle") else "无"),
            ("旋转", f"{entry.get('rotate',0)}°" if entry.get("rotate") else "无"),
            ("流数量", f"视频{entry.get('video_stream_count',1)} 音频{entry.get('audio_stream_count',1)} 字幕{entry.get('subtitle_stream_count',0)}"),
            ("封面", entry.get("thumb","") or "❌缺失"),
            ("入库时间", entry.get("added_at","")),
            ("备注", entry.get("notes","") or "无"),
            ("收藏", "是" if entry.get("favorite") else "否"),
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

        # ── HLS ──
        hls_path = entry.get("hls_path", "") or ""
        if hls_path:
            sep = QWidget(); sep.setFixedHeight(4); layout.addWidget(sep)
            sl = QLabel("── HLS 切片 ──"); sl.setStyleSheet(f"color: {C['muted']}; font-size: 10px; background: transparent;")
            layout.addWidget(sl)

            hls_d = os.path.dirname(hls_path)
            seg_count = 0
            if os.path.isdir(hls_d):
                seg_count = len([f for f in os.listdir(hls_d) if f.endswith(".ts")])
            hls_status = f"{seg_count}段" if seg_count > 0 else "目录存在但无片段"
            for label, value in [
                ("分片数", hls_status),
                ("目录", hls_d),
            ]:
                rw = QWidget(); rw.setStyleSheet("background: transparent;")
                rl = QHBoxLayout(rw); rl.setContentsMargins(0,0,0,0); rl.setSpacing(8)
                lb = QLabel(label); lb.setFixedWidth(80)
                lb.setStyleSheet(f"color: {C['muted']}; font-size: 11px; font-weight: bold; background: transparent;")
                lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter); rl.addWidget(lb)
                vl = QLabel(str(value)); vl.setStyleSheet(f"color: {C['accent']}; font-size: 11px; background: transparent;")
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

    def _show_image_detail(self, entry: dict):
        name = entry.get("name") or os.path.basename(entry["path"])
        dlg = QDialog(self)
        dlg.setWindowTitle(f"详情 — {name}")
        dlg.setMinimumWidth(520)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        layout = QVBoxLayout(dlg); layout.setContentsMargins(16, 16, 16, 16); layout.setSpacing(4)

        cover_id = entry.get("cover_image_id")
        cover_ok = bool(
            cover_id or
            (entry.get("cover") and os.path.exists(entry["cover"]))
        )
        fields = [
            ("ID", entry.get("id","")),
            ("名称", name),
            ("路径", entry.get("path","")),
            ("指纹", entry.get("fingerprint","")[:16]+"..." if entry.get("fingerprint") else "❌缺失"),
            ("图片数量", str(entry.get("image_count") or 0)),
            ("文件大小", f"{entry.get('file_size',0)/1024/1024:.1f}MB" if entry.get("file_size") else "❌缺失"),
            ("封面ID", f"→ {cover_id}" if cover_id else "❌缺失"),
            ("入库时间", entry.get("added_at","")),
            ("备注", entry.get("notes","") or "无"),
            ("收藏", "是" if entry.get("favorite") else "否"),
            ("文件夹存在", "是" if os.path.isdir(entry["path"]) else "否"),
            ("封面存在", "是" if cover_ok else "否"),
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

        # 封面预览：优先 cover_image_id → SSD WebP，fallback 旧 cover 路径
        cover_path = ""
        cover_id = entry.get("cover_image_id")
        if cover_id:
            from components.models import ImageFile as _IF
            from components.database.session import get_session
            with get_session("image") as session:
                img = session.get(_IF, cover_id)
                if img and img.thumb_path and os.path.exists(img.thumb_path):
                    cover_path = img.thumb_path
        if not cover_path:
            cover_path = entry.get("cover", "")
        if not (cover_path and os.path.exists(cover_path)):
            cover_path = ""
        if cover_path:
            from PySide6.QtGui import QPixmap
            pix = QPixmap(cover_path)
            if not pix.isNull():
                pv = QLabel(); pv.setPixmap(pix.scaledToWidth(480, Qt.SmoothTransformation))
                pv.setAlignment(Qt.AlignCenter); layout.addWidget(pv)

        close = QPushButton("关闭"); close.clicked.connect(dlg.accept); layout.addWidget(close, alignment=Qt.AlignRight)
        dlg.exec()

    # ══════════════════════════════════════════════════════════════
    # 重命名
    # ══════════════════════════════════════════════════════════════

    def _rename_file(self, rid: str):
        if self._media_type == "video":
            from components.database.video import get_one
            entry = get_one(rid)
        else:
            from components.database.image import get_album
            entry = get_album(rid)
        if not entry or not os.path.exists(entry["path"]):
            return

        if self._media_type == "video":
            old_path = entry["path"]
            old_dir = os.path.dirname(old_path)
            old_name = os.path.basename(old_path)
            name_noext, ext = os.path.splitext(old_name)
        else:
            old_path = entry["path"]
            old_dir = os.path.dirname(old_path)
            old_name = os.path.basename(old_path)
            name_noext, ext = old_name, ""  # 文件夹无扩展名

        from PySide6.QtWidgets import QInputDialog
        prompt = f"当前: {old_name}\n新名称:"
        new_name, ok = QInputDialog.getText(self, "重命名", prompt, text=name_noext)
        if not ok or not new_name.strip():
            return
        new_name = new_name.strip()
        new_path = os.path.join(old_dir, new_name + ext) if ext else os.path.join(old_dir, new_name)

        if new_path == old_path:
            return
        if os.path.exists(new_path):
            QMessageBox.warning(self, "错误", "目标已存在!")
            return

        try:
            os.rename(old_path, new_path)
            if self._media_type == "video":
                from components.database.video import update_one
                update_one(rid, path=new_path)
            else:
                from components.database.image import update_one
                update_one(rid, path=new_path, name=new_name)

            self._st.setText(f"已重命名: {new_name + ext}")
            self._st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
            self._load()
        except OSError as ex:
            QMessageBox.critical(self, "失败", str(ex))

    # ══════════════════════════════════════════════════════════════
    # 批量修复（逐条）
    # ══════════════════════════════════════════════════════════════

    def _repair_all(self):
        vids = self._mgr.checked_ids()
        if not vids:
            self._st.setText("请先勾选要修复的视频")
            self._st.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")
            return
        self._st.setText(f"批量修复 {len(vids)} 个...")
        self._st.setStyleSheet(f"color: {C['warn']}; font-size: 12px;")
        pd = ProgressDialog(self, f"批量修复 {len(vids)} 个..."); pd.show()

        if self._media_type == "video":
            from components.database.video import repair_record
        else:
            from components.database.image import repair_record
        repair_func = repair_record

        def task(report):
            total = len(vids)
            fixed = skipped = errors = 0
            for i, vid in enumerate(vids):
                r = repair_func(vid)
                if r["ok"]:
                    fixed += len(r.get("fixed", []))
                    skipped += (1 if not r.get("fixed") else 0)
                else:
                    errors += 1
                report(i + 1, total, f"已处理 {i+1}/{total}")
            return {"total": total, "fixed": fixed, "skipped": skipped, "errors": errors}

        self._repair_worker = LongWorker(task)
        self._repair_worker.signals.progress.connect(lambda d, t, m: pd.update_progress(d, t, str(m)))
        self._repair_worker.signals.finished.connect(lambda r: pd.finish(
            f"共{r['total']}条 | 修复{r['fixed']}处 | 跳过{r['skipped']}条 | 失败{r['errors']}条\n"
            f"GPU转码后台进行中 (最多同时2个)"))
        self._repair_worker.start()

    # ══════════════════════════════════════════════════════════════
    # 全量检查
    # ══════════════════════════════════════════════════════════════

    def _check_all(self):
        self._st.setText("全量检查中...")
        self._st.setStyleSheet(f"color: {C['warn']}; font-size: 12px;")
        pd = ProgressDialog(self, "全量检查中..."); pd.show()

        if self._media_type == "video":
            from components.database.video import check_all_records
            def task(report): return check_all_records(on_progress=report)
            self._check_worker = LongWorker(task)
            self._check_worker.signals.progress.connect(lambda d, t, m: pd.update_progress(d, t, str(m)))
            self._check_worker.signals.finished.connect(lambda r: self._on_check_done_video(pd, r))
            self._check_worker.start()
        else:
            from components.database.image import check_all_records
            def task(report): return check_all_records(on_progress=report)
            self._check_worker = LongWorker(task)
            self._check_worker.signals.progress.connect(lambda d, t, m: pd.update_progress(d, t, str(m)))
            self._check_worker.signals.finished.connect(lambda r: self._on_check_done_image(pd, r))
            self._check_worker.start()

    def _on_check_done_video(self, pd, result: dict):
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
            f"缺编码: {len(result['missing_codec'])}",
            f"缺分辨率: {len(result['missing_resolution'])}",
            f"缺码率: {len(result['missing_bitrate'])}",
        ]
        pd.finish("\n".join(lines))
        broken_ids = set()
        for cat in ['missing_file', 'corrupted']:
            for item in result[cat]:
                broken_ids.add(item["id"])
        self._check_filter_ids = broken_ids
        self._st.setText(f"已筛选 {len(broken_ids)} 条问题记录")
        self._st.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")
        self._show()

    def _on_check_done_image(self, pd, result: dict):
        lines = [
            f"总记录: {result['total']}",
            f"正常: {result['ok']}",
            f"文件夹丢失: {len(result['missing_file'])}",
            f"可找回: {len(result['try_find'])}",
            f"无图片: {len(result['corrupted'])}",
            f"缺封面: {len(result['missing_cover'])}",
            f"缺大小: {len(result['missing_size'])}",
            f"缺张数: {len(result['missing_count'])}",
        ]
        pd.finish("\n".join(lines))
        broken_ids = set()
        for cat in ['missing_file', 'corrupted']:
            for item in result[cat]:
                broken_ids.add(item["id"])
        self._check_filter_ids = broken_ids
        self._st.setText(f"已筛选 {len(broken_ids)} 条问题记录")
        self._st.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")
        self._show()

    # ══════════════════════════════════════════════════════════════
    # 单条修复
    # ══════════════════════════════════════════════════════════════

    def _repair_one(self, rid: str):
        from PySide6.QtCore import QThread, Signal as QtSignal

        self._st.setText("修复中...")
        self._st.setStyleSheet(f"color: {C['warn']}; font-size: 12px;")

        media_type = self._media_type

        class _Fixer(QThread):
            progress = QtSignal(str)
            done = QtSignal(str)
            def run(self):
                def on_step(s): self.progress.emit(s)
                if media_type == "video":
                    from components.database.video import repair_record
                else:
                    from components.database.image import repair_record
                r = repair_record(rid, on_step=on_step)
                if r["ok"]:
                    self.done.emit(f"已修复: {', '.join(r['fixed'])}" if r["fixed"] else "无需修复")
                else:
                    self.done.emit(f"失败: {r['errors'][0]}" if r["errors"] else "失败")

        w = _Fixer(self)
        w.progress.connect(lambda m: self._st.setText(m))
        def _on_repair_done(msg):
            from PySide6.QtGui import QPixmapCache
            QPixmapCache.clear()
            self._st.setText(msg)
            self._st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
            self._load()
        w.done.connect(_on_repair_done)
        w.finished.connect(w.deleteLater)
        w.start()

    def _fix_container(self, vid: str):
        """修复容器元数据 — remux 不重新编码。"""
        from PySide6.QtCore import QThread, Signal as QtSignal
        from components.database.video import get_one
        r = get_one(vid)
        if not r or not os.path.exists(r["path"]):
            return
        fp = r["path"]
        self._st.setText("容器修复中...")
        self._st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")

        class _Fixer(QThread):
            done = QtSignal(str, str)  # (message, color)
            def run(self):
                from components.transcode import fix_container, probe
                # 先查原始状态
                before = probe(fp)
                before_dur = before.get("duration", 0) if before else 0
                result = fix_container(fp)
                if result:
                    self.done.emit(f"已修复: {os.path.basename(result)}", C['server'])
                elif before_dur > 0:
                    # fix_container 返回 None → 容器本身没问题或修复失败
                    self.done.emit(f"容器正常，无需修复 (时长 {before_dur:.1f}s)", C['muted'])
                else:
                    self.done.emit("修复失败，查看日志", C['danger'])

        w = _Fixer(self)
        w.done.connect(lambda m, c: (self._st.setText(m),
                                      self._st.setStyleSheet(f"color: {c}; font-size: 12px;"),
                                      self._load()))
        w.finished.connect(w.deleteLater)
        w.start()

    def _on_lib_change(self, index: int):
        pass
