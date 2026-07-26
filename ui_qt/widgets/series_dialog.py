"""
系列管理弹窗 — 视频/图集共用同一套 UI，通过 media_type 切换数据源。

用法:
    dlg = SeriesDialog("video", parent=self)
    dlg.exec()
    self._refresh_series_filter()
"""

import os, re
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QWidget, QSplitter,
    QListWidget, QListWidgetItem, QTableWidget, QTableWidgetItem,
    QHeaderView, QLabel, QPushButton, QLineEdit, QDialogButtonBox,
    QAbstractItemView, QMessageBox, QInputDialog,
)
from PySide6.QtCore import Qt

from ui_qt.styles import C


def _parse_color(hex_color: str) -> str:
    """#RRGGBB → rgba(r,g,b,{}) 模板"""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {{}})"


# ── episode extract ──

_CN_NUM = {
    '零': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
    '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
    '百': 100, '千': 1000, '万': 10000,
}
_CN_EP = re.compile(r'第\s*([一二三四五六七八九十百千万零]+)\s*[集话卷章节回]')
_EP_PATTERNS = [
    re.compile(r'第\s*(\d+)\s*[集话卷章节回]'),
    re.compile(r'[Ee][Pp]?\s*(\d+)'),
    re.compile(r'[\[\(（](\d+)[\]\)）]'),
    re.compile(r'^(\d+)[\.\-\s_]'),
    re.compile(r'[\.\-\s_](\d+)$'),
]


def _cn_to_int(cn: str) -> int:
    total = unit = 0
    for ch in cn:
        n = _CN_NUM.get(ch)
        if n is None:
            continue
        if n >= 10:
            unit = max(unit or 1, 1) * n
            total += unit
            unit = 0
        else:
            unit = n
    return total + unit


def extract_episode(name: str) -> tuple[int, str]:
    """从文件名抽取序号。支持阿拉伯数字 + 中文数字。"""
    base, ext = name, ""
    dot = name.rfind(".")
    if dot > 0 and dot > name.rfind("/") and dot > name.rfind("\\"):
        base, ext = name[:dot], name[dot:]

    m = _CN_EP.search(base)
    if m:
        num = _cn_to_int(m.group(1))
        title = _CN_EP.sub("", base).strip(" .-_（）()[]") + ext
        return num, title

    for pat in _EP_PATTERNS:
        m = pat.search(base)
        if m:
            num = int(m.group(1))
            title = pat.sub("", base).strip(" .-_（）()[]") + ext
            return num, title
    return 0, name


# ═══════════════════════════════════════════════════════════
# SeriesDialog
# ═══════════════════════════════════════════════════════════

