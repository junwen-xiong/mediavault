"""图集管理页面 — 浏览、搜索、筛选、修改图集标签

复用与视频管理页相同的共享组件：
  - PageNav (分页)
  - TagPicker (标签选择器)
  - StyledComboBox (下拉框)

设计模式与 ManagePage 一致：异步加载 → 筛选 → 渲染 → 分页
"""

import os, json, logging

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea,
    QPushButton, QLabel, QCheckBox, QDialog, QSizePolicy,
)
from PySide6.QtCore import Qt, QThread, Signal as QtSignal

_log = logging.getLogger("album_manage")

from core import library
from core.tagger import load_tree
from core.image.database import find_albums, delete_albums_batch, update_album_tags, album_stats
from ui_qt.styles import C
from ui_qt.widgets.page_nav import PageNav
from ui_qt.widgets.tag_picker import TagPicker
from ui_qt.widgets.controls import StyledComboBox
from ui_qt.widgets.confirm_dialog import show_confirm
from ui_qt.widgets.collapsible_group import CollapsibleGroup


class AlbumManagePage(QWidget):
    """图集管理页面 — 浏览、搜索、筛选、修改图集标签"""

    PAGE_SIZE = 50  # 图集每页显示较少（行更高）

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries: list[dict] = []
        self._checks: dict[str, bool] = {}
        self._page = 0
        self._tag_tree: dict = {}

        self._init_ui()
        self._init_config()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(50, self._start_async_load)

    # ── UI 构建 ─────────────────────────────────────────────

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(6)
        main_layout.setAlignment(Qt.AlignTop)

        # 标题
        title = QLabel("图集管理")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['manage']};")
        main_layout.addWidget(title)

        # ── 搜索/筛选行 ──
        filter_row = QHBoxLayout()
        filter_row.setSpacing(4)

        self._search_mode = StyledComboBox()
        self._search_mode.addItems(["名称", "标签"])
        self._search_mode.setFixedWidth(120)
        self._search_mode.currentTextChanged.connect(self._on_mode_change)
        filter_row.addWidget(self._search_mode)

        self._search_field = StyledComboBox()
        self._search_field.setEditable(True)
        self._search_field.lineEdit().setPlaceholderText("搜索图集名称...")
        self._search_field.setFixedWidth(250)
        self._search_field.currentTextChanged.connect(self._on_search)
        filter_row.addWidget(self._search_field)

        # 标签筛选下拉（标签模式可见）
        self._ft_lv1 = StyledComboBox()
        self._ft_lv1.addItem("全部")
        self._ft_lv1.setFixedWidth(100)
        self._ft_lv1.currentTextChanged.connect(self._on_search_filter)
        self._ft_lv1.setVisible(False)
        filter_row.addWidget(self._ft_lv1)

        self._ft_lv2 = StyledComboBox()
        self._ft_lv2.addItem("全部")
        self._ft_lv2.setFixedWidth(100)
        self._ft_lv2.currentTextChanged.connect(self._on_search_filter)
        self._ft_lv2.setVisible(False)
        filter_row.addWidget(self._ft_lv2)

        self._ft_lv3 = StyledComboBox()
        self._ft_lv3.addItem("全部")
        self._ft_lv3.setFixedWidth(120)
        self._ft_lv3.currentTextChanged.connect(self._on_search_filter)
        self._ft_lv3.setVisible(False)
        filter_row.addWidget(self._ft_lv3)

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

        batch_tag_btn = QPushButton("批量改标签")
        batch_tag_btn.clicked.connect(self._batch_edit_tags)
        action_row.addWidget(batch_tag_btn)

        del_btn = QPushButton("删除选中")
        del_btn.setStyleSheet(
            f"QPushButton {{ color: {C['danger']}; }}")
        del_btn.clicked.connect(self._delete_selected)
        action_row.addWidget(del_btn)

        action_row.addStretch()

        self._stat_label = QLabel("")
        self._stat_label.setStyleSheet("color: #5a6a7e; font-size: 12px;")
        action_row.addWidget(self._stat_label)

        main_layout.addLayout(action_row)

        # ── 列表滚动区 ──
        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setSpacing(3)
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

        # ── 底部分页 + 状态 ──
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)

        self._page_nav = PageNav()
        self._page_nav.page_changed.connect(self._go)
        bottom_row.addWidget(self._page_nav)

        self._st = QLabel("")
        self._st.setStyleSheet("font-size: 12px; color: grey;")
        bottom_row.addWidget(self._st)

        bottom_row.addStretch()
        main_layout.addLayout(bottom_row)

    # ── 配置加载 ────────────────────────────────────────────

    def _init_config(self):
        self._tag_tree = load_tree()
        tree = self._tag_tree

        # 填充标签筛选下拉
        self._ft_lv1.blockSignals(True)
        self._ft_lv1.clear()
        self._ft_lv1.addItem("全部")
        for k in tree.keys():
            self._ft_lv1.addItem(k)
        self._ft_lv1.setCurrentText("全部")
        self._ft_lv1.blockSignals(False)

        all_types = set()
        all_methods = set()
        for types in tree.values():
            for t, methods in types.items():
                all_types.add(t)
                for m in methods:
                    all_methods.add(m)

        self._ft_lv2.blockSignals(True)
        self._ft_lv2.clear()
        self._ft_lv2.addItem("全部")
        for k in sorted(all_types):
            self._ft_lv2.addItem(k)
        self._ft_lv2.setCurrentText("全部")
        self._ft_lv2.blockSignals(False)

        self._ft_lv3.blockSignals(True)
        self._ft_lv3.clear()
        self._ft_lv3.addItem("全部")
        for k in sorted(all_methods):
            self._ft_lv3.addItem(k)
        self._ft_lv3.setCurrentText("全部")
        self._ft_lv3.blockSignals(False)

    # ── 数据加载 ────────────────────────────────────────────

    def _start_async_load(self):
        self._st.setText("加载中...")

        class _Loader(QThread):
            loaded = QtSignal(list, dict)
            def run(self):
                rows, _ = find_albums(page=1, limit=99999, sort="newest")
                stats = album_stats()
                self.loaded.emit(rows, stats)

        self._loader = _Loader(self)
        self._loader.loaded.connect(self._on_data_loaded)
        self._loader.start()

    def _reload(self):
        class _Loader(QThread):
            loaded = QtSignal(list)
            def run(self):
                rows, _ = find_albums(page=1, limit=99999, sort="newest")
                self.loaded.emit(rows)

        self._loader = _Loader(self)
        self._loader.loaded.connect(lambda rows: self._on_data_loaded(rows, None))
        self._loader.start()

    def _on_data_loaded(self, rows: list, stats: dict | None):
        self._entries = rows
        for e in self._entries:
            if e["id"] not in self._checks:
                self._checks[e["id"]] = False

        if stats:
            self._stat_label.setText(
                f"共 {stats['total']} 个图集 | "
                f"{stats['total_images']} 张图片 | "
                f"损坏 {stats['broken']}")
            self._stat_label.setStyleSheet("color: #8899aa; font-size: 12px;")

        self._st.setText(f"加载 {len(self._entries)} 条")
        self._render()

    # ── 筛选 ────────────────────────────────────────────────

    def _filtered(self) -> list[dict]:
        entries = self._entries
        mode = self._search_mode.currentText()
        if mode == "名称":
            kw = self._search_field.currentText().strip().lower()
            if kw:
                entries = [e for e in entries if kw in (e.get("name") or "").lower()]
        else:
            v1 = self._ft_lv1.currentText()
            v2 = self._ft_lv2.currentText()
            v3 = self._ft_lv3.currentText()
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

    def _on_mode_change(self, mode: str):
        is_tag = mode == "标签"
        self._search_field.setVisible(not is_tag)
        self._ft_lv1.setVisible(is_tag)
        self._ft_lv2.setVisible(is_tag)
        self._ft_lv3.setVisible(is_tag)
        self._page = 0
        self._render()

    def _clear_filter(self):
        self._search_field.setCurrentText("")
        self._ft_lv1.setCurrentText("全部")
        self._ft_lv2.setCurrentText("全部")
        self._ft_lv3.setCurrentText("全部")
        self._page = 0
        self._render()

    # ── 渲染 ────────────────────────────────────────────────

    def _render(self):
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        items = self._filtered()
        total_pages = max(1, (len(items) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self._page = min(self._page, total_pages - 1)
        start = self._page * self.PAGE_SIZE
        page_items = items[start:start + self.PAGE_SIZE]

        self._page_nav.update_state(self._page, total_pages)

        if not items:
            self._list_layout.addWidget(QLabel("暂无匹配的图集记录"))
            return

        for entry in page_items:
            row = self._build_album_row(entry)
            self._list_layout.addWidget(row)

        self._list_layout.addStretch()

    def _build_album_row(self, entry: dict) -> QWidget:
        """构建单条图集记录行"""
        aid = entry["id"]
        name = entry.get("name", "?")
        count = entry.get("image_count", 0)
        size_mb = (entry.get("file_size") or 0) / 1024 / 1024
        tags = json.loads(entry.get("tags", "[]"))
        tag_str = "/".join(tags) if tags else "未分类"
        path = entry.get("path", "")

        row = QWidget()
        row.setMinimumHeight(52)
        row.setStyleSheet(
            f"background-color: {C['card']}; border: 1px solid {C['border']}; "
            f"border-radius: 8px;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(10, 6, 10, 6)
        row_layout.setSpacing(10)

        # 勾选框
        cb = QCheckBox()
        cb.setChecked(self._checks.get(aid, False))
        cb.clicked.connect(lambda checked, i=aid: self._checks.__setitem__(i, checked))
        row_layout.addWidget(cb)

        # 图标
        icon = QLabel("🖼")
        icon.setFixedWidth(22)
        icon.setStyleSheet("font-size: 16px; background: transparent;")
        row_layout.addWidget(icon)

        # 名称
        name_label = QLabel(name)
        name_label.setStyleSheet(
            f"color: {C['text']}; font-size: 13px; font-weight: 600; "
            f"background: transparent;")
        name_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        name_label.setToolTip(path)
        row_layout.addWidget(name_label)

        # 图片数
        count_label = QLabel(f"{count}张")
        count_label.setStyleSheet(
            "color: #00b894; font-size: 12px; background: transparent;")
        count_label.setFixedWidth(50)
        row_layout.addWidget(count_label)

        # 大小
        size_label = QLabel(f"{size_mb:.1f}MB")
        size_label.setStyleSheet(
            "color: #8899aa; font-size: 11px; background: transparent;")
        size_label.setFixedWidth(55)
        row_layout.addWidget(size_label)

        # 标签
        tag_label = QLabel(tag_str)
        tag_label.setStyleSheet(
            "color: #e9a040; font-size: 12px; background: transparent;")
        tag_label.setFixedWidth(160)
        row_layout.addWidget(tag_label)

        # 编辑标签按钮
        edit_btn = QPushButton("改标签")
        edit_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent; border: 1px solid {C['border']};
                color: {C['text']}; font-size: 11px; border-radius: 4px;
                padding: 2px 8px;
            }}
            QPushButton:hover {{ background-color: #1a2540; }}
        """)
        edit_btn.clicked.connect(lambda checked, e=entry: self._edit_tags(e))
        row_layout.addWidget(edit_btn)

        # 预览（打开第一张图片）
        preview_btn = QPushButton("👁")
        preview_btn.setFixedWidth(28)
        preview_btn.setToolTip("打开第一张图片预览")
        preview_btn.setStyleSheet("""
            QPushButton { background-color: transparent; border: none; font-size: 14px; }
            QPushButton:hover { color: #00b894; }
        """)
        preview_btn.clicked.connect(lambda checked, p=path: self._preview_first_image(p))
        row_layout.addWidget(preview_btn)

        # 打开文件夹
        open_btn = QPushButton("📂")
        open_btn.setFixedWidth(28)
        open_btn.setToolTip("打开文件夹")
        open_btn.setStyleSheet("""
            QPushButton { background-color: transparent; border: none; font-size: 14px; }
            QPushButton:hover { color: #00b894; }
        """)
        open_btn.clicked.connect(lambda checked, p=path: os.startfile(p) if os.path.exists(p) else None)
        row_layout.addWidget(open_btn)

        return row

    # ── 标签编辑 ────────────────────────────────────────────

    def _edit_tags(self, entry: dict):
        """单条图集改标签"""
        aid = entry["id"]
        cur_tags = json.loads(entry.get("tags", "[]")) or []

        dlg = QDialog(self)
        dlg.setWindowTitle(f"改标签 — {entry['name']}")
        dlg.setMinimumWidth(420)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        dlg.setWindowFlags(dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        dlg_layout = QVBoxLayout(dlg)
        dlg_layout.setSpacing(12)
        dlg_layout.setContentsMargins(16, 16, 16, 16)

        picker = TagPicker(cur_tags, self._tag_tree)
        dlg_layout.addWidget(picker)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dlg.reject)
        btn_row.addWidget(cancel_btn)
        ok_btn = QPushButton("确定")
        ok_btn.setProperty("accent", True)
        ok_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}"
        )
        ok_btn.clicked.connect(
            lambda: self._apply_edit_tags(aid, picker.values(), dlg))
        btn_row.addWidget(ok_btn)
        dlg_layout.addLayout(btn_row)

        dlg.exec()

    def _apply_edit_tags(self, aid: str, tags: list, dlg):
        update_album_tags(aid, tags)
        dlg.accept()
        self._reload()

    def _batch_edit_tags(self):
        """批量改标签"""
        checked_ids = [eid for eid, v in self._checks.items() if v]
        if not checked_ids:
            self._st.setText("请先勾选图集!")
            return

        dlg = QDialog(self)
        dlg.setWindowTitle(f"批量改标签（{len(checked_ids)} 个）")
        dlg.setMinimumWidth(420)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        dlg.setWindowFlags(dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        dlg_layout = QVBoxLayout(dlg)
        dlg_layout.setSpacing(12)
        dlg_layout.setContentsMargins(16, 16, 16, 16)

        hint = QLabel(f"将为 {len(checked_ids)} 个图集统一修改标签")
        hint.setStyleSheet("color: #667788; font-size: 12px;")
        dlg_layout.addWidget(hint)

        picker = TagPicker(["无感", "3D", "AI制作"], self._tag_tree)
        dlg_layout.addWidget(picker)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dlg.reject)
        btn_row.addWidget(cancel_btn)
        ok_btn = QPushButton("应用")
        ok_btn.setProperty("accent", True)
        ok_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}"
        )
        def _apply():
            tags = picker.values()
            for aid in checked_ids:
                update_album_tags(aid, tags)
            dlg.accept()
            self._st.setText(f"已修改 {len(checked_ids)} 个图集标签")
            self._reload()
        ok_btn.clicked.connect(_apply)
        btn_row.addWidget(ok_btn)
        dlg_layout.addLayout(btn_row)

        dlg.exec()

    # ── 删除 ────────────────────────────────────────────────

    def _delete_selected(self):
        checked_ids = [eid for eid, v in self._checks.items() if v]
        if not checked_ids:
            self._st.setText("请先勾选要删除的图集!")
            return
        show_confirm(
            self, "确认删除",
            f"将删除 {len(checked_ids)} 个图集记录\n（图集文件夹不会删除）\n\n确认？",
            on_confirm=lambda: self._do_delete(checked_ids),
            danger=True)

    def _do_delete(self, aids: list[str]):
        n = delete_albums_batch(aids)
        self._st.setText(f"已删除 {n} 条记录")
        self._st.setStyleSheet("color: green; font-size: 12px;")
        self._reload()

    # ── 选择/分页 ────────────────────────────────────────────

    def _toggle_all(self, state: bool):
        for e in self._entries:
            self._checks[e["id"]] = state
        self._render()

    def _preview_first_image(self, folder: str):
        """用资源管理器打开图集文件夹，可翻看所有图片"""
        if os.path.isdir(folder):
            os.startfile(folder)

    def _go(self, page: int):
        self._page = page
        self._render()
