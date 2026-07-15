"""入库页面 — Qt6 实现，替代 ui/import_page.py (Flet)

工作流程:
  1. 用户选择库目录和视频来源目录
  2. 点击「开始扫描」: 递归扫描来源目录下的视频/图片文件，
     对每个文件做 quick_hash 快速查重（与 DB 比对），
     将文件按来源目录分组，呈现在可折叠的分组列表中
  3. 用户可为每个分组或全局勾选文件打标签（喜好→类型→制作三级标签）
  4. 可选：按分组批量重命名（前缀+后缀），或单个文件重命名
  5. 点击「入库」: 多线程并行计算完整 hash + 截图 + 时长检测，
     根据 duration_config 自动判定时长标签（短/长），
     批内去重 + 库内去重，然后将文件移动到
     library/视频/<tag1>/<tag2>/<tag3>/ 目录下，
     最后写入数据库

核心/UI 严格分层: core/ 零改动, 所有信号通过 QThread Worker 回传主线程。
"""

import os, traceback
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QCheckBox,
    QComboBox, QLineEdit, QLabel, QScrollArea, QDialog,
    QFileDialog, QMessageBox, QSizePolicy, QApplication, QTextEdit,
    QTabWidget
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont

from log import get_logger
from components.config import get_pref, save_pref, pick_dir
from components import library
from components.tagger import load_tree, load_duration
from components.video.scanner import quick_hash, scan_videos
from components.video.ingest import ingest_files
from components.fileops import batch_rename as fb_rename, compute_name
from components.database.video import hashes_exist, _connect

from ui_qt.worker import BatchWorker, LongWorker
from ui_qt.styles import C
from ui_qt.widgets.page_nav import PageNav, paginate
from ui_qt.widgets.confirm_dialog import show_confirm
from ui_qt.widgets.controls import StyledComboBox
from ui_qt.widgets.collapsible_group import CollapsibleGroup
from ui_qt.widgets.source_picker import SourcePicker
from ui_qt.widgets.import_progress_dialog import ImportProgressDialog
from ui_qt.widgets.tag_picker import TagPicker

_log = get_logger("import")

GROUP_PAGE_SIZE = 10  # 入库页每页显示 10 个文件夹组


def _paginate_groups(items: list, page: int) -> tuple:
    """分页：每页 GROUP_PAGE_SIZE 个文件夹"""
    total_pages = max(1, (len(items) + GROUP_PAGE_SIZE - 1) // GROUP_PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * GROUP_PAGE_SIZE
    return items[start:start + GROUP_PAGE_SIZE], total_pages


# ── 辅助函数 ──────────────────────────────────────────────────

def _norm(p: str) -> str:
    """规范化路径分隔符"""
    return os.path.normpath(p)


def _safe_size(fp: str) -> int:
    try:
        return os.path.getsize(fp)
    except OSError:
        return 0


# ── 批量重命名对话框 ──────────────────────────────────────────

class _BatchRenameDialog(QDialog):
    """批量重命名对话框 — 5条规则 + 实时预览"""

    def __init__(self, parent, fps: list, on_apply):
        """
        Args:
            parent: 父控件
            fps: [(索引, 路径), ...]
            on_apply: 回调(sel, rules)
        """
        super().__init__(parent)
        self._fps = fps
        self._on_apply = on_apply
        self.setWindowTitle(f"批量重命名（{len(fps)} 个文件）")
        self.setMinimumWidth(600)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; }}
        """)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        # ── 规则输入行 ──
        rule_layout = QHBoxLayout()
        rule_layout.setSpacing(4)
        rule_keys = ["添加前缀", "删除前缀", "添加后缀", "删除后缀", "改扩展名"]
        self._rule_inputs = {}
        for k in rule_keys:
            inp = QLineEdit()
            inp.setPlaceholderText(k)
            inp.setFixedWidth(100)
            inp.textChanged.connect(self._update_preview)
            rule_layout.addWidget(inp)
            label = QLabel(k)
            label.setStyleSheet("color: #5a6a7e; font-size: 11px;")
            vbox = QVBoxLayout()
            vbox.setSpacing(2)
            vbox.addWidget(label)
            vbox.addWidget(inp)
            rule_layout.addLayout(vbox)
            self._rule_inputs[k] = inp

        layout.addLayout(rule_layout)

        # ── 预览区域 ──
        preview_label = QLabel("预览:")
        preview_label.setStyleSheet("color: #667788; font-size: 12px;")
        layout.addWidget(preview_label)

        self._preview_area = QTextEdit()
        self._preview_area.setReadOnly(True)
        self._preview_area.setMaximumHeight(200)
        self._preview_area.setFont(QFont("Consolas", 10))
        self._preview_area.setStyleSheet(f"""
            QTextEdit {{
                background-color: #0a0f18;
                color: {C['text']};
                border: 1px solid {C['border']};
                border-radius: 6px;
                padding: 6px;
            }}
        """)
        layout.addWidget(self._preview_area)

        # ── 按钮 ──
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        apply_btn = QPushButton("应用")
        apply_btn.setProperty("accent", True)
        apply_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}"
        )
        apply_btn.clicked.connect(self._apply)
        btn_layout.addWidget(apply_btn)
        layout.addLayout(btn_layout)

        # 初始预览
        self._update_preview()

    def _update_preview(self):
        """实时更新预览"""
        ap = self._rule_inputs["添加前缀"].text()
        dp = self._rule_inputs["删除前缀"].text()
        as_ = self._rule_inputs["添加后缀"].text()
        ds = self._rule_inputs["删除后缀"].text()
        ne = self._rule_inputs["改扩展名"].text()

        self._preview_area.clear()
        for i, fp in self._fps[:100]:
            old = os.path.basename(fp)
            new = compute_name(old, ap, dp, as_, ds, ne)
            if old != new:
                color = "#00b894"
                line = f'<span style="color:{color};">{old}  →  {new}</span>'
            else:
                color = "#5a6a7e"
                line = f'<span style="color:{color};">{old}</span>'
            self._preview_area.append(line)

        if len(self._fps) > 100:
            self._preview_area.append(
                f'<span style="color:#667788;">... 还有 {len(self._fps) - 100} 个文件</span>')

    def _apply(self):
        rules = {k: inp.text() for k, inp in self._rule_inputs.items()}
        self._on_apply(self._fps, rules)
        self.accept()


# ── 单文件重命名对话框 ────────────────────────────────────────

class _RenameFileDialog(QDialog):
    """单文件重命名对话框"""

    def __init__(self, parent, old_path: str, on_rename):
        super().__init__(parent)
        self._old_path = old_path
        self._on_rename = on_rename
        self.setWindowTitle("重命名")
        self.setMinimumWidth(360)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; }}
        """)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        d = os.path.dirname(old_path)
        name_noext, ext = os.path.splitext(os.path.basename(old_path))

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        cur_label = QLabel(f"当前: {name_noext}{ext}")
        cur_label.setStyleSheet("color: #5a6a7e; font-size: 12px;")
        layout.addWidget(cur_label)

        self._name_input = QLineEdit()
        self._name_input.setText(name_noext)
        self._name_input.setPlaceholderText("新文件名（扩展名保留）")
        layout.addWidget(self._name_input)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        ok_btn = QPushButton("确定")
        ok_btn.setProperty("accent", True)
        ok_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}"
        )
        ok_btn.clicked.connect(self._do_rename)
        btn_layout.addWidget(ok_btn)
        layout.addLayout(btn_layout)

        self._name_input.setFocus()
        self._name_input.selectAll()

    def _do_rename(self):
        new_name = self._name_input.text().strip()
        if not new_name:
            return
        d = os.path.dirname(self._old_path)
        name_noext, ext = os.path.splitext(os.path.basename(self._old_path))
        new_path = os.path.join(d, new_name + ext)
        if os.path.exists(new_path):
            QMessageBox.warning(self, "错误", "目标文件已存在!")
            return
        try:
            os.rename(self._old_path, new_path)
            self._on_rename(new_path)
            self.accept()
        except Exception as ex:
            QMessageBox.critical(self, "失败", str(ex))