class SeriesDialog(QDialog):
    """系列管理弹窗 — 视频/图集共用一套 UI，通过 media_type 切换数据源。

    media_type: "video" | "image"
    """

    def __init__(self, media_type: str, parent=None):
        super().__init__(parent)
        self._media_type = media_type
        self._current_sid: int = 0
        self._items: list[dict] = []
        self._setup_ui()
        self._load_series()

    def _setup_ui(self):
        self.setWindowTitle("系列管理")
        self.setMinimumSize(700, 500)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)

        # ── left: series list ──
        left = QWidget()
        left.setMinimumWidth(160)
        left.setMaximumWidth(260)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 0, 4, 0)
        ll.setSpacing(4)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("搜索系列...")
        self._search_edit.setStyleSheet(self._input_style())
        self._search_edit.textChanged.connect(self._on_search)
        ll.addWidget(self._search_edit)

        self._series_list = QListWidget()
        self._series_list.setStyleSheet(self._list_style())
        self._series_list.currentItemChanged.connect(self._on_series_selected)
        ll.addWidget(self._series_list, 1)

        new_btn = QPushButton("＋ 新建系列")
        new_btn.setStyleSheet(self._btn_style(C["scene_image"]))
        new_btn.clicked.connect(self._on_new_series)
        ll.addWidget(new_btn)

        splitter.addWidget(left)

        # ── right: items ──
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 0, 4, 0)
        rl.setSpacing(6)

        hdr = QHBoxLayout()
        self._title = QLabel("请选择系列")
        self._title.setStyleSheet(f"font-size:15px; font-weight:bold; color:{C['text']};")
        hdr.addWidget(self._title)

        rename_btn = QPushButton("重命名")
        rename_btn.setStyleSheet(self._btn_style(C["warn"]))
        rename_btn.clicked.connect(self._on_rename)
        hdr.addWidget(rename_btn)

        del_btn = QPushButton("删除")
        del_btn.setStyleSheet(self._btn_style(C["danger"]))
        del_btn.clicked.connect(self._on_delete)
        hdr.addWidget(del_btn)

        sort_btn = QPushButton("排序")
        sort_btn.setStyleSheet(self._btn_style(C["scene_video"]))
        sort_btn.setToolTip("按文件名序号自动排序")
        sort_btn.clicked.connect(self._on_sort)
        hdr.addWidget(sort_btn)

        add_btn = QPushButton("追加")
        add_btn.setStyleSheet(self._btn_style(C["scene_image"]))
        add_btn.setToolTip("搜索并添加新剧集到系列")
        add_btn.clicked.connect(self._on_append)
        hdr.addWidget(add_btn)

        hdr.addStretch()
        rl.addLayout(hdr)

        self._stats = QLabel("")
        self._stats.setStyleSheet(f"color:{C['text_dim']}; font-size:11px;")
        rl.addWidget(self._stats)

        self._table = QTableWidget()
        self._table.setColumnCount(3)
        self._table.setHorizontalHeaderLabels(["#", "名称", "操作"])
        self._table.setStyleSheet(self._table_style())
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self._table.setColumnWidth(0, 40)
        self._table.setColumnWidth(2, 110)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setShowGrid(False)
        rl.addWidget(self._table, 1)

        splitter.addWidget(right)
        splitter.setSizes([200, 500])
        layout.addWidget(splitter, 1)

        btn_box = QDialogButtonBox(QDialogButtonBox.Ok)
        btn_box.button(QDialogButtonBox.Ok).setText("关闭")
        btn_box.accepted.connect(self.accept)
        layout.addWidget(btn_box)

    # ── data ──

    def _load_series(self):
        name = self._search_edit.text().strip().lower()
        if self._media_type == "video":
            from components.database.video import list_series
            series = list_series()
        else:
            from components.database.image import list_series
            series = list_series()

        if name:
            series = [s for s in series if name in s["name"].lower()]

        old_name = None
        if self._current_sid:
            for s in series:
                if s["id"] == self._current_sid:
                    old_name = s["name"]
                    break

        self._series_list.blockSignals(True)
        self._series_list.clear()
        for s in series:
            label = f"{s['name']}  ({s['total']})"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, s["id"])
            self._series_list.addItem(item)
        self._series_list.blockSignals(False)

        if old_name:
            for i in range(self._series_list.count()):
                if self._series_list.item(i).text().startswith(old_name):
                    self._series_list.setCurrentRow(i)
                    break

    def _load_items(self, series_id: int):
        self._current_sid = series_id
        if self._media_type == "video":
            from components.database.video import get_series_items
            self._items = get_series_items(series_id)
        else:
            from components.database.image import get_series_items
            self._items = get_series_items(series_id)

        self._stats.setText(f"共 {len(self._items)} 项")
        self._render_table()

    def _render_table(self):
        self._table.setRowCount(len(self._items))
        for row, item in enumerate(self._items):
            self._table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
            raw = item.get("filename") or item.get("name") or item["item_id"]
            ep, clean = extract_episode(raw)
            display = f"第{ep}集  {clean}" if ep > 0 else clean
            self._table.setItem(row, 1, QTableWidgetItem(display))

            ops = QWidget()
            ol = QHBoxLayout(ops)
            ol.setContentsMargins(0, 0, 0, 0)
            ol.setSpacing(2)
            up_btn = QPushButton("↑")
            up_btn.setFixedSize(22, 22)
            up_btn.setStyleSheet(self._small_btn_style())
            up_btn.clicked.connect(lambda checked, r=row: self._move(r, -1))
            ol.addWidget(up_btn)
            down_btn = QPushButton("↓")
            down_btn.setFixedSize(22, 22)
            down_btn.setStyleSheet(self._small_btn_style())
            down_btn.clicked.connect(lambda checked, r=row: self._move(r, 1))
            ol.addWidget(down_btn)
            rename_btn = QPushButton("✎")
            rename_btn.setFixedSize(22, 22)
            rename_btn.setStyleSheet(self._small_btn_style(C["scene_video"]))
            rename_btn.clicked.connect(lambda checked, r=row: self._on_rename_item(r))
            ol.addWidget(rename_btn)
            unbind_btn = QPushButton("✕")
            unbind_btn.setFixedSize(22, 22)
            unbind_btn.setStyleSheet(self._small_btn_style(C["danger"]))
            unbind_btn.clicked.connect(lambda checked, r=row: self._unbind(r))
            ol.addWidget(unbind_btn)
            self._table.setCellWidget(row, 2, ops)
            self._table.setRowHeight(row, 28)

    # ── actions ──

    def _on_search(self, text):
        self._current_sid = 0
        self._load_series()

    def _on_series_selected(self, current, previous):
        if not current:
            return
        sid = current.data(Qt.UserRole)
        if sid:
            self._load_items(sid)
            for i in range(self._series_list.count()):
                if self._series_list.item(i).data(Qt.UserRole) == sid:
                    self._title.setText(self._series_list.item(i).text())
                    break

    def _on_new_series(self):
        name, ok = QInputDialog.getText(self, "新建系列", "系列名称：")
        if ok and name.strip():
            if self._media_type == "video":
                from components.database.video import create_series
                create_series(name.strip())
            else:
                from components.database.image import create_series
                create_series(name.strip())
            self._load_series()

    def _on_rename(self):
        if not self._current_sid:
            return
        new_name, ok = QInputDialog.getText(self, "重命名", "新名称：")
        if ok and new_name.strip():
            if self._media_type == "video":
                from components.database.video import rename_series
                rename_series(self._current_sid, new_name.strip())
            else:
                from components.database.image import rename_series
                rename_series(self._current_sid, new_name.strip())
            self._load_series()

    def _on_rename_item(self, row: int):
        """重命名单条文件/文件夹。"""
        if row < 0 or row >= len(self._items):
            return
        item = self._items[row]
        raw = item.get("filename") or item.get("name") or item["item_id"]
        itype = item.get("item_type", self._media_type)

        if itype == "video":
            dot = raw.rfind(".")
            name_noext = raw[:dot] if dot > 0 else raw
            ext = raw[dot:] if dot > 0 else ""
            new_name, ok = QInputDialog.getText(
                self, "重命名", f"当前: {raw}\n新名称:", text=name_noext)
            if not ok or not new_name.strip():
                return
            new_full = new_name.strip() + ext
        else:
            new_name, ok = QInputDialog.getText(
                self, "重命名", f"当前文件夹: {raw}\n新名称:", text=raw)
            if not ok or not new_name.strip():
                return
            new_full = new_name.strip()

        try:
            from components.fileops.rename import rename_media
            ok, msg = rename_media(item["item_id"], itype, new_full)
            if ok:
                self._load_items(self._current_sid)
            else:
                QMessageBox.warning(self, "重命名失败", msg)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"重命名异常: {e}")

    def _on_delete(self):
        if not self._current_sid:
            return
        r = QMessageBox.question(
            self, "删除", "删除系列及其所有绑定？", QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        if self._media_type == "video":
            from components.database.video import delete_series
            delete_series(self._current_sid)
        else:
            from components.database.image import delete_series
            delete_series(self._current_sid)
        self._current_sid = 0
        self._items = []
        self._table.setRowCount(0)
        self._title.setText("请选择系列")
        self._stats.setText("")
        self._load_series()

    def _move(self, row, direction):
        new_row = row + direction
        if new_row < 0 or new_row >= len(self._items):
            return
        self._items[row], self._items[new_row] = self._items[new_row], self._items[row]
        ordered = [it["item_id"] for it in self._items]
        if self._media_type == "video":
            from components.database.video import reorder_series
            reorder_series(self._current_sid, ordered)
        else:
            from components.database.image import reorder_series
            reorder_series(self._current_sid, ordered)
        self._render_table()

    def _unbind(self, row):
        item = self._items[row]
        if self._media_type == "video":
            from components.database.video import remove_from_series
            remove_from_series(self._current_sid, item["item_id"])
        else:
            from components.database.image import remove_from_series
            remove_from_series(self._current_sid, item["item_id"])
        del self._items[row]
        self._render_table()
        self._stats.setText(f"共 {len(self._items)} 项")

    def _on_sort(self):
        """按文件名序号自动重排全部项。"""
        if not self._current_sid or not self._items:
            return
        self._items.sort(key=lambda it: extract_episode(
            it.get("filename") or it.get("name") or it["item_id"])[0])
        ordered = [it["item_id"] for it in self._items]
        if self._media_type == "video":
            from components.database.video import reorder_series
            reorder_series(self._current_sid, ordered)
        else:
            from components.database.image import reorder_series
            reorder_series(self._current_sid, ordered)
        self._render_table()
        self._stats.setText(f"共 {len(self._items)} 项 — 已排序")

    def _on_append(self):
        """搜索并追加新项到系列。"""
        if not self._current_sid:
            return
        dlg = _AppendDialog(self._media_type, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        added = 0
        for item_id in dlg.selected_ids():
            if self._media_type == "video":
                from components.database.video import add_to_series
                ok = add_to_series(self._current_sid, item_id)
            else:
                from components.database.image import add_to_series
                ok = add_to_series(self._current_sid, item_id)
            if ok:
                added += 1
        if added:
            self._load_items(self._current_sid)
            self._stats.setText(f"共 {len(self._items)} 项 — 新增 {added}")

    # ── styles ──

    def _input_style(self):
        return f"""QLineEdit {{ background:{C['card']}; border:1px solid {C['border']};
            border-radius:6px; padding:6px 10px; color:{C['text']}; font-size:13px; }}
            QLineEdit:focus {{ border-color:{C['scene_image']}; }}"""

    def _list_style(self):
        a = _parse_color(C["scene_image"])
        return f"""QListWidget {{ background:{C['card']}; border:1px solid {C['border']};
            border-radius:8px; color:{C['text']}; font-size:13px; outline:none; }}
            QListWidget::item {{ padding:8px 12px; border-radius:4px; }}
            QListWidget::item:selected {{ background:{a.format(0.2)}; color:{C['text']}; }}
            QListWidget::item:hover {{ background:{a.format(0.05)}; }}"""

    def _table_style(self):
        return f"""QTableWidget {{ background:{C['card']}; border:1px solid {C['border']};
            border-radius:8px; color:{C['text']}; font-size:13px; gridline-color:transparent; }}
            QTableWidget::item {{ padding:4px 8px; border-bottom:1px solid {C['border']}; }}
            QHeaderView::section {{ background:{C['card']}; color:{C['text_dim']}; border:none;
            border-bottom:1px solid {C['border']}; padding:6px 8px; font-weight:bold; font-size:12px; }}"""

    def _btn_style(self, accent=C["accent"]):
        a = _parse_color(accent)
        return f"""QPushButton {{ background:{a.format(0.15)}; border:1px solid {a.format(0.3)};
            border-radius:6px; padding:6px 14px; color:{accent}; font-size:13px; font-weight:bold; }}
            QPushButton:hover {{ background:{a.format(0.25)}; }}
            QPushButton:disabled {{ background:{a.format(0.05)}; border-color:{a.format(0.1)}; color:{C['text_dim']}; }}"""

    def _small_btn_style(self, accent=C["text_dim"]):
        a = _parse_color(accent)
        return f"""QPushButton {{ background:transparent; border:1px solid {a.format(0.2)};
            border-radius:4px; color:{accent}; font-size:11px; padding:0; }}
            QPushButton:hover {{ background:{a.format(0.15)}; }}"""

# ═══════════════════════════════════════════════════════════
# _AppendDialog — 搜索并追加视频/图集到系列
# ═══════════════════════════════════════════════════════════

class _AppendDialog(QDialog):
    """搜索并选择要追加到系列的项目。"""

    def __init__(self, media_type: str, parent=None):
        super().__init__(parent)
        self._media_type = media_type
        self._results: list[dict] = []
        self._checked: set[str] = set()
        self._setup_ui()
        self._do_search()

    def _setup_ui(self):
        self.setWindowTitle("追加到系列")
        self.setMinimumSize(500, 400)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # search bar
        sr = QHBoxLayout()
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText(
            "搜索文件名..." if self._media_type == "video" else "搜索图集名...")
        self._search_edit.setStyleSheet(
            f"QLineEdit {{ background:{C['card']}; border:1px solid {C['border']}; "
            f"border-radius:6px; padding:6px 10px; color:{C['text']}; font-size:13px; }}")
        self._search_edit.textChanged.connect(self._do_search)
        sr.addWidget(self._search_edit, 1)
        layout.addLayout(sr)

        # results table
        self._table = QTableWidget()
        self._table.setColumnCount(2)
        self._table.setHorizontalHeaderLabels(["名称", "信息"])
        self._table.setStyleSheet(
            f"QTableWidget {{ background:{C['card']}; border:1px solid {C['border']}; "
            f"border-radius:8px; color:{C['text']}; font-size:12px; gridline-color:transparent; }}"
            f"QTableWidget::item {{ padding:4px 8px; }}"
            f"QHeaderView::section {{ background:{C['card']}; color:{C['text_dim']}; "
            f"border:none; padding:6px 8px; font-weight:bold; }}")
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.MultiSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setShowGrid(False)
        layout.addWidget(self._table, 1)

        # buttons
        bl = QHBoxLayout()
        bl.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        bl.addWidget(cancel_btn)

        add_btn = QPushButton("追加")
        a = _parse_color(C["scene_image"])
        add_btn.setStyleSheet(
            f"QPushButton {{ background:{a.format(0.2)}; color:{C['scene_image']}; "
            f"border:1px solid {a.format(0.4)}; border-radius:6px; padding:6px 20px; "
            f"font-weight:bold; }}")
        add_btn.clicked.connect(self.accept)
        bl.addWidget(add_btn)
        layout.addLayout(bl)

    def _do_search(self, text=""):
        kw = self._search_edit.text().strip()
        if self._media_type == "video":
            from components.database.video import find
            items, _ = find(page=1, limit=500, search=kw, sort="newest")
            self._results = items
        else:
            from components.database.image import find_albums
            items, _ = find_albums(page=1, limit=500, search=kw, sort="newest")
            self._results = items

        self._table.setRowCount(len(self._results))
        for row, item in enumerate(self._results):
            if self._media_type == "video":
                name = os.path.basename(item["path"])
                ep, _ = extract_episode(name)
                display = f"第{ep}集  {name}" if ep > 0 else name
                info = f"{item.get('duration_min',0) or 0:.1f}分钟"
            else:
                name = item.get("name", "")
                ep, _ = extract_episode(name)
                display = f"第{ep}卷  {name}" if ep > 0 else name
                info = f"{item.get('image_count',0)}张"
            self._table.setItem(row, 0, QTableWidgetItem(display))
            self._table.setItem(row, 1, QTableWidgetItem(info))
            self._table.setRowHeight(row, 26)

    def selected_ids(self) -> list[str]:
        ids = []
        for idx in self._table.selectionModel().selectedRows():
            row = idx.row()
            if 0 <= row < len(self._results):
                ids.append(self._results[row]["id"])
        return ids
