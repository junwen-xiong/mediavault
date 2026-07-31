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
    QTabWidget, QFrame
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont

from log import get_logger
from components.config import get_pref, save_pref, pick_dir
from components import library
from components.tagger import tag_list
from components.video.scanner import scan_videos
from components.hashing import file_hash
from components.app import ingest_files, ingest_albums
from components.fileops import batch_rename as fb_rename, compute_name
from components.database.video import hashes_exist
from components.database.session import get_session

from ui.worker import BatchWorker, LongWorker
from ui.widgets.selection_bar import CheckManager, SelectionBar, CheckCell
from ui.styles import C
from ui.widgets.page_nav import PageNav, paginate
from ui.widgets.confirm_dialog import show_confirm
from ui.widgets.controls import StyledComboBox
from ui.widgets.collapsible_group import CollapsibleGroup
from ui.widgets.source_picker import SourcePicker
from ui.widgets.import_progress_dialog import ImportProgressDialog
from ui.widgets.tag_picker import TagPicker

_log = get_logger("import")


def _safe_startfile(path: str):
    """安全打开文件/文件夹，失败时静默忽略（文件可能已被移动或删除）。"""
    try:
        os.startfile(path)
    except OSError:
        pass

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
    """批量重命名对话框 — 全部重命名 / 5条规则 + 实时预览"""

    def __init__(self, parent, fps: list, on_apply, folder_name: str = ""):
        """
        Args:
            parent: 父控件
            fps: [(索引, 路径), ...]
            on_apply: 回调(sel, rules, rename_all, base_name)
            folder_name: 文件夹名，作为"全部重命名"的推荐名称
        """
        super().__init__(parent)
        self._fps = fps
        self._on_apply = on_apply
        self._folder_name = folder_name
        self._rename_all = bool(folder_name)  # 有文件夹名则默认启用全部重命名
        self.setWindowTitle(f"批量重命名（{len(fps)} 个文件）")
        self.setMinimumWidth(640)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QLabel {{ color: {C['text']}; }}
        """)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        # ── 全部重命名行 ──
        rename_all_row = QHBoxLayout()
        rename_all_row.setSpacing(8)

        self._rename_all_cb = QCheckBox("全部重命名")
        self._rename_all_cb.setChecked(self._rename_all)
        self._rename_all_cb.setToolTip(
            "以统一名称+序号重命名所有文件，如 demo-1.jpg, demo-2.jpg")
        self._rename_all_cb.setStyleSheet(f"""
            QCheckBox {{ color: {C['accent']}; font-size: 13px; font-weight: 600;
            spacing: 6px; }}
        """)
        self._rename_all_cb.clicked.connect(self._on_rename_all_toggled)
        rename_all_row.addWidget(self._rename_all_cb)

        base_label = QLabel("名称:")
        base_label.setStyleSheet(f"color: {C['text']}; font-size: 12px;")
        rename_all_row.addWidget(base_label)

        self._base_name_input = QLineEdit()
        self._base_name_input.setText(folder_name)
        self._base_name_input.setPlaceholderText("如 demo → demo-1.jpg")
        self._base_name_input.setMinimumWidth(400)
        self._base_name_input.setMaximumWidth(800)
        self._base_name_input.textChanged.connect(self._update_preview)
        rename_all_row.addWidget(self._base_name_input)

        start_label = QLabel("起始:")
        start_label.setStyleSheet(f"color: {C['text']}; font-size: 12px;")
        rename_all_row.addWidget(start_label)

        self._start_num = QLineEdit()
        self._start_num.setText("1")
        self._start_num.setFixedWidth(50)
        self._start_num.textChanged.connect(self._update_preview)
        rename_all_row.addWidget(self._start_num)

        rename_all_row.addStretch()
        layout.addLayout(rename_all_row)

        # ── 分隔线 ──
        sep = QLabel("── 或使用规则 ──")
        sep.setStyleSheet(f"color: {C['muted']}; font-size: 11px; padding: 2px 0;")
        layout.addWidget(sep)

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

        self._rule_widgets = []
        for i in range(rule_layout.count()):
            w = rule_layout.itemAt(i).widget()
            if w:
                self._rule_widgets.append(w)
        # 也收集 vbox 里的 label+input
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

        # 初始状态
        self._on_rename_all_toggled()
        self._update_preview()

    def _on_rename_all_toggled(self):
        """切换全部重命名/规则模式"""
        self._rename_all = self._rename_all_cb.isChecked()
        enabled = not self._rename_all
        self._base_name_input.setEnabled(self._rename_all)
        self._start_num.setEnabled(self._rename_all)
        for inp in self._rule_inputs.values():
            inp.setEnabled(enabled)
        self._update_preview()

    def _update_preview(self):
        """实时更新预览"""
        self._preview_area.clear()

        if self._rename_all:
            base = self._base_name_input.text().strip() or self._folder_name or "file"
            try:
                start = int(self._start_num.text())
            except ValueError:
                start = 1

            for idx, (i, fp) in enumerate(self._fps[:100]):
                old = os.path.basename(fp)
                ext = os.path.splitext(old)[1]
                new = f"{base}-{start + idx}{ext}"
                if old != new:
                    color = "#00b894"
                    line = f'<span style="color:{color};">{old}  →  {new}</span>'
                else:
                    color = "#5a6a7e"
                    line = f'<span style="color:{color};">{old}</span>'
                self._preview_area.append(line)
        else:
            ap = self._rule_inputs["添加前缀"].text()
            dp = self._rule_inputs["删除前缀"].text()
            as_ = self._rule_inputs["添加后缀"].text()
            ds = self._rule_inputs["删除后缀"].text()
            ne = self._rule_inputs["改扩展名"].text()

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
        base_name = self._base_name_input.text().strip() or self._folder_name or "file"
        try:
            start_num = int(self._start_num.text())
        except ValueError:
            start_num = 1
        self._on_apply(self._fps, rules, self._rename_all, base_name, start_num)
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

        self._src = _norm(get_pref("last_source_path", ""))
        self._img_src = _norm(get_pref("last_image_source_path", ""))
        self._files: list[dict] = []
        self._video_mgr = CheckManager()
        self._groups: dict[str, list[int]] = {}
        self._file_pickers: dict[str, TagPicker] = {}
        self._group_pickers: dict[str, TagPicker] = {}
        self._expanded: set[str] = set()
        self._page = 0
        # 图集扫描结果
        self._albums: list[dict] = []
        # 图集勾选状态 + 标签（必须在 __init__ 初始化，不能在 _build_image_tab）
        self._album_mgr = CheckManager()
        self._album_tags: dict[str, list] = {}
        self._album_pickers: dict[str, object] = {}  # 图集内联 TagPicker，初始化防止 AttributeError

        try:
            self._tag_tree = {}
        except Exception:
            self._tag_tree = {}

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
        self._import_busy = False
        self._img_import_busy = False
        self._img_scan_busy = False
        self._img_scan_worker: Optional[LongWorker] = None
        self._album_import_worker: Optional[LongWorker] = None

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

        # 批量打标签 — 同样的 TagPicker，应用到所有勾选文件
        self._batch_picker = TagPicker([])
        self._batch_picker.tag_changed.connect(self._apply_batch_tags)
        self._batch_picker.setVisible(False)
        btn_row.addWidget(self._batch_picker)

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

        self._video_sel_bar = SelectionBar(self._video_mgr)
        self._video_sel_bar.selection_changed.connect(self._show)
        self._video_sel_bar.setVisible(False)
        bottom_row.addWidget(self._video_sel_bar, 0, Qt.AlignTop)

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

        self._img_batch_picker = TagPicker([])
        self._img_batch_picker.tag_changed.connect(self._apply_batch_album_tags)
        self._img_batch_picker.setVisible(False)
        img_btn_row.addWidget(self._img_batch_picker)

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

        self._img_sel_bar = SelectionBar(self._album_mgr)
        self._img_sel_bar.selection_changed.connect(self._show_album_list)
        self._img_sel_bar.setVisible(False)
        img_bottom_row.addWidget(self._img_sel_bar)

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

        # 防止重复扫描（用布尔标志，不靠 isRunning() —— deleteLater 后半死状态不可靠）
        if self._img_scan_busy:
            _log.warning("扫描: 已有扫描任务进行中")
            return
        self._img_scan_busy = True
        self._img_scan_btn.setEnabled(False)
        self._img_st.setText("扫描中...")
        self._img_st.setStyleSheet("color: grey; font-size: 12px;")

        from components.image.scanner import scan_album_folders

        def _do_scan(report=None):
            return scan_album_folders(self._img_src)

        def on_done(result):
            self._img_scan_busy = False
            self._img_scan_btn.setEnabled(True)
            if isinstance(result, list):
                self._albums = result
                self._album_mgr.clear()
                self._album_tags = {}
                for a in result:
                    self._album_tags[a["path"]] = ["无感", "3D", "漫画"]
                # 延迟渲染，让线程彻底结束
                QTimer.singleShot(10, self._show_album_list)
                has_albums = len(result) > 0
                self._img_batch_picker.setVisible(has_albums)
                self._img_import_btn.setVisible(has_albums)
                self._img_sel_bar.setVisible(has_albums)
                (has_albums)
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
            self._img_scan_busy = False
            _log.error("扫描图集线程错误: %s", msg)
            self._img_st.setText(f"扫描失败: {msg}")
            self._img_st.setStyleSheet("color: red; font-size: 12px;")
            QMessageBox.critical(self, "扫描错误", f"扫描线程异常:\n{msg}")

        # 断开旧 worker 信号，避免残留回调污染新扫描
        if self._img_scan_worker is not None:
            try:
                self._img_scan_worker.signals.finished.disconnect()
                self._img_scan_worker.signals.error.disconnect()
            except (RuntimeError, TypeError):
                pass
        self._img_scan_worker = LongWorker(_do_scan, parent=self)
        self._img_scan_worker.signals.finished.connect(on_done, Qt.QueuedConnection)
        self._img_scan_worker.signals.error.connect(on_error, Qt.QueuedConnection)
        self._img_scan_worker.finished.connect(self._img_scan_worker.deleteLater)
        self._img_scan_worker.start()

    def _show_album_list(self):
        """渲染扫描到的图集列表（含勾选框 + 标签 + 指纹）"""
        self._album_pickers = {}
        while self._img_list_layout.count():
            item = self._img_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        from PySide6.QtWidgets import QApplication
        QApplication.instance().processEvents()

        if not self._albums:
            self._img_list_layout.addWidget(
                QLabel("未找到任何图集（目录下没有包含图片的子文件夹）"))
            return

        total_images = sum(a["image_count"] for a in self._albums)
        total_size = sum(a["total_size"] for a in self._albums)
        size_mb = total_size / 1024 / 1024
        self._img_sel_bar.set_filtered_ids([a["path"] for a in self._albums])
        checked = self._album_mgr.checked_count()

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
        cb.setChecked(self._album_mgr.is_checked(ap))
        cb.clicked.connect(lambda checked, p=ap: self._album_mgr.toggle(p, checked))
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
        # 内联标签选择器
        ap = album["path"]
        cur_tags = self._album_tags.get(ap, ["无感", "3D", "漫画"])
        picker = TagPicker(cur_tags)
        picker.tag_changed.connect(lambda p=picker, a=ap: self._album_tags.__setitem__(a, list(p.values())))
        self._album_pickers[ap] = picker
        row_layout.addWidget(picker)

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


    def _preview_album(self, folder: str):
        """用 Windows 图片查看器打开图集第一张图片"""
        if not os.path.isdir(folder):
            QMessageBox.information(self, "提示", "文件夹不存在")
            return
        # 找第一张图片
        img_exts = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
        try:
            for fn in sorted(os.listdir(folder)):
                if fn.lower().endswith(img_exts):
                    _safe_startfile(os.path.join(folder, fn))
                    return
        except OSError:
            pass
        # 没找到图片，回退到打开文件夹
        try:
            os.startfile(folder)
        except OSError:
            QMessageBox.information(self, "提示", "无法打开文件夹，可能已被移动或删除")

    def _edit_album_tags(self, album: dict):
        """单个图集修改标签 — 内联 TagPicker，无弹窗"""
        pass  # now handled by inline TagPicker in album list

    def _apply_batch_album_tags(self):
        """批量打标签到所有勾选图集 + 同步内联 TagPicker"""
        tags = self._img_batch_picker.values()
        for a in self._albums:
            if self._album_mgr.is_checked(a["path"]):
                self._album_tags[a["path"]] = list(tags)
        # 同步所有内联 TagPicker
        for ap, picker in self._album_pickers.items():
            if self._album_mgr.is_checked(ap):
                picker.set_values(list(tags))

    def _run_album_import(self):
        """入库入口：收集勾选的图集 → 确认 → 导入"""
        checked = [a for a in self._albums if self._album_mgr.is_checked(a["path"])]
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
        if self._img_import_busy:
            _log.warning("图集入库: 已有入库任务进行中")
            return
        self._img_import_busy = True
        self._img_import_btn.setEnabled(False)

        total = len(albums)
        progress_dlg = ImportProgressDialog(self, total, "图集入库中...")
        progress_dlg._import_active = True
        progress_dlg.show()

        from components.app import ingest_albums

        dup_collector = []  # 收集所有跳过的重复图

        def task(report):
            def _on_album(done_t, total_t, info):
                if isinstance(info, dict) and info.get("dup_details"):
                    dup_collector.extend(info["dup_details"])
                report(done_t, total_t, info)
            return ingest_albums(albums, on_album=_on_album)

        def _dlg_ok():
            """检查进度弹窗是否仍然存活。"""
            try:
                _ = progress_dlg.isVisible()
                return True
            except RuntimeError:
                return False

        def on_progress(done_t, total_t, info):
            if isinstance(info, dict) and _dlg_ok():
                info.setdefault("filename", info.get("name", "?"))
                progress_dlg.append_log(done_t, total_t, info)

        def on_done(result):
            self._img_import_busy = False
            self._img_import_btn.setEnabled(True)
            if _dlg_ok():
                progress_dlg._import_active = False
                if isinstance(result, dict):
                    progress_dlg.set_done(result)
                    self._img_st.setText(f"入库完成: {result.get('ok', 0)}/{total}")
                    self._img_st.setStyleSheet("color: green; font-size: 12px;")
                    imported = {a["path"] for a in albums}
                    self._albums = [a for a in self._albums if a["path"] not in imported]
                    self._album_mgr.clear()
                    self._img_batch_picker.setVisible(len(self._albums) > 0)
                    self._img_import_btn.setVisible(len(self._albums) > 0)
                    self._show_album_list()
                    if dup_collector:
                        _show_dup_dialog(self, dup_collector)

        def on_error(msg):
            self._img_import_busy = False
            self._img_import_btn.setEnabled(True)
            if _dlg_ok():
                progress_dlg._import_active = False
                progress_dlg._log.append(
                    f'<span style="color:#e94560;">错误: {msg}</span>')
                progress_dlg._close_btn.setVisible(True)

        # 断开旧 worker 信号
        if self._album_import_worker is not None:
            try:
                self._album_import_worker.signals.progress.disconnect()
                self._album_import_worker.signals.finished.disconnect()
                self._album_import_worker.signals.error.disconnect()
            except (RuntimeError, TypeError):
                pass

        self._album_import_worker = LongWorker(task, parent=self)
        self._album_import_worker.signals.progress.connect(on_progress, Qt.QueuedConnection)
        self._album_import_worker.signals.finished.connect(on_done, Qt.QueuedConnection)
        self._album_import_worker.signals.error.connect(on_error, Qt.QueuedConnection)
        self._album_import_worker.finished.connect(self._album_import_worker.deleteLater)
        # 延迟启动，让弹窗先渲染
        QTimer.singleShot(100, self._album_import_worker.start)

    # ── 扫描 ────────────────────────────────────────────────

    def _scan(self):
        """① LongWorker 扫描文件列表 → ② BatchWorker 并行 quick_hash → ③ DB 查重 → ④ 渲染"""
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
        self._scan_btn.setEnabled(False)

        # 重置状态
        self._files = []
        self._video_mgr.clear()
        self._expanded.clear()
        self._batch_picker.setVisible(False)
        self._import_btn.setVisible(False)
        self._video_sel_bar.setVisible(False)
        (False)
        self._st.setText("扫描中...")
        self._st.setStyleSheet("color: grey; font-size: 12px;")

        # ① 后台线程扫描文件列表（避免 os.walk 阻塞 UI）
        src = self._src

        def _scan_task(report):
            report(0, 1, "扫描目录...")
            return scan_videos(src)

        def on_scan_done(fps):
            if isinstance(fps, Exception):
                _log.error("扫描失败: %s", fps)
                self._st.setText(f"扫描失败: {fps}")
                self._st.setStyleSheet("color: red; font-size: 12px;")
                self._scan_busy = False
                self._scan_btn.setEnabled(True)
                return

            total = len(fps)
            if total == 0:
                self._st.setText("未找到任何媒体文件")
                self._st.setStyleSheet("color: grey; font-size: 12px;")
                self._scan_busy = False
                self._scan_btn.setEnabled(True)
                return
            _log.info("scan: %d files found, starting thread pool", total)

            # ② 线程池并行计算 quick_hash
            from components.hashing import quick_hash as qhash_fn
            def _hash_one(fp):
                return {
                    "path": fp,
                    "qh": qhash_fn(fp),
                    "md5": "",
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

            results = []

            def on_progress(done_t, total_t, r):
                results.append(r)
                if done_t % 50 == 0 or done_t == total_t:
                    self._st.setText(f"哈希 {done_t}/{total_t}")

            def on_hashes_done(summary):
                """③ DB 批量查重 → ④ 渲染"""
                qh_list = [f["qh"] for f in results if f["qh"]]
                existing_qh = set()
                if qh_list:
                    from components.models import Video
                    from sqlmodel import select
                    with get_session("video") as session:
                        # 分批查询，避免超过 SQLite IN 子句 ~32766 变量限制
                        CHUNK = 500
                        for i in range(0, len(qh_list), CHUNK):
                            chunk = qh_list[i:i + CHUNK]
                            rows = session.exec(
                                select(Video.quick_hash).where(Video.quick_hash.in_(chunk))
                            ).all()
                            existing_qh.update(rows)
                # full MD5 确认
                md5_list = [f["md5"] for f in results if f["md5"] and f["qh"] in existing_qh]
                full_existing = hashes_exist(md5_list) if md5_list else set()
                dup_count = 0
                for f in results:
                    if f["md5"] and f["md5"] in full_existing:
                        f["maybe_dup"] = True
                        f["match"] = "(库中已有)"
                        dup_count += 1

                self._files = results
                self._video_mgr.clear()
                self._build_groups()
                self._page = 0
                self._show()

                new_cnt = total - dup_count
                self._st.setText(f"扫描: {total}文件, 新{new_cnt}, 重复{dup_count}")
                self._st.setStyleSheet(
                    f"color: {'green' if new_cnt > 0 else 'grey'}; font-size: 12px;")

                has_new = any(not f["exists"] for f in results)
                self._batch_picker.setVisible(has_new)
                self._import_btn.setVisible(has_new)
                self._video_sel_bar.setVisible(len(self._files) > 0)
                (len(self._files) > 0)
                self._scan_busy = False
                self._scan_btn.setEnabled(True)
                _log.info("scan done: %d files, %d dup", total, dup_count)

                # 后台生成缩略图
                self._generate_thumbs()

            # 清理旧 worker
            old_sw = getattr(self, '_scan_worker', None)
            if old_sw is not None:
                old_sw.deleteLater()
            self._scan_worker = BatchWorker(tasks)
            self._scan_worker.signals.progress.connect(on_progress)
            self._scan_worker.signals.finished.connect(on_hashes_done)
            self._scan_worker.start()

        def on_scan_error(msg):
            _log.error("扫描线程异常: %s", msg)
            self._st.setText(f"扫描失败: {msg}")
            self._st.setStyleSheet("color: red; font-size: 12px;")
            self._scan_busy = False
            self._scan_btn.setEnabled(True)

        self._file_scan_worker = LongWorker(_scan_task, parent=self)
        self._file_scan_worker.signals.finished.connect(on_scan_done, Qt.QueuedConnection)
        self._file_scan_worker.signals.error.connect(on_scan_error, Qt.QueuedConnection)
        self._file_scan_worker.finished.connect(self._file_scan_worker.deleteLater)
        self._file_scan_worker.start()

    # ── 分组 ────────────────────────────────────────────────

    def _generate_thumbs(self):
        """后台批量生成临时缩略图（预览用，入库时才移到正式桶目录）"""
        from components.video.scanner import capture_thumb
        import tempfile
        new_files = [f for f in self._files if not f["exists"]]

        if not new_files:
            return

        # 临时缩略图目录
        self._temp_thumb_dir = os.path.join(
            tempfile.gettempdir(), "mv_thumbs", str(os.getpid()))
        os.makedirs(self._temp_thumb_dir, exist_ok=True)

        def _thumb_one(f):
            fp = f["path"]
            fn = os.path.basename(fp)
            name_noext = os.path.splitext(fn)[0]
            # 用路径哈希避免同名文件（不同目录）缩略图冲突
            import hashlib
            uid = hashlib.md5(fp.encode()).hexdigest()[:8]
            tp = os.path.join(self._temp_thumb_dir, f"{name_noext}_{uid}.jpg")
            if not os.path.exists(tp):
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

        old_tw = getattr(self, '_thumb_worker', None)
        if old_tw is not None:
            old_tw.deleteLater()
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
        self._file_pickers.clear()
        # 立即处理延迟删除，防止旧 widget 的 QSS 缓存与新 widget 冲突
        from PySide6.QtWidgets import QApplication
        QApplication.instance().processEvents()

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

        # 刷新标签树
        self._tag_tree = {}
        tree = self._tag_tree
        group_keys = sorted(self._groups.keys())

        page_groups, total_pages = _paginate_groups(group_keys, self._page)

        # 入库页全选 = 所有新文件（无搜索过滤，全量操作）
        self._video_sel_bar.set_filtered_ids(
            [f["path"] for f in self._files if not f["exists"]])
        total_new = sum(
            1 for f in self._files
            if not f["exists"] and self._video_mgr.is_checked(f["path"]))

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
            toggle_btn.setFixedSize(28, 28)
            toggle_btn.setStyleSheet("""
                QPushButton {
                    background-color: rgba(255,255,255,0.06);
                    color: #8899aa; font-size: 16px; font-weight: bold;
                    border: 1px solid #2a3a4a; border-radius: 4px;
                }
                QPushButton:hover {
                    background-color: rgba(255,255,255,0.12);
                    color: #cdd6e0; border-color: #4a5a6a;
                }
            """)
            toggle_btn.clicked.connect(lambda checked, key=dk: self._toggle_expand(key))
            header_layout.addWidget(toggle_btn)

            # 文件夹全选勾选框
            all_checked = all(
                self._video_mgr.is_checked(self._files[i]["path"])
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
            group_widget._group_key = dk  # 标记组key，供 _toggle_expand 定位

            self._file_list_layout.addWidget(group_widget)

        # 更新分页导航
        self._page_nav.update_state(self._page, total_pages)
        # 打印当前页组 checkbox
        group_states = {}
        for dk in page_groups:
            indices = self._groups[dk]
            ac = all(self._video_mgr.is_checked(self._files[i]["path"])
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

            play_btn = QPushButton("▶ 播放")
            play_btn.setToolTip("用系统播放器打开")
            play_btn.setStyleSheet(f"""
                QPushButton {{ background-color: transparent; border: 1px solid #60a5fa; color: #60a5fa; font-size: 12px; border-radius: 4px; padding: 2px 8px; }}
                QPushButton:hover {{ background-color: #60a5fa; color: #fff; }}
            """)
            play_btn.clicked.connect(lambda checked, p=fp: _safe_startfile(p))
            layout.addWidget(play_btn)

            del_btn = QPushButton("🗑")
            del_btn.setFixedWidth(28)
            del_btn.setToolTip("删除文件（送入回收站）")
            del_btn.setStyleSheet("""
                QPushButton { background-color: transparent; border: 1px solid #e94560; color: #e94560; font-size: 12px; border-radius: 4px; padding: 2px 6px; }
                QPushButton:hover { background-color: #e94560; color: #fff; }
            """)
            del_btn.clicked.connect(lambda checked, i=idx: self._delete_file(i))
            layout.addWidget(del_btn)

        elif f.get("maybe_dup"):
            # 疑似重复文件：橙色
            cb = QCheckBox()
            cb.blockSignals(True)
            cb.setChecked(self._video_mgr.is_checked(fp))
            cb.blockSignals(False)
            cb.clicked.connect(lambda checked, p=fp: self._video_mgr.toggle(p, checked))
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
            size_label.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
            layout.addWidget(size_label)

            play_btn = QPushButton("▶ 播放")
            play_btn.setToolTip("用系统播放器打开")
            play_btn.setStyleSheet(f"""
                QPushButton {{ background-color: transparent; border: 1px solid #60a5fa; color: #60a5fa; font-size: 12px; border-radius: 4px; padding: 2px 8px; }}
                QPushButton:hover {{ background-color: #60a5fa; color: #fff; }}
            """)
            play_btn.clicked.connect(lambda checked, p=fp: _safe_startfile(p))
            layout.addWidget(play_btn)

            del_btn = QPushButton("🗑")
            del_btn.setFixedWidth(28)
            del_btn.setToolTip("删除重复文件（送入回收站）")
            del_btn.setStyleSheet("""
                QPushButton { background-color: transparent; border: 1px solid #e94560; color: #e94560; font-size: 12px; border-radius: 4px; padding: 2px 6px; }
                QPushButton:hover { background-color: #e94560; color: #fff; }
            """)
            del_btn.clicked.connect(lambda checked, i=idx: self._delete_file(i))
            layout.addWidget(del_btn)

        else:
            # 新文件：绿色
            cb = QCheckBox()
            cb.blockSignals(True)
            cb.setChecked(self._video_mgr.is_checked(fp))
            cb.blockSignals(False)
            cb.clicked.connect(lambda checked, p=fp: self._video_mgr.toggle(p, checked))
            layout.addWidget(cb)

            name_label = QLabel(fn)
            name_label.setStyleSheet("color: #00b894; font-size: 13px;")
            name_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            layout.addWidget(name_label)

            # 标签选择
            file_tags = f.get("tags", [])
            tag_picker = TagPicker(file_tags)
            tag_picker.tag_changed.connect(lambda picker=tag_picker, fi=f: fi.__setitem__("tags", picker.values()))
            self._file_pickers[fp] = tag_picker
            layout.addWidget(tag_picker)

            size_label = QLabel(sz)
            size_label.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
            layout.addWidget(size_label)

            play_btn = QPushButton("▶ 播放")
            play_btn.setToolTip("用系统播放器打开")
            play_btn.setStyleSheet(f"""
                QPushButton {{ background-color: transparent; border: 1px solid #60a5fa; color: #60a5fa; font-size: 12px; border-radius: 4px; padding: 2px 8px; }}
                QPushButton:hover {{ background-color: #60a5fa; color: #fff; }}
            """)
            play_btn.clicked.connect(lambda checked, p=fp: _safe_startfile(p))
            layout.addWidget(play_btn)

            del_btn = QPushButton("🗑")
            del_btn.setFixedWidth(28)
            del_btn.setToolTip("删除文件（送入回收站）")
            del_btn.setStyleSheet("""
                QPushButton { background-color: transparent; border: 1px solid #e94560; color: #e94560; font-size: 12px; border-radius: 4px; padding: 2px 6px; }
                QPushButton:hover { background-color: #e94560; color: #fff; }
            """)
            del_btn.clicked.connect(lambda checked, i=idx: self._delete_file(i))
            layout.addWidget(del_btn)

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

    def _apply_batch_tags(self):
        """批量打标签：只应用到勾选的文件 + 同步组级picker"""
        tags = self._batch_picker.values()
        # 更新文件数据
        for f in self._files:
            if not f.get("exists") and self._video_mgr.is_checked(f["path"]):
                f["tags"] = list(tags)
        # 同步文件级 TagPicker
        for fp, picker in self._file_pickers.items():
            if self._video_mgr.is_checked(fp):
                picker.set_values(list(tags))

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
        """组批量重命名 — 支持全部重命名 + 5条规则"""
        indices = self._groups.get(dir_path, [])
        fps = [(i, self._files[i]["path"]) for i in indices]
        if not fps:
            self._st.setText("请先勾选该组文件!")
            self._st.setStyleSheet("color: red; font-size: 12px;")
            return

        # 提取文件夹名作为推荐名称
        folder_name = os.path.basename(dir_path)

        def on_apply(sel, rules, rename_all, base_name, start_num):
            """执行批量重命名"""
            if rename_all:
                # 全部重命名模式：直接逐文件改名
                ok = fail = 0
                for idx, (i, fp) in enumerate(sel):
                    old_name = os.path.basename(fp)
                    ext = os.path.splitext(old_name)[1]
                    new_name = f"{base_name}-{start_num + idx}{ext}"
                    if old_name == new_name:
                        ok += 1
                        continue
                    new_path = os.path.join(os.path.dirname(fp), new_name)
                    if os.path.exists(new_path):
                        fail += 1
                        continue
                    try:
                        os.rename(fp, new_path)
                        self._files[i]["path"] = new_path
                        ok += 1
                    except OSError:
                        fail += 1
                self._show()
                self._st.setText(f"重命名: {ok}成功 {fail}失败")
                self._st.setStyleSheet(
                    f"color: {'green' if fail == 0 else C['warn']}; font-size: 12px;")
            else:
                # 规则模式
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

        dialog = _BatchRenameDialog(self, fps, on_apply, folder_name)
        dialog.exec()

    # ── 展开/折叠 ───────────────────────────────────────────

    def _toggle_expand(self, dk: str):
        if dk in self._expanded:
            self._expanded.discard(dk)
        else:
            self._expanded.add(dk)
        # 直接切换对应组的展开状态，不重建整个页面
        for i in range(self._file_list_layout.count()):
            w = self._file_list_layout.itemAt(i).widget()
            if hasattr(w, '_group_key') and w._group_key == dk:
                w.set_expanded(dk in self._expanded)
                break

    def _toggle_group(self, indices: list, state: bool):
        for i in indices:
            f = self._files[i]
            if not f["exists"]:
                self._video_mgr.toggle(f["path"], state)
        self._show()  # 组级勾选需要重建（组头 checkbox + 所有文件行）

    def _go(self, page: int):
        """跳转到指定页码"""
        self._page = page
        self._show()

    def _copy_path(self, text: str):
        """复制文本到剪贴板"""
        clipboard = QApplication.clipboard()
        clipboard.setText(text)

    def _delete_file(self, idx: int):
        """删除文件行：送回收站 + 从列表中移除"""
        fp = self._files[idx]["path"]
        if not os.path.exists(fp):
            self._st.setText("文件不存在")
            self._st.setStyleSheet("color: red; font-size: 12px;")
            return

        from send2trash import send2trash

        def do_del():
            try:
                send2trash(fp)
            except OSError as e:
                self._st.setText(f"删除失败: {e}")
                self._st.setStyleSheet("color: red; font-size: 12px;")
                return

            # 清理状态
            self._files.pop(idx)
            self._video_mgr.toggle(fp, False)
            self._file_pickers.pop(fp, None)
            # 重建分组（索引变了）
            self._build_groups()
            self._st.setText(f"已删除: {os.path.basename(fp)}")
            self._st.setStyleSheet("color: green; font-size: 12px;")
            self._show()

        show_confirm(self, "确认删除",
                     f"将 {os.path.basename(fp)} 送入回收站\n\n不可撤销！",
                     on_confirm=do_del, danger=True)

    # ── 入库 ────────────────────────────────────────────────

    def _run(self):
        """入库入口：勾选文件优先，无勾选则全部入库"""
        if self._import_busy:
            _log.warning("入库: 已有入库任务进行中")
            return

        new_files = [f for f in self._files
                     if not f["exists"] and self._video_mgr.is_checked(f["path"])]
        if not new_files:
            new_files = [f for f in self._files if not f["exists"]]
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
        """弹窗显示逐条入库进度（MD5由ingest_files逐条计算，不卡UI）"""
        if self._import_busy:
            return
        self._import_busy = True
        self._import_btn.setEnabled(False)

        total = len(new_files)
        progress_dlg = ImportProgressDialog(self, total, "视频入库中...")
        progress_dlg._import_active = True  # 标记入库进行中，closeEvent 检查此标记
        progress_dlg.show()

        def task(report):
            return ingest_files(new_files, on_file=report)

        def _dlg_ok():
            """检查进度弹窗是否仍然存活（防止窗口关闭后访问已销毁控件）。"""
            try:
                # 尝试访问 C++ 对象属性，已销毁则抛出 RuntimeError
                _ = progress_dlg.isVisible()
                return True
            except RuntimeError:
                return False

        def on_progress(done_t, total_t, info):
            """逐条进度回调（主线程，由 signal 调度）"""
            if isinstance(info, dict) and _dlg_ok():
                progress_dlg.append_log(done_t, total_t, info)

        def on_done(result):
            """入库完成（主线程）"""
            self._import_busy = False
            self._import_btn.setEnabled(True)
            if _dlg_ok():
                progress_dlg._import_active = False
                if isinstance(result, dict):
                    progress_dlg.set_done(result)
                    self._st.setText(
                        f"入库完成: {result.get('ok', 0)}/{total}")
                    self._st.setStyleSheet("color: green; font-size: 12px;")
                    for f in new_files:
                        f["exists"] = True
                    # 重新扫描目录，已入库文件自动消失
                    self._scan()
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
            self._import_busy = False
            self._import_btn.setEnabled(True)
            if _dlg_ok():
                progress_dlg._import_active = False
                progress_dlg._log.append(
                    f'<span style="color:#e94560;">错误: {msg}</span>')
                progress_dlg._close_btn.setVisible(True)

        # 断开旧 worker 信号
        if self._import_worker is not None:
            try:
                self._import_worker.signals.progress.disconnect()
                self._import_worker.signals.finished.disconnect()
                self._import_worker.signals.error.disconnect()
            except (RuntimeError, TypeError):
                pass

        self._import_worker = LongWorker(task, parent=self)
        self._import_worker.signals.progress.connect(on_progress, Qt.QueuedConnection)
        self._import_worker.signals.finished.connect(on_done, Qt.QueuedConnection)
        self._import_worker.signals.error.connect(on_error, Qt.QueuedConnection)
        self._import_worker.finished.connect(self._import_worker.deleteLater)
        # 延迟启动，让弹窗先渲染
        QTimer.singleShot(100, self._import_worker.start)


def _show_dup_dialog(parent, dup_details: list[dict]):
    """弹窗展示入库跳过的重复图片，支持预览/删除/补录。"""
    from PySide6.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QFrame,
        QMessageBox,
    )
    from PySide6.QtGui import QPixmap
    from PySide6.QtCore import Qt as Qt2

    dlg = QDialog(parent)
    dlg.setWindowTitle(f"跳过 {len(dup_details)} 张重复图片")
    dlg.setMinimumWidth(700)
    dlg.setMaximumHeight(750)
    dlg.setStyleSheet("QDialog { background-color: #1a1d2e; }")

    layout = QVBoxLayout(dlg)
    layout.setSpacing(8)

    tip = QLabel(
        f"以下 {len(dup_details)} 张图片与库中已有图片重复（MD5 一致），已自动跳过。\n"
        "可预览确认后删除源文件，或强制补录到当前图集。"
    )
    tip.setWordWrap(True)
    tip.setStyleSheet("color: #e9a040; font-size: 12px; padding: 8px;")
    layout.addWidget(tip)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

    container = QFrame()
    container.setStyleSheet("background: transparent;")
    clayout = QVBoxLayout(container)
    clayout.setSpacing(6)

    pending_del = []      # (source_path, row_widget)
    pending_reingest = [] # dup_detail dict

    for d in dup_details:
        row = QFrame()
        row.setStyleSheet(
            "QFrame { background: #222640; border: 1px solid #333; border-radius: 6px; }"
        )
        rl = QHBoxLayout(row)
        rl.setContentsMargins(8, 6, 8, 6)
        rl.setSpacing(8)

        src_path = d.get("source_path", "")
        src_name = d.get("source_name", "")
        exist_path = os.path.join(d.get("album_path", ""), d.get("filename", ""))
        exist_name = d.get("filename", "")
        exist_image_id = d.get("image_id", 0)
        exist_thumb = d.get("thumb_path", "")

        # ── 左: 新图（源文件）──
        src_col = _make_image_card(
            src_path, f"新导入: {src_name}", "#60a5fa", "源文件",
            lambda p=src_path: _safe_startfile(p) if p and os.path.exists(p) else None,
            lambda p=src_path, r=row: _do_delete_file(p, r),
        )
        rl.addWidget(src_col, 1)

        # ── VS 分隔 ──
        vs = QLabel("VS")
        vs.setFixedWidth(30)
        vs.setAlignment(Qt2.AlignCenter)
        vs.setStyleSheet("color: #e9a040; font-size: 14px; font-weight: bold;")
        rl.addWidget(vs)

        # ── 右: 库中已有 ──
        exist_col = _make_image_card(
            exist_thumb or exist_path,
            f"库中: {d.get('album_name', '?')} / {exist_name}",
            "#e9a040", "库中已有",
            lambda p=exist_path: _safe_startfile(p) if p and os.path.exists(p) else (
                _safe_startfile(exist_thumb) if exist_thumb and os.path.exists(exist_thumb) else None
            ),
            lambda r=row, eid=exist_image_id, aid=d.get('album_id',''):
                _do_delete_existing(eid, aid, r, parent),
        )
        rl.addWidget(exist_col, 1)

        # ── 补录按钮 ──
        re_btn = QPushButton("补录")
        re_btn.setFixedSize(50, 24)
        re_btn.setStyleSheet(
            "QPushButton { background: #2a4a2a; color: #34d399; border: none; "
            "border-radius: 3px; font-size: 11px; }"
            "QPushButton:hover { background: #3a5a3a; }"
        )
        re_btn.clicked.connect(
            lambda checked=False, d=d, r=row:
            _do_reingest_dup(d, r, parent)
        )
        rl.addWidget(re_btn)

        clayout.addWidget(row)

    scroll.setWidget(container)
    layout.addWidget(scroll)

    close_btn = QPushButton("关闭")
    close_btn.setFixedWidth(80)
    close_btn.setStyleSheet(
        "QPushButton { background: #333; color: #ccc; border: 1px solid #555; "
        "border-radius: 4px; padding: 6px 16px; font-size: 12px; }"
        "QPushButton:hover { background: #444; }"
    )
    close_btn.clicked.connect(dlg.accept)
    layout.addWidget(close_btn, alignment=Qt2.AlignRight)

    dlg.exec()


def _make_image_card(img_path: str, label: str, accent: str, tag: str,
                     on_preview, on_delete):
    """创建图片卡片: 预览图 + 标签 + 预览/删除按钮。"""
    from PySide6.QtGui import QPixmap
    from PySide6.QtCore import Qt as Qt2

    card = QFrame()
    card.setStyleSheet("background: transparent;")
    cl = QVBoxLayout(card)
    cl.setContentsMargins(0, 0, 0, 0)
    cl.setSpacing(4)

    # 预览图
    thumb = QLabel()
    thumb.setFixedSize(120, 90)
    thumb.setAlignment(Qt2.AlignCenter)
    thumb.setStyleSheet(
        f"background: #1a1d2e; border: 1px solid {accent}; border-radius: 4px;"
    )
    if img_path and os.path.exists(img_path):
        pix = QPixmap(img_path)
        if not pix.isNull():
            thumb.setPixmap(pix.scaled(118, 88, Qt2.KeepAspectRatio, Qt2.SmoothTransformation))
    else:
        thumb.setText("无预览")
        thumb.setStyleSheet("color: #444; font-size: 10px; background: #1a1d2e; "
                           f"border: 1px solid {accent}; border-radius: 4px;")
    cl.addWidget(thumb)

    # 标签
    tag_lbl = QLabel(tag)
    tag_lbl.setAlignment(Qt2.AlignCenter)
    tag_lbl.setStyleSheet(f"color: {accent}; font-size: 9px; font-weight: bold;")
    cl.addWidget(tag_lbl)

    # 文件名
    name_lbl = QLabel(label)
    name_lbl.setWordWrap(True)
    name_lbl.setMaximumHeight(30)
    name_lbl.setStyleSheet("color: #999; font-size: 10px;")
    cl.addWidget(name_lbl)

    # 按钮行
    bl = QHBoxLayout()
    bl.setSpacing(4)

    pv = QPushButton("预览")
    pv.setFixedSize(50, 22)
    pv.setStyleSheet(
        f"QPushButton {{ background: #2a3a5c; color: {accent}; border: none; "
        "border-radius: 3px; font-size: 10px; }}"
        "QPushButton:hover { background: #3a4a6c; }"
    )
    pv.clicked.connect(on_preview)
    bl.addWidget(pv)

    dl = QPushButton("删除")
    dl.setFixedSize(50, 22)
    dl.setStyleSheet(
        "QPushButton { background: #4a2020; color: #e17055; border: none; "
        "border-radius: 3px; font-size: 10px; }"
        "QPushButton:hover { background: #5a3030; }"
    )
    dl.clicked.connect(on_delete)
    bl.addWidget(dl)

    cl.addLayout(bl)
    return card


def _do_delete_file(path: str, row):
    """删除磁盘文件并隐藏行。"""
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass
    row.setVisible(False)


def _do_delete_existing(image_id: int, album_id: str, row, parent):
    """从库中删除已有图片（image_file + SSD 缩略图 + 更新计数）。"""
    from PySide6.QtWidgets import QMessageBox

    reply = QMessageBox.question(
        parent, "确认删除",
        f"将从库中删除该图片记录。\n原图文件和缩略图将被移除。\n确认？",
        QMessageBox.Yes | QMessageBox.No
    )
    if reply != QMessageBox.Yes:
        return

    from components.database.image import delete_image
    if delete_image(image_id):
        row.setVisible(False)


def _do_reingest_dup(d: dict, row, parent):
    """补录：强行写入 image_file，允许同 hash 存在于两个图集。"""
    from PySide6.QtWidgets import QMessageBox
    from components.database.image import add_images_batch, update_one, get_album_images

    new_aid = d.get("new_album_id", "")
    source_name = d.get("source_name", "")
    source_path = d.get("source_path", "")

    if not new_aid:
        QMessageBox.warning(parent, "补录失败", "缺少新图集信息")
        return

    reply = QMessageBox.question(
        parent, "确认补录",
        f"将 {source_name} 强制写入新图集。\n"
        "同 hash 图片可能已存在于其他图集。\n\n确认？",
        QMessageBox.Yes | QMessageBox.No
    )
    if reply != QMessageBox.Yes:
        return

    img_meta = {
        "filename": source_name,
        "file_hash": d.get("source_hash", d.get("file_hash", "")),
        "file_size": os.path.getsize(source_path) if source_path and os.path.exists(source_path) else 0,
        "width": d.get("width", 0),
        "height": d.get("height", 0),
        "orientation": d.get("orientation", 0),
        "format": d.get("format", os.path.splitext(source_name)[1].lstrip(".").lower()),
    }
    add_images_batch(new_aid, [img_meta])
    update_one(new_aid, image_count=len(get_album_images(new_aid)))

    row.setVisible(False)
    QMessageBox.information(parent, "补录完成", f"{source_name} 已写入图集")