# ── 全局打标签对话框 ──────────────────────────────────────────

class _TagDialog(QDialog):
    """全局打标签弹窗 — 三级联动标签选择"""

    def __init__(self, parent, tree: dict, on_apply):
        """
        Args:
            parent: 父控件
            tree: 标签树 {"喜欢": {"真人": {...}, ...}, ...}
            on_apply: 回调(tags_list)
        """
        super().__init__(parent)
        self._tree = tree
        self._on_apply = on_apply
        self.setWindowTitle("打标签")
        self.setMinimumWidth(400)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; }}
        """)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        hint = QLabel("选择标签后点应用，将应用到所有勾选的新文件")
        hint.setStyleSheet("color: #667788; font-size: 12px;")
        layout.addWidget(hint)

        # ── 三级标签下拉 ──
        picker_layout = QHBoxLayout()
        picker_layout.setSpacing(6)

        lv1_keys = list(tree.keys())
        v1 = lv1_keys[0] if lv1_keys else ""

        self._lv1 = QComboBox()
        self._lv1.addItems(lv1_keys)
        self._lv1.setCurrentText(v1)
        self._lv1.setMinimumWidth(110)
        self._lv1.currentTextChanged.connect(self._cascade_lv2)
        picker_layout.addWidget(QLabel("喜好:"))
        picker_layout.addWidget(self._lv1)

        self._lv2 = QComboBox()
        self._lv2.setMinimumWidth(100)
        self._lv2.currentTextChanged.connect(self._cascade_lv3)
        picker_layout.addWidget(QLabel("类型:"))
        picker_layout.addWidget(self._lv2)

        self._lv3 = QComboBox()
        self._lv3.setMinimumWidth(130)
        picker_layout.addWidget(QLabel("制作:"))
        picker_layout.addWidget(self._lv3)

        layout.addLayout(picker_layout)

        # 初始化级联
        self._cascade_lv2(v1)

        # ── 按钮 ──
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        apply_btn = QPushButton("应用")
        apply_btn.setProperty("accent", True)
        apply_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}"
        )
        apply_btn.clicked.connect(self._apply)
        btn_layout.addWidget(apply_btn)
        layout.addLayout(btn_layout)

    def _cascade_lv2(self, v1: str):
        self._lv2.blockSignals(True)
        self._lv2.clear()
        types = self._tree.get(v1, {}) if v1 else {}
        self._lv2.addItems(types.keys())
        self._lv2.blockSignals(False)
        if self._lv2.count() > 0:
            self._cascade_lv3(self._lv2.currentText())

    def _cascade_lv3(self, v2: str):
        v1 = self._lv1.currentText()
        self._lv3.blockSignals(True)
        self._lv3.clear()
        methods = self._tree.get(v1, {}).get(v2, {}) if v1 and v2 else {}
        self._lv3.addItems(methods.keys())
        self._lv3.blockSignals(False)

    def _apply(self):
        tags = []
        for cb in [self._lv1, self._lv2, self._lv3]:
            t = cb.currentText()
            if t:
                tags.append(t)
        if tags:
            self._on_apply(tags)
        self.accept()


# ── 入库页面 ──────────────────────────────────────────────────

class ImportPage(QWidget):
    """入库页面 — Qt6 实现

    扫描来源目录 → 分组展示 → 打标签 → 重命名 → 入库
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"QWidget {{ background-color: {C['bg']}; }}")

        # ── 状态变量 ──
        try:
            cur = library.current()
            self._root = cur.get("path", "")
            self._db_ready = bool(cur.get("id"))
            if not self._db_ready:
                _log.warning("入库页: 未加载任何库")
        except Exception as e:
            _log.error("入库页初始化失败: %s", e)
            self._root = ""
            self._db_ready = False

        self._src = _norm(get_pref("last_source_path") or "")
        self._img_src = _norm(get_pref("last_image_source_path") or "")
        self._files: list[dict] = []
        self._checks: dict[str, bool] = {}
        self._groups: dict[str, list[int]] = {}
        self._expanded: set[str] = set()
        self._page = 0
        # 图集扫描结果
        self._albums: list[dict] = []
        # 图集勾选状态 + 标签（必须在 __init__ 初始化，不能在 _build_image_tab）
        self._album_checks: dict[str, bool] = {}
        self._album_tags: dict[str, list] = {}

        try:
            self._tag_tree = load_tree()
            self._dur_config = load_duration()
        except Exception:
            self._tag_tree = {}
            self._dur_config = {}

        # 图片标签树（独立于视频，从 image_library.json 加载）
        self._image_tag_tree = {}
        try:
            import json as _json
            _ip = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                               "data", "image_library.json")
            if os.path.exists(_ip):
                with open(_ip, encoding="utf-8") as f:
                    self._image_tag_tree = _json.load(f).get("tag_tree", {})
        except Exception:
            pass

        # 工作线程跟踪
        self._scan_busy = False
        self._scan_worker: Optional[BatchWorker] = None
        self._import_worker: Optional[LongWorker] = None

        # 延迟渲染 — 合并短时间内的多次 _show() 调用为一次
        self._show_pending = False
        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.timeout.connect(self._do_show)

        # 构建 UI
        self._build_ui()

    # ── UI 构建 ──────────────────────────────────────────────

    def _build_ui(self):
        """构建页面主布局"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignTop)

        # ── 标题 ──
        title = QLabel("入库")
        title.setProperty("heading", True)
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['accent']};")
        layout.addWidget(title)

        # ── 库状态行 ──
        cur = library.current()
        has_lib = bool(cur.get("id"))
        self._lib_status = QLabel(
            f"库: {cur.get('name', '')} ({cur.get('path', '')})" if has_lib else "未打开任何库")
        self._lib_status.setStyleSheet(
            f"color: {'white' if has_lib else '#5a6a7e'}; font-size: 12px;")
        layout.addWidget(self._lib_status)

        # ── 横向标签栏：视频入库 | 图片入库 ──
        self._tab_bar = QTabWidget()
        self._tab_bar.setStyleSheet(f"""
            QTabWidget::pane {{
                border: none;
                background: transparent;
                padding-top: 8px;
            }}
            QTabBar::tab {{
                background: transparent;
                color: {C['muted']};
                padding: 8px 24px;
                border: none;
                border-bottom: 2px solid transparent;
                font-size: 13px;
                font-weight: 500;
            }}
            QTabBar::tab:selected {{
                color: {C['white']};
                font-weight: 600;
                border-bottom: 2px solid {C['accent']};
            }}
            QTabBar::tab:hover {{
                color: {C['text']};
            }}
        """)
        self._tab_bar.currentChanged.connect(self._on_tab_changed)

        # ── 视频入库页 ──
        self._video_page = QWidget()
        self._build_video_tab()
        self._tab_bar.addTab(self._video_page, "🎬 视频入库")

        # ── 图片入库页 ──
        self._image_page = QWidget()
        self._build_image_tab()
        self._tab_bar.addTab(self._image_page, "🖼 图片入库")

        layout.addWidget(self._tab_bar, stretch=1)

    def _build_video_tab(self):
        """构建视频入库标签页的内容"""
        vlayout = QVBoxLayout(self._video_page)
        vlayout.setContentsMargins(0, 0, 0, 0)
        vlayout.setSpacing(6)
        vlayout.setAlignment(Qt.AlignTop)

        # ── 操作按钮行 ──
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.setAlignment(Qt.AlignTop)

        self._src_picker = SourcePicker("🎬 视频来源", "last_source_path", self._src)
        self._src_picker.path_changed.connect(self._on_video_src_changed)
        btn_row.addWidget(self._src_picker)

        self._scan_btn = QPushButton("开始扫描")
        self._scan_btn.clicked.connect(self._scan)
        btn_row.addWidget(self._scan_btn)

        self._tag_btn = QPushButton("打标签")
        self._tag_btn.setVisible(False)
        self._tag_btn.clicked.connect(self._show_tag_dialog)
        btn_row.addWidget(self._tag_btn)

        self._import_btn = QPushButton("入库")
        self._import_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 14px; }}"
            f"QPushButton:hover {{ background-color: #ff5a75; }}"
        )
        self._import_btn.setVisible(False)
        self._import_btn.clicked.connect(self._run)
        btn_row.addWidget(self._import_btn)

        btn_row.addStretch()
        vlayout.addLayout(btn_row)

        # ── 文件列表容器（滚动区域） ──
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: #0d1220;
                border: 1px solid {C['border']};
                border-radius: 8px;
            }}
        """)

        self._file_list_widget = QWidget()
        self._file_list_widget.setStyleSheet("background-color: transparent;")
        self._file_list_layout = QVBoxLayout(self._file_list_widget)
        self._file_list_layout.setContentsMargins(8, 8, 8, 8)
        self._file_list_layout.setSpacing(4)
        self._file_list_layout.setAlignment(Qt.AlignTop)
        self._file_list_layout.addWidget(
            QLabel("请选择库目录和视频来源，然后点击「开始扫描」"))

        self._scroll.setWidget(self._file_list_widget)
        vlayout.addWidget(self._scroll, stretch=1)

        # ── 工具栏 + 分页 + 状态 ──
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        bottom_row.setAlignment(Qt.AlignTop)

        self._select_all_btn = QPushButton("全选")
        self._select_all_btn.clicked.connect(lambda: self._toggle_select(True))
        self._select_all_btn.setVisible(False)
        bottom_row.addWidget(self._select_all_btn, 0, Qt.AlignTop)

        self._deselect_all_btn = QPushButton("取消全选")
        self._deselect_all_btn.clicked.connect(lambda: self._toggle_select(False))
        self._deselect_all_btn.setVisible(False)
        bottom_row.addWidget(self._deselect_all_btn, 0, Qt.AlignTop)

        # 分页导航
        self._page_nav = PageNav()
        self._page_nav.page_changed.connect(self._go)
        bottom_row.addWidget(self._page_nav, 0, Qt.AlignTop)

        bottom_row.addStretch()

        # 状态文本
        self._st = QLabel("")
        self._st.setStyleSheet("color: #5a6a7e; font-size: 12px;")
        bottom_row.addWidget(self._st, 0, Qt.AlignTop)

        vlayout.addLayout(bottom_row)

    def _build_image_tab(self):
        """构建图片入库标签页的内容 — 扫描图集文件夹"""
        ilayout = QVBoxLayout(self._image_page)
        ilayout.setContentsMargins(0, 0, 0, 0)
        ilayout.setSpacing(6)
        ilayout.setAlignment(Qt.AlignTop)

        # ── 操作按钮行 ──
        img_btn_row = QHBoxLayout()
        img_btn_row.setSpacing(8)
        img_btn_row.setAlignment(Qt.AlignTop)

        self._img_src_picker = SourcePicker(
            "🖼 图集来源", "last_image_source_path", self._img_src)
        self._img_src_picker.path_changed.connect(self._on_image_src_changed)
        img_btn_row.addWidget(self._img_src_picker)

        self._img_scan_btn = QPushButton("扫描图集")
        self._img_scan_btn.clicked.connect(self._scan_albums)
        img_btn_row.addWidget(self._img_scan_btn)

        self._img_tag_btn = QPushButton("打标签")
        self._img_tag_btn.setVisible(False)
        self._img_tag_btn.clicked.connect(self._show_album_tag_dialog)
        img_btn_row.addWidget(self._img_tag_btn)

        self._img_import_btn = QPushButton("入库")
        self._img_import_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 14px; }}"
            f"QPushButton:hover {{ background-color: #ff5a75; }}"
        )
        self._img_import_btn.setVisible(False)
        self._img_import_btn.clicked.connect(self._run_album_import)
        img_btn_row.addWidget(self._img_import_btn)

        img_btn_row.addStretch()
        ilayout.addLayout(img_btn_row)

        # ── 图集列表容器 ──
        self._img_scroll = QScrollArea()
        self._img_scroll.setWidgetResizable(True)
        self._img_scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: #0d1220;
                border: 1px solid {C['border']};
                border-radius: 8px;
            }}
        """)

        self._img_list_widget = QWidget()
        self._img_list_widget.setStyleSheet("background-color: transparent;")
        self._img_list_layout = QVBoxLayout(self._img_list_widget)
        self._img_list_layout.setContentsMargins(12, 12, 12, 12)
        self._img_list_layout.setSpacing(6)
        self._img_list_layout.setAlignment(Qt.AlignTop)
        self._img_list_layout.addWidget(
            QLabel("请选择图集来源目录，然后点击「扫描图集」"))

        self._img_scroll.setWidget(self._img_list_widget)
        ilayout.addWidget(self._img_scroll, stretch=1)

        # ── 底部工具栏 + 状态 ──
        img_bottom_row = QHBoxLayout()
        img_bottom_row.setSpacing(8)

        self._img_select_all_btn = QPushButton("全选")
        self._img_select_all_btn.clicked.connect(lambda: self._toggle_album_select(True))
        self._img_select_all_btn.setVisible(False)
        img_bottom_row.addWidget(self._img_select_all_btn)

        self._img_deselect_all_btn = QPushButton("取消全选")
        self._img_deselect_all_btn.clicked.connect(lambda: self._toggle_album_select(False))
        self._img_deselect_all_btn.setVisible(False)
        img_bottom_row.addWidget(self._img_deselect_all_btn)

        img_bottom_row.addStretch()

        self._img_st = QLabel("")
        self._img_st.setStyleSheet("color: #5a6a7e; font-size: 12px;")
        img_bottom_row.addWidget(self._img_st, 0, Qt.AlignTop)
        ilayout.addLayout(img_bottom_row)

    def _on_tab_changed(self, index: int):
        """标签页切换"""
        tab_names = {0: "视频入库", 1: "图片入库"}
        _log.info("切换到标签页: %s", tab_names.get(index, index))

    # ── 选择来源 ──────────────────────────────────────────────

    def _on_video_src_changed(self, path: str):
        """视频来源目录变更"""
        self._src = path
        self._scan_busy = False  # 换目录后允许重新扫描

    # ── 图片入库：来源选择 ──────────────────────────────────

    def _on_image_src_changed(self, path: str):
        """图集来源目录变更"""
        self._img_src = path

    # ── 图片入库：扫描图集 ──────────────────────────────────

    def _scan_albums(self):
        """扫描图集来源目录下的所有子文件夹，识别为图集"""
        if not self._img_src:
            self._img_st.setText("请先选择图集来源目录!")
            self._img_st.setStyleSheet("color: red; font-size: 12px;")
            return
        if not library.current().get("id"):
            self._img_st.setText("请先在设置中创建或选择一个库!")
            self._img_st.setStyleSheet("color: red; font-size: 12px;")
            return

        # 防止重复扫描
        if hasattr(self, '_img_scan_worker') and self._img_scan_worker.isRunning():
            _log.warning("扫描: 已有扫描任务进行中")
            return

        self._img_scan_btn.setEnabled(False)
        self._img_st.setText("扫描中...")
        self._img_st.setStyleSheet("color: grey; font-size: 12px;")

        from components.video.scanner import scan_album_folders

        def _do_scan(report=None):
            return scan_album_folders(self._img_src)

        def on_done(result):
            self._img_scan_btn.setEnabled(True)
            if isinstance(result, list):
                self._albums = result
                self._album_checks = {a["path"]: False for a in result}
                self._album_tags = {}
                for a in result:
                    self._album_tags[a["path"]] = ["无感", "3D", "漫画"]
                # 延迟渲染，让线程彻底结束
                QTimer.singleShot(10, self._show_album_list)
                has_albums = len(result) > 0
                self._img_tag_btn.setVisible(has_albums)
                self._img_import_btn.setVisible(has_albums)
                self._img_select_all_btn.setVisible(has_albums)
                self._img_deselect_all_btn.setVisible(has_albums)
                self._img_st.setText(
                    f"扫描完成: {len(result)} 个图集, "
                    f"{sum(a['image_count'] for a in result)} 张图片")
                self._img_st.setStyleSheet("color: green; font-size: 12px;")
            elif isinstance(result, Exception):
                self._img_st.setText(f"扫描失败: {result}")
                self._img_st.setStyleSheet("color: red; font-size: 12px;")
            else:
                err_msg = str(result) if result else "未知错误"
                _log.error("扫描图集失败: %s", err_msg)
                self._img_st.setText(f"扫描失败: {err_msg}")
                self._img_st.setStyleSheet("color: red; font-size: 12px;")

        def on_error(msg: str):
            _log.error("扫描图集线程错误: %s", msg)
            self._img_st.setText(f"扫描失败: {msg}")
            self._img_st.setStyleSheet("color: red; font-size: 12px;")
            QMessageBox.critical(self, "扫描错误", f"扫描线程异常:\n{msg}")

        self._img_scan_worker = LongWorker(_do_scan, parent=self)
        self._img_scan_worker.signals.finished.connect(on_done, Qt.QueuedConnection)
        self._img_scan_worker.signals.error.connect(on_error, Qt.QueuedConnection)
        self._img_scan_worker.finished.connect(self._img_scan_worker.deleteLater)
        self._img_scan_worker.start()

    def _show_album_list(self):
        """渲染扫描到的图集列表（含勾选框 + 标签 + 指纹）"""
        while self._img_list_layout.count():
            item = self._img_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self._albums:
            self._img_list_layout.addWidget(
                QLabel("未找到任何图集（目录下没有包含图片的子文件夹）"))
            return

        total_images = sum(a["image_count"] for a in self._albums)
        total_size = sum(a["total_size"] for a in self._albums)
        size_mb = total_size / 1024 / 1024
        checked = sum(1 for v in self._album_checks.values() if v)

        summary = QLabel(
            f"共 {len(self._albums)} 个图集 | {total_images} 张图片 | "
            f"{size_mb:.1f} MB | 已选 {checked}")
        summary.setStyleSheet("color: #8899aa; font-size: 12px; padding: 4px 0;")
        self._img_list_layout.addWidget(summary)

        for album in self._albums:
            row = self._build_album_row(album)
            self._img_list_layout.addWidget(row)

        self._img_list_layout.addStretch()

    def _build_album_row(self, album: dict) -> QWidget:
        """构建单个图集行：☑ | 🖼 | 名称 | 数量 | 大小 | 指纹 | 标签 | 📋"""
        name = album["name"]
        ap = album["path"]
        count = album["image_count"]
        size_mb = album["total_size"] / 1024 / 1024

        row = QWidget()
        row.setMinimumHeight(56)
        row.setStyleSheet(
            f"background-color: {C['card']}; border: 1px solid {C['border']}; "
            f"border-radius: 8px;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(10, 6, 10, 6)
        row_layout.setSpacing(10)

        # 勾选框
        cb = QCheckBox()
        cb.setChecked(self._album_checks.get(ap, False))
        cb.clicked.connect(lambda checked, p=ap: self._album_checks.__setitem__(p, checked))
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
        name_label.setToolTip(ap)
        row_layout.addWidget(name_label)

        # 图片数
        count_label = QLabel(f"{count} 张")
        count_label.setStyleSheet(
            "color: #00b894; font-size: 12px; background: transparent;")
        count_label.setFixedWidth(55)
        row_layout.addWidget(count_label)

        # 大小
        size_label = QLabel(f"{size_mb:.1f}MB")
        size_label.setStyleSheet(
            "color: #8899aa; font-size: 11px; background: transparent;")
        size_label.setFixedWidth(60)
        row_layout.addWidget(size_label)

        # 标签预览
        tags = self._album_tags.get(ap, [])
        tag_text = "/".join(tags) if tags else "未设置"
        tag_btn = QPushButton(tag_text)
        tag_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: 1px solid {C['border']};
                color: #e9a040; font-size: 11px;
                border-radius: 4px; padding: 2px 8px;
            }}
            QPushButton:hover {{ background-color: #1a2540; }}
        """)
        tag_btn.clicked.connect(lambda checked, a=album: self._edit_album_tags(a))
        row_layout.addWidget(tag_btn)

        # 预览
        preview_btn = QPushButton("👁 预览")
        preview_btn.setToolTip(f"用系统图片查看器打开第一张图")
        preview_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: 1px solid {C['border']};
                color: {C['accent']}; font-size: 12px;
                border-radius: 4px; padding: 4px 10px;
            }}
            QPushButton:hover {{ background-color: rgba(0,184,148,0.1); }}
        """)
        preview_btn.clicked.connect(lambda checked, p=ap: self._preview_album(p))
        row_layout.addWidget(preview_btn)

        # 复制
        copy_btn = QPushButton("📋")
        copy_btn.setFixedWidth(24)
        copy_btn.setToolTip("复制路径")
        copy_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent; border: none;
                color: #5a6a7e; font-size: 12px;
            }
            QPushButton:hover { color: #00b894; }
        """)
        copy_btn.clicked.connect(lambda checked, p=ap: self._copy_path(p))
        row_layout.addWidget(copy_btn)

        return row

    # ── 图片入库：选择/标签/导入 ──────────────────────────────

    def _toggle_album_select(self, state: bool):
        """全选/取消全选图集"""
        for a in self._albums:
            self._album_checks[a["path"]] = state
        self._show_album_list()

    def _preview_album(self, folder: str):
        """用资源管理器打开图集文件夹，可翻看所有图片"""
        if os.path.isdir(folder):
            os.startfile(folder)
        else:
            QMessageBox.information(self, "提示", "文件夹不存在")

    def _edit_album_tags(self, album: dict):
        """单个图集修改标签"""
        ap = album["path"]
        cur_tags = self._album_tags.get(ap, ["无感", "3D", "漫画"])

        dlg = QDialog(self)
        dlg.setWindowTitle(f"标签 — {album['name']}")
        dlg.setMinimumWidth(420)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        dlg.setWindowFlags(dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        dlg_layout = QVBoxLayout(dlg)
        dlg_layout.setSpacing(12)
        dlg_layout.setContentsMargins(16, 16, 16, 16)

        picker = TagPicker(cur_tags, self._image_tag_tree, levels=3)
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
        ok_btn.clicked.connect(lambda: self._apply_album_tag(ap, picker.values(), dlg))
        btn_row.addWidget(ok_btn)
        dlg_layout.addLayout(btn_row)
        dlg.exec()

    def _apply_album_tag(self, ap: str, tags: list, dlg):
        self._album_tags[ap] = list(tags)
        dlg.accept()
        self._show_album_list()

    def _show_album_tag_dialog(self):
        """全局打标签 — 对勾选的图集统一设置标签"""
        checked = [a for a in self._albums if self._album_checks.get(a["path"])]
        if not checked:
            self._img_st.setText("请先勾选图集!")
            self._img_st.setStyleSheet("color: red; font-size: 12px;")
            return

        dlg = QDialog(self)
        dlg.setWindowTitle(f"批量打标签（{len(checked)} 个图集）")
        dlg.setMinimumWidth(420)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        dlg.setWindowFlags(dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        dlg_layout = QVBoxLayout(dlg)
        dlg_layout.setSpacing(12)
        dlg_layout.setContentsMargins(16, 16, 16, 16)

        hint = QLabel(f"将为 {len(checked)} 个勾选的图集统一设置标签")
        hint.setStyleSheet("color: #667788; font-size: 12px;")
        dlg_layout.addWidget(hint)

        picker = TagPicker(["无感", "3D", "漫画"], self._image_tag_tree)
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
            for a in checked:
                self._album_tags[a["path"]] = list(tags)
            dlg.accept()
            self._show_album_list()
            self._img_st.setText(f"已为 {len(checked)} 个图集打标签: {'/'.join(tags)}")
            self._img_st.setStyleSheet("color: green; font-size: 12px;")
        ok_btn.clicked.connect(_apply)
        btn_row.addWidget(ok_btn)
        dlg_layout.addLayout(btn_row)
        dlg.exec()

    def _run_album_import(self):
        """入库入口：收集勾选的图集 → 确认 → 导入"""
        checked = [a for a in self._albums if self._album_checks.get(a["path"])]
        if not checked:
            self._img_st.setText("请先勾选要入库的图集!")
            self._img_st.setStyleSheet("color: red; font-size: 12px;")
            return

        for a in checked:
            a["tags"] = self._album_tags.get(a["path"], ["无感", "3D", "漫画"])

        show_confirm(
            self, "确认入库",
            f"将入库 {len(checked)} 个图集\n\n确认？",
            on_confirm=lambda: self._do_album_import(checked),
            danger=False)

    def _do_album_import(self, albums: list[dict]):
        """弹窗显示逐条图集入库进度"""
        total = len(albums)
        progress_dlg = ImportProgressDialog(self, total, "图集入库中...")
        progress_dlg.show()

        from components.image.ingest import ingest_albums

        def task(report):
            return ingest_albums(albums, on_album=report)

        def on_progress(done_t, total_t, info):
            if isinstance(info, dict):
                info.setdefault("filename", info.get("name", "?"))
                progress_dlg.append_log(done_t, total_t, info)

        def on_done(result):
            if isinstance(result, dict):
                progress_dlg.set_done(result)
                self._img_st.setText(f"入库完成: {result.get('ok', 0)}/{total}")
                self._img_st.setStyleSheet("color: green; font-size: 12px;")
                # 移除已入库的，清理状态
                imported = {a["path"] for a in albums}
                self._albums = [a for a in self._albums if a["path"] not in imported]
                self._album_checks = {a["path"]: False for a in self._albums}
                self._img_tag_btn.setVisible(len(self._albums) > 0)
                self._img_import_btn.setVisible(len(self._albums) > 0)
                self._show_album_list()

        def on_error(msg):
            progress_dlg._log.append(
                f'<span style="color:#e94560;">错误: {msg}</span>')
            progress_dlg._close_btn.setVisible(True)

        self._album_import_worker = LongWorker(task, parent=self)
        self._album_import_worker.signals.progress.connect(on_progress, Qt.QueuedConnection)
        self._album_import_worker.signals.finished.connect(on_done, Qt.QueuedConnection)
        self._album_import_worker.signals.error.connect(on_error, Qt.QueuedConnection)
        self._album_import_worker.finished.connect(self._album_import_worker.deleteLater)
        self._album_import_worker.start()

    # ── 扫描 ────────────────────────────────────────────────

    def _scan(self):
        """线程池并行扫描：① 收集文件列表 → ② 并行 quick_hash → ③ DB 批量查重"""
        if not self._src:
            _log.warning("扫描: 未选择视频来源")
            self._st.setText("请先选择视频来源!")
            self._st.setStyleSheet("color: red; font-size: 12px;")
            return
        if not library.current().get("id"):
            _log.warning("扫描: 库未加载 (current=%s)", library.current())
            self._st.setText("请先在设置中创建或选择一个库!")
            self._st.setStyleSheet("color: red; font-size: 12px;")
            return

        # 如果已有扫描正在运行，忽略
        if self._scan_busy:
            _log.warning("扫描: 已有扫描任务进行中")
            return
        self._scan_busy = True

        # 重置状态
        self._files = []
        self._checks.clear()
        self._expanded.clear()
        self._tag_btn.setVisible(False)
        self._import_btn.setVisible(False)
        self._select_all_btn.setVisible(False)
        self._deselect_all_btn.setVisible(False)
        self._st.setText("扫描中...")
        self._st.setStyleSheet("color: grey; font-size: 12px;")

        # ① 收集文件列表（递归扫描视频）
        fps = scan_videos(self._src)
        total = len(fps)
        if total == 0:
            self._st.setText("未找到任何媒体文件")
            self._st.setStyleSheet("color: grey; font-size: 12px;")
            self._scan_busy = False
            return
        _log.info("scan: %d files found, starting thread pool", total)

        # ② 线程池并行 quick_hash（BatchWorker 用 ThreadPoolExecutor）
        def _hash_one(fp):
            return {
                "path": fp,
                "qh": quick_hash(fp),
                "size": _safe_size(fp),
                "exists": False,
                "maybe_dup": False,
                "match": "",
                "tags": ["无感", "3D", "AI制作"],
            }

        tasks = []
        for fp in fps:
            def _task(p=fp):
                return _hash_one(p)
            tasks.append(_task)

        # 收集结果
        results = []

        def on_progress(done_t, total_t, r):
            results.append(r)
            if done_t % 100 == 0 or done_t == total_t:
                self._st.setText(f"查重 {done_t}/{total_t}")

        def on_done(summary):
            """③ DB 批量查重 → ④ 渲染"""
            # 按 quick_hash 分组
            qh_map = {}
            for f in results:
                if f["qh"]:
                    qh_map.setdefault(f["qh"], []).append(f)

            dup_count = 0
            if qh_map:
                existing = hashes_exist(list(qh_map.keys()), column="quick_hash")
                if existing:
                    conn = _connect()
                    ph = ','.join('?' * len(existing))
                    rows = conn.execute(
                        f"SELECT quick_hash, path FROM videos WHERE quick_hash IN ({ph})",
                        list(existing)).fetchall()
                    conn.close()
                    for qh, files_in_group in qh_map.items():
                        match = next((r[1] for r in rows if r[0] == qh), None)
                        if match:
                            for f in files_in_group:
                                f["maybe_dup"] = True
                                f["match"] = match
                                dup_count += 1

            self._files = results
            self._checks = {f["path"]: False for f in results}
            self._build_groups()
            self._page = 0
            self._show()

            new_cnt = total - dup_count
            self._st.setText(f"扫描: {total}文件, 新{new_cnt}, 重复{dup_count}")
            self._st.setStyleSheet(
                f"color: {'green' if new_cnt > 0 else 'grey'}; font-size: 12px;")

            has_new = any(not f["exists"] for f in results)
            self._tag_btn.setVisible(has_new)
            self._import_btn.setVisible(has_new)
            self._select_all_btn.setVisible(len(self._files) > 0)
            self._deselect_all_btn.setVisible(len(self._files) > 0)
            self._scan_busy = False
            _log.info("scan done: %d files, %d dup", total, dup_count)

            # 后台生成缩略图
            self._generate_thumbs()

        self._scan_worker = BatchWorker(tasks)
        self._scan_worker.signals.progress.connect(on_progress)
        self._scan_worker.signals.finished.connect(on_done)
        self._scan_worker.start()

    # ── 分组 ────────────────────────────────────────────────

    def _generate_thumbs(self):
        """后台批量生成缩略图（预览时截图，入库时自动跳过）"""
        from components.video.scanner import capture_thumb, thumb_path_for
        new_files = [f for f in self._files if not f["exists"]]

        if not new_files:
            return

        def _thumb_one(f):
            fp = f["path"]
            tags = f.get("tags", [])
            tp = thumb_path_for(fp, tags)
            if not os.path.exists(tp):
                os.makedirs(os.path.dirname(tp), exist_ok=True)
                capture_thumb(fp, tp)
            if os.path.exists(tp):
                f["thumb"] = tp
            return f

        tasks = []
        for f in new_files:
            def _task(fi=f):
                return _thumb_one(fi)
            tasks.append(_task)

        def on_thumb_progress(done_t, total_t, r):
            if done_t % 20 == 0 or done_t == total_t:
                self._st.setText(f"截图 {done_t}/{total_t}")
                if done_t % 100 == 0 or done_t == total_t:
                    self._show()

        def on_thumb_done(summary):
            self._st.setText(f"扫描: {len(self._files)}文件, 截图{summary['success']}张")
            self._st.setStyleSheet("color: green; font-size: 12px;")
            self._show()

        self._thumb_worker = BatchWorker(tasks)
        self._thumb_worker.signals.progress.connect(on_thumb_progress)
        self._thumb_worker.signals.finished.connect(on_thumb_done)
        self._thumb_worker.start()

    def _build_groups(self):
        """按文件所在目录对 _files 进行分组"""
        self._groups.clear()
        for i, f in enumerate(self._files):
            d = os.path.dirname(f["path"])
            self._groups.setdefault(d, []).append(i)

    # ── 渲染 ────────────────────────────────────────────────

    def _clear_file_list(self):
        while self._file_list_layout.count():
            item = self._file_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _show(self):
        self._show_pending = True
        self._show_timer.start(16)  # 每次重置 timer，渲染拿到最新 _checks

    def _do_show(self):
        self._show_pending = False
        self._scroll.setVisible(False)
        self._clear_file_list()

        if not self._files:
            self._file_list_layout.addWidget(QLabel(
                "请选择库目录和视频来源，然后点击「开始扫描」"))
            return

        # 刷新标签树（设置可能已更新）
        self._tag_tree = load_tree()
        self._dur_config = load_duration()

        tree = self._tag_tree
        group_keys = sorted(self._groups.keys())

        page_groups, total_pages = _paginate_groups(group_keys, self._page)

        total_new = sum(
            1 for f in self._files
            if not f["exists"] and self._checks.get(f["path"]))

        # 统计行
        summary = QLabel(
            f"共 {len(self._files)} 个文件 | {len(self._groups)} 个目录 | 新 {total_new}")
        summary.setStyleSheet("color: #8899aa; font-size: 12px; padding: 4px 0;")
        self._file_list_layout.addWidget(summary)

        for dk in page_groups:
            indices = self._groups[dk]
            expanded = dk in self._expanded
            new_cnt = sum(1 for i in indices if not self._files[i]["exists"])
            old_cnt = len(indices) - new_cnt

            # 计算相对来源目录的路径显示
            if self._src and dk.startswith(self._src):
                rel = dk[len(self._src):].lstrip(os.sep) or "."
            else:
                rel = dk
            display = rel.replace(os.sep, "-") or "."

            # 该组第一个文件的标签作为初始值
            sample_tags = self._files[indices[0]].get("tags", []) if indices else []
            v1 = sample_tags[0] if len(sample_tags) > 0 else (
                list(tree.keys())[0] if tree else None)
            v2 = sample_tags[1] if len(sample_tags) > 1 else None
            v3 = sample_tags[2] if len(sample_tags) > 2 else None

            # ── 构建组头部 ──
            header = QWidget()
            header.setStyleSheet("background-color: transparent;")
            header_layout = QHBoxLayout(header)
            header_layout.setContentsMargins(8, 4, 8, 4)
            header_layout.setSpacing(4)

            # 展开/折叠按钮
            toggle_btn = QPushButton("▼" if expanded else "▶")
            toggle_btn.setFixedWidth(24)
            toggle_btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    border: none;
                    color: #5a6a7e;
                    font-size: 11px;
                }
                QPushButton:hover { color: white; }
            """)
            toggle_btn.clicked.connect(lambda checked, key=dk: self._toggle_expand(key))
            header_layout.addWidget(toggle_btn)

            # 文件夹全选勾选框
            all_checked = all(
                self._checks.get(self._files[i]["path"], False)
                for i in indices if not self._files[i]["exists"])
            group_cb = QCheckBox()
            group_cb.setChecked(all_checked)
            group_cb.setToolTip("全选/取消该文件夹下所有新文件")
            # 用 clicked 信号代替 stateChanged，避免 setChecked 触发
            group_cb.clicked.connect(
                lambda checked, ids=indices: self._toggle_group(ids, checked))
            header_layout.addWidget(group_cb)

            # 目录名 + 缩略图计数
            thumb_count = sum(1 for i in indices if self._files[i].get("thumb"))
            extra = f"  🖼{thumb_count}" if thumb_count > 0 else ""
            dir_label = QLabel(f"📁 {display}  (新{new_cnt} 旧{old_cnt}){extra}")
            dir_label.setStyleSheet("color: white; font-size: 13px; font-weight: bold;")
            header_layout.addWidget(dir_label)

            # 复制路径按钮
            copy_btn = QPushButton("📋")
            copy_btn.setFixedWidth(24)
            copy_btn.setToolTip("复制路径")
            copy_btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    border: none;
                    color: #5a6a7e;
                    font-size: 12px;
                }
                QPushButton:hover { color: #00b894; }
            """)
            copy_btn.clicked.connect(lambda checked, p=dk: self._copy_path(p))
            header_layout.addWidget(copy_btn)

            # 三级标签选择器（复用的级联下拉组件）
            tag_picker = TagPicker(sample_tags, tree)
            header_layout.addWidget(tag_picker)

            # 批量重命名按钮
            rename_group_btn = QPushButton("重命名组")
            rename_group_btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    border: 1px solid #1e2a3a;
                    color: #cdd6e0;
                    font-size: 11px;
                    border-radius: 4px;
                    padding: 2px 8px;
                }
                QPushButton:hover {
                    background-color: #1a2540;
                }
            """)
            rename_group_btn.clicked.connect(
                lambda checked, d=dk: self._rename_group(d))
            header_layout.addWidget(rename_group_btn)

            header_layout.addStretch()

            # ── 构建文件行 ──
            content = QWidget()
            content.setStyleSheet("background-color: transparent;")
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(8, 0, 8, 4)
            content_layout.setSpacing(2)

            for i in indices:
                row = self._build_file_row(i)
                content_layout.addWidget(row)

            # ── 创建可折叠组 ──
            group_widget = CollapsibleGroup(header, content, expanded)

            # ── 组标签变更 → 应用到该组所有文件 ──
            def _on_group_tag(_level, _text):
                cur_tags = tag_picker.values()
                for i in indices:
                    f = self._files[i]
                    if not f["exists"]:
                        f["tags"] = list(cur_tags)

            tag_picker.tag_changed.connect(_on_group_tag)

            self._file_list_layout.addWidget(group_widget)

        # 更新分页导航
        self._page_nav.update_state(self._page, total_pages)
        # 打印当前页组 checkbox
        group_states = {}
        for dk in page_groups:
            indices = self._groups[dk]
            ac = all(self._checks.get(self._files[i]["path"], False)
                     for i in indices if not self._files[i]["exists"])
            rel = dk[len(self._src):].lstrip(os.sep) if self._src and dk.startswith(self._src) else dk
            display = rel.replace(os.sep, '-') or '.'
            group_states[display] = ac
        _log.info(f"GROUP_CHECKBOXES: {group_states}")
        self._scroll.setVisible(True)

    def _build_file_row(self, idx: int) -> QWidget:
        """构建单个文件行

        Args:
            idx: 文件在 _files 中的索引

        Returns:
            QWidget: 文件行控件
        """
        f = self._files[idx]
        fp = f["path"]
        fn = os.path.basename(fp)
        sz = f"{f['size'] / 1024 / 1024:.1f}MB"

        row = QWidget()
        row.setMinimumHeight(58)
        row.setStyleSheet("background-color: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(6, 3, 6, 3)
        layout.setSpacing(10)

        # ── 缩略图（96×56） ──
        thumb = QLabel("🎬")
        thumb.setFixedSize(96, 56)
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setStyleSheet(f"""
            QLabel {{
                background-color: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 5px;
                font-size: 20px;
            }}
        """)
        thumb_path = f.get("thumb", "")
        if thumb_path and os.path.exists(thumb_path):
            from PySide6.QtGui import QPixmap
            pix = QPixmap(thumb_path)
            if not pix.isNull():
                thumb.setPixmap(pix.scaled(96, 56, Qt.KeepAspectRatio,
                                            Qt.SmoothTransformation))
        layout.addWidget(thumb)

        if f["exists"]:
            # 已入库文件：灰色，禁用勾选框
            cb = QCheckBox()
            cb.setEnabled(False)
            layout.addWidget(cb)

            name_label = QLabel(fn)
            name_label.setStyleSheet("color: #667788; font-size: 13px;")
            name_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            layout.addWidget(name_label)

            status_label = QLabel("已入库")
            status_label.setStyleSheet("color: #667788; font-size: 11px;")
            layout.addWidget(status_label)

            size_label = QLabel(sz)
            size_label.setStyleSheet("color: #5a6a7e; font-size: 11px;")
            layout.addWidget(size_label)

            play_btn = QPushButton("▶")
            play_btn.setFixedWidth(24)
            play_btn.setToolTip("播放")
            play_btn.setStyleSheet("""
                QPushButton { background-color: transparent; border: none; color: #5a6a7e; }
                QPushButton:hover { color: #00b894; }
            """)
            play_btn.clicked.connect(lambda checked, p=fp: os.startfile(p))
            layout.addWidget(play_btn)

        elif f.get("maybe_dup"):
            # 疑似重复文件：橙色
            cb = QCheckBox()
            cb.blockSignals(True)
            cb.setChecked(self._checks.get(fp, False))
            cb.blockSignals(False)
            cb.clicked.connect(lambda checked, p=fp: self._checks.__setitem__(p, checked))
            layout.addWidget(cb)

            name_label = QLabel(fn)
            name_label.setStyleSheet("color: #e9a040; font-size: 13px;")
            name_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            layout.addWidget(name_label)

            match = f.get("match", "")
            match_text = os.path.basename(match) if match else "疑似重复"
            match_label = QLabel(f"⚠ {match_text}")
            match_label.setStyleSheet("color: #e9a040; font-size: 12px;")
            layout.addWidget(match_label)

            size_label = QLabel(sz)
            size_label.setStyleSheet("color: #5a6a7e; font-size: 11px;")
            layout.addWidget(size_label)

            play_btn = QPushButton("▶")
            play_btn.setFixedWidth(24)
            play_btn.setToolTip("播放")
            play_btn.setStyleSheet("""
                QPushButton { background-color: transparent; border: none; color: #5a6a7e; }
                QPushButton:hover { color: #00b894; }
            """)
            play_btn.clicked.connect(lambda checked, p=fp: os.startfile(p))
            layout.addWidget(play_btn)

        else:
            # 新文件：绿色
            cb = QCheckBox()
            cb.blockSignals(True)
            cb.setChecked(self._checks.get(fp, False))
            cb.blockSignals(False)
            cb.clicked.connect(lambda checked, p=fp: self._checks.__setitem__(p, checked))
            layout.addWidget(cb)

            name_label = QLabel(fn)
            name_label.setStyleSheet("color: #00b894; font-size: 13px;")
            name_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            layout.addWidget(name_label)

            # 标签显示
            tags_str = "/".join(f.get("tags", [])) if f.get("tags") else ""
            if tags_str:
                tags_label = QLabel(tags_str)
                tags_label.setStyleSheet("color: #e9a040; font-size: 12px;")
                layout.addWidget(tags_label)

            size_label = QLabel(sz)
            size_label.setStyleSheet("color: #5a6a7e; font-size: 11px;")
            layout.addWidget(size_label)

            play_btn = QPushButton("▶")
            play_btn.setFixedWidth(24)
            play_btn.setToolTip("播放")
            play_btn.setStyleSheet("""
                QPushButton { background-color: transparent; border: none; color: #5a6a7e; }
                QPushButton:hover { color: #00b894; }
            """)
            play_btn.clicked.connect(lambda checked, p=fp: os.startfile(p))
            layout.addWidget(play_btn)

            copy_btn = QPushButton("📋")
            copy_btn.setFixedWidth(24)
            copy_btn.setToolTip("复制路径")
            copy_btn.setStyleSheet("""
                QPushButton { background-color: transparent; border: none; color: #5a6a7e; }
                QPushButton:hover { color: #00b894; }
            """)
            copy_btn.clicked.connect(lambda checked, p=fp: self._copy_path(p))
            layout.addWidget(copy_btn)

            rename_btn = QPushButton("重命名")
            rename_btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent; border: 1px solid #1e2a3a;
                    color: #cdd6e0; font-size: 11px; border-radius: 3px;
                    padding: 1px 6px;
                }
                QPushButton:hover { background-color: #1a2540; }
            """)
            rename_btn.clicked.connect(lambda checked, i=idx: self._rename_file(i))
            layout.addWidget(rename_btn)

        return row

    # ── 标签操作 ────────────────────────────────────────────

    def _show_tag_dialog(self):
        """打开全局打标签弹窗"""
        tree = self._tag_tree
        if not tree:
            return

        def apply(tags):
            for f in self._files:
                if not f["exists"] and self._checks.get(f["path"]):
                    f["tags"] = list(tags)
            self._st.setText(f"已为勾选文件打标签: {'/'.join(tags)}")
            self._st.setStyleSheet("color: green; font-size: 12px;")
            self._show()

        dialog = _TagDialog(self, tree, apply)
        dialog.exec()

    # ── 重命名 ──────────────────────────────────────────────

    def _rename_file(self, idx: int):
        """单个文件重命名弹窗"""
        old = self._files[idx]["path"]

        def on_rename(new_path):
            self._files[idx]["path"] = new_path
            self._show()
            self._st.setText("重命名完成")
            self._st.setStyleSheet("color: green; font-size: 12px;")

        dialog = _RenameFileDialog(self, old, on_rename)
        dialog.exec()

    def _rename_group(self, dir_path: str):
        """组批量重命名"""
        indices = self._groups.get(dir_path, [])
        fps = [(i, self._files[i]["path"]) for i in indices
               if self._checks.get(self._files[i]["path"], True)]
        if not fps:
            self._st.setText("请先勾选该组文件!")
            self._st.setStyleSheet("color: red; font-size: 12px;")
            return

        def on_apply(sel, rules):
            """执行批量重命名"""
            sel_paths = [(fp, os.path.dirname(fp)) for _, fp in sel]
            ok, fail = fb_rename(sel_paths, rules)
            # 更新内存中的文件路径
            for i, fp in sel:
                old_name = os.path.basename(fp)
                ap = rules.get("添加前缀", "")
                dp = rules.get("删除前缀", "")
                as_ = rules.get("添加后缀", "")
                ds = rules.get("删除后缀", "")
                ne = rules.get("改扩展名", "")
                new_name = compute_name(old_name, ap, dp, as_, ds, ne)
                if old_name != new_name:
                    new_path = os.path.join(os.path.dirname(fp), new_name)
                    if os.path.exists(new_path):
                        self._files[i]["path"] = new_path
            self._show()
            self._st.setText(f"重命名: {ok}成功 {fail}失败")
            self._st.setStyleSheet(
                f"color: {'green' if fail == 0 else C['warn']}; font-size: 12px;")

        dialog = _BatchRenameDialog(self, fps, on_apply)
        dialog.exec()

    # ── 展开/折叠 ───────────────────────────────────────────

    def _toggle_expand(self, dk: str):
        if dk in self._expanded:
            self._expanded.discard(dk)
        else:
            self._expanded.add(dk)
        self._show()

    def _toggle_select(self, state: bool):
        for f in self._files:
            if not f["exists"]:
                self._checks[f["path"]] = state
        self._show()

    def _toggle_group(self, indices: list, state: bool):
        for i in indices:
            f = self._files[i]
            if not f["exists"]:
                self._checks[f["path"]] = state
        self._show()  # 组级勾选需要重建（组头 checkbox + 所有文件行）

    def _go(self, page: int):
        """跳转到指定页码"""
        self._page = page
        self._show()

    def _copy_path(self, text: str):
        """复制文本到剪贴板"""
        clipboard = QApplication.clipboard()
        clipboard.setText(text)

    # ── 入库 ────────────────────────────────────────────────

    def _run(self):
        """入库入口：收集勾选的新文件，确认后启动异步入库流程"""
        new_files = [f for f in self._files
                     if not f["exists"] and self._checks.get(f["path"])]
        if not new_files:
            self._st.setText("没有可入库的新文件!")
            self._st.setStyleSheet("color: red; font-size: 12px;")
            return

        show_confirm(
            self, "确认入库",
            f"将入库 {len(new_files)} 个文件\n\n确认？",
            on_confirm=lambda: self._do_import(new_files),
            danger=False)

    def _do_import(self, new_files: list[dict]):
        """弹窗显示逐条入库进度。UI 更新通过 LongWorker 的 signal 回到主线程。"""
        total = len(new_files)

        # 构建进度弹窗
        progress_dlg = ImportProgressDialog(self, total, "视频入库中...")
        progress_dlg.show()

        def task(report):
            """后台任务 — 传入 report 回调，ingest_files 会逐条调用"""
            return ingest_files(
                new_files, self._dur_config, on_file=report)

        def on_progress(done_t, total_t, info):
            """逐条进度回调（主线程，由 signal 调度）"""
            if isinstance(info, dict):
                progress_dlg.append_log(done_t, total_t, info)

        def on_done(result):
            """入库完成（主线程）"""
            if isinstance(result, dict):
                progress_dlg.set_done(result)
                self._st.setText(
                    f"入库完成: {result.get('ok', 0)}/{total}")
                self._st.setStyleSheet("color: green; font-size: 12px;")
                for f in new_files:
                    f["exists"] = True
                self._show()
            else:
                # 异常情况
                progress_dlg._title.setText("入库失败")
                progress_dlg._title.setStyleSheet(
                    "font-size: 16px; font-weight: bold; color: #e94560;")
                progress_dlg._close_btn.setVisible(True)
                self._st.setText("入库失败")
                self._st.setStyleSheet("color: red; font-size: 12px;")

        def on_error(msg):
            progress_dlg._log.append(
                f'<span style="color:#e94560;">错误: {msg}</span>')
            progress_dlg._close_btn.setVisible(True)

        self._import_worker = LongWorker(task)
        self._import_worker.signals.progress.connect(on_progress)
        self._import_worker.signals.finished.connect(on_done)
        self._import_worker.signals.error.connect(on_error)
        self._import_worker.start()
