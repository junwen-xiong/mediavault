"""文件整理 — 懒加载目录树 + 右键批量操作 + 文件预览

设计决策:
  不用 QFileSystemModel（启动慢、监控全盘变化）。
  改用 QTreeView + 懒加载：展开时才用 os.scandir() 读取子目录，不展开不加载。
  因此秒开，大机械盘也不卡。
"""
import os, shutil

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QLabel, QTreeView, QMenu, QDialog, QCheckBox, QFileDialog,
    QMessageBox, QHeaderView, QInputDialog, QScrollArea,
    QTextEdit, QProgressBar, QSplitter,
    QListWidget, QListWidgetItem, QFrame,
)
from PySide6.QtCore import Qt, QDir, QModelIndex, QTimer, QSize, QAbstractItemModel
from PySide6.QtGui import QAction, QFont, QPixmap, QIcon, QStandardItemModel, QStandardItem
from ui_qt.styles import C
from ui_qt.widgets.confirm_dialog import show_confirm
from ui_qt.worker import LongWorker
from components.hashing import file_hash, dir_fingerprint, album_fingerprint
from components.video.scanner import extract_pattern
from components.config import get_pref, save_pref

# 占位符标记，展开时识别并替换
_PLACEHOLDER = "__loading__"


class OrganizerPage(QWidget):
    """文件整理 — 懒加载目录树 + 可注册右键菜单"""

    def __init__(self):
        super().__init__()
        self._context_actions: list[tuple[str, callable, bool]] = [
            ("📝 子文件夹批量重命名...", self._rename_subfolders, False),
            ("📦 按数量拆分文件...", self._split_files, False),
            ("📂 展开单目录", self._flatten_one, False),
            ("── 垃圾清理 ──", None, True),
            ("🔍 智能发现垃圾...", self._smart_find, False),
            ("🔁 查找重复文件夹...", self._dup_dirs, False),
            ("🗑 扫描空文件夹...", self._empty_dirs, False),
            ("🔍 与库比对查重...", self._check_library_dup, False),
            ("📎 以文件为样本找重复...", self._find_by_file, True),
            ("📁 以文件夹为样本找重复...", self._find_by_folder, False),
            ("── 工具 ──", None, True),
            ("📋 复制路径", self._copy_path, False),
            ("📁 在资源管理器中打开", self._open_in_explorer, False),
        ]
        self._build_ui()

    # ── 内置右键回调 ──────────────────────────────────────────

    def _copy_path(self, dir_path: str):
        from PySide6.QtWidgets import QApplication
        QApplication.instance().clipboard().setText(dir_path)

    def _open_in_explorer(self, dir_path: str):
        os.startfile(dir_path)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignTop)

        title_row = QHBoxLayout()
        title = QLabel("文件整理")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['warn']};")
        title_row.addWidget(title)
        title_row.addStretch()
        refresh_btn = QPushButton("🔄 刷新")
        refresh_btn.clicked.connect(self._refresh)
        title_row.addWidget(refresh_btn)
        layout.addLayout(title_row)

        jump_row = QHBoxLayout()
        jump_row.setSpacing(8)
        jump_row.addWidget(QLabel("跳转:"))
        self._jump_input = QLineEdit()
        self._jump_input.setPlaceholderText("粘贴路径后回车跳转...")
        last = get_pref("organizer_last_jump", "")
        if last:
            self._jump_input.setText(last)
        self._jump_input.returnPressed.connect(self._jump_to)
        jump_row.addWidget(self._jump_input, 1)
        layout.addLayout(jump_row)

        # ── 主区域 ──
        splitter = QSplitter(Qt.Horizontal)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background: {C['border']}; width: 2px; }}")

        # 左：懒加载目录树
        self._model = QStandardItemModel()
        self._model.setHorizontalHeaderLabels(["名称"])
        self._tree = QTreeView()
        self._tree.setModel(self._model)
        self._tree.setHeaderHidden(False)
        self._tree.header().setStretchLastSection(True)
        self._tree.setAnimated(True)
        self._tree.setIndentation(18)
        self._tree.setMinimumWidth(260)
        self._tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        self._tree.selectionModel().selectionChanged.connect(self._on_tree_selection)
        self._tree.expanded.connect(self._on_expand)
        self._tree.setStyleSheet(f"""
            QTreeView {{
                background-color: {C['sidebar']};
                border: 1px solid {C['border']};
                border-radius: 8px;
                color: {C['text']};
                font-size: 13px;
            }}
            QTreeView::item {{ padding: 4px 6px; }}
            QTreeView::item:hover {{ background-color: {C['card']}; }}
            QTreeView::item:selected {{
                background-color: rgba(0,184,148,0.2); color: {C['accent']}; }}
            QHeaderView::section {{
                background-color: {C['card']}; color: {C['text_dim']};
                border: none; border-bottom: 1px solid {C['border']};
                padding: 4px 8px; font-size: 12px; }}
        """)
        splitter.addWidget(self._tree)

        # 右：文件列表 + 预览
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(4)

        self._file_list = QListWidget()
        self._file_list.setIconSize(QSize(48, 48))
        self._file_list.setResizeMode(QListWidget.Adjust)
        self._file_list.setViewMode(QListWidget.IconMode)
        self._file_list.setSpacing(8)
        self._file_list.setMinimumHeight(160)
        self._file_list.itemClicked.connect(self._on_file_clicked)
        self._file_list.itemDoubleClicked.connect(self._on_file_double_clicked)
        self._file_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {C['sidebar']};
                border: 1px solid {C['border']};
                border-radius: 8px;
                color: {C['text']};
                font-size: 11px;
            }}
            QListWidget::item {{
                background: {C['card']};
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 6px;
                width: 80px;
            }}
            QListWidget::item:hover {{ border-color: {C['border_hover']}; }}
            QListWidget::item:selected {{
                border-color: {C['accent']};
                background-color: rgba(0,184,148,0.15);
            }}
        """)
        right_layout.addWidget(self._file_list, 1)

        self._preview_frame = QFrame()
        self._preview_frame.setMinimumHeight(180)
        self._preview_frame.setMaximumHeight(320)
        self._preview_frame.setStyleSheet(f"""
            QFrame {{ background-color: #0a0f18; border: 1px solid {C['border']};
            border-radius: 8px; }}
        """)
        preview_layout = QVBoxLayout(self._preview_frame)
        preview_layout.setContentsMargins(8, 8, 8, 8)
        self._preview_label = QLabel("选择一个文件以预览")
        self._preview_label.setAlignment(Qt.AlignCenter)
        self._preview_label.setStyleSheet(
            f"color: {C['muted']}; font-size: 12px; border: none;")
        self._preview_label.setScaledContents(False)
        preview_layout.addWidget(self._preview_label)
        self._preview_info = QLabel("")
        self._preview_info.setAlignment(Qt.AlignCenter)
        self._preview_info.setStyleSheet(
            f"color: {C['text_dim']}; font-size: 11px; border: none;")
        preview_layout.addWidget(self._preview_info)
        right_layout.addWidget(self._preview_frame)
        splitter.addWidget(right_panel)
        splitter.setSizes([350, 550])
        layout.addWidget(splitter, 1)

        hint = QLabel("右键目录 → 批量操作  |  双击文件 → 系统查看器打开  |  单击文件 → 预览")
        hint.setStyleSheet(f"color: {C['muted']}; font-size: 11px; padding: 2px 0;")
        layout.addWidget(hint)

        # 初始加载根节点
        self._populate_root()

    # ═══════════════════════════════════════════════════════════
    # 懒加载目录树
    # ═══════════════════════════════════════════════════════════

    def _populate_root(self):
        """初始化根节点：列出 Windows 驱动器"""
        self._model.removeRows(0, self._model.rowCount())
        for d in self._list_subdirs(""):
            item = QStandardItem(f"📁 {d}")
            item.setData(d, Qt.UserRole)
            item.setData(True, Qt.UserRole + 1)  # is_dir
            item.setEditable(False)
            # 加占位符，让展开箭头出现
            placeholder = QStandardItem(_PLACEHOLDER)
            placeholder.setData("", Qt.UserRole)
            item.appendRow(placeholder)
            self._model.appendRow(item)

    def _list_subdirs(self, parent_path: str) -> list[str]:
        """列出路径下的所有子目录（使用 os.scandir，极快）"""
        if not parent_path:
            # 列出驱动器
            import string
            drives = []
            for letter in string.ascii_uppercase:
                p = f"{letter}:\\"
                if os.path.exists(p):
                    drives.append(p)
            return drives
        try:
            with os.scandir(parent_path) as it:
                return sorted([
                    e.path for e in it if e.is_dir() and not e.name.startswith('.')
                ])
        except (OSError, PermissionError):
            return []

    def _on_expand(self, index: QModelIndex):
        """展开节点时懒加载子目录"""
        item = self._model.itemFromIndex(index)
        if not item:
            return

        # 检查是否需要加载（第一个子节点文本是不是占位符）
        if item.rowCount() == 0:
            return
        first = item.child(0)
        if first and first.text() != _PLACEHOLDER:
            return

        # 移除占位符
        item.removeRows(0, item.rowCount())

        path = item.data(Qt.UserRole)
        for d in self._list_subdirs(path):
            child = QStandardItem(os.path.basename(d))
            child.setData(d, Qt.UserRole)
            child.setData(True, Qt.UserRole + 1)
            child.setEditable(False)
            if len(d) < 200:  # 跳过深层路径（大概率是系统目录）
                placeholder = QStandardItem(_PLACEHOLDER)
                placeholder.setData("", Qt.UserRole)
                child.appendRow(placeholder)
            item.appendRow(child)

    def _refresh(self):
        """刷新当前选中节点及其子节点"""
        idx = self._tree.currentIndex()
        if idx.isValid():
            item = self._model.itemFromIndex(idx)
            if item:
                path = item.data(Qt.UserRole)
                item.removeRows(0, item.rowCount())
                placeholder = QStandardItem(_PLACEHOLDER)
                placeholder.setData("", Qt.UserRole)
                item.appendRow(placeholder)
                self._tree.collapse(idx)
                self._tree.expand(idx)
        else:
            self._populate_root()

    def _jump_to(self):
        """跳转到指定路径"""
        path = self._jump_input.text().strip()
        if not path or not os.path.isdir(path):
            self._jump_input.setStyleSheet("border: 1px solid #e94560;")
            return
        self._jump_input.setStyleSheet("")
        save_pref("organizer_last_jump", path)

        # 逐层构建节点直到目标路径
        parts = path.replace('\\', '/').split('/')
        if parts and ':' in parts[0]:
            parts[0] = parts[0] + '\\'  # 恢复 D: → D:\
        if parts and parts[0].endswith('\\'):
            current_path = parts[0]
        else:
            current_path = ''

        # 确保根节点存在
        if self._model.rowCount() == 0:
            self._populate_root()

        parent_item = self._model.invisibleRootItem()
        # 找驱动器
        for r in range(parent_item.rowCount()):
            drv_item = parent_item.child(r)
            if drv_item.data(Qt.UserRole) == current_path:
                parent_item = drv_item
                break

        idx = self._model.indexFromItem(parent_item)
        self._tree.setExpanded(idx, True)
        # 展开驱动下的子目录时需要等懒加载完成
        QTimer.singleShot(200, lambda: self._jump_expand(
            path.replace('\\', '/').split('/')[1:], parent_item))

    def _jump_expand(self, parts: list[str], parent_item: QStandardItem):
        """递归展开到目标路径"""
        if not parts:
            idx = self._model.indexFromItem(parent_item)
            self._tree.scrollTo(idx)
            self._tree.setCurrentIndex(idx)
            return
        target = parts[0]
        for r in range(parent_item.rowCount()):
            child = parent_item.child(r)
            if child.text() == target or child.data(Qt.UserRole) and \
               os.path.basename(child.data(Qt.UserRole)) == target:
                idx = self._model.indexFromItem(child)
                self._tree.setExpanded(idx, True)
                QTimer.singleShot(150, lambda: self._jump_expand(parts[1:], child))
                return

    def _current_dir(self) -> str:
        idx = self._tree.currentIndex()
        if not idx.isValid():
            return ""
        item = self._model.itemFromIndex(idx)
        return item.data(Qt.UserRole) if item else ""

    # ═══════════════════════════════════════════════════════════
    # 右键菜单
    # ═══════════════════════════════════════════════════════════

    def _on_context_menu(self, pos):
        idx = self._tree.indexAt(pos)
        if not idx.isValid():
            return
        item = self._model.itemFromIndex(idx)
        dir_path = item.data(Qt.UserRole) if item else ""
        if not dir_path or not os.path.isdir(dir_path):
            return
        self._tree.setCurrentIndex(idx)

        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 6px;
                padding: 4px;
                color: {C['text']};
            }}
            QMenu::item {{
                padding: 8px 32px 8px 16px;
                border-radius: 4px;
            }}
            QMenu::item:selected {{
                background-color: rgba(0,184,148,0.15);
                color: {C['accent']};
            }}
            QMenu::separator {{
                height: 1px;
                background: {C['border']};
                margin: 4px 8px;
            }}
        """)

        for label, callback, sep in self._context_actions:
            if sep:
                menu.addSeparator()
            if callback is None:
                action = QAction(label, menu)
                action.setEnabled(False)
                menu.addAction(action)
                continue
            action = QAction(label, menu)
            action.triggered.connect(
                lambda checked, cb=callback, d=dir_path: cb(d))
            menu.addAction(action)

        menu.exec(self._tree.viewport().mapToGlobal(pos))

    # ═══════════════════════════════════════════════════════════
    # 右侧面板：文件列表 + 预览
    # ═══════════════════════════════════════════════════════════

    _MAX_FILE_ITEMS = 500

    def _on_tree_selection(self):
        dir_path = self._current_dir()
        if not dir_path or not os.path.isdir(dir_path):
            return

        self._file_list.clear()
        self._preview_label.setText("")
        self._preview_info.setText("")
        self._thumb_queue = []

        img_exts = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.gif'}
        video_exts = {'.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm', '.m4v'}

        try:
            with os.scandir(dir_path) as it:
                entries = sorted(it, key=lambda e: e.name.lower())
        except OSError:
            return

        count = 0
        for entry in entries:
            if not entry.is_file():
                continue
            name = entry.name
            fp = entry.path
            ext = os.path.splitext(name)[1].lower()
            is_img = ext in img_exts
            is_video = ext in video_exts
            if not is_img and not is_video:
                continue

            count += 1
            if count > self._MAX_FILE_ITEMS:
                over = QListWidgetItem(f"... 还有 {len(entries) - self._MAX_FILE_ITEMS}+ 个文件")
                over.setFlags(Qt.NoItemFlags)
                over.setForeground(Qt.gray)
                self._file_list.addItem(over)
                break

            item = QListWidgetItem(name)
            item.setToolTip(fp)
            item.setData(Qt.UserRole, fp)

            if is_img:
                item.setText(f"🖼 {name}")
                self._thumb_queue.append((item, fp))
            else:
                item.setText(f"🎬 {name}")

            self._file_list.addItem(item)

        if self._thumb_queue:
            self._thumb_idx = 0
            QTimer.singleShot(10, self._load_thumb_batch)

    def _load_thumb_batch(self):
        batch = 0
        while self._thumb_idx < len(self._thumb_queue) and batch < 5:
            item, fp = self._thumb_queue[self._thumb_idx]
            try:
                pix = QPixmap(fp)
                if not pix.isNull():
                    pix = pix.scaled(72, 72, Qt.KeepAspectRatio,
                                     Qt.SmoothTransformation)
                    item.setIcon(QIcon(pix))
                    item.setText(os.path.basename(fp))
            except Exception:
                pass
            self._thumb_idx += 1
            batch += 1
        if self._thumb_idx < len(self._thumb_queue):
            QTimer.singleShot(30, self._load_thumb_batch)

    def _on_file_clicked(self, item: QListWidgetItem):
        fp = item.data(Qt.UserRole)
        if not fp or not os.path.isfile(fp):
            return
        ext = os.path.splitext(fp)[1].lower()
        img_exts = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.gif'}

        try:
            sz = os.path.getsize(fp)
            sz_str = f"{sz / 1024:.0f}KB" if sz < 1024 * 1024 else f"{sz / 1024 / 1024:.1f}MB"
        except OSError:
            sz_str = ""

        if ext in img_exts:
            pix = QPixmap(fp)
            if not pix.isNull():
                pix = pix.scaled(self._preview_frame.width() - 20, 280,
                                 Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self._preview_label.setPixmap(pix)
                self._preview_info.setText(
                    f"{os.path.basename(fp)}  |  {pix.width()}×{pix.height()}  |  {sz_str}")
            else:
                self._preview_label.setText("无法预览")
                self._preview_info.setText(f"{os.path.basename(fp)}  |  {sz_str}")
        else:
            self._preview_label.setText("🎬")
            self._preview_label.setStyleSheet(
                f"color: {C['text_dim']}; font-size: 36px; border: none;")
            self._preview_info.setText(f"🎬 {os.path.basename(fp)}  |  {sz_str}")

    def _on_file_double_clicked(self, item: QListWidgetItem):
        fp = item.data(Qt.UserRole)
        if fp and os.path.isfile(fp):
            os.startfile(fp)

    # ═══════════════════════════════════════════════════════════
    # 子文件夹批量重命名
    # ═══════════════════════════════════════════════════════════

    def _rename_subfolders(self, parent_dir: str):
        subdirs = sorted([
            d for d in os.listdir(parent_dir)
            if os.path.isdir(os.path.join(parent_dir, d))
        ])
        if not subdirs:
            QMessageBox.information(self, "提示", "该目录下没有子文件夹")
            return
        dlg = _RenameDirsDialog(self, parent_dir, subdirs, on_apply=self._refresh)
        dlg.exec()

    # ═══════════════════════════════════════════════════════════
    # 按数量拆分文件
    # ═══════════════════════════════════════════════════════════

    def _split_files(self, parent_dir: str):
        files = sorted([
            f for f in os.listdir(parent_dir)
            if os.path.isfile(os.path.join(parent_dir, f))
        ])
        if not files:
            QMessageBox.information(self, "提示", "该目录下没有文件")
            return
        dlg = _SplitFilesDialog(self, parent_dir, files, on_done=self._refresh)
        dlg.exec()

    # ═══════════════════════════════════════════════════════════
    # 展开单目录
    # ═══════════════════════════════════════════════════════════

    def _flatten_one(self, parent_dir: str):
        total = 0
        while True:
            moved = 0
            for dp, dns, fns in os.walk(parent_dir, topdown=False):
                if dp == parent_dir:
                    continue
                try:
                    items = os.listdir(dp)
                except OSError:
                    continue
                has_files = any(os.path.isfile(os.path.join(dp, x)) for x in items)
                subdirs = [x for x in items if os.path.isdir(os.path.join(dp, x))]
                if not has_files and len(subdirs) == 1:
                    child = os.path.join(dp, subdirs[0])
                    try:
                        for x in os.listdir(child):
                            shutil.move(os.path.join(child, x), os.path.join(dp, x))
                        os.rmdir(child)
                        moved += 1
                    except OSError:
                        pass
            if moved == 0:
                break
            total += moved
        if total > 0:
            self._refresh()
            QMessageBox.information(self, "完成", f"展开了 {total} 个单子目录")
        else:
            QMessageBox.information(self, "提示", "无需展开")

    # ═══════════════════════════════════════════════════════════
    # 垃圾清理（从 junk.py 迁移）
    # ═══════════════════════════════════════════════════════════

    def _smart_find(self, parent_dir: str):
        dlg = _JunkScanDialog(self, parent_dir, "智能发现垃圾", _do_smart_scan)
        dlg.exec()

    def _dup_dirs(self, parent_dir: str):
        dlg = _JunkScanDialog(self, parent_dir, "查找重复文件夹", _do_dup_dir_scan)
        dlg.exec()

    def _empty_dirs(self, parent_dir: str):
        dlg = _JunkScanDialog(self, parent_dir, "扫描空文件夹", _do_empty_dir_scan)
        dlg.exec()

    def _find_by_file(self, parent_dir: str):
        files, _ = QFileDialog.getOpenFileNames(self, "选择样本文件（可多选）")
        if not files:
            return
        dlg = _JunkScanDialog(self, parent_dir, "以文件为样本找重复",
                              lambda r, d=parent_dir, f=files: _do_manual_scan(r, d, f))
        dlg.exec()

    def _find_by_folder(self, parent_dir: str):
        ref = QFileDialog.getExistingDirectory(self, "选择参考文件夹")
        if not ref:
            return
        dlg = _JunkScanDialog(self, parent_dir, "以文件夹为样本找重复",
                              lambda r, d=parent_dir, rf=ref: _do_manual_dir_scan(r, d, rf))
        dlg.exec()

    def _check_library_dup(self, parent_dir: str):
        """与库比对查重 — 扫描目录中的文件，检查是否已在库中"""
        dlg = _JunkScanDialog(self, parent_dir, "与库比对查重",
                              lambda r, d=parent_dir: _do_library_dup_check(r, d),
                              lib_mode=True)
        dlg.exec()


# ═══════════════════════════════════════════════════════════════
# 垃圾扫描对话框（原 junk.py 逻辑）
# ═══════════════════════════════════════════════════════════════

class _JunkScanDialog(QDialog):
    def __init__(self, parent, target_dir: str, title: str, scan_fn, lib_mode: bool = False):
        super().__init__(parent)
        self._target_dir = target_dir
        self._scan_fn = scan_fn
        self._result: dict[str, list[str]] = {}
        self._sample: dict[str, str] = {}
        self._checks: dict[str, bool] = {}
        self._lib: dict[str, str] = {}
        self._lib_mode = lib_mode
        self._worker: LongWorker | None = None

        self.setWindowTitle(f"{title} — {os.path.basename(target_dir)}")
        self.setMinimumWidth(650)
        self.setMinimumHeight(450)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        self._status = QLabel("扫描中...")
        self._status.setStyleSheet(f"color: {C['text_dim']}; font-size: 13px;")
        layout.addWidget(self._status)

        self._progress = QProgressBar()
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(f"""
            QScrollArea {{ background-color: #0a0f18; border: 1px solid {C['border']};
            border-radius: 6px; }}
        """)
        self._scroll_content = QWidget()
        self._scroll_layout = QVBoxLayout(self._scroll_content)
        self._scroll_layout.setContentsMargins(8, 8, 8, 8)
        self._scroll_layout.setSpacing(4)
        self._scroll_layout.setAlignment(Qt.AlignTop)
        self._scroll.setWidget(self._scroll_content)
        layout.addWidget(self._scroll, 1)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        sel_all = QPushButton("全选")
        sel_all.clicked.connect(lambda: self._toggle_all(True))
        toolbar.addWidget(sel_all)
        desel_all = QPushButton("取消全选")
        desel_all.clicked.connect(lambda: self._toggle_all(False))
        toolbar.addWidget(desel_all)
        toolbar.addStretch()
        self._count_label = QLabel("")
        self._count_label.setStyleSheet(f"color: {C['text_dim']}; font-size: 12px;")
        toolbar.addWidget(self._count_label)
        del_label = "🗑 删除本地重复" if lib_mode else "🗑 删除勾选"
        del_btn = QPushButton(del_label)
        del_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #ff5a75; }}")
        del_btn.clicked.connect(self._delete_checked)
        toolbar.addWidget(del_btn)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        toolbar.addWidget(close_btn)
        layout.addLayout(toolbar)

        self._start_scan()

    def _start_scan(self):
        def task(report):
            return self._scan_fn(report, self._target_dir)

        def on_progress(done, total, msg):
            self._status.setText(str(msg))
            self._progress.setVisible(total > 0)
            self._progress.setMaximum(total)
            self._progress.setValue(done)

        def on_done(data):
            if isinstance(data, dict) and "result" in data:
                self._result = data["result"]
                self._sample = data.get("sample", {})
                self._lib = data.get("lib", {})
            else:
                self._result = {}
                self._sample = {}
                self._lib = {}
            self._checks = {}
            for paths in self._result.values():
                for fp in paths:
                    self._checks[fp] = True
            self._show_results()
            n = sum(len(v) for v in self._result.values())
            if self._lib_mode:
                lib_count = len(self._lib)
                self._status.setText(
                    f"发现 {n} 个本地文件与库内 {lib_count} 条记录重复" if n > 0 else "未发现重复")
            else:
                self._status.setText(
                    f"发现 {len(self._result)} 组 {n} 个文件/文件夹" if n > 0 else "未发现垃圾")
            self._progress.setVisible(False)
            self._worker = None

        def on_error(msg):
            self._status.setText(f"扫描失败: {msg}")
            self._worker = None

        self._worker = LongWorker(task, parent=self)
        self._worker.signals.progress.connect(on_progress, Qt.QueuedConnection)
        self._worker.signals.finished.connect(on_done, Qt.QueuedConnection)
        self._worker.signals.error.connect(on_error, Qt.QueuedConnection)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.start()

    def _show_results(self):
        for i in reversed(range(self._scroll_layout.count())):
            item = self._scroll_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()
        if not self._result:
            self._scroll_layout.addWidget(QLabel("未发现垃圾"))
            self._scroll_layout.addStretch()
            return
        for key, paths in sorted(self._result.items(), key=lambda x: -len(x[1])):
            group = _ResultGroup(key, paths, self._sample.get(key, ""),
                                 self._checks, self._update_count,
                                 lib_map=self._lib)
            self._scroll_layout.addWidget(group)
        self._scroll_layout.addStretch()
        self._update_count()

    def _toggle_all(self, state: bool):
        for fp in self._checks:
            self._checks[fp] = state
        self._show_results()

    def _update_count(self):
        checked = sum(1 for v in self._checks.values() if v)
        total = sum(len(v) for v in self._result.values())
        self._count_label.setText(f"已选 {checked}/{total}")

    def _delete_checked(self):
        to_del = [fp for fp, v in self._checks.items() if v]
        if not to_del:
            return

        def do_del():
            from send2trash import send2trash
            ok = 0
            for fp in to_del:
                if os.path.exists(fp):
                    try:
                        send2trash(fp)
                        ok += 1
                    except OSError:
                        pass
            ds = set(to_del)
            for key in list(self._result.keys()):
                self._result[key] = [p for p in self._result[key] if p not in ds]
                if not self._result[key]:
                    del self._result[key]
                    self._lib.pop(key, None)
            for fp in to_del:
                self._checks.pop(fp, None)
                self._lib.pop(fp, None)
            self._show_results()
            self._status.setText(f"已删除 {ok}/{len(to_del)}")

        show_confirm(self, "确认删除",
                     f"将 {len(to_del)} 个项目送入回收站\n不可撤销！",
                     on_confirm=do_del, danger=True)


class _ResultGroup(QWidget):
    def __init__(self, key, paths, display, checks, on_change, lib_map=None):
        super().__init__()
        self._key = key
        self._paths = paths
        self._checks = checks
        self._on_change = on_change
        self._expanded = False
        self._lib_map = lib_map or {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        nd = len({os.path.dirname(p) for p in paths})
        h = key[:8] if len(key) > 8 else key
        name = display or os.path.basename(paths[0])

        # lib_mode 下调整标题格式：显示文件名 + 去重标识
        if self._lib_map:
            lib_path = self._lib_map.get(key, "")
            lib_name = os.path.basename(lib_path) if lib_path else ""
            self._header = QPushButton(
                f"▶ {name}  ← 库里已有  |  h={h}")
        else:
            self._header = QPushButton(
                f"▶ {name}  |  {len(paths)} 个  {nd} 目录  h={h}")
        self._header.setCursor(Qt.PointingHandCursor)
        self._header.setStyleSheet(f"""
            QPushButton {{ text-align: left; padding: 4px 8px; border: none;
            border-radius: 4px; color: {C['warn']}; font-size: 12px;
            background-color: transparent; }}
            QPushButton:hover {{ background-color: {C['card']}; }}
        """)
        self._header.clicked.connect(self._toggle)
        layout.addWidget(self._header)

        self._content = QWidget()
        self._content.setVisible(False)
        cl = QVBoxLayout(self._content)
        cl.setContentsMargins(20, 0, 0, 0)
        cl.setSpacing(2)
        for fp in paths:
            local_name = os.path.basename(fp)
            # 查找该路径对应的库内匹配
            lib_match = self._lib_map.get(key, "") or self._lib_map.get(fp, "")
            if lib_match:
                cb = QCheckBox(f"{local_name}  🔴库内重复")
                cb.setToolTip(f"本地: {fp}\n库内: {lib_match}")
                cb.setStyleSheet(
                    f"color: {C['danger']}; font-size: 11px; spacing: 6px;")
                # 库内路径标签
                lib_label = QLabel(f"     📂 库内: {lib_match}")
                lib_label.setStyleSheet(
                    f"color: {C['muted']}; font-size: 10px; border: none;")
                lib_label.setWordWrap(True)
            else:
                cb = QCheckBox(local_name)
                cb.setToolTip(fp)
                cb.setStyleSheet(f"color: {C['text']}; font-size: 11px; spacing: 6px;")
                lib_label = None
            cb.setChecked(checks.get(fp, True))
            cb.stateChanged.connect(lambda state, p=fp: self._on_check(p, state))
            cl.addWidget(cb)
            if lib_label:
                cl.addWidget(lib_label)
        layout.addWidget(self._content)

    def _toggle(self):
        self._expanded = not self._expanded
        self._content.setVisible(self._expanded)
        t = self._header.text()
        self._header.setText(t.replace("▶", "▼") if self._expanded else t.replace("▼", "▶"))

    def _on_check(self, fp, state):
        self._checks[fp] = (state == Qt.Checked)
        self._on_change()


# ═══════════════════════════════════════════════════════════════
# 子文件夹批量重命名对话框
# ═══════════════════════════════════════════════════════════════

class _RenameDirsDialog(QDialog):
    def __init__(self, parent, parent_dir, subdirs, on_apply=None):
        super().__init__(parent)
        self._parent_dir = parent_dir
        self._subdirs = subdirs
        self._on_apply = on_apply
        self.setWindowTitle(f"批量重命名 — {len(subdirs)} 个子文件夹")
        self.setMinimumWidth(600)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        dir_label = QLabel(f"📁 {parent_dir}")
        dir_label.setStyleSheet(f"color: {C['text_dim']}; font-size: 11px;")
        dir_label.setWordWrap(True)
        layout.addWidget(dir_label)

        param_row = QHBoxLayout()
        param_row.setSpacing(8)
        param_row.addWidget(QLabel("名称:"))
        self._base_name = QLineEdit()
        self._base_name.setPlaceholderText("如: 海贼王 CH")
        self._base_name.setMinimumWidth(250)
        parent_name = os.path.basename(parent_dir)
        self._base_name.setText(parent_name + " ")
        param_row.addWidget(self._base_name)
        param_row.addWidget(QLabel("起始:"))
        self._start_num = QLineEdit("1")
        self._start_num.setFixedWidth(60)
        param_row.addWidget(self._start_num)
        self._pad_cb = QCheckBox("补齐3位")
        self._pad_cb.setChecked(True)
        self._pad_cb.setStyleSheet(f"color: {C['text_dim']};")
        param_row.addWidget(self._pad_cb)
        param_row.addStretch()
        layout.addLayout(param_row)

        preview_label = QLabel("预览:")
        preview_label.setStyleSheet("color: #667788; font-size: 12px;")
        layout.addWidget(preview_label)

        self._preview_area = QScrollArea()
        self._preview_area.setWidgetResizable(True)
        self._preview_area.setMaximumHeight(300)
        self._preview_area.setStyleSheet(f"""
            QScrollArea {{ background-color: #0a0f18; border: 1px solid {C['border']};
            border-radius: 6px; }}
        """)
        self._preview_content = QWidget()
        self._preview_layout = QVBoxLayout(self._preview_content)
        self._preview_layout.setContentsMargins(8, 8, 8, 8)
        self._preview_layout.setSpacing(2)
        self._preview_area.setWidget(self._preview_content)
        layout.addWidget(self._preview_area)

        self._base_name.textChanged.connect(self._preview)
        self._start_num.textChanged.connect(self._preview)
        self._pad_cb.clicked.connect(self._preview)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        apply_btn = QPushButton("应用")
        apply_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}")
        apply_btn.clicked.connect(self._apply)
        btn_layout.addWidget(apply_btn)
        layout.addLayout(btn_layout)
        self._preview()

    def _preview(self):
        for i in reversed(range(self._preview_layout.count())):
            item = self._preview_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        base = self._base_name.text().strip()
        try:
            start = int(self._start_num.text())
        except ValueError:
            start = 1
        pad = self._pad_cb.isChecked()

        for idx, old_name in enumerate(self._subdirs):
            num = start + idx
            suffix = f"{num:03d}" if pad else str(num)
            new_name = f"{base}{suffix}" if base else old_name
            if base and old_name != new_name:
                label = QLabel(f"{old_name}  →  {new_name}")
                label.setStyleSheet("color: #00b894; font-size: 12px;")
            else:
                label = QLabel(old_name)
                label.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
            self._preview_layout.addWidget(label)
        self._preview_layout.addStretch()

    def _apply(self):
        base = self._base_name.text().strip()
        if not base:
            return
        try:
            start = int(self._start_num.text())
        except ValueError:
            start = 1
        pad = self._pad_cb.isChecked()

        ok = fail = 0
        for idx, old_name in enumerate(self._subdirs):
            num = start + idx
            suffix = f"{num:03d}" if pad else str(num)
            new_name = f"{base}{suffix}"
            if old_name == new_name:
                continue
            src = os.path.join(self._parent_dir, old_name)
            dst = os.path.join(self._parent_dir, new_name)
            if os.path.exists(dst):
                fail += 1
                continue
            try:
                os.rename(src, dst)
                ok += 1
            except OSError:
                fail += 1
        if self._on_apply:
            self._on_apply()
        self.accept()


# ═══════════════════════════════════════════════════════════════
# 按数量拆分文件对话框
# ═══════════════════════════════════════════════════════════════

class _SplitFilesDialog(QDialog):
    def __init__(self, parent, parent_dir, files, on_done=None):
        super().__init__(parent)
        self._parent_dir = parent_dir
        self._files = files
        self._on_done = on_done
        self.setWindowTitle(f"拆分文件 — {len(files)} 个文件")
        self.setMinimumWidth(600)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        dir_label = QLabel(f"📁 {parent_dir}")
        dir_label.setStyleSheet(f"color: {C['text_dim']}; font-size: 11px;")
        dir_label.setWordWrap(True)
        layout.addWidget(dir_label)

        param_row = QHBoxLayout()
        param_row.setSpacing(8)
        param_row.addWidget(QLabel("每"))
        self._count = QLineEdit("50")
        self._count.setFixedWidth(60)
        param_row.addWidget(self._count)
        param_row.addWidget(QLabel("个文件一个文件夹"))
        param_row.addWidget(QLabel("  名称:"))
        self._base_name = QLineEdit()
        parent_name = os.path.basename(parent_dir)
        self._base_name.setText(parent_name)
        self._base_name.setMinimumWidth(180)
        param_row.addWidget(self._base_name)
        param_row.addWidget(QLabel("起始:"))
        self._start_num = QLineEdit("1")
        self._start_num.setFixedWidth(50)
        param_row.addWidget(self._start_num)
        self._pad_cb = QCheckBox("补齐3位")
        self._pad_cb.setChecked(True)
        self._pad_cb.setStyleSheet(f"color: {C['text_dim']};")
        param_row.addWidget(self._pad_cb)
        param_row.addStretch()
        layout.addLayout(param_row)

        self._preview_area = QScrollArea()
        self._preview_area.setWidgetResizable(True)
        self._preview_area.setMaximumHeight(300)
        self._preview_area.setStyleSheet(f"""
            QScrollArea {{ background-color: #0a0f18; border: 1px solid {C['border']};
            border-radius: 6px; }}
        """)
        self._preview_content = QWidget()
        self._preview_layout = QVBoxLayout(self._preview_content)
        self._preview_layout.setContentsMargins(8, 8, 8, 8)
        self._preview_layout.setSpacing(2)
        self._preview_area.setWidget(self._preview_content)
        layout.addWidget(self._preview_area)

        self._count.textChanged.connect(self._preview)
        self._base_name.textChanged.connect(self._preview)
        self._start_num.textChanged.connect(self._preview)
        self._pad_cb.clicked.connect(self._preview)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        apply_btn = QPushButton("开始拆分")
        apply_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background-color: #00d9a3; }}")
        apply_btn.clicked.connect(self._apply)
        btn_layout.addWidget(apply_btn)
        layout.addLayout(btn_layout)
        self._preview()

    def _preview(self):
        for i in reversed(range(self._preview_layout.count())):
            item = self._preview_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()
        try:
            per = int(self._count.text())
        except ValueError:
            per = 50
        if per < 1:
            per = 1
        base = self._base_name.text().strip()
        try:
            start = int(self._start_num.text())
        except ValueError:
            start = 1
        pad = self._pad_cb.isChecked()
        total = len(self._files)
        groups = (total + per - 1) // per
        limit = min(groups, 30)
        for g in range(limit):
            num = start + g
            suffix = f"{num:03d}" if pad else str(num)
            gn = f"{base}{suffix}" if base else f"Part{suffix}"
            i0 = g * per
            i1 = min(i0 + per, total)
            label = QLabel(
                f"📁 {gn}/  ({i1 - i0} 个文件)  "
                f"{', '.join(self._files[i0:i0 + 3])} ...")
            label.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
            self._preview_layout.addWidget(label)
        if groups > 30:
            self._preview_layout.addWidget(
                QLabel(f"... 还有 {groups - 30} 组"))
        self._preview_layout.addStretch()

    def _apply(self):
        try:
            per = int(self._count.text())
        except ValueError:
            per = 50
        if per < 1:
            per = 1
        base = self._base_name.text().strip()
        try:
            start = int(self._start_num.text())
        except ValueError:
            start = 1
        pad = self._pad_cb.isChecked()
        total = len(self._files)
        groups = (total + per - 1) // per

        def do_split():
            ok = fail = 0
            for g in range(groups):
                num = start + g
                suffix = f"{num:03d}" if pad else str(num)
                gn = f"{base}{suffix}" if base else f"Part{suffix}"
                gd = os.path.join(self._parent_dir, gn)
                os.makedirs(gd, exist_ok=True)
                i0 = g * per
                i1 = min(i0 + per, total)
                for fn in self._files[i0:i1]:
                    try:
                        shutil.move(os.path.join(self._parent_dir, fn),
                                    os.path.join(gd, fn))
                        ok += 1
                    except OSError:
                        fail += 1
            if self._on_done:
                self._on_done()

        show_confirm(self, "确认拆分",
                     f"将 {total} 个文件拆分到 {groups} 个文件夹\n"
                     f"每 {per} 个文件一个文件夹\n不可撤销！",
                     on_confirm=do_split, danger=True)
        self.accept()


# ═══════════════════════════════════════════════════════════════
# 后台扫描函数
# ═══════════════════════════════════════════════════════════════

def _do_smart_scan(report, root: str) -> dict:
    try:
        entries = os.listdir(root)
    except OSError:
        return {"result": {}, "sample": {}}
    subdirs = [os.path.join(root, n) for n in entries
               if os.path.isdir(os.path.join(root, n))]
    total = len(subdirs)
    all_junk = []
    for i, dp in enumerate(subdirs):
        report(i + 1, total, f"序号剥离... {os.path.basename(dp)}")
        try:
            files = [f for f in os.listdir(dp) if os.path.isfile(os.path.join(dp, f))]
        except OSError:
            continue
        if len(files) < 2:
            continue
        groups = {}
        for fn in files:
            groups.setdefault(extract_pattern(fn), []).append(fn)
        for fn in files:
            pat = extract_pattern(fn)
            if len(groups.get(pat, [])) < 5:
                all_junk.append((os.path.join(dp, fn), fn))
    hash_map = {}
    for i, (fp, fn) in enumerate(all_junk):
        h = file_hash(fp)
        if h:
            hash_map.setdefault(h, []).append(fp)
        if (i + 1) % 100 == 0 or i == len(all_junk) - 1:
            report(total, total, f"哈希 {i + 1}/{len(all_junk)}")
    result = {}
    sample = {}
    for h, paths in hash_map.items():
        u = list(set(paths))
        pd = {os.path.dirname(p) for p in u}
        if len(pd) >= 2:
            result[h] = sorted(u)
            sample[h] = os.path.basename(u[0])
    return {"result": result, "sample": sample}


def _do_dup_dir_scan(report, root: str) -> dict:
    name_map = {}
    try:
        for dn in os.listdir(root):
            dp = os.path.join(root, dn)
            if not os.path.isdir(dp):
                continue
            for sub in os.listdir(dp):
                sp = os.path.join(dp, sub)
                if os.path.isdir(sp):
                    name_map.setdefault(sub, []).append(sp)
    except OSError:
        return {"result": {}, "sample": {}}
    result = {}
    sample = {}
    total = sum(len(v) for v in name_map.values())
    done = 0
    for name, paths in name_map.items():
        if len(paths) < 2:
            done += len(paths)
            continue
        fp_groups = {}
        for p in paths:
            fp = dir_fingerprint(p)
            fp_groups.setdefault(fp, []).append(p)
            done += 1
            report(done, total, f"{name}")
        for fp_hash, plist in fp_groups.items():
            if len(plist) >= 2:
                key = f"{name}_{fp_hash[:8]}"
                result[key] = sorted(plist)
                sample[key] = f"📁 {name}"
    return {"result": result, "sample": sample}


def _do_empty_dir_scan(report, root: str) -> dict:
    empty = []
    for dp, dns, fns in os.walk(root, topdown=False):
        if dp == root:
            continue
        try:
            if not os.listdir(dp):
                empty.append(dp)
        except OSError:
            continue
    result = {}
    sample = {}
    for p in empty:
        parent = os.path.dirname(p)
        result.setdefault(parent, []).append(p)
        sample[parent] = os.path.basename(parent)
    return {"result": result, "sample": sample}


def _do_manual_scan(report, root: str, sample_files: list[str]) -> dict:
    ref = {}
    for fp in sample_files:
        h = file_hash(fp)
        if h:
            ref[h] = fp
    sizes = {}
    for h, fp in ref.items():
        try:
            sizes[os.path.getsize(fp)] = h
        except OSError:
            pass
    hm = {}
    for rp, _, fns in os.walk(root):
        for fn in fns:
            fp = os.path.join(rp, fn)
            try:
                sz = os.path.getsize(fp)
            except OSError:
                continue
            if sz not in sizes:
                continue
            h = file_hash(fp)
            if h in ref:
                hm.setdefault(h, []).append(fp)
    result = {}
    sample = {}
    for h, paths in hm.items():
        u = list(set(paths))
        if ref.get(h):
            u.append(ref[h])
        result[h] = sorted(set(u))
        sample[h] = os.path.basename(ref.get(h, u[0]))
    return {"result": result, "sample": sample}


def _do_manual_dir_scan(report, root: str, ref_dir: str) -> dict:
    ref_name = os.path.basename(ref_dir)
    ref_fp = dir_fingerprint(ref_dir)
    result = {}
    sample = {}
    try:
        packs = [os.path.join(root, n) for n in os.listdir(root)
                 if os.path.isdir(os.path.join(root, n))]
    except OSError:
        return {"result": {}, "sample": {}}
    for pack in packs:
        for dp, dns, _ in os.walk(pack):
            for dn in dns:
                sp = os.path.join(dp, dn)
                if dn == ref_name:
                    fp = dir_fingerprint(sp)
                    if fp == ref_fp and sp != ref_dir:
                        key = f"{ref_name}_{fp[:8]}"
                        result.setdefault(key, [ref_dir]).append(sp)
                        sample[key] = f"📁 {ref_name}"
    for key in result:
        result[key] = sorted(set(result[key]))
    return {"result": result, "sample": sample}


# ═══════════════════════════════════════════════════════════════
# 与库比对查重（新增）
# ═══════════════════════════════════════════════════════════════

def _do_library_dup_check(report, root: str) -> dict:
    """扫描目录中的媒体文件，逐一与 video.db / image.db 比对查重。

    视频：递归扫描 → 计算 MD5 → 查 video.db hashes_exist + get_by_md5
    图集：一级子目录 → 计算 album_fingerprint → 查 image.db get_by_fingerprint

    Returns:
        {"result": {hash: [local_path]}, "sample": {hash: name}, "lib": {hash: lib_path}}
    """
    from components.config import VIDEO_EXT, IMAGE_EXT
    from components.database.video import hashes_exist, get_by_md5
    from components.database.image import get_by_fingerprint

    # ── 收集文件 ──
    video_files = []   # [(path,)]
    album_dirs = []    # [(path,)]

    try:
        with os.scandir(root) as it:
            for entry in it:
                if entry.is_file():
                    ext = os.path.splitext(entry.name)[1].lower()
                    if ext in VIDEO_EXT:
                        video_files.append(entry.path)
                elif entry.is_dir():
                    album_dirs.append(entry.path)
    except OSError:
        pass

    # 递归收集子目录中的视频
    all_videos = list(video_files)
    for sd in list(album_dirs):
        try:
            for dp, _, fns in os.walk(sd):
                for fn in fns:
                    ext = os.path.splitext(fn)[1].lower()
                    if ext in VIDEO_EXT:
                        all_videos.append(os.path.join(dp, fn))
        except OSError:
            pass

    total = len(all_videos) + len(album_dirs)
    result: dict[str, list[str]] = {}
    sample: dict[str, str] = {}
    lib: dict[str, str] = {}
    done = 0

    # ── 视频比对 ──
    for vp in all_videos:
        fn = os.path.basename(vp)
        done += 1
        report(done, total, f"视频: {fn}")

        md5 = file_hash(vp)
        if not md5:
            continue
        if md5 in hashes_exist([md5]):
            rec = get_by_md5(md5)
            if rec:
                result[md5] = [vp]
                sample[md5] = fn
                lib[md5] = rec["path"]

    # ── 图集比对（一级子目录） ──
    for sd in album_dirs:
        fn = os.path.basename(sd)
        done += 1
        report(done, total, f"图集: {fn}")

        fp = album_fingerprint(sd)
        if not fp or fp == "EMPTY_ALBUM":
            continue
        rec = get_by_fingerprint(fp)
        if rec:
            result[fp] = [sd]
            sample[fp] = fn
            lib[fp] = rec["path"]

    return {"result": result, "sample": sample, "lib": lib}
