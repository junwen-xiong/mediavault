"""
系列管理页 — 创建系列，绑定视频/图集，排序管理。
布局：左侧系列列表 + 右侧系列内容。
"""
import os, logging
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QListWidget, QListWidgetItem,
    QTableWidget, QTableWidgetItem, QPushButton, QLineEdit, QLabel,
    QHeaderView, QDialog, QDialogButtonBox, QMessageBox, QMenu,
    QAbstractItemView,
)
from PySide6.QtCore import Qt, Signal, QSize, QMimeData
from PySide6.QtGui import QIcon, QPixmap, QColor, QDrag

from ui.styles import C


class _DragTable(QTableWidget):
    """支持拖拽排序的表格。"""
    rowDropped = Signal(int, int)  # from_row, to_row

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self._drag_from = -1

    def dropEvent(self, event):
        if event.source() == self:
            target = self.indexAt(event.position().toPoint()).row()
            if target < 0:
                target = self.rowCount() - 1
            source = self.currentRow()
            if source >= 0 and target >= 0 and source != target:
                self.rowDropped.emit(source, target)
        event.ignore()

_log = logging.getLogger("series_page")

PAGE_SIZE = 100

# 文件名序号提取正则（按优先级）
import re
_EP_PATTERNS = [
    re.compile(r'第\s*(\d+)\s*[集话卷章节回]'),   # 第01集 / 第1话 / 第3卷
    re.compile(r'[Ee][Pp]?\s*(\d+)'),               # EP01 / E01
    re.compile(r'[\[\(（](\d+)[\]\)）]'),            # [01] / (01) / （01）
    re.compile(r'^(\d+)[\.\-\s_]'),                  # 01. / 01- / 01_ 开头
    re.compile(r'[\.\-\s_](\d+)$'),                  # .01 / -01 结尾
]


def extract_episode(name: str) -> tuple[int, str]:
    """从文件名抽取序号和标题。

    Returns: (序号, 标题) — 序号默认为 0（未识别时），标题为清理后的名称。
    """
    # 先去掉扩展名
    base, ext = name, ''
    dot = name.rfind('.')
    if dot > 0 and dot > name.rfind('/') and dot > name.rfind('\\'):
        base, ext = name[:dot], name[dot:]

    for pat in _EP_PATTERNS:
        m = pat.search(base)
        if m:
            num = int(m.group(1))
            # 去掉序号部分，留下标题
            title = pat.sub('', base).strip(' .-_（）()[]') + ext
            return num, title
    return 0, name


def _rgba(hex_color: str, alpha: float) -> str:
    """将 #RRGGBB 转为 rgba(r, g, b, alpha)。"""
    h = hex_color.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha})"


