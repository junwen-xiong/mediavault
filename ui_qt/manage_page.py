"""管理页面 — Qt6 (PySide6) 实现，替代 ui/manage_page.py (Flet)

功能概述:
  1. 显示媒体库中所有记录的列表（分页，每页 100 条）
  2. 两种搜索/筛选模式：
     - 「文件名」模式：按文件名关键词模糊搜索
     - 「标签」模式：通过三级下拉框（喜好、类型、制作）筛选记录
  3. 单条记录标签编辑：打开级联标签选择弹窗，修改后自动更新数据库
     并移动文件到新的标签目录下
  4. 批量标签编辑：勾选多条记录后统一修改标签，自动重检测时长并移动文件

设计要点:
  - 数据通过 core.database.find() 读取
  - 每次修改标签后自动移动文件到 library/视频/<新标签>/ 目录下
  - 分页、全选/取消全选等基本操作
  - core/ 模块零改动，仅依赖公开 API
"""

import os
import json
import shutil
import logging

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea,
    QPushButton, QComboBox, QLineEdit, QLabel, QCheckBox,
    QDialog, QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer, QThread, Signal as QtSignal

_log = logging.getLogger("manage")

from components.database.video import _connect, find
from components import library
from components.tagger import load_tree, load_duration
from components.video.scanner import get_video_duration
from ui_qt.styles import C
from ui_qt.widgets.page_nav import PageNav
from ui_qt.widgets.tag_picker import TagPicker
from ui_qt.widgets.controls import StyledComboBox


