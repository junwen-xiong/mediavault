"""主窗口 — 无边框 + WM_NCHITTEST 完整实现 + 贴靠/缩放/Win11 Snap Layout"""

import os, json, traceback
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                                QStackedWidget, QLabel, QPushButton, QFrame,
                                QScrollArea, QGraphicsDropShadowEffect)
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QMouseEvent, QColor, QPixmap
from ui.styles import C, RGBA
from ui.title_bar import TitleBar
from ui.widgets.controls import StyledComboBox
from ui.icons import get_icon

PREFS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "prefs.json")


def _load_prefs() -> dict:
    try:
        with open(PREFS, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        import logging
        logging.getLogger("main").debug("加载 prefs.json 失败: %s", e)
        return {}


def _save_pref(key: str, value: str):
    prefs = _load_prefs()
    prefs[key] = value
    os.makedirs(os.path.dirname(PREFS), exist_ok=True)
    with open(PREFS, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)


NAV_ITEMS = [
    ("import",    "入库",   "import",   C["accent"],     "扫描并导入媒体库"),
    ("media",     "媒体管理","video",   C["scene_video"],"浏览搜索编辑标签/系列"),
    ("database",  "数据库", "database", C["danger"],     "查看记录修复库"),
    ("preprocess","预处理", "preprocess",C["warn"],      "标签管理/解压去重"),
    ("server",    "服务",   "server",   C["scene_video"],"启动 Web 服务"),
]

# ── 窗口边框常量 ──
BORDER = 6


def _parse_color(hex_color: str) -> tuple | None:
    """安全解析 #RRGGBB，非法格式返回 None"""
    try:
        h = hex_color.lstrip('#')
        if len(h) != 6:
            return None
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except (ValueError, IndexError):
        return None

# ═══════════════════════════════════════════════════════════════
# 导航项
# ═══════════════════════════════════════════════════════════════

class NavItem(QWidget):
    clicked = Signal(str)

    def __init__(self, key: str, label: str, icon_key: str, color: str,
                 desc: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.color = color
        self.icon_key = icon_key
        self._selected = False
        self._glow = None

        self.setMinimumHeight(54)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(3)

        row = QHBoxLayout()
        row.setSpacing(10)

        self._icon = QLabel()
        self._icon.setFixedSize(22, 22)
        self._icon.setStyleSheet("background: transparent;")
        row.addWidget(self._icon)

        self._label = QLabel(label)
        self._label.setStyleSheet("font-size: 13px; font-weight: 600; background: transparent;")
        row.addWidget(self._label)
        row.addStretch()

        self._dot = QLabel()
        self._dot.setFixedSize(6, 6)
        self._dot.setStyleSheet("background: transparent; border-radius: 3px;")
        row.addWidget(self._dot)

        layout.addLayout(row)

        self._desc = QLabel(desc)
        self._desc.setStyleSheet("font-size: 10px; background: transparent; padding-left: 2px;")
        layout.addWidget(self._desc)

        self.set_selected(False)

    def set_selected(self, sel: bool):
        self._selected = sel
        rgb = _parse_color(self.color)
        if rgb is None:
            r = g = b = 255
        else:
            r, g, b = rgb
        if sel:
            # 渐变背景 + 发光边框
            self.setStyleSheet(f"""
                NavItem {{
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 rgba({r},{g},{b},0.18), stop:1 transparent);
                    border-left: 3px solid {self.color};
                    border-radius: 8px;
                }}
                NavItem:hover {{ background-color: rgba({r},{g},{b},0.22); }}
            """)
            self._label.setStyleSheet(
                f"font-size: 13px; font-weight: 600; color: {self.color}; background: transparent;")
            self._desc.setStyleSheet(
                f"font-size: 10px; color: {self.color}; background: transparent; padding-left: 2px;")
            self._dot.setStyleSheet(f"background-color: {self.color}; border-radius: 3px;")
            # 发光效果
            if not self._glow:
                self._glow = QGraphicsDropShadowEffect(self)
                self._glow.setBlurRadius(10)
                self._glow.setOffset(0, 0)
            self._glow.setColor(QColor(self.color))
            self._glow.setEnabled(True)
            self.setGraphicsEffect(self._glow)
            # 选中态图标用主题色
            self._icon.setPixmap(get_icon(self.icon_key, self.color, 18))
        else:
            self.setStyleSheet("""
                NavItem { border-left: 3px solid transparent; border-radius: 8px; }
                NavItem:hover { background-color: rgba(255,255,255,0.03); }
            """)
            self._label.setStyleSheet(
                f"font-size: 13px; font-weight: 500; color: {C['text']}; background: transparent;")
            self._desc.setStyleSheet(
                f"font-size: 10px; color: {C['muted']}; background: transparent; padding-left: 2px;")
            self._dot.setStyleSheet("background: transparent; border-radius: 3px;")
            if self._glow:
                self._glow.setEnabled(False)
            # 未选中图标用 muted 色
            self._icon.setPixmap(get_icon(self.icon_key, C["muted"], 18))

    def mousePressEvent(self, event: QMouseEvent):
        self.clicked.emit(self.key)
        event.accept()


# ═══════════════════════════════════════════════════════════════
# 主窗口
# ═══════════════════════════════════════════════════════════════

class MainWindow(QMainWindow):
    """MediaVault — DWM 扩展客户区，原生贴靠/缩放/阴影全部生效"""
    _title_bar_h = 32

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MediaVault")
        self.resize(1240, 800)
        self.setMinimumSize(980, 640)

        # 原生窗口 → 贴靠生效
        # 不用 WA_TranslucentBackground——会让 Windows 先画白底窗再画 Qt 暗色层
        self.setWindowFlags(Qt.Window)
        self.setAutoFillBackground(True)

        # 暗色调色板
        dark_palette = self.palette()
        dark_palette.setColor(dark_palette.ColorRole.Window, QColor(C["bg"]))
        dark_palette.setColor(dark_palette.ColorRole.Base, QColor(C["bg"]))
        self.setPalette(dark_palette)

        self._pages = {}
        self._nav_widgets = {}
        self._selected = "import"
        self._title_bar = None

        self._build()
        self._switch("import")

        # ── 启动后流程：欢迎页 或 加载库数据 ──
        from components import library
        if not library.list_all():
            QTimer.singleShot(300, lambda: self._startup_welcome())
        else:
            self._loading.setText("加载中...")
            QTimer.singleShot(100, self._reload_all_pages)

        # ── Windows 无边框处理 ──
        import sys as _sys, os as _os
        if _sys.platform == 'win32' and not _os.environ.get('MV_NATIVE_TITLE'):
            self._fix_to_frameless()

    def closeEvent(self, event):
        """关闭窗口时停止后台服务，确保进程完全退出。"""
        server = self._pages.get("server")
        if server and hasattr(server, '_stop'):
            try:
                server._stop()
            except Exception as e:
                import logging
                logging.getLogger("main").debug("closeEvent 停止服务失败: %s", e)
        event.accept()

    def paintEvent(self, event):
        """直接用暗色填充整个窗口——绕过所有 Qt/Windows 默认白底"""
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["bg"]))
        p.end()

    def _fix_to_frameless(self):
        """去掉 WS_POPUP+WS_CAPTION，保留 WS_THICKFRAME → 无标题栏 + 贴靠生效"""
        import ctypes
        self.create()
        hwnd = int(self.winId())
        GWL_STYLE, GWL_EXSTYLE = -16, -20

        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
        style &= 0xFFFFFFFF
        style &= ~0x80000000   # 去掉 WS_POPUP（贴靠杀手）
        style &= ~0x00C00000   # 去掉 WS_CAPTION（隐藏标题栏）
        style |= 0x00040000    # 保留 WS_THICKFRAME（贴靠+缩放）
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_STYLE, style & 0xFFFFFFFF)

        ex = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ex &= ~0x00000080  # 去掉 WS_EX_TOOLWINDOW
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)

        ctypes.windll.user32.SetWindowPos(
            hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)

        # DWM 不再扩展玻璃区域进客户区（32px 玻璃层在重绘时会"下面画一个新窗口"）
        class MARGINS(ctypes.Structure):
            _fields_ = [("cxLeft", ctypes.c_int), ("cxRight", ctypes.c_int),
                        ("cyTop", ctypes.c_int), ("cyBottom", ctypes.c_int)]
        m = MARGINS(0, 0, 0, 0)
        ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))

        # Win10/11 深色模式 — 禁 DWM 白色边框闪烁
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        dark = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(dark), ctypes.sizeof(dark))
        # Win11 边框/标题栏颜色
        try:
            DWMWA_BORDER_COLOR = 34
            DWMWA_CAPTION_COLOR = 35
            border_color = ctypes.c_uint(0x00170E0A)  # #0a0e17 → COLORREF 0x00BBGGRR
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_BORDER_COLOR,
                ctypes.byref(border_color), ctypes.sizeof(border_color))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_CAPTION_COLOR,
                ctypes.byref(border_color), ctypes.sizeof(border_color))
        except Exception:
            pass  # Win10 不支持这两个属性

    # ── WM_NCHITTEST：只补 HTCAPTION 让标题栏可拖拽贴靠 ─────

    def nativeEvent(self, eventType, message):
        import sys
        if sys.platform != 'win32':
            return False, 0
        import ctypes
        from ctypes import wintypes
        try:
            msg = wintypes.MSG.from_address(int(message))
        except Exception:
            return False, 0

        # WM_ERASEBKGND: 用暗色画刷填充背景，代替 Windows 默认白底
        if msg.message == 0x0014:
            hdc = ctypes.c_void_p(msg.wParam).value
            if hdc:
                brush = ctypes.windll.gdi32.CreateSolidBrush(0x00170E0A)
                rect = wintypes.RECT(0, 0, self.width(), self.height())
                ctypes.windll.user32.FillRect(hdc, ctypes.byref(rect), brush)
                ctypes.windll.gdi32.DeleteObject(brush)
            return True, 0

        # WM_NCCALCSIZE: 非客户区缩到 0 → 白边消失
        if msg.message == 0x0083 and msg.wParam:
            return True, 0

        if msg.message != 0x0084:  # WM_NCHITTEST
            return False, 0

        x = ctypes.c_short(msg.lParam & 0xFFFF).value
        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
        from PySide6.QtCore import QPoint, QRect
        pos = self.mapFromGlobal(QPoint(x, y))

        if self._title_bar is None:
            return False, 0

        # 标题栏范围内？
        if pos.y() < 0 or pos.y() > self._title_bar_h:
            return False, 0

        # 按钮上 → 不拦截
        for child in self._title_bar.findChildren(QPushButton):
            r = QRect(child.mapTo(self, QPoint(0, 0)), child.size())
            if r.contains(pos):
                return False, 0
        # 标题栏空白 → HTCAPTION（拖拽即贴靠）
        return True, 2

    # ── 构建 ────────────────────────────────────────────────

    def _build(self):
        outer = QWidget()
        outer.setObjectName("outer")
        outer.setAttribute(Qt.WA_NoSystemBackground, True)
        outer.setAutoFillBackground(True)
        outer.setStyleSheet(f"background-color: {C['bg']};")
        self.setCentralWidget(outer)

        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self._title_bar = TitleBar()
        self._title_bar.min_clicked.connect(self.showMinimized)
        self._title_bar.max_clicked.connect(self._toggle_max)
        self._title_bar.close_clicked.connect(self.close)
        outer_layout.addWidget(self._title_bar)

        body = QWidget()
        body.setAttribute(Qt.WA_NoSystemBackground, True)
        body.setAutoFillBackground(True)
        body.setStyleSheet(f"background-color: {C['bg']};")
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        sidebar = self._build_sidebar()
        body_layout.addWidget(sidebar)

        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setStyleSheet(f"background-color: {C['border']}; max-width: 1px;")
        body_layout.addWidget(sep)

        self._stack = QStackedWidget()
        self._stack.setStyleSheet("background-color: transparent;")
        body_layout.addWidget(self._stack, 1)

        from ui.widgets.loading_overlay import LoadingOverlay
        self._loading = LoadingOverlay(self._stack, "加载中...")

        outer_layout.addWidget(body, 1)

    def _toggle_max(self):
        if self.isMaximized():
            self.showNormal()
            self._title_bar.set_maximized_state(False)
        else:
            self.showMaximized()
            self._title_bar.set_maximized_state(True)

    # ── 侧边栏 ──────────────────────────────────────────────

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setFixedWidth(225)
        sidebar.setAttribute(Qt.WA_NoSystemBackground, True)
        sidebar.setAutoFillBackground(True)
        sidebar.setStyleSheet(f"background-color: {C['sidebar']};")

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 14, 12, 8)
        layout.setSpacing(0)

        from components import library
        libs = library.list_all()
        cur = library.current()

        # 自动恢复上次打开的库
        if not cur.get("id"):
            last_id = _load_prefs().get("last_library_id", "")
            if last_id and any(l["id"] == last_id for l in libs):
                library.switch(last_id)
                cur = library.current()

        self._lib_dd = StyledComboBox()
        self._lib_dd.setMinimumWidth(220)
        for lib in libs:
            self._lib_dd.addItem(f"  📁 {lib['id']} — {lib['name']}", lib["id"])
        if cur["id"]:
            idx = self._lib_dd.findData(cur["id"])
            if idx >= 0:
                self._lib_dd.setCurrentIndex(idx)
        self._lib_dd.currentIndexChanged.connect(self._on_lib_change)
        layout.addWidget(self._lib_dd)

        # 类型切换：视频 / 图集
        from components.library import current_type, switch_type
        self._type_dd = StyledComboBox()
        self._type_dd.addItems(["🎬 视频", "🖼 图集"])
        self._type_dd.setCurrentIndex(0 if current_type() == "video" else 1)
        self._type_dd.currentIndexChanged.connect(self._on_type_change)
        layout.addWidget(self._type_dd)
        layout.addSpacing(14)

        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav_scroll.verticalScrollBar().setSingleStep(20)  # 滚动步长
        nav_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        nav_container = QWidget()
        nav_container.setStyleSheet("background: transparent;")
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(3)

        for key, label, icon, color, desc in NAV_ITEMS:
            nav = NavItem(key, label, icon, color, desc)
            self._nav_widgets[key] = nav
            nav.clicked.connect(lambda k=key: self._switch(k))
            nav_layout.addWidget(nav)

        nav_layout.addStretch()
        nav_scroll.setWidget(nav_container)
        layout.addWidget(nav_scroll, 1)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"background-color: {C['border']}; max-height: 1px;")
        layout.addWidget(line)
        layout.addSpacing(6)

        for text, icon_key, slot in [("设置", "settings", self._show_settings),
                           ("日志", "log", self._show_log_viewer)]:
            btn = QPushButton(text)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(get_icon(icon_key, C["muted"], 15))
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {C['muted']}; border: none;
                    text-align: left; padding: 7px 10px; font-size: 12px;
                    border-radius: 6px;
                }}
                QPushButton:hover {{
                    background-color: {RGBA['white_04']}; color: {C['text']};
                }}
            """)
            btn.clicked.connect(slot)
            layout.addWidget(btn)

        return sidebar

    # ── 导航 ────────────────────────────────────────────────

    def _switch(self, key: str):
        try:
            if key not in self._pages:
                if key == "import":
                    from ui.import_page import ImportPage
                    self._pages[key] = ImportPage()
                elif key == "media":
                    from ui.media_page import MediaPage
                    self._pages[key] = MediaPage()
                elif key == "database":
                    from ui.db_page import DbPage
                    self._pages[key] = DbPage()
                elif key == "preprocess":
                    self._pages[key] = self._build_preprocess()
                elif key == "server":
                    from ui.server_page import ServerPage
                    self._pages[key] = ServerPage()

            if self._stack.indexOf(self._pages[key]) < 0:
                self._stack.addWidget(self._pages[key])
            else:
                # 已缓存页面：切回来时刷新数据
                page = self._pages[key]
                if hasattr(page, '_render'):
                    page._render()
                elif hasattr(page, '_show'):
                    page._show()
            self._stack.setCurrentWidget(self._pages[key])

            self._selected = key
            for k, nav in self._nav_widgets.items():
                nav.set_selected(k == key)
        except Exception:
            tb = traceback.format_exc()
            # 清除失败缓存，下次重试
            self._pages.pop(key, None)
            import logging
            logging.getLogger("main").error(f"switch to {key} failed:\n{tb}")
            err = QLabel(f"页面 '{key}' 加载失败，点击重试\n\n{tb[:500]}")
            err.setStyleSheet(f"color: {C['danger']}; padding: 24px; font-size: 12px;")
            err.setWordWrap(True)
            err.mousePressEvent = lambda e, k=key: self._switch(k)
            if self._stack.indexOf(err) < 0:
                self._stack.addWidget(err)
            self._stack.setCurrentWidget(err)

    def _build_preprocess(self) -> QWidget:
        from PySide6.QtWidgets import QTabWidget
        from ui.preprocess.password import PasswordPage
        from ui.preprocess.archive import ArchivePage
        from ui.preprocess.tag_manage import TagManagePage
        from ui.preprocess.organizer import OrganizerPage

        wrap = QWidget()
        layout = QVBoxLayout(wrap)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        title = QLabel("文件预处理")
        title.setStyleSheet(
            f"font-size: 22px; font-weight: bold; color: {C['warn']}; "
            f"padding: 16px 16px 8px 16px; background: transparent;")
        layout.addWidget(title)

        tabs = QTabWidget()
        tabs.setStyleSheet(f"""
            QTabWidget::pane {{ border: none; background: transparent; }}
            QTabBar::tab {{
                background: transparent; color: #8899aa;
                padding: 10px 22px; border: none;
                border-bottom: 2px solid transparent; font-size: 13px;
                font-weight: 500;
            }}
            QTabBar::tab:selected {{
                color: {C['white']}; font-weight: 600;
                border-bottom: 2px solid {C['accent']};
            }}
            QTabBar::tab:hover {{ color: {C['text']}; }}
        """)
        tabs.addTab(PasswordPage(), "🔑 密码管理")
        tabs.addTab(ArchivePage(), "📦 解压")
        tabs.addTab(OrganizerPage(), "📝 文件整理")
        tabs.addTab(TagManagePage(), "🏷 标签管理")
        layout.addWidget(tabs)
        return wrap

    def _startup_welcome(self):
        """首次启动页 — 新建/选择库 → 启动。"""
        from PySide6.QtWidgets import QDialog
        from ui.widgets.app_startup import StartupDialog
        dlg = StartupDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._loading.setText("加载中...")
            self._reload_all_pages()

    def _on_type_change(self, index: int):
        from components.library import switch_type
        new_type = "video" if index == 0 else "image"
        switch_type(new_type)
        # 刷新当前页面
        self._switch(self._selected)

    def _on_lib_change(self, index: int):
        lib_id = self._lib_dd.currentData()
        if not lib_id:
            return
        from components import library as lib_mgr
        if lib_id == lib_mgr.current()["id"]:
            return

        # 先disable下拉，让UI立即响应，再延迟执行切换
        self._lib_dd.setEnabled(False)
        self._type_dd.setEnabled(False)
        QTimer.singleShot(50, lambda: self._do_lib_switch(lib_id))

    def _reload_all_pages(self):
        """统一的页面重载：全清 + 预加载全部页面 + loading遮罩。切换库和首次加载共用。"""
        from components import library
        if not library.current_id():
            self._loading.hide()
            return
        # 库已就绪，将启动阶段的日志刷入文件
        from log.handler import flush_buffered_logs
        flush_buffered_logs()
        self._loading.show()

        # 先停掉正在运行的服务，防止子进程残留占端口
        server = self._pages.get("server")
        if server and hasattr(server, '_stop'):
            try:
                server._stop()
            except Exception:
                pass

        # 全清所有页面
        self._pages.clear()
        widgets = [self._stack.widget(i) for i in range(self._stack.count())]
        for w in widgets:
            if w:
                self._stack.removeWidget(w)
                w.hide()
                w.deleteLater()

        # 预加载全部页面
        for key in ("media", "database", "import", "server"):
            try:
                self._switch(key)
            except Exception:
                pass
        # 回到用户选中页面
        self._switch(self._selected)

        self._loading.hide()
        self._lib_dd.setEnabled(True)
        self._type_dd.setEnabled(True)

    def _do_lib_switch(self, lib_id: str):
        self._loading.setText("切换库中...")

        from components import library as lib_mgr
        lib_mgr.switch(lib_id)
        _save_pref("last_library_id", lib_id)

        # 重启 Web 服务子进程（让服务端也切库）
        if getattr(sys, 'frozen', False):
            from main_all import restart_server
            restart_server()

        self._reload_all_pages()

    def _show_settings(self):
        from ui.settings_dialog import SettingsDialog
        SettingsDialog(self).exec()
        from components import library
        cur = library.current()
        self._lib_dd.blockSignals(True)
        self._lib_dd.clear()
        for lib in library.list_all():
            self._lib_dd.addItem(f"  📁 {lib['id']} — {lib['name']}", lib["id"])
        idx = self._lib_dd.findData(cur["id"])
        if idx >= 0:
            self._lib_dd.setCurrentIndex(idx)
        self._lib_dd.blockSignals(False)
        # 刷新类型下拉
        self._type_dd.blockSignals(True)
        self._type_dd.setCurrentIndex(0 if library.current_type() == "video" else 1)
        self._type_dd.blockSignals(False)

        # 如果库被切了，走统一重载流程
        if self._selected:
            self._loading.setText("切换库中...")
            self._reload_all_pages()

    def _show_log_viewer(self):
        from PySide6.QtWidgets import QDialog, QVBoxLayout
        from ui.widgets.log_viewer import LogViewer
        dlg = QDialog(self)
        dlg.setWindowTitle("日志查看器")
        dlg.resize(820, 560)
        dlg.setWindowFlags(dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addWidget(LogViewer())
        close = QPushButton("关闭")
        close.clicked.connect(dlg.accept)
        layout.addWidget(close)
        dlg.exec()
