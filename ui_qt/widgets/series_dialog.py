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

        batch_rename_btn = QPushButton("一键改名")
        batch_rename_btn.setStyleSheet(self._btn_style(C["scene_tag"]))
        batch_rename_btn.setToolTip("按当前顺序批量重命名为「系列名 - 第N集」")
        batch_rename_btn.clicked.connect(self._on_batch_rename)
        hdr.addWidget(batch_rename_btn)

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
        self._table.setColumnWidth(2, 90)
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
            self._table.setItem(row, 1, QTableWidgetItem(raw))

            ops = QWidget()
            ol = QHBoxLayout(ops)
            ol.setContentsMargins(0, 0, 0, 0)
            ol.setSpacing(2)
            # 位置输入框 — 直接改数字调整排序
            pos_inp = QLineEdit(str(row + 1))
            pos_inp.setFixedWidth(32)
            pos_inp.setAlignment(Qt.AlignCenter)
            pos_inp.setStyleSheet(
                f"QLineEdit {{ background:{C['card']}; border:1px solid {C['border']}; "
                f"border-radius:3px; padding:1px 2px; color:{C['text']}; font-size:11px; }}")
            pos_inp.editingFinished.connect(self._make_reorder_handler(row, pos_inp))
            ol.addWidget(pos_inp)
            rename_btn = QPushButton("✎")
            rename_btn.setFixedSize(22, 22)
            rename_btn.setStyleSheet(self._small_btn_style(C["scene_video"]))
            rename_btn.pressed.connect(self._make_rename_handler(row))
            ol.addWidget(rename_btn)
            unbind_btn = QPushButton("✕")
            unbind_btn.setFixedSize(22, 22)
            unbind_btn.setStyleSheet(self._small_btn_style(C["danger"]))
            unbind_btn.pressed.connect(self._make_unbind_handler(row))
            ol.addWidget(unbind_btn)
            self._table.setCellWidget(row, 2, ops)
            self._table.setRowHeight(row, 28)

    def _make_rename_handler(self, row: int):
        def handler():
            self._on_rename_item(row)
        return handler

    def _make_unbind_handler(self, row: int):
        def handler():
            self._unbind(row)
        return handler

    def _make_reorder_handler(self, row: int, inp):
        def handler():
            self._on_reorder(row, inp)
        return handler

    def _on_reorder(self, row: int, inp: QLineEdit):
        """手动改序号 → 确认 → 移动项到目标位置。"""
        try:
            target = int(inp.text().strip())
        except ValueError:
            inp.setText(str(row + 1))
            return
        target = max(1, min(target, len(self._items)))

        if target - 1 == row:
            return

        item = self._items[row]
        raw = item.get("filename") or item.get("name") or item["item_id"]
        r = QMessageBox.question(
            self, "调整排序",
            f"将「{raw}」\n从第 {row + 1} 位移到第 {target} 位？",
            QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            inp.setText(str(row + 1))
            return

        self._items.pop(row)
        self._items.insert(target - 1, item)

        ordered = [it["item_id"] for it in self._items]
        if self._media_type == "video":
            from components.database.video import reorder_series
            reorder_series(self._current_sid, ordered)
        else:
            from components.database.image import reorder_series
            reorder_series(self._current_sid, ordered)
        self._render_table()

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

    def _on_batch_rename(self):
        """按当前顺序一键重命名全部项: {系列名} - 第N集"""
        if not self._current_sid or not self._items:
            return

        # 获取系列名
        series_name = ""
        for i in range(self._series_list.count()):
            if self._series_list.item(i).data(Qt.UserRole) == self._current_sid:
                series_name = self._series_list.item(i).text().split("  (")[0]
                break
        if not series_name:
            return

        # 确认 + 模板输入
        template, ok = QInputDialog.getText(
            self, "一键重命名",
            f"将按当前顺序重命名全部 {len(self._items)} 项：\n\n"
            f"格式: 系列名 - 第N集\n\n可修改命名模板（N 为序号）：",
            text=f"{series_name} - 第N集")
        if not ok or not template.strip() or "N" not in template:
            return

        tpl = template.strip()
        ok_cnt = fail_cnt = 0
        for i, item in enumerate(self._items):
            ep = i + 1
            itype = item.get("item_type", self._media_type)
            new_base = tpl.replace("N", str(ep))

            if itype == "video":
                raw = item.get("filename", "")
                dot = raw.rfind(".")
                ext = raw[dot:] if dot > 0 else ".mp4"
                new_full = new_base + ext
            else:
                new_full = new_base

            try:
                from components.fileops.rename import rename_media
                ok, msg = rename_media(item["item_id"], itype, new_full)
                if ok:
                    ok_cnt += 1
                else:
                    fail_cnt += 1
            except Exception:
                fail_cnt += 1

        self._load_items(self._current_sid)
        self._stats.setText(f"已重命名 {ok_cnt} 项" + (f"，失败 {fail_cnt} 项" if fail_cnt else ""))

    def _on_append(self):
        """搜索 → 选择 → 确认位置 → 追加。"""
        if not self._current_sid:
            return

        # 第1步: 搜索并选择
        picker = _AppendDialog(self._media_type, self._items, self)
        if picker.exec() != QDialog.DialogCode.Accepted:
            return

        selected = picker.selected_items()
        if not selected:
            return

        # 第2步: 确认位置
        confirm = _AppendConfirmDialog(self._media_type, selected,
                                        self._items, self)
        if confirm.exec() != QDialog.DialogCode.Accepted:
            return

        # 按指定位置加入
        added = 0
        for item_id, sort_order in confirm.positions():
            if self._media_type == "video":
                from components.database.video import add_to_series
                ok = add_to_series(self._current_sid, item_id, sort_order)
            else:
                from components.database.image import add_to_series
                ok = add_to_series(self._current_sid, item_id, sort_order)
            if ok:
                added += 1

        if added:
            self._load_items(self._current_sid)
        self._stats.setText(f"共 {len(self._items)} 项" + (f" — 新增 {added}" if added else ""))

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
    """搜索 → 选文件 → 确认位置 → 追加。

    两步: ①搜索多选 ②确认弹窗指定每项的集数/位置（默认末尾）。
    """

    def __init__(self, media_type: str, current_items: list[dict], parent=None):
        super().__init__(parent)
        self._media_type = media_type
        self._results: list[dict] = []
        self._current_items = current_items  # 系列现有项，用于算默认位置
        self._setup_ui()
        self._do_search()

    def _setup_ui(self):
        self.setWindowTitle("追加到系列 — 第1步：搜索选择")
        self.setMinimumSize(500, 400)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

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

        bl = QHBoxLayout()
        bl.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        bl.addWidget(cancel_btn)
        next_btn = QPushButton("下一步 →")
        a = _parse_color(C["scene_image"])
        next_btn.setStyleSheet(
            f"QPushButton {{ background:{a.format(0.2)}; color:{C['scene_image']}; "
            f"border:1px solid {a.format(0.4)}; border-radius:6px; padding:6px 20px; "
            f"font-weight:bold; }}")
        next_btn.clicked.connect(self._on_next)
        bl.addWidget(next_btn)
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
                info = f"{item.get('duration_min',0) or 0:.1f}分钟"
            else:
                name = item.get("name", "")
                info = f"{item.get('image_count',0)}张"
            self._table.setItem(row, 0, QTableWidgetItem(name))
            self._table.setItem(row, 1, QTableWidgetItem(info))
            self._table.setRowHeight(row, 26)

    def _on_next(self):
        """选中项后关闭搜索对话框，由 _on_append 统一打开确认弹窗。"""
        selected = []
        for idx in self._table.selectionModel().selectedRows():
            row = idx.row()
            if 0 <= row < len(self._results):
                selected.append(self._results[row])
        if not selected:
            return
        self.accept()

    def selected_ids(self) -> list[str]:
        """返回选中的 item ID 列表。"""
        ids = []
        for idx in self._table.selectionModel().selectedRows():
            row = idx.row()
            if 0 <= row < len(self._results):
                ids.append(self._results[row]["id"])
        return ids

    def selected_items(self) -> list[dict]:
        """返回选中的完整 item 列表。"""
        items = []
        for idx in self._table.selectionModel().selectedRows():
            row = idx.row()
            if 0 <= row < len(self._results):
                items.append(self._results[row])
        return items


class _AppendConfirmDialog(QDialog):
    """确认追加位置弹窗 — 每项可指定集数，默认追加到末尾。"""

    def __init__(self, media_type: str, items: list[dict],
                 current_items: list[dict], parent=None):
        super().__init__(parent)
        self._media_type = media_type
        self._items = items
        self._current_items = current_items
        self._position_inputs: list[QLineEdit] = []
        self._setup_ui()

    def _setup_ui(self):
        self.setWindowTitle(f"追加到系列 — 第2步：确认位置 ({len(self._items)}项)")
        self.setMinimumSize(550, 350)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        hint = QLabel(
            "集数相同会按表格顺序插入，后面的自动后移。\n"
            "默认追加到末尾（自动递增）。")
        hint.setStyleSheet(f"color:{C['text_dim']}; font-size:11px;")
        layout.addWidget(hint)

        # 算默认起始位置：当前系列最大 sort_order + 1
        max_n = len(self._current_items)
        default_start = max_n + 1

        table = QTableWidget()
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(["名称", "信息", "集数/位置"])
        table.setStyleSheet(
            f"QTableWidget {{ background:{C['card']}; border:1px solid {C['border']}; "
            f"border-radius:8px; color:{C['text']}; font-size:12px; gridline-color:transparent; }}"
            f"QTableWidget::item {{ padding:4px 8px; }}"
            f"QHeaderView::section {{ background:{C['card']}; color:{C['text_dim']}; "
            f"border:none; padding:6px 8px; font-weight:bold; }}")
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        table.setColumnWidth(1, 100)
        table.setColumnWidth(2, 80)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        layout.addWidget(table, 1)

        table.setRowCount(len(self._items))
        for row, item in enumerate(self._items):
            if self._media_type == "video":
                name = os.path.basename(item["path"])
                ep, _ = extract_episode(name)
                info = f"{item.get('duration_min',0) or 0:.1f}分钟"
            else:
                name = item.get("name", "")
                ep, _ = extract_episode(name)
                info = f"{item.get('image_count',0)}张"
            table.setItem(row, 0, QTableWidgetItem(name))
            table.setItem(row, 1, QTableWidgetItem(info))

            # 集数输入框：用提取的序号，没有则默认末尾递增值
            pos_default = ep if ep > 0 else (default_start + row)
            inp = QLineEdit(str(pos_default))
            inp.setFixedWidth(60)
            inp.setStyleSheet(
                f"QLineEdit {{ background:{C['card']}; border:1px solid {C['border']}; "
                f"border-radius:4px; padding:2px 6px; color:{C['text']}; font-size:12px; }}")
            table.setCellWidget(row, 2, inp)
            self._position_inputs.append(inp)
            table.setRowHeight(row, 28)

        bl = QHBoxLayout()
        bl.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        bl.addWidget(cancel_btn)
        confirm_btn = QPushButton("确认追加")
        a = _parse_color(C["scene_image"])
        confirm_btn.setStyleSheet(
            f"QPushButton {{ background:{a.format(0.2)}; color:{C['scene_image']}; "
            f"border:1px solid {a.format(0.4)}; border-radius:6px; padding:6px 20px; "
            f"font-weight:bold; }}")
        confirm_btn.clicked.connect(self.accept)
        bl.addWidget(confirm_btn)
        layout.addLayout(bl)

    def positions(self) -> list[tuple[str, float]]:
        """返回 [(item_id, sort_order), ...]。"""
        result = []
        for row, item in enumerate(self._items):
            try:
                pos = float(self._position_inputs[row].text().strip())
            except ValueError:
                pos = float(len(self._current_items) + row + 1)
            result.append((item["id"], pos))
        return result