class SeriesPage(QWidget):
    """系列管理页面 — 双面板布局。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_series = ""
        self._all_items: list[dict] = []
        self._setup_ui()
        self._load_series_list()

    # ══════════════════════════════════════════════════════
    # UI 搭建
    # ══════════════════════════════════════════════════════

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # ── 标题 ──
        title = QLabel("系列管理")
        title.setStyleSheet(
            f"font-size: 18px; font-weight: bold; color: {C['text']}; "
            "padding: 12px 16px 4px 16px;")
        layout.addWidget(title)

        # ── 双面板 ──
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)

        # ── 左侧：系列列表 ──
        left = QWidget()
        left.setMinimumWidth(200)
        left.setMaximumWidth(320)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 8, 4, 8)
        ll.setSpacing(4)

        # 搜索
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("搜索系列...")
        self._search_edit.setStyleSheet(self._input_style())
        self._search_edit.textChanged.connect(self._on_search)
        ll.addWidget(self._search_edit)

        # 列表
        self._series_list = QListWidget()
        self._series_list.setStyleSheet(self._list_style())
        self._series_list.currentItemChanged.connect(self._on_series_selected)
        self._series_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self._series_list.customContextMenuRequested.connect(self._on_series_menu)
        ll.addWidget(self._series_list, 1)

        # 按钮行
        btn_row = QHBoxLayout()
        self._new_btn = QPushButton("＋ 新建")
        self._new_btn.setStyleSheet(self._btn_style(C["scene_image"]))
        self._new_btn.clicked.connect(self._on_new_series)
        btn_row.addWidget(self._new_btn)
        ll.addLayout(btn_row)

        splitter.addWidget(left)

        # ── 右侧：系列内容 ──
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 8, 12, 8)
        rl.setSpacing(6)

        # 系列标题行
        header_row = QHBoxLayout()
        self._series_title = QLabel("请选择一个系列")
        self._series_title.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {C['text']};")
        header_row.addWidget(self._series_title)

        self._rename_btn = QPushButton("重命名")
        self._rename_btn.setStyleSheet(self._btn_style(C["warn"]))
        self._rename_btn.clicked.connect(self._on_rename_series)
        self._rename_btn.setEnabled(False)
        header_row.addWidget(self._rename_btn)

        self._delete_series_btn = QPushButton("删除系列")
        self._delete_series_btn.setStyleSheet(self._btn_style(C["danger"]))
        self._delete_series_btn.clicked.connect(self._on_delete_series)
        self._delete_series_btn.setEnabled(False)
        header_row.addWidget(self._delete_series_btn)

        self._batch_rename_btn = QPushButton("一键重命名")
        self._batch_rename_btn.setStyleSheet(self._btn_style(C["scene_video"]))
        self._batch_rename_btn.clicked.connect(self._on_batch_rename)
        self._batch_rename_btn.setEnabled(False)
        header_row.addWidget(self._batch_rename_btn)

        header_row.addStretch()
        rl.addLayout(header_row)

        # 统计标签
        self._stats_label = QLabel("")
        self._stats_label.setStyleSheet(
            f"color: {C['text_dim']}; font-size: 12px; padding: 0 0 4px 0;")
        rl.addWidget(self._stats_label)

        # 内容表格（支持拖拽排序）
        self._table = _DragTable()
        self._table.setColumnCount(5)
        self._table.setHorizontalHeaderLabels(["#", "类型", "名称", "信息", "操作"])
        self._table.setStyleSheet(self._table_style())
        self._table.rowDropped.connect(self._on_row_dropped)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self._table.setColumnWidth(0, 40)
        self._table.setColumnWidth(1, 40)
        self._table.setColumnWidth(3, 120)
        self._table.setColumnWidth(4, 120)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setShowGrid(False)
        rl.addWidget(self._table, 1)

        # 绑定按钮
        action_row = QHBoxLayout()
        self._bind_btn = QPushButton("＋ 绑定视频/图集")
        self._bind_btn.setStyleSheet(self._btn_style(C["scene_image"]))
        self._bind_btn.clicked.connect(self._on_bind_items)
        self._bind_btn.setEnabled(False)
        action_row.addWidget(self._bind_btn)
        action_row.addStretch()
        rl.addLayout(action_row)

        splitter.addWidget(right)
        splitter.setSizes([240, 600])
        layout.addWidget(splitter, 1)

    # ══════════════════════════════════════════════════════
    # 数据加载
    # ══════════════════════════════════════════════════════

    def _load_series_list(self, search: str = ""):
        """加载系列列表到左侧 QListWidget。"""
        from components.database.series import list_all_series
        series_list = list_all_series()
        if search:
            search_lower = search.lower()
            series_list = [s for s in series_list if search_lower in s["name"].lower()]

        self._series_list.blockSignals(True)
        self._series_list.clear()
        for s in series_list:
            label = f"{s['name']}  ({s['total']})"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, s["name"])
            self._series_list.addItem(item)
        self._series_list.blockSignals(False)

        # 恢复选中
        if self._current_series:
            for i in range(self._series_list.count()):
                if self._series_list.item(i).data(Qt.UserRole) == self._current_series:
                    self._series_list.setCurrentRow(i)
                    break

    def _load_items(self, series_name: str):
        """加载系列内容到右侧表格。"""
        from components.database.series import get_series_items
        self._current_series = series_name
        self._series_title.setText(series_name)
        self._rename_btn.setEnabled(True)
        self._delete_series_btn.setEnabled(True)
        self._bind_btn.setEnabled(True)
        self._batch_rename_btn.setEnabled(True)

        self._all_items = get_series_items(series_name)

        video_count = sum(1 for it in self._all_items if it.get("item_type") == "video")
        image_count = len(self._all_items) - video_count
        self._stats_label.setText(
            f"共 {len(self._all_items)} 项 — 视频 {video_count} · 图集 {image_count}")

        self._render_table()

    def _render_table(self):
        """渲染右侧表格。"""
        self._table.setRowCount(len(self._all_items))
        for row, item in enumerate(self._all_items):
            # 序号
            self._set_cell(row, 0, str(row + 1))

            # 类型图标
            if item.get("item_type") == "video":
                self._set_cell(row, 1, "▶", C["scene_video"])
            else:
                self._set_cell(row, 1, "▦", C["scene_image"])

            # 名称 — 抽取序号+标题显示
            raw_name = item.get("filename") or item.get("name") or item["item_id"]
            ep_num, clean = extract_episode(raw_name)
            if ep_num > 0:
                display_name = f"第{ep_num}集  {clean}"
            else:
                display_name = clean
            self._set_cell(row, 2, display_name)

            # 信息
            if item.get("item_type") == "video":
                dur = item.get("duration_min", 0) or 0
                sz = (item.get("file_size", 0) or 0) / (1024 * 1024)
                info = f"{dur:.1f}分钟 · {sz:.0f}MB"
            else:
                cnt = item.get("image_count", 0) or 0
                sz = (item.get("file_size", 0) or 0) / (1024 * 1024)
                info = f"{cnt}张 · {sz:.0f}MB"
            self._set_cell(row, 3, info)

            # 操作按钮
            ops = QWidget()
            ops_layout = QHBoxLayout(ops)
            ops_layout.setContentsMargins(0, 0, 0, 0)
            ops_layout.setSpacing(2)

            iid = item["item_id"]
            itype = item.get("item_type", "video")

            up_btn = QPushButton("↑")
            up_btn.setFixedSize(24, 24)
            up_btn.setStyleSheet(self._small_btn_style())
            up_btn.clicked.connect(lambda checked, rid=iid: self._move_by_id(rid, -1))
            ops_layout.addWidget(up_btn)

            down_btn = QPushButton("↓")
            down_btn.setFixedSize(24, 24)
            down_btn.setStyleSheet(self._small_btn_style())
            down_btn.clicked.connect(lambda checked, rid=iid: self._move_by_id(rid, 1))
            ops_layout.addWidget(down_btn)

            rename_btn = QPushButton("✎")
            rename_btn.setFixedSize(24, 24)
            rename_btn.setStyleSheet(self._small_btn_style(C["scene_video"]))
            rename_btn.clicked.connect(lambda checked, rid=iid: self._rename_by_id(rid))
            ops_layout.addWidget(rename_btn)

            unbind_btn = QPushButton("✕")
            unbind_btn.setFixedSize(24, 24)
            unbind_btn.setStyleSheet(self._small_btn_style(C["danger"]))
            unbind_btn.clicked.connect(lambda checked, rid=iid: self._unbind_by_id(rid))
            ops_layout.addWidget(unbind_btn)

            self._table.setCellWidget(row, 4, ops)
            self._table.setRowHeight(row, 32)

    def _set_cell(self, row: int, col: int, text: str, color: str = ""):
        """Set a simple text cell."""
        item = QTableWidgetItem(text)
        if color:
            item.setForeground(QColor(color))
        self._table.setItem(row, col, item)

    # ══════════════════════════════════════════════════════
    # 操作
    # ══════════════════════════════════════════════════════

    def _on_search(self, text: str):
        self._load_series_list(text)

    def _on_series_selected(self, current, previous):
        if current is None:
            return
        name = current.data(Qt.UserRole)
        if name:
            self._load_items(name)

    def _on_new_series(self):
        """新建系列。"""
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(
            self, "新建系列", "系列名称：",
            QLineEdit.Normal, "")
        if ok and name.strip():
            name = name.strip()
            # 直接设为当前系列（空系列无绑定项，list_all_series 查不到）
            self._current_series = name
            self._series_title.setText(name)
            self._all_items = []
            self._table.setRowCount(0)
            self._stats_label.setText("暂无内容 — 点击下方按钮绑定视频/图集")
            self._rename_btn.setEnabled(True)
            self._delete_series_btn.setEnabled(True)
            self._bind_btn.setEnabled(True)
            self._batch_rename_btn.setEnabled(True)
            # 刷新左侧列表（空系列不显示，绑定后会自动出现）
            self._load_series_list()

    def _on_rename_series(self):
        """重命名系列。"""
        from PySide6.QtWidgets import QInputDialog
        old_name = self._current_series
        new_name, ok = QInputDialog.getText(
            self, "重命名系列", "新名称：",
            QLineEdit.Normal, old_name)
        if ok and new_name.strip() and new_name.strip() != old_name:
            from components.database.series import rename_series
            if rename_series(old_name, new_name.strip()):
                self._current_series = new_name.strip()
                self._load_series_list()
                self._select_series(new_name.strip())

    def _on_delete_series(self):
        """删除系列。"""
        from ui.widgets.confirm_dialog import show_confirm
        name = self._current_series
        if not name:
            return

        def do_delete():
            from components.database.series import delete_series
            delete_series(name)
            self._current_series = ""
            self._all_items = []
            self._table.setRowCount(0)
            self._series_title.setText("请选择一个系列")
            self._stats_label.setText("")
            self._rename_btn.setEnabled(False)
            self._delete_series_btn.setEnabled(False)
            self._bind_btn.setEnabled(False)
            self._batch_rename_btn.setEnabled(False)
            self._load_series_list()

        show_confirm(self, f"删除系列「{name}」",
                     f"将移除所有 {len(self._all_items)} 项绑定，不可恢复。",
                     do_delete)

    def _on_bind_items(self):
        """弹出绑定对话框。"""
        if not self._current_series:
            return
        dlg = BindDialog(self._current_series, self)
        if dlg.exec() == QDialog.Accepted:
            self._load_series_list()          # 刷新左侧（新增系列现在有数据了）
            self._load_items(self._current_series)

    def _find_row(self, item_id: str) -> int:
        """按 item_id 查找当前行号，未找到返回 -1。"""
        for i, it in enumerate(self._all_items):
            if it.get("item_id") == item_id:
                return i
        return -1

    def _move_by_id(self, item_id: str, direction: int):
        row = self._find_row(item_id)
        if row < 0:
            return
        self._move_item(row, direction)

    def _rename_by_id(self, item_id: str):
        row = self._find_row(item_id)
        if row < 0:
            return
        self._rename_item(row)

    def _unbind_by_id(self, item_id: str):
        row = self._find_row(item_id)
        if row < 0:
            return
        self._unbind_item(row)

    def _on_row_dropped(self, from_row: int, to_row: int):
        """拖拽排序：移动行并更新数据库。"""
        if from_row < 0 or from_row >= len(self._all_items):
            return
        if to_row < 0 or to_row >= len(self._all_items):
            return
        # 移动 _all_items
        item = self._all_items.pop(from_row)
        self._all_items.insert(to_row, item)
        # 更新数据库 sort_order
        from components.database.series import update_sort
        for i, it in enumerate(self._all_items):
            update_sort(self._current_series, it["item_id"], i + 1,
                        it.get("item_type", "video"))
        self._render_table()

    def _move_item(self, row: int, direction: int):
        """上移/下移一项。"""
        from components.database.series import update_sort
        new_row = row + direction
        if new_row < 0 or new_row >= len(self._all_items):
            return
        # 交换列表中的位置
        self._all_items[row], self._all_items[new_row] = \
            self._all_items[new_row], self._all_items[row]
        # 更新 sort_order
        for i, item in enumerate(self._all_items):
            update_sort(self._current_series, item["item_id"], i + 1,
                        item.get("item_type", "video"))
        self._render_table()

    def _rename_item(self, row: int):
        """重命名单项文件/文件夹。"""
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        if row < 0 or row >= len(self._all_items):
            return
        item = self._all_items[row]
        itype = item.get("item_type", "video")
        raw_name = item.get("filename") or item.get("name") or item["item_id"]

        if itype == "video":
            old_name = raw_name
            dot = old_name.rfind('.')
            if dot > 0:
                name_noext, ext = old_name[:dot], old_name[dot:]
            else:
                name_noext, ext = old_name, ''
            new_name, ok = QInputDialog.getText(
                self, "重命名", f"当前: {old_name}\n新名称:", text=name_noext)
            if not ok or not new_name.strip():
                return
            new_full = new_name.strip() + ext
        else:
            new_name, ok = QInputDialog.getText(
                self, "重命名", f"当前文件夹: {raw_name}\n新名称:", text=raw_name)
            if not ok or not new_name.strip():
                return
            new_full = new_name.strip()

        try:
            from components.fileops.rename import rename_media
            ok, msg = rename_media(item["item_id"], itype, new_full)
            if ok:
                self._load_items(self._current_series)
            else:
                QMessageBox.warning(self, "重命名失败", msg)
        except Exception as e:
            _log.error("rename_item failed: %s", e, exc_info=True)
            QMessageBox.critical(self, "错误", f"重命名异常: {e}")

    def _unbind_item(self, row: int):
        """解绑单项。"""
        if row < 0 or row >= len(self._all_items):
            return
        item = self._all_items[row]
        from components.database.series import remove_from_series
        remove_from_series(item["item_id"], self._current_series,
                          item.get("item_type", "video"))
        del self._all_items[row]
        # 重排剩余项
        from components.database.series import update_sort
        for i, it in enumerate(self._all_items):
            update_sort(self._current_series, it["item_id"], i + 1,
                        it.get("item_type", "video"))
        self._load_series_list()  # 刷新左侧计数
        self._render_table()
        if self._all_items:
            self._stats_label.setText(f"共 {len(self._all_items)} 项")
        else:
            self._stats_label.setText("暂无内容 — 点击下方按钮绑定视频/图集")

    def _on_batch_rename(self):
        """一键按顺序重命名系列内所有项。

        格式: {系列名} - 第{序号}集{ext}
        """
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        from components.fileops.rename import rename_media

        if not self._all_items:
            QMessageBox.information(self, "提示", "系列中没有内容")
            return

        name = self._current_series
        total = len(self._all_items)
        # 确认
        fmt, ok = QInputDialog.getText(
            self, "一键重命名",
            f"将按顺序重命名全部 {total} 项：\n\n"
            f"格式: {name} - 第N集\n\n"
            f"可修改命名模板（{name} 和 N 为变量）：",
            text=f"{name} - 第N集")
        if not ok or not fmt.strip():
            return
        template = fmt.strip()
        if 'N' not in template:
            QMessageBox.warning(self, "格式错误", "模板必须包含 N（序号占位符）")
            return

        ok_count = fail_count = 0
        for i, item in enumerate(self._all_items):
            ep = i + 1
            itype = item.get("item_type", "video")
            new_base = template.replace('N', str(ep))

            if itype == "video":
                # 保留原扩展名
                raw = item.get("filename", "")
                dot = raw.rfind('.')
                ext = raw[dot:] if dot > 0 else '.mp4'
                new_full = new_base + ext
            else:
                new_full = new_base

            success, msg = rename_media(item["item_id"], itype, new_full)
            if success:
                ok_count += 1
            else:
                fail_count += 1
                _log.warning("重命名失败: %s → %s (%s)", item["item_id"], new_full, msg)

        self._load_items(self._current_series)
        if fail_count == 0:
            self._stats_label.setText(f"已重命名 {ok_count} 项")
        else:
            QMessageBox.warning(
                self, "完成", f"成功 {ok_count} 项，失败 {fail_count} 项")

    def _on_series_menu(self, pos):
        """右键菜单。"""
        item = self._series_list.itemAt(pos)
        if not item:
            return
        menu = QMenu(self)
        menu.addAction("重命名", lambda: self._on_rename_series())
        menu.addAction("删除", lambda: self._on_delete_series())
        menu.exec(self._series_list.mapToGlobal(pos))

    def _select_series(self, name: str):
        """选中指定系列名。"""
        for i in range(self._series_list.count()):
            if self._series_list.item(i).data(Qt.UserRole) == name:
                self._series_list.setCurrentRow(i)
                break

    # ══════════════════════════════════════════════════════
    # 样式
    # ══════════════════════════════════════════════════════

    def _input_style(self):
        return f"""
            QLineEdit {{
                background: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 6px;
                padding: 6px 10px;
                color: {C['text']};
                font-size: 13px;
            }}
            QLineEdit:focus {{ border-color: {C['scene_image']}; }}
        """

    def _list_style(self):
        return f"""
            QListWidget {{
                background: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 8px;
                color: {C['text']};
                font-size: 13px;
                outline: none;
            }}
            QListWidget::item {{
                padding: 8px 12px;
                border-radius: 4px;
            }}
            QListWidget::item:selected {{
                background: {_rgba(C['scene_image'], 0.2)};
                color: {C['text']};
            }}
            QListWidget::item:hover {{
                background: {_rgba(C['text'], 0.05)};
            }}
        """

    def _table_style(self):
        return f"""
            QTableWidget {{
                background: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 8px;
                color: {C['text']};
                font-size: 13px;
                gridline-color: transparent;
            }}
            QTableWidget::item {{
                padding: 4px 8px;
                border-bottom: 1px solid {C['border']};
            }}
            QHeaderView::section {{
                background: {C['card']};
                color: {C['text_dim']};
                border: none;
                border-bottom: 1px solid {C['border']};
                padding: 6px 8px;
                font-weight: bold;
                font-size: 12px;
            }}
        """

    def _btn_style(self, accent: str = C["accent"]):
        return f"""
            QPushButton {{
                background: {_rgba(accent, 0.15)};
                border: 1px solid {_rgba(accent, 0.3)};
                border-radius: 6px;
                padding: 6px 14px;
                color: {accent};
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background: {_rgba(accent, 0.25)};
            }}
            QPushButton:pressed {{
                background: {_rgba(accent, 0.35)};
            }}
            QPushButton:disabled {{
                background: {_rgba(C['text_dim'], 0.1)};
                border-color: {_rgba(C['text_dim'], 0.15)};
                color: {C['text_dim']};
            }}
        """

    def _small_btn_style(self, accent: str = C["text_dim"]):
        return f"""
            QPushButton {{
                background: transparent;
                border: 1px solid {_rgba(accent, 0.2)};
                border-radius: 4px;
                color: {accent};
                font-size: 11px;
                padding: 0;
            }}
            QPushButton:hover {{
                background: {_rgba(accent, 0.15)};
            }}
        """


# ═══════════════════════════════════════════════════════════════
# 绑定对话框
# ═══════════════════════════════════════════════════════════════

class BindDialog(QDialog):
    """搜索并绑定视频/图集到系列。"""

    def __init__(self, series_name: str, parent=None):
        super().__init__(parent)
        self._series_name = series_name
        self._selected: list[tuple[str, str]] = []
        self.setWindowTitle(f"绑定到「{series_name}」")
        self.setMinimumSize(600, 480)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        # 搜索行
        search_row = QHBoxLayout()
        self._type_combo = None

        type_row = QHBoxLayout()
        self._video_btn = QPushButton("视频")
        self._video_btn.setCheckable(True)
        self._video_btn.setChecked(True)
        self._video_btn.setStyleSheet(self._toggle_style())
        self._video_btn.clicked.connect(lambda: self._switch_type("video"))
        type_row.addWidget(self._video_btn)

        self._image_btn = QPushButton("图集")
        self._image_btn.setCheckable(True)
        self._image_btn.setStyleSheet(self._toggle_style())
        self._image_btn.clicked.connect(lambda: self._switch_type("image"))
        type_row.addWidget(self._image_btn)
        type_row.addStretch()
        search_row.addLayout(type_row)

        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("搜索文件名/名称...")
        self._search_edit.setStyleSheet(f"""
            QLineEdit {{
                background: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 6px;
                padding: 6px 10px;
                color: {C['text']};
                font-size: 13px;
            }}
            QLineEdit:focus {{ border-color: {C['scene_image']}; }}
        """)
        self._search_edit.textChanged.connect(self._on_search)
        search_row.addWidget(self._search_edit, 1)
        layout.addLayout(search_row)

        # 结果表格
        self._table = QTableWidget()
        self._table.setColumnCount(2)
        self._table.setHorizontalHeaderLabels(["名称", "信息"])
        self._table.setStyleSheet(f"""
            QTableWidget {{
                background: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 8px;
                color: {C['text']};
                font-size: 12px;
            }}
            QTableWidget::item {{
                padding: 4px 8px;
            }}
            QHeaderView::section {{
                background: {C['card']};
                color: {C['text_dim']};
                border: none;
                border-bottom: 1px solid {C['border']};
                padding: 6px 8px;
                font-weight: bold;
            }}
        """)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.MultiSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setShowGrid(False)
        layout.addWidget(self._table, 1)

        # 按钮
        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        ok_btn = btn_box.button(QDialogButtonBox.Ok)
        ok_btn.setText("绑定")
        ok_btn.setStyleSheet(
            f"background: {_rgba(C['scene_image'], 0.2)}; "
            f"color: {C['scene_image']}; "
            f"border: 1px solid {_rgba(C['scene_image'], 0.4)}; "
            "border-radius: 6px; padding: 6px 20px; font-weight: bold;")
        layout.addWidget(btn_box)

        self._item_type = "video"
        self._do_search()

    def _switch_type(self, item_type: str):
        self._item_type = item_type
        self._video_btn.setChecked(item_type == "video")
        self._image_btn.setChecked(item_type == "image")
        self._do_search()

    def _on_search(self, text: str):
        self._do_search()

    def _do_search(self):
        from components.database.series import search_items
        items, total = search_items(
            self._item_type, self._search_edit.text().strip(), limit=200)
        self._table.setRowCount(len(items))
        for row, item in enumerate(items):
            # 名称 — 尝试抽取序号
            raw_name = item.get("filename") or item.get("name") or item["id"]
            ep_num, clean_name = extract_episode(raw_name)
            display = f"#{ep_num}  {clean_name}" if ep_num > 0 else clean_name
            name_item = QTableWidgetItem(display)
            name_item.setData(Qt.UserRole, (item["id"], item["item_type"], ep_num))
            self._table.setItem(row, 0, name_item)

            # 信息
            if item["item_type"] == "video":
                dur = item.get("duration_min", 0) or 0
                sz = (item.get("file_size", 0) or 0) / (1024 * 1024)
                info = f"{dur:.1f}分钟 · {sz:.0f}MB"
            else:
                cnt = item.get("image_count", 0) or 0
                sz = (item.get("file_size", 0) or 0) / (1024 * 1024)
                info = f"{cnt}张 · {sz:.0f}MB"
            self._table.setItem(row, 1, QTableWidgetItem(info))
            self._table.setRowHeight(row, 28)

    def _on_accept(self):
        """执行绑定。"""
        selected_rows = set()
        for idx in self._table.selectedIndexes():
            selected_rows.add(idx.row())

        items = []
        for row in selected_rows:
            data = self._table.item(row, 0).data(Qt.UserRole)
            if data:
                items.append(data)  # (item_id, item_type, episode_num)

        if not items:
            QMessageBox.information(self, "提示", "请先选择要绑定的项目")
            return

        # 按抽取的序号排序（同号按名称）
        items.sort(key=lambda x: (x[2], x[0]) if len(x) > 2 else (0, x[0]))

        from components.database.series import add_batch_to_series
        ok = add_batch_to_series(self._series_name,
                                 [(iid, itype) for iid, itype, *_ in items])
        self.accept()

    def _toggle_style(self):
        return f"""
            QPushButton {{
                background: transparent;
                border: 1px solid {C['border']};
                border-radius: 6px;
                padding: 6px 16px;
                color: {C['text_dim']};
                font-size: 13px;
            }}
            QPushButton:checked {{
                background: {_rgba(C['scene_image'], 0.2)};
                border-color: {C['scene_image']};
                color: {C['scene_image']};
                font-weight: bold;
            }}
            QPushButton:hover {{ border-color: {C['text_dim']}; }}
        """
