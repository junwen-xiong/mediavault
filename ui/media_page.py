"""
媒体管理页 — 合并 manage_page + album_manage_page + series 功能。

通过顶部 ComboBox 切换视频/图集数据库，内嵌系列管理。
修复库和删除功能已移入 db_page，本页只管日常操作。
"""

import logging
import os

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtCore import Signal as QtSignal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from components import library
from components.tagger import merge_tags, tag_list
from ui.styles import C
from ui.widgets.controls import StyledComboBox
from ui.widgets.page_nav import PageNav
from ui.widgets.selection_bar import CheckCell, CheckManager, SelectionBar
from ui.widgets.series_dialog import SeriesDialog, _AppendConfirmDialog
from ui.widgets.tag_picker import TagPicker
from ui.widgets.utils import extract_episode
from ui.widgets.utils import safe_startfile as _safe_startfile
from ui.worker import thread_alive as _thread_alive

_log = logging.getLogger("media_page")

PAGE_SIZE = 100


class MediaPage(QWidget):
    """媒体管理页 — 视频/图集通用，内嵌系列管理。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._root = library.current()["path"]
        self._entries: list[dict] = []
        self._page = 0
        self._check_mgr = CheckManager()
        self._tag_tree: dict = {}
        self._media_type = "video"
        self._series_list: list[dict] = []  # [{id, name, total}]

        self._init_ui()
        self._init_config()

        # 搜索防抖：输入停止 200ms 后才触发查询
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(self._do_search)

        QTimer.singleShot(50, self._start_async_load)

    # ── UI ──

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignTop)

        # ── 标题行 + 类型切换 ──
        header = QHBoxLayout()
        title = QLabel("媒体管理")
        title.setStyleSheet(f"font-size:18px; font-weight:bold; color:{C['scene_video']};")
        header.addWidget(title)
        header.addStretch()

        self._type_switcher = StyledComboBox()
        self._type_switcher.addItems(["视频管理", "图集管理"])
        self._type_switcher.setFixedWidth(130)
        self._type_switcher.currentIndexChanged.connect(self._on_type_switch)
        header.addWidget(self._type_switcher)
        layout.addLayout(header)

        # ── 搜索/筛选行 ──
        filter_row = QHBoxLayout()
        filter_row.setSpacing(4)

        self.search_mode = StyledComboBox()
        self.search_mode.addItems(["文件名", "标签"])
        self.search_mode.setFixedWidth(100)
        self.search_mode.currentTextChanged.connect(self._on_mode_change)
        filter_row.addWidget(self.search_mode)

        self.search_field = QLineEdit()
        self.search_field.setPlaceholderText("搜索文件名...")
        self.search_field.setFixedWidth(250)
        self.search_field.setStyleSheet(f"""
            QLineEdit {{ background:{C['card']}; color:{C['text']};
            border:1px solid {C['border']}; border-radius:8px; padding:6px 12px; font-size:13px; }}
            QLineEdit:focus {{ border-color:{C['scene_video']}; }}""")
        self.search_field.textChanged.connect(self._on_search_text_changed)
        filter_row.addWidget(self.search_field)

        self.ft_lv1 = StyledComboBox(); self.ft_lv1.addItem("全部")
        self.ft_lv1.setFixedWidth(140); self.ft_lv1.currentTextChanged.connect(self._on_search_filter)
        self.ft_lv1.setVisible(False); filter_row.addWidget(self.ft_lv1)

        self.ft_lv2 = StyledComboBox(); self.ft_lv2.addItem("全部")
        self.ft_lv2.setFixedWidth(140); self.ft_lv2.currentTextChanged.connect(self._on_search_filter)
        self.ft_lv2.setVisible(False); filter_row.addWidget(self.ft_lv2)

        self.ft_lv3 = StyledComboBox(); self.ft_lv3.addItem("全部")
        self.ft_lv3.setFixedWidth(160); self.ft_lv3.currentTextChanged.connect(self._on_search_filter)
        self.ft_lv3.setVisible(False); filter_row.addWidget(self.ft_lv3)

        self._series_filter = StyledComboBox()
        self._series_filter.addItem("全部系列")
        self._series_filter.setFixedWidth(140)
        self._series_filter.currentTextChanged.connect(self._on_search_filter)
        filter_row.addWidget(self._series_filter)

        clear_btn = QPushButton("清除")
        clear_btn.clicked.connect(self._clear_filter)
        filter_row.addWidget(clear_btn)
        filter_row.addStretch()
        layout.addLayout(filter_row)

        # ── 操作按钮行 ──
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self._sel_bar = SelectionBar(self._check_mgr)
        self._sel_bar.selection_changed.connect(self._render)
        action_row.addWidget(self._sel_bar)

        batch_btn = QPushButton("批量改标签")
        batch_btn.clicked.connect(self._batch_edit_tags)
        action_row.addWidget(batch_btn)

        merge_btn = QPushButton("合并标签")
        merge_btn.clicked.connect(self._merge_tags)
        action_row.addWidget(merge_btn)

        series_add_btn = QPushButton("加入系列")
        series_add_btn.clicked.connect(self._add_to_series)
        action_row.addWidget(series_add_btn)

        mgmt_btn = QPushButton("管理系列")
        mgmt_btn.clicked.connect(self._manage_series)
        action_row.addWidget(mgmt_btn)

        action_row.addStretch()
        layout.addLayout(action_row)

        # ── 列表 ──
        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setSpacing(2)
        self._list_layout.setContentsMargins(8, 8, 8, 8)
        self._list_layout.setAlignment(Qt.AlignTop)

        self._scroll = QScrollArea()
        self._scroll.setWidget(self._list_container)
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(f"""
            QScrollArea {{ background:{C['card']}; border:1px solid {C['border']}; border-radius:8px; }}""")
        layout.addWidget(self._scroll, 1)

        # ── 底部分页 ──
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self._page_nav = PageNav()
        self._page_nav.page_changed.connect(self._go)
        bottom.addWidget(self._page_nav)
        self.st = QLabel("")
        self.st.setStyleSheet(f"font-size:12px; color:{C['muted']};")
        bottom.addWidget(self.st)
        bottom.addStretch()
        layout.addLayout(bottom)

    # ── config / data ──

    def _init_config(self):
        self._tag_tree = {}
        if not library.current_id():
            return
        try:
            self._refresh_series_filter()
        except Exception:
            self._series_list = []
        self.ft_lv1.blockSignals(True); self.ft_lv1.clear(); self.ft_lv1.addItem("全部")
        for k in self._tag_tree:
            self.ft_lv1.addItem(k)
        self.ft_lv1.setCurrentText("全部"); self.ft_lv1.blockSignals(False)
        # ft_lv2 标签列表由 _start_async_load 后台加载
        self.ft_lv2.blockSignals(True); self.ft_lv2.clear(); self.ft_lv2.addItem("全部")
        self.ft_lv2.setCurrentText("全部"); self.ft_lv2.blockSignals(False)
        self.ft_lv3.blockSignals(True); self.ft_lv3.clear(); self.ft_lv3.addItem("全部")
        self.ft_lv3.setCurrentText("全部"); self.ft_lv3.blockSignals(False)

    def _refresh_series_filter_ui(self):
        """仅更新系列下拉 UI，不查 DB。_series_list 已在后台线程加载。"""
        self._series_filter.blockSignals(True)
        cur = self._series_filter.currentText()
        self._series_filter.clear()
        self._series_filter.addItem("全部系列")
        for s in self._series_list:
            self._series_filter.addItem(s["name"])
        idx = self._series_filter.findText(cur)
        self._series_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self._series_filter.blockSignals(False)

    def _refresh_series_filter(self):
        """强制刷新系列下拉（含 DB 查询）。"""
        if self._media_type == "video":
            from components.database.video import list_series
            self._series_list = list_series()
        else:
            from components.database.image import list_series
            self._series_list = list_series()
        self._refresh_series_filter_ui()

    def _on_type_switch(self, idx: int):
        self._media_type = "video" if idx == 0 else "image"
        if self._media_type == "video":
            self.search_mode.clear(); self.search_mode.addItems(["文件名", "标签"])
            self.search_field.setPlaceholderText("搜索文件名...")
        else:
            self.search_mode.clear(); self.search_mode.addItems(["名称", "标签"])
            self.search_field.setPlaceholderText("搜索图集名称...")
        self._entries = []; self._check_mgr.clear(); self._page = 0
        self._clear_list()
        self.st.setText("加载中..."); self.st.setStyleSheet(f"color:{C['muted']}; font-size:12px;")
        self._start_async_load()

    def _start_async_load(self):
        """首次加载/切换类型时后台加载系列列表 + 标签列表，然后渲染第1页。"""
        if not library.current_id():
            return

        # 用代号作废旧线程的迟到回调；不再 wait() 阻塞 GUI。
        # 旧线程 parent=self（页面），结束后自行 deleteLater，不能再去 isRunning()
        # ——那时候 C++ 对象已经销毁，会抛 RuntimeError: Internal C++ object already deleted。
        self._load_gen = getattr(self, "_load_gen", 0) + 1
        gen = self._load_gen

        media_type = self._media_type

        class _L(QThread):
            loaded = QtSignal(list, list)  # series, tag_names
            def run(self):
                if media_type == "video":
                    from components.database.video import list_series as ls
                    series = ls()
                else:
                    from components.database.image import list_series as ls
                    series = ls()
                try:
                    tag_names = [t["name"] for t in tag_list() if t.get("count", 0) > 0]
                except Exception:
                    tag_names = []
                self.loaded.emit(series, tag_names)

        self._loader = _L(self)
        self._loader_threads = getattr(self, "_loader_threads", [])
        self._loader_threads.append(self._loader)
        self._loader_threads = [t for t in self._loader_threads if _thread_alive(t)]
        self._loader.loaded.connect(
            lambda series, tags, g=gen: self._on_series_loaded(series, tags, g))
        self._loader.finished.connect(self._loader.deleteLater)
        self._loader.start()

    def _on_series_loaded(self, series, tag_names, gen=None):
        # 旧代号的迟到结果直接丢弃，避免切类型时把上一类型的系列/标签刷进来
        if gen is not None and gen != getattr(self, "_load_gen", 0):
            return
        self._series_list = series
        self._refresh_series_filter_ui()
        # 填充标签下拉（后台加载，不阻塞 UI）
        self.ft_lv2.blockSignals(True)
        self.ft_lv2.clear(); self.ft_lv2.addItem("全部")
        for t in sorted(tag_names):
            self.ft_lv2.addItem(t)
        self.ft_lv2.setCurrentText("全部")
        self.ft_lv2.blockSignals(False)
        self._render()

    def shutdown(self):
        """页面销毁前等后台加载线程收尾，否则 QThread 运行中被析构会 qFatal 直接 abort 进程。"""
        for t in getattr(self, "_loader_threads", []) or []:
            if t is not None:
                try:
                    if t.isRunning():
                        t.wait(3000)
                except RuntimeError:
                    pass
        self._loader_threads = []
        self._loader = None

    def _reload(self):
        self._render()

    # ── query + render ──

    def _do_query(self) -> tuple[list[dict], int]:
        """根据当前筛选条件查询 DB（搜索/标签推给 SQL 分页）。"""
        page = self._page + 1
        kw = self.search_field.text().strip()
        mode = self.search_mode.currentText()

        tags = None
        if mode == "标签":
            # 标签候选在 ft_lv2（_init_config 里 ft_lv1 一直是空的"全部"）
            v1 = self.ft_lv2.currentText()
            if v1 and v1 != "全部":
                tags = [v1]

        if self._media_type == "video":
            from components.database.video import find
            entries, total = find(page=page, limit=PAGE_SIZE,
                                  search=kw if mode == "文件名" else "",
                                  tags=tags, sort="newest")
        else:
            from components.database.image import find_albums
            entries, total = find_albums(page=page, limit=PAGE_SIZE,
                                         search=kw if mode == "名称" else "",
                                         tags=tags, sort="newest")

        # series filter — 批量查询（一次 DB 往返替代 N 次）
        sf = self._series_filter.currentText()
        if sf and sf != "全部系列" and entries:
            from components.database.series import get_items_series_batch
            ids = [e["id"] for e in entries]
            batch = get_items_series_batch(ids, self._media_type)
            entries = [e for e in entries if sf in batch.get(e["id"], [])]

        return entries, total

    def _render(self):
        # 保存滚动位置，列表重建后恢复（避免选标签后滑轨置顶）
        vbar = self._scroll.verticalScrollBar()
        saved_scroll = vbar.value()

        # 先处理 combo box 下拉关闭等排队的绘制事件
        from PySide6.QtWidgets import QApplication
        QApplication.instance().processEvents()

        self.setUpdatesEnabled(False)
        self._clear_list()
        if not library.current_id():
            el = QLabel("请先创建或选择一个库")
            el.setStyleSheet(f"color:{C['muted']}; font-size:12px;")
            self._list_layout.addWidget(el)
            self.setUpdatesEnabled(True)
            return

        entries, total = self._do_query()
        # 结果数变了可能切到第0页，这时不恢复旧滚动位置
        if self._page == 0:
            saved_scroll = 0

        if not entries and self._page > 0:
            self._page = 0
            entries, total = self._do_query()

        tp = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        checked_cnt = self._check_mgr.checked_count()

        self._sel_bar.set_filtered_ids([e["id"] for e in entries])
        parts = [f"共 {total} 条"]
        parts.append(f"已选 {checked_cnt}")
        parts.append(f"第{self._page + 1}/{tp}页")
        tl = QLabel(" | ".join(parts))
        tl.setStyleSheet(f"color:{C['text_dim']}; font-size:12px;")
        self._list_layout.addWidget(tl)

        sep = QLabel(""); sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color:{C['border']};")
        self._list_layout.addWidget(sep)

        if not entries:
            el = QLabel("库为空，请先入库")
            el.setStyleSheet(f"color:{C['muted']}; font-size:12px;")
            self._list_layout.addWidget(el)
            self._page_nav.update_state(0, 1)
            self.st.setText("共 0 条 | 筛选 0 条")
            vbar.setValue(0)
            self.setUpdatesEnabled(True)
            return

        # 批量检查文件是否存在（避免每行一个文件系统调用）
        missing = set()
        for e in entries:
            p = e.get("path", "")
            if p and not os.path.exists(p):
                missing.add(p)

        for e in entries:
            row = self._create_row(e, e["path"] in missing) if self._media_type == "video" else self._create_image_row(e, e["path"] in missing)
            self._list_layout.addWidget(row)

        self._list_layout.addStretch()
        self._page_nav.update_state(self._page, tp)
        self.st.setText(f"共 {total} 条 | 第{self._page + 1}/{tp}页")
        self.setUpdatesEnabled(True)
        vbar.setValue(saved_scroll)

    def _on_search_text_changed(self):
        """输入变化时重启防抖定时器，避免每次按键都查库。"""
        self._search_timer.start()

    def _do_search(self):
        """防抖定时器触发时执行实际查询。"""
        self._page = 0; self._render()

    def _on_search(self):
        """保留兼容：直接触发（清除按钮等场景）。"""
        self._page = 0; self._render()

    def _on_search_filter(self):
        self._page = 0; self._render()

    def _on_mode_change(self, text):
        is_tag = text == "标签"
        self.search_field.setVisible(not is_tag)
        self.ft_lv1.setVisible(is_tag)
        self.ft_lv2.setVisible(is_tag)
        self.ft_lv3.setVisible(is_tag)

    def _clear_filter(self):
        self.search_field.blockSignals(True); self.search_field.setText(""); self.search_field.blockSignals(False)
        self.ft_lv1.blockSignals(True); self.ft_lv1.setCurrentText("全部"); self.ft_lv1.blockSignals(False)
        self.ft_lv2.blockSignals(True); self.ft_lv2.setCurrentText("全部"); self.ft_lv2.blockSignals(False)
        self.ft_lv3.blockSignals(True); self.ft_lv3.setCurrentText("全部"); self.ft_lv3.blockSignals(False)
        self._series_filter.blockSignals(True); self._series_filter.setCurrentText("全部系列"); self._series_filter.blockSignals(False)
        self._page = 0; self._render()

    def _clear_list(self):
        while self._list_layout.count() > 0:
            w = self._list_layout.takeAt(0).widget()
            if w:
                w.blockSignals(True); w.deleteLater()

    def _create_row(self, entry: dict, missing: bool = False) -> QWidget:
        """视频行。"""
        row = QWidget(); row.setMinimumHeight(32)
        row.setStyleSheet("background-color:transparent;")
        lo = QHBoxLayout(row); lo.setContentsMargins(6, 4, 6, 4); lo.setSpacing(10)

        lo.addWidget(CheckCell(self._check_mgr, entry["id"]))

        exists = not missing
        fn = os.path.basename(entry["path"])
        fnl = QLabel(fn); fnl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        fnl.setStyleSheet(f"color:{C['danger'] if not exists else C['text']}; font-size:12px; background:transparent; border:none;")
        lo.addWidget(fnl)

        tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []
        ts = QLabel("/".join(tags) if tags else "未分类"); ts.setFixedWidth(140)
        ts.setStyleSheet(f"color:{C['manage']}; font-size:11px; background:transparent; border:none;")
        lo.addWidget(ts)

        dur = f"{entry['duration_min']:.1f}min" if entry.get("duration_min") else "?"
        sz = f"{entry['file_size'] / 1048576:.1f}MB" if entry.get("file_size") else "?"
        il = QLabel(f"{dur}  {sz}"); il.setFixedWidth(100)
        il.setStyleSheet(f"color:{C['muted']}; font-size:10px; background:transparent; border:none;")
        lo.addWidget(il)

        play = QPushButton("播放"); play.setFixedWidth(56); play.setCursor(Qt.PointingHandCursor)
        play.setStyleSheet(f"QPushButton {{ background:transparent; border:none; color:{C['accent']}; font-size:12px; }} QPushButton:hover {{ color:{C['white']}; }}")
        play.clicked.connect(lambda checked=False, p=entry["path"]: _safe_startfile(p))
        lo.addWidget(play)

        edit = QPushButton("改"); edit.setFixedWidth(32); edit.setCursor(Qt.PointingHandCursor)
        edit.setStyleSheet(f"QPushButton {{ background:transparent; border:1px solid {C['border']}; color:{C['text']}; font-size:10px; border-radius:3px; }} QPushButton:hover {{ background:{C['card']}; border-color:{C['manage']}; color:{C['manage']}; }}")
        edit.clicked.connect(lambda checked=False, e=entry: self._edit_tags(e))
        lo.addWidget(edit)

        return row

    def _create_image_row(self, entry: dict, missing: bool = False) -> QWidget:
        """图集行。"""
        row = QWidget(); row.setMinimumHeight(32)
        row.setStyleSheet("background-color:transparent;")
        lo = QHBoxLayout(row); lo.setContentsMargins(6, 4, 6, 4); lo.setSpacing(10)

        lo.addWidget(CheckCell(self._check_mgr, entry["id"]))

        exists = not missing
        name = entry.get("name") or os.path.basename(entry["path"])
        fnl = QLabel(name); fnl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        fnl.setStyleSheet(f"color:{C['danger'] if not exists else C['text']}; font-size:12px; background:transparent; border:none;")
        lo.addWidget(fnl)

        tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []
        ts = QLabel("/".join(tags) if tags else "未分类"); ts.setFixedWidth(140)
        ts.setStyleSheet(f"color:{C['manage']}; font-size:11px; background:transparent; border:none;")
        lo.addWidget(ts)

        cnt = f"{entry.get('image_count',0)}张"
        sz = f"{entry.get('file_size',0) / 1048576:.1f}MB" if entry.get("file_size") else "?"
        il = QLabel(f"{cnt}  {sz}"); il.setFixedWidth(100)
        il.setStyleSheet(f"color:{C['muted']}; font-size:10px; background:transparent; border:none;")
        lo.addWidget(il)

        preview = QPushButton("浏览"); preview.setFixedWidth(56); preview.setCursor(Qt.PointingHandCursor)
        preview.setStyleSheet(f"QPushButton {{ background:transparent; border:none; color:{C['accent']}; font-size:12px; }} QPushButton:hover {{ color:{C['white']}; }}")
        preview.clicked.connect(lambda checked=False, p=entry["path"]: _safe_startfile(p))
        lo.addWidget(preview)

        edit = QPushButton("改"); edit.setFixedWidth(32); edit.setCursor(Qt.PointingHandCursor)
        edit.setStyleSheet(f"QPushButton {{ background:transparent; border:1px solid {C['border']}; color:{C['text']}; font-size:10px; border-radius:3px; }} QPushButton:hover {{ background:{C['card']}; border-color:{C['manage']}; color:{C['manage']}; }}")
        edit.clicked.connect(lambda checked=False, e=entry: self._edit_tags(e))
        lo.addWidget(edit)

        return row

    # ── pagination ──

    def _go(self, page: int):
        self._page = page; self._render()

    # ── tag editing ──

    def _checked_entries(self):
        checked_ids = self._check_mgr.checked_ids()
        if not checked_ids:
            return []
        if self._media_type == "video":
            from components.database.video import get_one
            result = []
            for vid in checked_ids:
                e = get_one(vid)
                if e: result.append(e)
            return result
        else:
            from components.database.image import get_album
            result = []
            for aid in checked_ids:
                e = get_album(aid)
                if e: result.append(e)
            return result

    def _edit_tags(self, entry: dict):
        tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []
        dlg = QDialog(self)
        name = os.path.basename(entry["path"]) if self._media_type == "video" else (entry.get("name") or "")
        dlg.setWindowTitle(f"改标签 - {name}")
        dlg.setMinimumWidth(480)
        dlg.setStyleSheet(f"QDialog {{ background-color:{C['bg']}; }} QLabel {{ color:{C['text']}; font-size:13px; }}")
        lo = QVBoxLayout(dlg); lo.setSpacing(16); lo.setContentsMargins(20, 20, 20, 16)
        picker = TagPicker(selected=tags[:3] if tags else None, tree=self._tag_tree, parent=dlg)
        lo.addWidget(picker)
        bl = QHBoxLayout(); bl.addStretch()
        cancel = QPushButton("取消"); cancel.clicked.connect(dlg.reject); bl.addWidget(cancel)
        save = QPushButton("保存")
        save.setStyleSheet(f"QPushButton {{ background:{C['accent']}; color:#fff; border:none; border-radius:6px; padding:6px 18px; }} QPushButton:hover {{ background:#00d4a8; }}")
        save.clicked.connect(lambda: self._apply_tag(entry, picker, dlg)); bl.addWidget(save)
        lo.addLayout(bl); dlg.exec()

    def _apply_tag(self, entry: dict, picker, dlg):
        new_tags = [v for v in picker.values() if v]
        if self._media_type == "video":
            from components.tagger import set_tags_for_video
            set_tags_for_video(entry.get("md5", ""), new_tags)
        else:
            from components.database.image import update_album_tags
            update_album_tags(entry["id"], new_tags)
        dlg.accept(); self._reload()
        self.st.setText("标签已更新"); self.st.setStyleSheet(f"color:{C['accent']}; font-size:12px;")

    def _batch_edit_tags(self):
        checked = self._checked_entries()
        if not checked:
            self.st.setText("请先勾选项目!"); self.st.setStyleSheet(f"color:{C['danger']}; font-size:12px;"); return

        dlg = QDialog(self)
        dlg.setWindowTitle(f"批量改标签 ({len(checked)}个)")
        dlg.setMinimumWidth(350)
        dlg.setStyleSheet(f"QDialog {{ background:{C['bg']}; }} QLabel {{ color:{C['text']}; font-size:13px; }}")
        lo = QVBoxLayout(dlg); lo.setSpacing(16); lo.setContentsMargins(20, 20, 20, 16)
        self._batch_picker = TagPicker([]); lo.addWidget(self._batch_picker)
        bl = QHBoxLayout(); bl.addStretch()
        cancel = QPushButton("取消"); cancel.clicked.connect(dlg.reject); bl.addWidget(cancel)
        apply_btn = QPushButton("应用")
        apply_btn.setStyleSheet(f"QPushButton {{ background:{C['accent']}; color:#fff; border:none; border-radius:6px; padding:6px 18px; }} QPushButton:hover {{ background:#00d4a8; }}")
        apply_btn.clicked.connect(lambda: self._apply_batch(checked, dlg)); bl.addWidget(apply_btn)
        lo.addLayout(bl); dlg.exec()

    def _apply_batch(self, checked, dlg):
        new_tags = self._batch_picker.values()
        updated = 0
        if self._media_type == "video":
            from components.tagger import set_tags_for_video
            for e in checked:
                if e.get("md5") and new_tags:
                    set_tags_for_video(e["md5"], new_tags); updated += 1
        else:
            from components.database.image import update_album_tags
            for e in checked:
                if new_tags:
                    update_album_tags(e["id"], new_tags); updated += 1
        dlg.accept()
        self.st.setText(f"已更新 {updated} 项"); self.st.setStyleSheet(f"color:{C['accent']}; font-size:12px;")
        self._reload()

    def _merge_tags(self):
        from components.tagger import tag_usage_stats
        stats = tag_usage_stats()
        all_names = sorted(stats.keys()) if stats else sorted(self._tag_tree.keys())

        dlg = QDialog(self)
        dlg.setWindowTitle("合并标签"); dlg.setFixedSize(400, 250)
        dlg.setStyleSheet(f"QDialog {{ background:{C['bg']}; }} QLabel {{ color:{C['text']}; font-size:13px; }}")
        lo = QVBoxLayout(dlg); lo.setSpacing(12); lo.setContentsMargins(20, 20, 20, 16)
        lo.addWidget(QLabel("将旧标签合并到新标签"))
        lo.addWidget(QLabel("旧标签（将被替换）："))
        old_cb = StyledComboBox(); old_cb.addItems(all_names); lo.addWidget(old_cb)
        lo.addWidget(QLabel("新标签（替换为）："))
        new_cb = StyledComboBox(); new_cb.addItems(all_names); lo.addWidget(new_cb)
        hint = QLabel(); hint.setStyleSheet(f"color:{C['muted']}; font-size:11px;"); lo.addWidget(hint)

        def update_hint():
            o, n = old_cb.currentText(), new_cb.currentText()
            oc = stats.get(o, {}).get("total", 0)
            nc = stats.get(n, {}).get("total", 0)
            hint.setText(f"「{o}」({oc}个文件) → 「{n}」({nc}个文件)")
        old_cb.currentTextChanged.connect(update_hint); new_cb.currentTextChanged.connect(update_hint)
        if all_names: update_hint()

        bl = QHBoxLayout(); bl.addStretch()
        blc = QPushButton("取消"); blc.clicked.connect(dlg.reject); bl.addWidget(blc)
        apply_btn = QPushButton("执行合并")
        apply_btn.setStyleSheet(f"QPushButton {{ background:{C['accent']}; color:#000; border:none; border-radius:6px; padding:6px 18px; font-weight:600; }}")
        apply_btn.clicked.connect(lambda: self._do_merge(old_cb.currentText(), new_cb.currentText(), dlg)); bl.addWidget(apply_btn)
        lo.addLayout(bl); dlg.exec()

    def _do_merge(self, old, new, dlg):
        if not old or not new or old == new:
            return
        try:
            merge_tags(old, new)
        except Exception as e:
            _log.exception("合并标签失败: %s -> %s", old, new)
            self.st.setText(f"合并失败: {e}")
            self.st.setStyleSheet(f"color:{C['danger']}; font-size:12px;")
            return
        dlg.accept()
        self.st.setText(f"已合并: 「{old}」→「{new}」"); self.st.setStyleSheet(f"color:{C['accent']}; font-size:12px;")
        self._reload()

    # ── series ──

    def _add_to_series(self):
        checked = self._checked_entries()
        if not checked:
            self.st.setText("请先勾选项目!"); self.st.setStyleSheet(f"color:{C['danger']}; font-size:12px;"); return

        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getItem(
            self, "加入系列", "选择系列：",
            [s["name"] for s in self._series_list], editable=True)
        if not ok or not name.strip():
            return
        name = name.strip()

        # 创建或查找系列
        if self._media_type == "video":
            from components.database.video import add_to_series, create_series, get_series_items, list_series
            sid = None
            for s in list_series():
                if s["name"] == name: sid = s["id"]; break
            if sid is None: sid = create_series(name)
            current_items = get_series_items(sid)
        else:
            from components.database.image import add_to_series as img_add
            from components.database.image import create_series as img_create
            from components.database.image import get_series_items as img_get
            from components.database.image import list_series as img_list
            sid = None
            for s in img_list():
                if s["name"] == name: sid = s["id"]; break
            if sid is None: sid = img_create(name)
            current_items = img_get(sid)

        # 新系列（无现有项）直接加入，不弹确认窗
        if not current_items:
            # 按文件名序号排好，直接加
            checked.sort(key=lambda e: extract_episode(
                os.path.basename(e["path"]) if e.get("path") else (e.get("name") or e["id"]))[0])
            ok_cnt = 0
            for i, e in enumerate(checked):
                ok = (add_to_series(sid, e["id"], i + 1) if self._media_type == "video"
                      else img_add(sid, e["id"], i + 1))
                if ok:
                    ok_cnt += 1
        else:
            # 已有项 → 位置确认弹窗
            dlg = _AppendConfirmDialog(self._media_type, checked, current_items, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            ok_cnt = 0
            for item_id, sort_order in dlg.positions():
                if self._media_type == "video":
                    ok = add_to_series(sid, item_id, sort_order)
                else:
                    ok = img_add(sid, item_id, sort_order)
                if ok:
                    ok_cnt += 1

        self._refresh_series_filter()
        self.st.setText(f"已加入 {ok_cnt} 项到「{name}」"); self.st.setStyleSheet(f"color:{C['accent']}; font-size:12px;")

    def _manage_series(self):
        dlg = SeriesDialog(self._media_type, self)
        dlg.exec()
        self._refresh_series_filter()
        self._reload()
