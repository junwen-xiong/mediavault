"""主窗口白闪隔离——完全复制 MainWindow 代码，逐步减配定位根因。"""
import sys, os, json, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_mw_test_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
os.makedirs(os.path.join(media_dir, "video", "a"), exist_ok=True)
os.makedirs(os.path.join(media_dir, "image", "a"), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("mwtest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel, QFrame, QStackedWidget, QScrollArea)
from PySide6.QtCore import Qt, QTimer, Signal, QPoint, QRect
from PySide6.QtGui import QMouseEvent, QColor, QPixmap
from ui.styles import C, QSS
from ui.title_bar import TitleBar
from ui.icons import get_icon

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(QSS)

PREFS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "prefs.json")

# ── helpers (from main_window) ──
def _load_prefs():
    try:
        with open(PREFS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _save_pref(key, value):
    prefs = _load_prefs()
    prefs[key] = value
    os.makedirs(os.path.dirname(PREFS), exist_ok=True)
    with open(PREFS, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)

NAV_ITEMS = [
    ("import", "入库", "import", C["accent"], "扫描并导入媒体库"),
    ("media", "媒体管理", "video", C["scene_video"], "浏览搜索编辑标签/系列"),
]

BORDER = 6

# ═══════════════════════════════════════════════════════════
# Test variants: identical MainWindow with different flags
# ═══════════════════════════════════════════════════════════

def make_main_window(variant=0):
    """创建测试用 MainWindow。
    variant:
      0 = 当前配置 (WA_TranslucentBackground + NoSystemBackground + autoFill + palette)
      1 = 去掉 WA_TranslucentBackground
      2 = 去掉 _fix_to_frameless (原生标题栏)
      3 = 不用 DwmExtendFrameIntoClientArea (margin全0)
    """
    win = QMainWindow()
    win.setWindowTitle(f"Variant {variant}")
    win.resize(600, 400)
    win.setWindowFlags(Qt.Window)
    win.setAttribute(Qt.WA_TranslucentBackground)
    win.setAttribute(Qt.WA_NoSystemBackground, True)
    win.setAutoFillBackground(True)
    pal = win.palette()
    pal.setColor(pal.ColorRole.Window, QColor(C["bg"]))
    pal.setColor(pal.ColorRole.Base, QColor(C["bg"]))
    win.setPalette(pal)
    if variant == 1:
        win.setAttribute(Qt.WA_TranslucentBackground, False)

    # 简单的中央控件（不复用完整的 _build）
    outer = QWidget()
    outer.setObjectName("outer")
    outer.setStyleSheet(f"background-color: {C['bg']};")
    outer.setAutoFillBackground(True)
    outer.setAttribute(Qt.WA_NoSystemBackground, True)
    win.setCentralWidget(outer)

    layout = QVBoxLayout(outer)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(4)

    # 模拟 TitleBar
    tb = TitleBar()
    layout.addWidget(tb)

    # 触发重绘按钮
    count = [0]
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    container = QWidget()
    container_layout = QVBoxLayout(container)
    container_layout.setAlignment(Qt.AlignTop)
    scroll.setWidget(container)
    layout.addWidget(scroll, 1)

    def trigger():
        count[0] += 1
        # 模拟列表重建（deleteLater + 重建）
        while container_layout.count() > 0:
            w = container_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i in range(30):
            btn = QPushButton(f"Item {count[0]}-{i}")
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; border: 1px solid {C['border']};
                    color: {C['text']}; font-size: 12px; border-radius: 4px;
                    padding: 4px 8px;
                }}
            """)
            container_layout.addWidget(btn)
        container_layout.addStretch()
        print(f"  Variant {variant} rebuild #{count[0]}")

    btn = QPushButton(f"V{variant}: Trigger Repaint (模拟列表重建)")
    btn.setStyleSheet(f"""
        QPushButton {{ background: {C['accent']}; color: #fff; border: none;
            border-radius: 6px; padding: 8px 16px; font-weight: 600; }}
    """)
    btn.clicked.connect(trigger)
    layout.insertWidget(1, btn)  # 在 titlebar 下面

    # _fix_to_frameless (除 variant 2)
    if variant != 2:
        import ctypes
        win.create()
        hwnd = int(win.winId())
        style = ctypes.windll.user32.GetWindowLongW(hwnd, -16)
        style &= 0xFFFFFFFF
        style &= ~0x80000000   # remove WS_POPUP
        style &= ~0x00C00000   # remove WS_CAPTION
        style |= 0x00040000    # keep WS_THICKFRAME
        ctypes.windll.user32.SetWindowLongW(hwnd, -16, style & 0xFFFFFFFF)
        ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)

        class MARGINS(ctypes.Structure):
            _fields_ = [("cxLeft", ctypes.c_int), ("cxRight", ctypes.c_int),
                        ("cyTop", ctypes.c_int), ("cyBottom", ctypes.c_int)]
        if variant == 3:
            m = MARGINS(0, 0, 0, 0)  # no DWM extension
        else:
            m = MARGINS(0, 0, 32, 0)  # original: 32px glass
        ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))

        # dark mode
        try:
            DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            dark = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE,
                ctypes.byref(dark), ctypes.sizeof(dark))
        except Exception:
            pass

    return win

# ═══════════════════════════════════════════════════════════
# Show 4 variants in a grid
# ═══════════════════════════════════════════════════════════
positions = [(0, 0), (620, 0), (0, 450), (620, 450)]
for v in range(4):
    win = make_main_window(v)
    win.move(*positions[v])
    win.show()

print("=" * 50)
print("4 variants of MainWindow:")
print("  V0: Current (TranslucentBg + DWM 32px glass + dark mode)")
print("  V1: No WA_TranslucentBackground")
print("  V2: Native title bar (no _fix_to_frameless)")
print("  V3: DWM margin=0 (no glass)")
print("=")
print("Click 'Trigger Repaint' on each. Which one DOESN'T flash?")
print("This tells us exactly which flag/feature causes the flash.")
print("Press Ctrl+C to close.")

app.exec()