class ManagePage(QWidget):
    """媒体管理页面 — 浏览、搜索、筛选、修改媒体库记录标签

    状态变量:
        _root (str): 媒体库根目录路径，从 library.current() 获取
        _entries (list[dict]): 数据库所有记录，每项包含:
            id, path, hash, tags (JSON), tag1~tag4, duration_min, file_size, thumb
        _checks (dict[str, bool]): 记录 id -> 勾选状态
        _page (int): 当前分页页码
        _tag_tree (dict): 三级标签树结构，从配置加载
        _dur_config (dict): 时长阈值配置
    """

    PAGE_SIZE = 100

    def __init__(self, parent=None):
        """初始化管理页面：加载偏好设置、构建 UI 控件"""
        super().__init__(parent)
        self._root = library.current()["path"]
        self._entries: list[dict] = []
        self._checks: dict[str, bool] = {}
        self._page = 0
        self._tag_tree: dict = {}
        self._dur_config: dict = {}

        self._init_ui()
        self._init_config()
        # 异步加载数据，避免主线程卡死
        QTimer.singleShot(50, self._start_async_load)

    # ── UI 构建 ─────────────────────────────────────────────

    def _init_ui(self):
        """构建页面主布局

        包含: 标题、搜索/筛选行、操作按钮行、记录列表滚动区、分页导航行
        """
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(6)
        main_layout.setAlignment(Qt.AlignTop)

        # ── 标题 ──
        title = QLabel("媒体管理")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['manage']};")
        main_layout.addWidget(title)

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
        self.search_field.textChanged.connect(self._on_search)
        filter_row.addWidget(self.search_field)

        self.ft_lv1 = StyledComboBox()
        self.ft_lv1.addItem("全部")
        self.ft_lv1.setFixedWidth(140)
        self.ft_lv1.currentTextChanged.connect(self._on_search_filter)
        self.ft_lv1.setVisible(False)
        filter_row.addWidget(self.ft_lv1)

        self.ft_lv2 = StyledComboBox()
        self.ft_lv2.addItem("全部")
        self.ft_lv2.setFixedWidth(140)
        self.ft_lv2.currentTextChanged.connect(self._on_search_filter)
        self.ft_lv2.setVisible(False)
        filter_row.addWidget(self.ft_lv2)

        self.ft_lv3 = StyledComboBox()
        self.ft_lv3.addItem("全部")
        self.ft_lv3.setFixedWidth(160)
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
        self.st.setStyleSheet("font-size: 12px; color: grey;")
        bottom_row.addWidget(self.st)

        bottom_row.addStretch()
        main_layout.addLayout(bottom_row)

    # ── 配置加载 ────────────────────────────────────────────

    def _init_config(self):
        """加载标签树和时长配置，填充筛选下拉框。"""
        self._tag_tree = load_tree()
        self._dur_config = load_duration()
        tree = self._tag_tree

        # 填充第一级下拉
        self.ft_lv1.blockSignals(True)
        self.ft_lv1.clear()
        self.ft_lv1.addItem("全部")
        for k in tree.keys():
            self.ft_lv1.addItem(k)
        self.ft_lv1.setCurrentText("全部")
        self.ft_lv1.blockSignals(False)

        # 收集所有二级和三级标签（跨一级标签去重）
        all_types: set[str] = set()
        all_methods: set[str] = set()
        for types in tree.values():
            for t, methods in types.items():
                all_types.add(t)
                for m in methods:
                    all_methods.add(m)

        # 填充第二级下拉
        self.ft_lv2.blockSignals(True)
        self.ft_lv2.clear()
        self.ft_lv2.addItem("全部")
        for k in sorted(all_types):
            self.ft_lv2.addItem(k)
        self.ft_lv2.setCurrentText("全部")
        self.ft_lv2.blockSignals(False)

        # 填充第三级下拉
        self.ft_lv3.blockSignals(True)
        self.ft_lv3.clear()
        self.ft_lv3.addItem("全部")
        for k in sorted(all_methods):
            self.ft_lv3.addItem(k)
        self.ft_lv3.setCurrentText("全部")
        self.ft_lv3.blockSignals(False)

    # ── 数据加载 ────────────────────────────────────────────

    def _start_async_load(self):
        """启动后台线程加载数据，UI 立即响应"""
        self.st.setText("加载中...")
        self.st.setStyleSheet("color: grey; font-size: 12px;")

        class _Loader(QThread):
            loaded = QtSignal(list)
            def run(self): self.loaded.emit(find(page=1, limit=999999, sort="newest")[0])

        self._loader = _Loader(self)
        self._loader.loaded.connect(self._on_data_loaded)
        self._loader.start()

    def _reload(self):
        """静默后台重新加载（用于标签修改后刷新）"""
        class _Loader(QThread):
            loaded = QtSignal(list)
            def run(self): self.loaded.emit(find(page=1, limit=999999, sort="newest")[0])

        self._loader = _Loader(self)
        self._loader.loaded.connect(self._on_data_loaded)
        self._loader.start()

    def _on_data_loaded(self, rows: list):
        self._entries = rows
        _log.info("加载 %d 条记录", len(self._entries))
        for e in self._entries:
            if e["id"] not in self._checks:
                self._checks[e["id"]] = False
        self._render()

    # ── 筛选 ────────────────────────────────────────────────

    def _filtered(self) -> list[dict]:
        """根据当前搜索/筛选条件过滤记录

        两种模式:
          - 「文件名」: 按文件名关键词（大小写不敏感）模糊匹配
          - 「标签」: 按三个标签下拉框的值精确匹配数据库的 tag1/tag2/tag3 列

        Returns:
            list[dict]: 过滤后的记录列表
        """
        entries = self._entries
        mode = self.search_mode.currentText()
        if mode == "文件名":
            kw = self.search_field.text().strip().lower()
            if kw:
                entries = [
                    e for e in entries
                    if kw in os.path.basename(e["path"]).lower()
                ]
        else:
            # 标签模式下逐层筛选
            v1 = self.ft_lv1.currentText()
            v2 = self.ft_lv2.currentText()
            v3 = self.ft_lv3.currentText()
            for lv, col in [(v1, "tag1"), (v2, "tag2"), (v3, "tag3")]:
                if lv and lv != "全部":
                    entries = [
                        e for e in entries if (e.get(col) or "") == lv
                    ]
        return entries

    def _on_search(self):
        """文件名搜索输入变更回调：重置到第一页并重新渲染"""
        self._page = 0
        self._render()

    def _on_search_filter(self):
        """标签筛选下拉变更回调：重置到第一页并重新渲染

        与 _on_search 功能相同但连接的是标签下拉框，
        信号签名兼容 currentTextChanged(str) 和 textChanged(str)。
        """
        self._page = 0
        self._render()

    def _on_mode_change(self, text: str):
        """搜索模式切换回调：显示/隐藏对应的筛选控件

        「文件名」模式: 显示输入框，隐藏标签下拉
        「标签」模式: 隐藏输入框，显示标签下拉
        """
        is_tag = text == "标签"
        self.search_field.setVisible(not is_tag)
        self.ft_lv1.setVisible(is_tag)
        self.ft_lv2.setVisible(is_tag)
        self.ft_lv3.setVisible(is_tag)

    def _clear_filter(self):
        """清除所有筛选条件：清空搜索框、重置标签下拉为「全部」、重置到第一页"""
        # 临时阻断信号避免触发 _on_search/_on_search_filter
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
        """渲染记录列表（分页）"""
        self._clear_list()

        if not self._entries:
            empty_label = QLabel("库为空，请先入库")
            empty_label.setStyleSheet("color: grey; font-size: 12px;")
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

        # 标题行（统计信息）
        parts = [f"共 {len(self._entries)} 条"]
        if kw:
            parts.append(f"搜索: {total} 条")
        parts.append(f"已选 {checked_cnt}")
        parts.append(f"第{self._page + 1}/{total_pages}页")
        title_text = " | ".join(parts)

        title_label = QLabel(title_text)
        title_label.setStyleSheet("color: #8899aa; font-size: 12px;")
        self._list_layout.addWidget(title_label)

        # 分隔线
        sep = QLabel("")
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {C['border']};")
        self._list_layout.addWidget(sep)

        # 渲染每一行
        for e in page_entries:
            row = self._create_row(e)
            self._list_layout.addWidget(row)

        # 末尾弹性空间（保证内容靠上对齐）
        self._list_layout.addStretch()

        self._page_nav.update_state(self._page, total_pages)
        self.st.setText(f"共 {len(self._entries)} 条 | 筛选 {total} 条")

    def _clear_list(self):
        """清除列表中的所有控件"""
        while self._list_layout.count() > 0:
            item = self._list_layout.takeAt(0)
            w = item.widget()
            if w:
                w.blockSignals(True)
                w.deleteLater()

    def _create_row(self, entry: dict) -> QWidget:
        """创建单行记录控件

        Args:
            entry: 视频记录 dict

        Returns:
            QWidget: 包含勾选框+文件名+标签+时长+播放+编辑的行控件
        """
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
            lambda state, eid=entry["id"]: self._checks.__setitem__(eid, bool(state))
        )
        layout.addWidget(cb)

        # ── 文件名（文件丢失标红） ──
        exists = os.path.exists(entry["path"])
        fn = os.path.basename(entry["path"])
        fn_label = QLabel(fn)
        fn_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        file_color = C["danger"] if not exists else C["text"]
        fn_label.setStyleSheet(
            f"color: {file_color}; font-size: 12px; "
            f"background-color: transparent; border: none;"
        )
        layout.addWidget(fn_label)

        # ── 标签 ──
        tags = json.loads(entry["tags"]) if entry.get("tags") else []
        tags_str = "/".join(tags) if tags else "未分类"
        tags_label = QLabel(tags_str)
        tags_label.setFixedWidth(140)
        tags_label.setStyleSheet(
            f"color: {C['manage']}; font-size: 11px; "
            f"background-color: transparent; border: none;"
        )
        layout.addWidget(tags_label)

        # ── 时长 + 大小 ──
        dur = f"{entry['duration_min']:.1f}min" if entry.get("duration_min") else "?"
        sz = f"{entry['file_size'] / 1024 / 1024:.1f}MB" if entry.get("file_size") else "?"
        info_label = QLabel(f"{dur}  {sz}")
        info_label.setFixedWidth(100)
        info_label.setStyleSheet(
            "color: grey; font-size: 10px; "
            "background-color: transparent; border: none;"
        )
        layout.addWidget(info_label)

        # ── 播放按钮 ──
        play_btn = QPushButton("播放")
        play_btn.setFixedWidth(45)
        play_btn.setCursor(Qt.PointingHandCursor)
        play_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: none;
                color: {C['accent']};
                font-size: 11px;
                padding: 2px 6px;
            }}
            QPushButton:hover {{
                color: {C['white']};
            }}
        """)
        play_btn.clicked.connect(lambda checked=False, p=entry["path"]: os.startfile(p))
        layout.addWidget(play_btn)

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
        edit_btn.clicked.connect(lambda checked=False, e=entry: self._edit_tags(e))
        layout.addWidget(edit_btn)

        return row

    # ── 全选/取消全选 ──────────────────────────────────────

    def _toggle_all(self, st: bool):
        """全选/取消全选所有记录

        Args:
            st: True=全选, False=取消全选
        """
        for e in self._entries:
            self._checks[e["id"]] = st
        self._render()

    # ── 分页 ────────────────────────────────────────────────

    def _go(self, page: int):
        """跳转到指定页码

        Args:
            page: 目标页码（从 0 开始）
        """
        self._page = page
        self._render()

    # ── 单条标签编辑 ────────────────────────────────────────

    def _edit_tags(self, entry: dict):
        """打开单个视频的标签编辑弹窗

        弹窗包含三级联动的标签下拉框，初始值回显当前标签。
        保存后自动更新数据库并移动文件到新标签目录。

        Args:
            entry: 视频记录 dict，包含 id, path, tags, tag1~tag4 等字段
        """
        tree = self._tag_tree
        tags = json.loads(entry["tags"]) if entry.get("tags") else []

        dlg = QDialog(self)
        dlg.setWindowTitle(f"改标签 - {os.path.basename(entry['path'])}")
        dlg.setMinimumWidth(480)
        dlg.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; font-size: 13px; }}
        """)

        layout = QVBoxLayout(dlg)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 16)

        # 三级级联标签选择器
        picker = TagPicker(
            selected=tags[:3] if tags else None,
            tree=tree,
            parent=dlg,
        )
        layout.addWidget(picker)

        # 按钮行
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)

        save_btn = QPushButton("保存")
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['accent']};
                color: #fff;
                border: none;
                border-radius: 6px;
                padding: 6px 18px;
            }}
            QPushButton:hover {{
                background-color: #00d9a5;
            }}
        """)
        save_btn.clicked.connect(
            lambda: self._apply_single_tag(entry, picker, dlg)
        )
        btn_layout.addWidget(save_btn)

        layout.addLayout(btn_layout)
        dlg.exec()

    def _apply_single_tag(self, entry: dict, picker: TagPicker, dlg: QDialog):
        """保存单条标签修改：更新数据库 + 移动文件到新目录

        Args:
            entry: 视频记录 dict
            picker: TagPicker 实例，通过 values() 获取新标签
            dlg: 待关闭的 QDialog
        """
        new_tags = [v for v in picker.values() if v]

        # 保留原有的时长标签（tag4）
        old_tags = json.loads(entry.get("tags") or "[]")
        if len(old_tags) > 3:
            new_tags.append(old_tags[3])

        # 更新数据库
        conn = _connect()
        conn.execute(
            "UPDATE videos SET tags=?, tag1=?, tag2=?, tag3=? WHERE id=?",
            (
                json.dumps(new_tags, ensure_ascii=False),
                new_tags[0] if len(new_tags) > 0 else "",
                new_tags[1] if len(new_tags) > 1 else "",
                new_tags[2] if len(new_tags) > 2 else "",
                entry["id"],
            ),
        )
        conn.commit()
        conn.close()

        # 将文件从原目录移动到新标签目录
        old_path = entry["path"]
        if old_path and os.path.exists(old_path) and new_tags:
            dest_dir = os.path.join(self._root, "视频", *new_tags)
            try:
                os.makedirs(dest_dir, exist_ok=True)
                fn = os.path.basename(old_path)
                dst = os.path.join(dest_dir, fn)
                if old_path != dst and not os.path.exists(dst):
                    shutil.move(old_path, dst)
                    conn2 = _connect()
                    conn2.execute(
                        "UPDATE videos SET path=? WHERE id=?",
                        (dst, entry["id"]),
                    )
                    conn2.commit()
                    conn2.close()
            except OSError:
                pass

        dlg.accept()
        self._reload()
        self.st.setText("标签已更新")
        self.st.setStyleSheet("color: green; font-size: 12px;")

    # ── 批量标签编辑 ────────────────────────────────────────

    def _batch_edit_tags(self):
        """打开批量标签编辑弹窗 — 修改所有勾选记录的标签

        弹窗提供三级标签下拉框（非级联，独立选择所有可选值），
        应用时对每条记录:
          1. 重新检测视频时长，根据 duration_config 自动判定时长标签
          2. 更新数据库中的 tags/tag1~tag4 字段
          3. 将文件移动到新标签目录

        注意:
          批量修改时标签下拉不级联（直接展示所有可选项），
          因为不同记录的原有标签可能不同，级联无意义。
        """
        checked = [
            entry for entry in self._entries
            if self._checks.get(entry["id"])
        ]
        if not checked:
            self.st.setText("请先勾选视频!")
            self.st.setStyleSheet("color: red; font-size: 12px;")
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

        # 构建所有可选标签列表
        lv1_keys = list(tree.keys())
        all_types: set[str] = set()
        all_methods: set[str] = set()
        for types in tree.values():
            for t, methods in types.items():
                all_types.add(t)
                for m in methods:
                    all_methods.add(m)

        # 标签下拉行（非级联，各自独立显示所有可选值）
        picker_row = QHBoxLayout()
        picker_row.setSpacing(8)

        self._batch_lv1 = StyledComboBox()
        self._batch_lv1.addItems(lv1_keys)
        if lv1_keys:
            self._batch_lv1.setCurrentText(lv1_keys[0])
        self._batch_lv1.setMinimumWidth(140)
        picker_row.addWidget(self._batch_lv1)

        self._batch_lv2 = StyledComboBox()
        self._batch_lv2.addItems(sorted(all_types))
        self._batch_lv2.setMinimumWidth(140)
        picker_row.addWidget(self._batch_lv2)

        self._batch_lv3 = StyledComboBox()
        self._batch_lv3.addItems(sorted(all_methods))
        self._batch_lv3.setMinimumWidth(160)
        picker_row.addWidget(self._batch_lv3)

        picker_row.addStretch()
        layout.addLayout(picker_row)

        # 按钮行
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)

        apply_btn = QPushButton("应用")
        apply_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {C['accent']};
                color: #fff;
                border: none;
                border-radius: 6px;
                padding: 6px 18px;
            }}
            QPushButton:hover {{
                background-color: #00d9a5;
            }}
        """)
        apply_btn.clicked.connect(
            lambda: self._apply_batch_tag(checked, dlg)
        )
        btn_layout.addWidget(apply_btn)

        layout.addLayout(btn_layout)
        dlg.exec()

    def _apply_batch_tag(self, checked: list[dict], dlg: QDialog):
        """应用批量标签修改

        对每条勾选记录:
          1. 重新检测视频时长并判定时长标签
          2. 更新数据库
          3. 移动文件到新标签目录

        Args:
            checked: 勾选的记录列表
            dlg: 待关闭的 QDialog
        """
        new_tags = [
            v for v in [
                self._batch_lv1.currentText(),
                self._batch_lv2.currentText(),
                self._batch_lv3.currentText(),
            ] if v
        ]

        conn = _connect()
        dur_config = self._dur_config
        moved = 0

        for entry in checked:
            all_tags = list(new_tags)
            old_tags = json.loads(entry.get("tags") or "[]")
            # 保留原有的时长标签（tag4），后续可能被重新检测覆盖
            if len(old_tags) > 3:
                all_tags.append(old_tags[3])

            # 重新检测视频时长并判定时长标签
            old_path = entry["path"]
            if old_path and os.path.exists(old_path):
                try:
                    dur_min = get_video_duration(old_path)
                    if dur_min:
                        prod = new_tags[2] if len(new_tags) > 2 else "default"
                        threshold_str = dur_config.get(
                            prod, dur_config.get("default", "3min")
                        )
                        try:
                            threshold = float(str(threshold_str).replace("min", ""))
                        except (ValueError, AttributeError):
                            threshold = 3
                        dur_tag = "短" if dur_min <= threshold else "长"
                        if len(all_tags) > 3:
                            all_tags[3] = dur_tag
                        else:
                            all_tags.append(dur_tag)
                except Exception:
                    pass

            # 更新数据库
            conn.execute(
                "UPDATE videos SET tags=?, tag1=?, tag2=?, tag3=?, tag4=? WHERE id=?",
                (
                    json.dumps(all_tags, ensure_ascii=False),
                    all_tags[0] if len(all_tags) > 0 else "",
                    all_tags[1] if len(all_tags) > 1 else "",
                    all_tags[2] if len(all_tags) > 2 else "",
                    all_tags[3] if len(all_tags) > 3 else "",
                    entry["id"],
                ),
            )

            # 移动文件到新标签目录
            if old_path and os.path.exists(old_path):
                try:
                    dest_dir = os.path.join(self._root, "视频", *all_tags)
                    os.makedirs(dest_dir, exist_ok=True)
                    fn = os.path.basename(old_path)
                    dst = os.path.join(dest_dir, fn)
                    if old_path != dst and not os.path.exists(dst):
                        shutil.move(old_path, dst)
                        conn.execute(
                            "UPDATE videos SET path=? WHERE id=?",
                            (dst, entry["id"]),
                        )
                        moved += 1
                except OSError:
                    pass

        conn.commit()
        conn.close()
        dlg.accept()

        self.st.setText(f"已更新 {len(checked)} 个视频 (移动{moved})")
        self.st.setStyleSheet("color: green; font-size: 12px;")
        self._reload()
