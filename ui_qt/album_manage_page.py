"""图集管理页面 — 浏览、搜索、筛选、修改图集标签，与视频管理页功能一致"""

import os, json, shutil, logging

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea,
    QPushButton, QLineEdit, QLabel, QCheckBox, QDialog, QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer, QThread, Signal as QtSignal
from PySide6.QtGui import QPixmap

_log = logging.getLogger("album_manage")


class _AlbumLoader(QThread):
    """加载图集列表的后台线程（复用，不每次创建新类）。"""
    loaded = QtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)

    def run(self):
        rows, _ = find_albums(page=1, limit=99999, sort="newest")
        self.loaded.emit(rows)


from components.database.image import find_albums, delete_albums_batch, update_album_tags
from components import library
from components.tagger import (load_image_scale, image_scale_tag,
                                tag_list, merge_tags)
from ui_qt.styles import C, RGBA
from ui_qt.widgets.page_nav import PageNav
from ui_qt.widgets.tag_picker import TagPicker
from ui_qt.widgets.controls import StyledComboBox
from ui_qt.widgets.confirm_dialog import show_confirm


class AlbumManagePage(QWidget):
    """图集管理页面 — 浏览、搜索、筛选、修改图集标签"""

    PAGE_SIZE = 100

    def __init__(self, parent=None):
        super().__init__(parent)
        self._root = library.current()["path"]
        self._entries: list[dict] = []
        self._checks: dict[str, bool] = {}
        self._page = 0
        self._tag_tree: dict = {}
        self._scale_config: dict = {}

        self._init_ui()
        self._init_config()
        QTimer.singleShot(50, self._start_async_load)

    # ── UI 构建 ─────────────────────────────────────────────

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(6)
        main_layout.setAlignment(Qt.AlignTop)

        # 标题
        title = QLabel("图集管理")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['scene_image']};")
        main_layout.addWidget(title)

        # ── 搜索/筛选行 ──
        filter_row = QHBoxLayout()
        filter_row.setSpacing(4)

        self.search_mode = StyledComboBox()
        self.search_mode.addItems(["名称", "标签"])
        self.search_mode.setFixedWidth(100)
        self.search_mode.currentTextChanged.connect(self._on_mode_change)
        filter_row.addWidget(self.search_mode)

        self.search_field = QLineEdit()
        self.search_field.setPlaceholderText("搜索图集名称...")
        self.search_field.setFixedWidth(250)
        self.search_field.setStyleSheet(f"""
            QLineEdit {{
                border: 1px solid {C['border']};
                border-radius: 4px;
                padding: 4px 8px;
                background-color: {C['card']};
                color: {C['text']};
            }}
            QLineEdit:focus {{
                border-color: {C['scene_image']};
            }}
        """)
        self.search_field.textChanged.connect(self._on_search)
        filter_row.addWidget(self.search_field)

        self.ft_lv1 = StyledComboBox()
        self.ft_lv1.addItem("全部")
        self.ft_lv1.setFixedWidth(100)
        self.ft_lv1.currentTextChanged.connect(self._on_search_filter)
        self.ft_lv1.setVisible(False)
        filter_row.addWidget(self.ft_lv1)

        self.ft_lv2 = StyledComboBox()
        self.ft_lv2.addItem("全部")
        self.ft_lv2.setFixedWidth(100)
        self.ft_lv2.currentTextChanged.connect(self._on_search_filter)
        self.ft_lv2.setVisible(False)
        filter_row.addWidget(self.ft_lv2)

        self.ft_lv3 = StyledComboBox()
        self.ft_lv3.addItem("全部")
        self.ft_lv3.setFixedWidth(100)
        self.ft_lv3.currentTextChanged.connect(self._on_search_filter)
        self.ft_lv3.setVisible(False)
        filter_row.addWidget(self.ft_lv3)

        clear_btn = QPushButton("清除")
        clear_btn.clicked.connect(self._clear_filter)
        filter_row.addWidget(clear_btn)

        filter_row.addStretch()
        main_layout.addLayout(filter_row)

        # ── 操作按钮行 ──
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        sel_all_btn = QPushButton("全选")
        sel_all_btn.clicked.connect(lambda: self._toggle_all(True))
        action_row.addWidget(sel_all_btn)

        desel_all_btn = QPushButton("取消")
        desel_all_btn.clicked.connect(lambda: self._toggle_all(False))
        action_row.addWidget(desel_all_btn)

        batch_btn = QPushButton("批量改标签")
        batch_btn.clicked.connect(self._batch_edit_tags)
        action_row.addWidget(batch_btn)

        merge_btn = QPushButton("合并标签")
        merge_btn.setToolTip("将一个标签合并到另一个标签")
        merge_btn.clicked.connect(self._merge_tags)
        action_row.addWidget(merge_btn)

        repair_btn = QPushButton("修复库")
        repair_btn.clicked.connect(self._repair)
        action_row.addWidget(repair_btn)

        del_btn = QPushButton("删除选中")
        del_btn.setStyleSheet(f"QPushButton {{ color: {C['danger']}; }}")
        del_btn.clicked.connect(self._delete_selected)
        action_row.addWidget(del_btn)

        action_row.addStretch()
        main_layout.addLayout(action_row)

        # ── 记录列表滚动区 ──
        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setSpacing(2)
        self._list_layout.setContentsMargins(8, 8, 8, 8)
        self._list_layout.setAlignment(Qt.AlignTop)

        scroll = QScrollArea()
        scroll.setWidget(self._list_container)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 8px;
            }}
        """)
        main_layout.addWidget(scroll, 1)

        # ── 底部：分页导航 + 状态文本 ──
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)

        self._page_nav = PageNav()
        self._page_nav.page_changed.connect(self._go)
        bottom_row.addWidget(self._page_nav)

        self.st = QLabel("")
        self.st.setStyleSheet(f"font-size: 12px; color: {C['muted']};")
        bottom_row.addWidget(self.st)

        bottom_row.addStretch()
        main_layout.addLayout(bottom_row)

    # ── 配置加载 ────────────────────────────────────────────

    def _init_config(self):
        """加载图片标签树和张数阈值配置。"""
        import json as _json
        ip = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                          "data", "image_library.json")
        self._tag_tree = {}
        if os.path.exists(ip):
            with open(ip, encoding="utf-8") as f:
                self._tag_tree = _json.load(f).get("tag_tree", {})

        self._scale_config = load_image_scale()
        tree = self._tag_tree

        # 填充下拉
        self.ft_lv1.blockSignals(True)
        self.ft_lv1.clear()
        self.ft_lv1.addItem("全部")
        for k in tree.keys():
            self.ft_lv1.addItem(k)
        self.ft_lv1.setCurrentText("全部")
        self.ft_lv1.blockSignals(False)

        all_types = [t["name"] for t in tag_list() if t.get("count", 0) > 0]
        all_sub = []

        self.ft_lv2.blockSignals(True)
        self.ft_lv2.clear()
        self.ft_lv2.addItem("全部")
        for k in sorted(all_types):
            self.ft_lv2.addItem(k)
        self.ft_lv2.setCurrentText("全部")
        self.ft_lv2.blockSignals(False)

        self.ft_lv3.blockSignals(True)
        self.ft_lv3.clear()
        self.ft_lv3.addItem("全部")
        for k in sorted(all_sub):
            self.ft_lv3.addItem(k)
        self.ft_lv3.setCurrentText("全部")
        self.ft_lv3.blockSignals(False)

    # ── 数据加载 ────────────────────────────────────────────

    def _start_async_load(self):
        self._reload()

    def _reload(self):
        self.st.setText("加载中...")

        # 杀旧线程，断开连接，防止并发触发
        old = getattr(self, '_loader', None)
        if old and old.isRunning():
            old.loaded.disconnect()
            old.quit()
            old.wait(2000)

        self._loader = _AlbumLoader(self)
        self._loader.loaded.connect(self._on_data_loaded)
        self._loader.start()

    def _on_data_loaded(self, rows: list):
        self._entries = rows
        _log.info("加载 %d 条图集记录", len(self._entries))
        for e in self._entries:
            if e["id"] not in self._checks:
                self._checks[e["id"]] = False
        self._render()

    # ── 筛选 ────────────────────────────────────────────────

    def _filtered(self) -> list[dict]:
        entries = self._entries
        mode = self.search_mode.currentText()
        if mode == "名称":
            kw = self.search_field.text().strip().lower()
            if kw:
                entries = [e for e in entries if kw in (e.get("name") or "").lower()]
        else:
            v1 = self.ft_lv1.currentText()
            v2 = self.ft_lv2.currentText()
            v3 = self.ft_lv3.currentText()
            for lv, col in [(v1, "tag1"), (v2, "tag2"), (v3, "tag3")]:
                if lv and lv != "全部":
                    entries = [e for e in entries if (e.get(col) or "") == lv]
        return entries

    def _on_search(self):
        self._page = 0
        self._render()

    def _on_search_filter(self):
        self._page = 0
        self._render()

    def _on_mode_change(self, text: str):
        is_tag = text == "标签"
        self.search_field.setVisible(not is_tag)
        self.ft_lv1.setVisible(is_tag)
        self.ft_lv2.setVisible(is_tag)
        self.ft_lv3.setVisible(is_tag)

    def _clear_filter(self):
        self.search_field.blockSignals(True)
        self.search_field.setText("")
        self.search_field.blockSignals(False)
        self.ft_lv1.blockSignals(True)
        self.ft_lv2.blockSignals(True)
        self.ft_lv3.blockSignals(True)
        self.ft_lv1.setCurrentText("全部")
        self.ft_lv2.setCurrentText("全部")
        self.ft_lv3.setCurrentText("全部")
        self.ft_lv1.blockSignals(False)
        self.ft_lv2.blockSignals(False)
        self.ft_lv3.blockSignals(False)
        self._page = 0
        self._render()

    # ── 渲染 ────────────────────────────────────────────────

    def _render(self):
        self._clear_list()

        if not self._entries:
            empty_label = QLabel("库为空，请先入库")
            empty_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
            self._list_layout.addWidget(empty_label)
            self._page_nav.update_state(0, 1)
            self.st.setText("共 0 条 | 筛选 0 条")
            return

        entries = self._filtered()
        total = len(entries)
        total_pages = max(1, (total + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        if self._page >= total_pages:
            self._page = total_pages - 1
            self._page = max(0, self._page)
        start = self._page * self.PAGE_SIZE
        page_entries = entries[start:start + self.PAGE_SIZE]

        checked_cnt = sum(1 for e in entries if self._checks.get(e["id"]))
        kw = self.search_field.text().strip()

        parts = [f"共 {len(self._entries)} 条"]
        if kw:
            parts.append(f"搜索: {total} 条")
        parts.append(f"已选 {checked_cnt}")
        parts.append(f"第{self._page + 1}/{total_pages}页")
        title_label = QLabel(" | ".join(parts))
        title_label.setStyleSheet(f"color: {C['text_dim']}; font-size: 12px;")
        self._list_layout.addWidget(title_label)

        sep = QLabel("")
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {C['border']};")
        self._list_layout.addWidget(sep)

        for e in page_entries:
            row = self._create_row(e)
            self._list_layout.addWidget(row)

        self._list_layout.addStretch()
        self._page_nav.update_state(self._page, total_pages)
        self.st.setText(f"共 {len(self._entries)} 条 | 筛选 {total} 条")

    def _clear_list(self):
        while self._list_layout.count() > 0:
            item = self._list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.blockSignals(True)
                w.deleteLater()

    def _create_row(self, entry: dict) -> QWidget:
        """创建单行记录控件 — 与视频管理页布局一致"""
        row = QWidget()
        row.setMinimumHeight(32)
        row.setStyleSheet("background-color: transparent;")

        layout = QHBoxLayout(row)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(10)

        # ── 勾选框 ──
        cb = QCheckBox()
        cb.setChecked(self._checks.get(entry["id"], False))
        cb.stateChanged.connect(
            lambda state, eid=entry["id"]: self._checks.__setitem__(eid, bool(state)))
        layout.addWidget(cb)

        # ── 封面缩略图 ──
        thumb = QLabel()
        thumb.setFixedSize(48, 32)
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setStyleSheet(
            f"background: {C['card']}; border: 1px solid {C['border']}; border-radius: 3px;"
        )
        cover_path = _get_cover_path(entry)
        if cover_path:
            pix = QPixmap(cover_path)
            if not pix.isNull():
                thumb.setPixmap(pix.scaled(46, 30, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            thumb.setText("🖼")
            thumb.setStyleSheet(
                f"color: {C['muted']}; font-size: 16px; background: {C['card']}; "
                f"border: 1px solid {C['border']}; border-radius: 3px;"
            )
        layout.addWidget(thumb)

        # ── 名称（文件夹丢失标红）──
        exists = os.path.exists(entry["path"])
        fn = entry.get("name", os.path.basename(entry["path"]))
        fn_label = QLabel(fn)
        fn_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        file_color = C["danger"] if not exists else C["text"]
        fn_label.setStyleSheet(
            f"color: {file_color}; font-size: 12px; "
            f"background-color: transparent; border: none;")
        layout.addWidget(fn_label)

        # ── 标签 ──
        tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []
        tags_str = "/".join(tags) if tags else "未分类"
        tags_label = QLabel(tags_str)
        tags_label.setFixedWidth(160)
        tags_label.setStyleSheet(
            f"color: {C['manage']}; font-size: 11px; "
            f"background-color: transparent; border: none;")
        layout.addWidget(tags_label)

        # ── 张数 + 大小 ──
        cnt = entry.get("image_count") or 0
        sz = f"{entry['file_size'] / 1024 / 1024:.1f}MB" if entry.get("file_size") else "?"
        info_label = QLabel(f"{cnt}张  {sz}")
        info_label.setFixedWidth(110)
        info_label.setStyleSheet(
            f"color: {C['muted']}; font-size: 10px; "
            "background-color: transparent; border: none;")
        layout.addWidget(info_label)

        # ── 预览按钮 ──
        preview_btn = QPushButton("👁")
        preview_btn.setFixedWidth(28)
        preview_btn.setCursor(Qt.PointingHandCursor)
        preview_btn.setToolTip("在资源管理器中打开")
        preview_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent; border: none;
                color: {C['accent']}; font-size: 14px;
            }}
            QPushButton:hover {{ color: {C['white']}; }}
        """)
        preview_btn.clicked.connect(
            lambda checked=False, p=entry["path"]: os.startfile(p) if os.path.exists(p) else None)
        layout.addWidget(preview_btn)

        # ── 编辑按钮 ──
        edit_btn = QPushButton("改")
        edit_btn.setFixedWidth(28)
        edit_btn.setCursor(Qt.PointingHandCursor)
        edit_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: 1px solid {C['border']};
                color: {C['text']};
                font-size: 10px;
                padding: 1px 3px;
                border-radius: 3px;
            }}
            QPushButton:hover {{
                background-color: {C['card']};
                border-color: {C['manage']};
                color: {C['manage']};
            }}
        """)
        edit_btn.clicked.connect(
            lambda checked=False, e=entry: self._edit_tags(e))
        layout.addWidget(edit_btn)

        return row

    # ── 全选/分页 ──────────────────────────────────────────

    def _toggle_all(self, st: bool):
        for e in self._entries:
            self._checks[e["id"]] = st
        self._render()

    def _go(self, page: int):
        self._page = page
        self._render()

    # ── 单条标签编辑 ────────────────────────────────────────

    def _edit_tags(self, entry: dict):
        """打开单个图集的标签编辑弹窗"""
        tree = self._tag_tree
        tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []

        dlg = QDialog(self)
        dlg.setWindowTitle(f"改标签 - {entry.get('name', '?')}")
        dlg.setMinimumWidth(480)
        dlg.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; font-size: 13px; }}
        """)

        layout = QVBoxLayout(dlg)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 16)

        picker = TagPicker(selected=tags[:3] if tags else None,
                           tree=tree, levels=3, parent=dlg)
        layout.addWidget(picker)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)

        save_btn = QPushButton("保存")
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['accent']};
                color: #fff; border: none;
                border-radius: 6px; padding: 6px 18px;
            }}
            QPushButton:hover {{ background-color: #00d9a5; }}
        """)
        save_btn.clicked.connect(
            lambda: self._apply_single_tag(entry, picker, dlg))
        btn_layout.addWidget(save_btn)

        layout.addLayout(btn_layout)
        dlg.exec()

    def _apply_single_tag(self, entry: dict, picker: TagPicker, dlg: QDialog):
        """保存单条标签修改"""
        new_tags = [v for v in picker.values() if v]

        # 保留原 tag4，或按张数重新判定
        old_tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []
        cnt = entry.get("image_count") or 0
        cat = new_tags[2] if len(new_tags) > 2 else "default"
        new_tags.append(image_scale_tag(cnt, cat))

        # 更新数据库 + 移动文件夹
        update_album_tags(entry["id"], new_tags)

        dlg.accept()
        self._reload()
        self.st.setText("标签已更新")
        self.st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")

    # ── 批量标签编辑 ────────────────────────────────────────

    def _batch_edit_tags(self):
        """批量改标签 — 与视频管理页逻辑一致"""
        checked = [e for e in self._entries if self._checks.get(e["id"])]
        if not checked:
            self.st.setText("请先勾选图集!")
            self.st.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")
            return

        tree = self._tag_tree

        dlg = QDialog(self)
        dlg.setWindowTitle(f"批量改标签 ({len(checked)}个)")
        dlg.setMinimumWidth(520)
        dlg.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; font-size: 13px; }}
        """)

        layout = QVBoxLayout(dlg)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 16)

        # 标签下拉行（非级联，各自显示所有可选值）
        lv1_keys = list(tree.keys())
        all_types = [t["name"] for t in tag_list() if t.get("count", 0) > 0]
        all_sub = []

        picker_row = QHBoxLayout()
        picker_row.setSpacing(8)

        self._batch_lv1 = StyledComboBox()
        self._batch_lv1.addItems(lv1_keys)
        if lv1_keys:
            self._batch_lv1.setCurrentText(lv1_keys[0])
        self._batch_lv1.setMinimumWidth(100)
        picker_row.addWidget(self._batch_lv1)

        self._batch_lv2 = StyledComboBox()
        self._batch_lv2.addItems(sorted(all_types))
        self._batch_lv2.setMinimumWidth(100)
        picker_row.addWidget(self._batch_lv2)

        self._batch_lv3 = StyledComboBox()
        self._batch_lv3.addItems(sorted(all_sub))
        self._batch_lv3.setMinimumWidth(100)
        picker_row.addWidget(self._batch_lv3)

        picker_row.addStretch()
        layout.addLayout(picker_row)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)

        apply_btn = QPushButton("应用")
        apply_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['accent']};
                color: #fff; border: none;
                border-radius: 6px; padding: 6px 18px;
            }}
            QPushButton:hover {{ background-color: #00d9a5; }}
        """)
        apply_btn.clicked.connect(
            lambda: self._apply_batch_tag(checked, dlg))
        btn_layout.addWidget(apply_btn)

        layout.addLayout(btn_layout)
        dlg.exec()

    def _apply_batch_tag(self, checked: list[dict], dlg: QDialog):
        """应用批量标签修改 — 重新判定 tag4（短/长）"""
        new_tags = [
            v for v in [
                self._batch_lv1.currentText(),
                self._batch_lv2.currentText(),
                self._batch_lv3.currentText(),
            ] if v
        ]

        moved = 0
        for entry in checked:
            all_tags = list(new_tags)
            cnt = entry.get("image_count") or 0
            cat = new_tags[2] if len(new_tags) > 2 else "default"
            all_tags.append(image_scale_tag(cnt, cat))

            # 更新数据库 + 移动文件夹
            update_album_tags(entry["id"], all_tags)
            moved += 1

        dlg.accept()
        self.st.setText(f"已更新 {len(checked)} 个图集")
        self.st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
        self._reload()

    def _merge_tags(self):
        """合并标签弹窗（图集版）"""
        from components.tagger import tag_usage_stats
        from ui_qt.widgets.controls import StyledComboBox

        stats = tag_usage_stats()
        tree = self._tag_tree if hasattr(self, '_tag_tree') else _load_tag_tree()
        all_names = sorted(stats.keys()) if stats else sorted(tree.keys())

        dlg = QDialog(self)
        dlg.setWindowTitle("合并标签")
        dlg.setFixedSize(400, 250)
        dlg.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; font-size: 13px; }}
        """)

        layout = QVBoxLayout(dlg)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 16)

        layout.addWidget(QLabel("将旧标签合并到新标签"))

        layout.addWidget(QLabel("旧标签（将被替换）："))
        old_cb = StyledComboBox()
        old_cb.addItems(all_names)
        layout.addWidget(old_cb)

        layout.addWidget(QLabel("新标签（替换为）："))
        new_cb = StyledComboBox()
        new_cb.addItems(all_names)
        layout.addWidget(new_cb)

        hint = QLabel()
        hint.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        layout.addWidget(hint)

        def _update_hint():
            o, n = old_cb.currentText(), new_cb.currentText()
            hint.setText(
                f"「{o}」({stats.get(o,{}).get('total',0)}个) → "
                f"「{n}」({stats.get(n,{}).get('total',0)}个)")

        old_cb.currentTextChanged.connect(_update_hint)
        new_cb.currentTextChanged.connect(_update_hint)
        if all_names:
            _update_hint()

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)
        apply_btn = QPushButton("执行合并")
        apply_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['accent']}; color: #000;
            border: none; border-radius: 6px; padding: 6px 18px; font-weight: 600; }}
        """)
        apply_btn.clicked.connect(
            lambda: self._do_merge(old_cb.currentText(), new_cb.currentText(), dlg))
        btn_layout.addWidget(apply_btn)
        layout.addLayout(btn_layout)
        dlg.exec()

    def _do_merge(self, old_name: str, new_name: str, dlg: QDialog):
        if not old_name or not new_name or old_name == new_name:
            return
        merge_tags(self._tag_tree if hasattr(self, '_tag_tree') else {},
                   old_name, new_name)
        dlg.accept()
        self.st.setText(f"已合并: 「{old_name}」→「{new_name}」")
        self.st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
        self._reload()

    # ── 修复 ────────────────────────────────────────────────

    def _repair(self):
        """修复图集库：扫描目录，按指纹匹配——清理失效记录、去重、更新路径、补录新图集"""
        show_confirm(
            self, "确认修复",
            "将扫描图集目录，按文件夹指纹匹配数据库——清理失效记录、去重、更新路径、补录新图集。",
            on_confirm=self._do_repair,
            danger=False)

    def _do_repair(self):
        from components.app import image_repair
        from ui_qt.worker import LongWorker

        self.st.setText("修复中...")
        self.st.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")

        def task(report):
            def progress(pct, msg):
                report(pct, 100, str(msg))
            return image_repair(on_progress=progress)

        def on_progress(done, total, msg):
            if isinstance(msg, str):
                self.st.setText(f"修复: {msg}")

        def on_done(result):
            if isinstance(result, dict):
                parts = [f"扫描 {result.get('total', 0)}"]
                if result.get('updated'):
                    parts.append(f"更新 {result['updated']}")
                if result.get('inserted'):
                    parts.append(f"新增 {result['inserted']}")
                if result.get('deleted'):
                    parts.append(f"删失效 {result['deleted']}")
                if result.get('dup_deleted'):
                    parts.append(f"去重 {result['dup_deleted']}")
                self.st.setText(f"修复完成: {', '.join(parts)}")
                self.st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
                self._reload()
            else:
                self.st.setText("修复失败")
                self.st.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")

        worker = LongWorker(task, parent=self)
        worker.signals.progress.connect(on_progress, Qt.QueuedConnection)
        worker.signals.finished.connect(on_done, Qt.QueuedConnection)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    # ── 删除 ────────────────────────────────────────────────

    def _delete_selected(self):
        checked_ids = [eid for eid, v in self._checks.items() if v]
        if not checked_ids:
            self.st.setText("请先勾选要删除的图集!")
            return
        show_confirm(
            self, "确认删除",
            f"将删除 {len(checked_ids)} 个图集记录\n（图集文件夹不会删除）\n\n确认？",
            on_confirm=lambda: self._do_delete(checked_ids),
            danger=True)

    def _do_delete(self, aids: list[str]):
        n = delete_albums_batch(aids)
        self.st.setText(f"已删除 {n} 条记录")
        self.st.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
        self._reload()


def _get_cover_path(entry: dict) -> str:
    """取封面路径：优先 cover_image_id→SSD WebP，fallback 旧 cover。"""
    cover_id = entry.get("cover_image_id")
    if cover_id:
        try:
            from components.database.session import get_session
            from components.models import ImageFile
            with get_session("image") as session:
                img = session.get(ImageFile, cover_id)
                if img and img.thumb_path and os.path.exists(img.thumb_path):
                    return img.thumb_path
        except Exception:
            pass
    old = entry.get("cover", "")
    if old and os.path.exists(old):
        return old
    return ""
