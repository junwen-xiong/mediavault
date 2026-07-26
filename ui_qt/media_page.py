"""
媒体管理页 — 合并 manage_page + album_manage_page + series 功能。

通过顶部 ComboBox 切换视频/图集数据库，内嵌系列管理。
修复库和删除功能已移入 db_page，本页只管日常操作。
"""

import os, logging
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea,
    QPushButton, QLineEdit, QLabel,
    QDialog, QDialogButtonBox, QListWidget, QListWidgetItem,
    QTableWidget, QTableWidgetItem, QHeaderView, QSplitter,
    QAbstractItemView, QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer, QThread, Signal as QtSignal

_log = logging.getLogger("media_page")

from components import library
from components.tagger import merge_tags, tag_list
from ui_qt.styles import C, RGBA
from ui_qt.widgets.page_nav import PageNav
from ui_qt.widgets.tag_picker import TagPicker
from ui_qt.widgets.controls import StyledComboBox
from ui_qt.widgets.selection_bar import CheckManager, SelectionBar, CheckCell

PAGE_SIZE = 100


def _parse_color(hex_color: str) -> str:
    """将 #RRGGBB 转为 rgba 模板（{} 占位 alpha）。"""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {{}})"


# ── episode extract ──
import re
_EP_PATTERNS = [
    re.compile(r'第\s*(\d+)\s*[集话卷章节回]'),
    re.compile(r'[Ee][Pp]?\s*(\d+)'),
    re.compile(r'[\[\(（](\d+)[\]\)）]'),
    re.compile(r'^(\d+)[\.\-\s_]'),
    re.compile(r'[\.\-\s_](\d+)$'),
]

# 中文数字映射
_CN_NUM = {
    '零':0,'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10,
    '百':100,'千':1000,'万':10000,
}
_CN_EP = re.compile(r'第\s*([一二三四五六七八九十百千万零]+)\s*[集话卷章节回]')


def _cn_to_int(cn: str) -> int:
    """中文数字 → int，如 十二 → 12, 一百二十 → 120"""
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
    """从文件名抽取序号。支持阿拉伯数字 + 中文数字（一/二/三...）。"""
    base, ext = name, ""
    dot = name.rfind(".")
    if dot > 0 and dot > name.rfind("/") and dot > name.rfind("\\"):
        base, ext = name[:dot], name[dot:]

    # 先试中文数字: 第一集 / 第十二话
    m = _CN_EP.search(base)
    if m:
        num = _cn_to_int(m.group(1))
        title = _CN_EP.sub("", base).strip(" .-_（）()[]") + ext
        return num, title

    # 再试阿拉伯数字
    for pat in _EP_PATTERNS:
        m = pat.search(base)
        if m:
            num = int(m.group(1))
            title = pat.sub("", base).strip(" .-_（）()[]") + ext
            return num, title
    return 0, name


# ═══════════════════════════════════════════════════════════
# Series Management Dialog
# ═══════════════════════════════════════════════════════════

class SeriesDialog(QDialog):
    """系列管理弹窗 — 左侧系列列表 + 右侧内容。"""

    def __init__(self, media_type: str, parent=None):
        super().__init__(parent)
        self._media_type = media_type  # "video" | "image"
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

        # splitter
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)

        # left: series list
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

        # right: items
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
        self._table.setColumnWidth(2, 100)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setShowGrid(False)
        rl.addWidget(self._table, 1)

        splitter.addWidget(right)
        splitter.setSizes([200, 500])
        layout.addWidget(splitter, 1)

        # bottom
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

        old_selected_name = None
        if self._current_sid:
            for s in series:
                if s["id"] == self._current_sid:
                    old_selected_name = s["name"]
                    break

        self._series_list.blockSignals(True)
        self._series_list.clear()
        for s in series:
            label = f"{s['name']}  ({s['total']})"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, s["id"])
            self._series_list.addItem(item)
        self._series_list.blockSignals(False)

        if old_selected_name:
            for i in range(self._series_list.count()):
                if self._series_list.item(i).text().startswith(old_selected_name):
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
            # actions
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
                    name = self._series_list.item(i).text()
                    self._title.setText(name)
                    break

    def _on_new_series(self):
        from PySide6.QtWidgets import QInputDialog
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
        from PySide6.QtWidgets import QInputDialog
        new_name, ok = QInputDialog.getText(self, "重命名", "新名称：")
        if ok and new_name.strip():
            if self._media_type == "video":
                from components.database.video import rename_series
                rename_series(self._current_sid, new_name.strip())
            else:
                from components.database.image import rename_series
                rename_series(self._current_sid, new_name.strip())
            self._load_series()

    def _on_delete(self):
        if not self._current_sid:
            return
        from PySide6.QtWidgets import QMessageBox
        r = QMessageBox.question(
            self, "删除", f"删除系列及其所有绑定？", QMessageBox.Yes | QMessageBox.No)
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
# Main Page
# ═══════════════════════════════════════════════════════════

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
        self.search_field.textChanged.connect(self._on_search)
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

        self._series_remove_btn = QPushButton("从系列移除")
        self._series_remove_btn.clicked.connect(self._remove_from_series)
        action_row.addWidget(self._series_remove_btn)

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

        scroll = QScrollArea()
        scroll.setWidget(self._list_container)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"""
            QScrollArea {{ background:{C['card']}; border:1px solid {C['border']}; border-radius:8px; }}""")
        layout.addWidget(scroll, 1)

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
        self._refresh_series_filter()
        self.ft_lv1.blockSignals(True); self.ft_lv1.clear(); self.ft_lv1.addItem("全部")
        for k in self._tag_tree.keys():
            self.ft_lv1.addItem(k)
        self.ft_lv1.setCurrentText("全部"); self.ft_lv1.blockSignals(False)
        self.ft_lv2.blockSignals(True); self.ft_lv2.clear(); self.ft_lv2.addItem("全部")
        for t in sorted([t["name"] for t in tag_list() if t.get("count", 0) > 0]):
            self.ft_lv2.addItem(t)
        self.ft_lv2.setCurrentText("全部"); self.ft_lv2.blockSignals(False)
        self.ft_lv3.blockSignals(True); self.ft_lv3.clear(); self.ft_lv3.addItem("全部")
        self.ft_lv3.setCurrentText("全部"); self.ft_lv3.blockSignals(False)

    def _refresh_series_filter(self):
        if self._media_type == "video":
            from components.database.video import list_series
            self._series_list = list_series()
        else:
            from components.database.image import list_series
            self._series_list = list_series()
        self._series_filter.blockSignals(True)
        cur = self._series_filter.currentText()
        self._series_filter.clear()
        self._series_filter.addItem("全部系列")
        for s in self._series_list:
            self._series_filter.addItem(s["name"])
        idx = self._series_filter.findText(cur)
        self._series_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self._series_filter.blockSignals(False)

    def _on_type_switch(self, idx: int):
        self._media_type = "video" if idx == 0 else "image"
        if self._media_type == "video":
            self.search_mode.clear(); self.search_mode.addItems(["文件名", "标签"])
            self.search_field.setPlaceholderText("搜索文件名...")
        else:
            self.search_mode.clear(); self.search_mode.addItems(["名称", "标签"])
            self.search_field.setPlaceholderText("搜索图集名称...")
        self._entries = []; self._check_mgr.clear(); self._page = 0
        self._refresh_series_filter()
        self._start_async_load()

    def _start_async_load(self):
        if not library.current_id():
            self.st.setText("请先创建或选择一个库")
            self.st.setStyleSheet(f"color:{C['warn']}; font-size:12px;")
            return
        self.st.setText("加载中..."); self.st.setStyleSheet(f"color:{C['muted']}; font-size:12px;")

        media_type = self._media_type

        class _L(QThread):
            loaded = QtSignal(list)
            def run(self):
                if media_type == "video":
                    from components.database.video import find
                    self.loaded.emit(find(page=1, limit=999999, sort="newest")[0])
                else:
                    from components.database.image import find_albums
                    self.loaded.emit(find_albums(page=1, limit=999999, sort="newest")[0])

        self._loader = _L(self)
        self._loader.loaded.connect(self._on_loaded)
        self._loader.start()

    def _reload(self):
        media_type = self._media_type

        class _L(QThread):
            loaded = QtSignal(list)
            def run(self):
                if media_type == "video":
                    from components.database.video import find
                    self.loaded.emit(find(page=1, limit=999999, sort="newest")[0])
                else:
                    from components.database.image import find_albums
                    self.loaded.emit(find_albums(page=1, limit=999999, sort="newest")[0])

        self._loader = _L(self)
        self._loader.loaded.connect(self._on_loaded)
        self._loader.start()

    def _on_loaded(self, rows: list):
        self._entries = rows
        self._render()

    # ── filter ──

    def _filtered(self) -> list[dict]:
        entries = self._entries
        mode = self.search_mode.currentText()
        kw = self.search_field.text().strip().lower()

        if self._media_type == "video":
            if mode == "文件名" and kw:
                entries = [e for e in entries if kw in os.path.basename(e["path"]).lower()]
            elif mode == "标签":
                v1 = self.ft_lv1.currentText()
                if v1 and v1 != "全部":
                    entries = [e for e in entries if v1 in (e.get("tags") or [])]
        else:
            if mode == "名称" and kw:
                entries = [e for e in entries if kw in (e.get("name") or "").lower()]
            elif mode == "标签":
                v1 = self.ft_lv1.currentText()
                if v1 and v1 != "全部":
                    entries = [e for e in entries if v1 in (e.get("tags") or [])]

        # series filter
        sf = self._series_filter.currentText()
        if sf and sf != "全部系列":
            if self._media_type == "video":
                from components.database.series import get_item_series
                filtered = []
                for e in entries:
                    if sf in get_item_series(e["id"], "video"):
                        filtered.append(e)
                entries = filtered
            else:
                from components.database.series import get_item_series
                filtered = []
                for e in entries:
                    if sf in get_item_series(e["id"], "image"):
                        filtered.append(e)
                entries = filtered

        return entries

    def _on_search(self):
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

    # ── render ──

    def _render(self):
        self._clear_list()
        if not self._entries:
            el = QLabel("库为空，请先入库")
            el.setStyleSheet(f"color:{C['muted']}; font-size:12px;")
            self._list_layout.addWidget(el)
            self._page_nav.update_state(0, 1)
            self.st.setText("共 0 条 | 筛选 0 条")
            return

        entries = self._filtered()
        total = len(entries)
        tp = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        if self._page >= tp:
            self._page = max(0, tp - 1)
        start = self._page * PAGE_SIZE
        page_entries = entries[start:start + PAGE_SIZE]

        # 更新全选栏的筛选 ID 列表，确保全选只操作可见项
        self._sel_bar.set_filtered_ids([e["id"] for e in entries])
        checked_cnt = self._check_mgr.checked_count()
        kw = self.search_field.text().strip()

        parts = [f"共 {len(self._entries)} 条"]
        if kw:
            parts.append(f"搜索: {total} 条")
        parts.append(f"已选 {checked_cnt}")
        parts.append(f"第{self._page + 1}/{tp}页")
        tl = QLabel(" | ".join(parts))
        tl.setStyleSheet(f"color:{C['text_dim']}; font-size:12px;")
        self._list_layout.addWidget(tl)

        sep = QLabel(""); sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color:{C['border']};")
        self._list_layout.addWidget(sep)

        for e in page_entries:
            row = self._create_row(e) if self._media_type == "video" else self._create_image_row(e)
            self._list_layout.addWidget(row)

        self._list_layout.addStretch()
        self._page_nav.update_state(self._page, tp)
        self.st.setText(f"共 {len(self._entries)} 条 | 筛选 {total} 条")

    def _clear_list(self):
        while self._list_layout.count() > 0:
            w = self._list_layout.takeAt(0).widget()
            if w:
                w.blockSignals(True); w.deleteLater()

    def _create_row(self, entry: dict) -> QWidget:
        """视频行。"""
        row = QWidget(); row.setMinimumHeight(32)
        row.setStyleSheet("background-color:transparent;")
        lo = QHBoxLayout(row); lo.setContentsMargins(6, 4, 6, 4); lo.setSpacing(10)

        lo.addWidget(CheckCell(self._check_mgr, entry["id"]))

        exists = os.path.exists(entry["path"])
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

        play = QPushButton("播放"); play.setFixedWidth(45); play.setCursor(Qt.PointingHandCursor)
        play.setStyleSheet(f"QPushButton {{ background:transparent; border:none; color:{C['accent']}; font-size:11px; }} QPushButton:hover {{ color:{C['white']}; }}")
        play.clicked.connect(lambda checked=False, p=entry["path"]: os.startfile(p))
        lo.addWidget(play)

        edit = QPushButton("改"); edit.setFixedWidth(28); edit.setCursor(Qt.PointingHandCursor)
        edit.setStyleSheet(f"QPushButton {{ background:transparent; border:1px solid {C['border']}; color:{C['text']}; font-size:10px; border-radius:3px; }} QPushButton:hover {{ background:{C['card']}; border-color:{C['manage']}; color:{C['manage']}; }}")
        edit.clicked.connect(lambda checked=False, e=entry: self._edit_tags(e))
        lo.addWidget(edit)

        return row

    def _create_image_row(self, entry: dict) -> QWidget:
        """图集行。"""
        row = QWidget(); row.setMinimumHeight(32)
        row.setStyleSheet("background-color:transparent;")
        lo = QHBoxLayout(row); lo.setContentsMargins(6, 4, 6, 4); lo.setSpacing(10)

        lo.addWidget(CheckCell(self._check_mgr, entry["id"]))

        exists = os.path.isdir(entry["path"])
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

        preview = QPushButton("浏览"); preview.setFixedWidth(45); preview.setCursor(Qt.PointingHandCursor)
        preview.setStyleSheet(f"QPushButton {{ background:transparent; border:none; color:{C['accent']}; font-size:11px; }} QPushButton:hover {{ color:{C['white']}; }}")
        preview.clicked.connect(lambda checked=False, p=entry["path"]: os.startfile(p))
        lo.addWidget(preview)

        edit = QPushButton("改"); edit.setFixedWidth(28); edit.setCursor(Qt.PointingHandCursor)
        edit.setStyleSheet(f"QPushButton {{ background:transparent; border:1px solid {C['border']}; color:{C['text']}; font-size:10px; border-radius:3px; }} QPushButton:hover {{ background:{C['card']}; border-color:{C['manage']}; color:{C['manage']}; }}")
        edit.clicked.connect(lambda checked=False, e=entry: self._edit_tags(e))
        lo.addWidget(edit)

        return row

    # ── pagination ──

    def _go(self, page: int):
        self._page = page; self._render()

    # ── tag editing ──

    def _checked_entries(self):
        return [e for e in self._entries if self._check_mgr.is_checked(e["id"])]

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
        merge_tags(self._tag_tree, old, new)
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

        # 按文件名抽取的序号排序，确保系列内顺序正确
        checked.sort(key=lambda e: extract_episode(
            os.path.basename(e["path"]) if e.get("path") else (e.get("name") or e["id"]))[0])

        if self._media_type == "video":
            from components.database.video import create_series, add_to_series, list_series
            sid = None
            for s in list_series():
                if s["name"] == name:
                    sid = s["id"]; break
            if sid is None:
                sid = create_series(name)
            ok_cnt = 0
            for e in checked:
                if add_to_series(sid, e["id"]):
                    ok_cnt += 1
        else:
            from components.database.image import create_series, add_to_series, list_series
            sid = None
            for s in list_series():
                if s["name"] == name:
                    sid = s["id"]; break
            if sid is None:
                sid = create_series(name)
            ok_cnt = 0
            for e in checked:
                if add_to_series(sid, e["id"]):
                    ok_cnt += 1

        self._refresh_series_filter()
        self.st.setText(f"已加入 {ok_cnt} 项到「{name}」"); self.st.setStyleSheet(f"color:{C['accent']}; font-size:12px;")

    def _remove_from_series(self):
        checked = self._checked_entries()
        if not checked:
            self.st.setText("请先勾选项目!"); self.st.setStyleSheet(f"color:{C['danger']}; font-size:12px;"); return
        sf = self._series_filter.currentText()
        if not sf or sf == "全部系列":
            self.st.setText("请先在系列筛选里选择一个系列"); self.st.setStyleSheet(f"color:{C['danger']}; font-size:12px;"); return

        sid = None
        for s in self._series_list:
            if s["name"] == sf:
                sid = s["id"]; break
        if sid is None:
            return

        ok_cnt = 0
        if self._media_type == "video":
            from components.database.video import remove_from_series
            for e in checked:
                remove_from_series(sid, e["id"]); ok_cnt += 1
        else:
            from components.database.image import remove_from_series
            for e in checked:
                remove_from_series(sid, e["id"]); ok_cnt += 1

        self._refresh_series_filter()
        self.st.setText(f"已从「{sf}」移除 {ok_cnt} 项"); self.st.setStyleSheet(f"color:{C['accent']}; font-size:12px;")
        self._reload()

    def _manage_series(self):
        dlg = SeriesDialog(self._media_type, self)
        dlg.exec()
        self._refresh_series_filter()
        self._reload()
