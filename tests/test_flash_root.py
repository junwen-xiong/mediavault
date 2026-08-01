"""白闪根因排除测试 — 从裸窗口逐层加特性，定位触发条件。

测试矩阵:
  Level 0: bare QMainWindow + dark QSS
  Level 1: + WA_TranslucentBackground
  Level 2: + _fix_to_frameless (remove WS_CAPTION)
  Level 3: + DWM extension (32px glass)
  Level 4: + TitleBar widget
  Level 5: + QStackedWidget with heavy child pages
  Level 6: + trigger child repaint (simulate tag select)

每个窗口依次点按钮模拟重绘，看哪一级开始出现白闪。
"""
import sys, os, json, tempfile, ctypes, time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_root_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
for d in ["video/a", "image/a"]:
    os.makedirs(os.path.join(media_dir, d), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("roottest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel, QScrollArea, QStackedWidget)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from ui.styles import C, QSS

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(QSS)

_windows = []

def fix_frameless(win):
    """与 main_window._fix_to_frameless 完全一致"""
    win.create()
    hwnd = int(win.winId())
    style = ctypes.windll.user32.GetWindowLongW(hwnd, -16)
    style &= 0xFFFFFFFF
    style &= ~0x80000000   # WS_POPUP
    style &= ~0x00C00000   # WS_CAPTION
    style |= 0x00040000    # WS_THICKFRAME
    ctypes.windll.user32.SetWindowLongW(hwnd, -16, style & 0xFFFFFFFF)
    ex = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
    ex &= ~0x00000080  # WS_EX_TOOLWINDOW
    ctypes.windll.user32.SetWindowLongW(hwnd, -20, ex)
    ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)

    class MARGINS(ctypes.Structure):
        _fields_ = [("cxLeft", ctypes.c_int), ("cxRight", ctypes.c_int),
                    ("cyTop", ctypes.c_int), ("cyBottom", ctypes.c_int)]
    m = MARGINS(0, 0, 32, 0)
    dwmapi = ctypes.windll.dwmapi
    dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))

def make_test(level, x, y):
    """Level 0-6: 逐层加特性"""
    win = QMainWindow()
    win.setWindowTitle(f"L{level}")
    win.resize(500, 350)
    win.move(x, y)
    win.setWindowFlags(Qt.Window)

    if level >= 1:
        win.setAttribute(Qt.WA_TranslucentBackground)

    # outer widget
    outer = QWidget()
    outer.setStyleSheet(f"background-color: {C['bg']};")
    layout = QVBoxLayout(outer)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(4)

    # TitleBar (level 4+)
    if level >= 4:
        from ui.title_bar import TitleBar
        tb = TitleBar()
        layout.addWidget(tb)

    # content area
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    container = QWidget()
    cl = QVBoxLayout(container)
    cl.setAlignment(Qt.AlignTop)
    scroll.setWidget(container)
    layout.addWidget(scroll, 1)

    count = [0]
    def trigger():
        count[0] += 1
        while cl.count() > 0:
            w = cl.takeAt(0).widget()
            if w: w.deleteLater()
        app.processEvents()  # <-- KEY: 模拟 import_page._clear_file_list
        for i in range(30):
            btn = QPushButton(f"Item {count[0]}-{i}")
            btn.setStyleSheet(f"""QPushButton {{
                background:transparent; border:1px solid {C['border']};
                color:{C['text']}; padding:4px 8px; font-size:12px; border-radius:4px;
            }}""")
            cl.addWidget(btn)
        cl.addStretch()
        print(f"  L{level} rebuild #{count[0]}")

    btn = QPushButton(f"L{level}: Trigger Repaint (含 processEvents)")
    btn.setStyleSheet(f"""QPushButton {{
        background:{C['accent']}; color:#fff; border:none;
        border-radius:6px; padding:6px 12px; font-weight:600;
    }}""")
    btn.clicked.connect(trigger)
    layout.insertWidget(0, btn)

    win.setCentralWidget(outer)

    # QStackedWidget (level 5+)
    if level >= 5:
        # Replace scroll with stacked widget
        pass  # TBD if needed

    if level >= 2:
        fix_frameless(win)

    win.show()
    _windows.append(win)
    return win

# ═══════════════════════════════════════════════════════════
# Show levels 0-3 (first row), 4-6 (second row if needed)
# ═══════════════════════════════════════════════════════════
positions = [(0, 0), (520, 0), (0, 400), (520, 400), (0, 800), (520, 800)]
for lv in range(0, 4):  # Start with 0-3
    make_test(lv, *positions[lv])

print("=" * 50)
print("Level 0: bare QMainWindow + dark QSS")
print("Level 1: + WA_TranslucentBackground")
print("Level 2: + _fix_to_frameless (WS_CAPTION removed)")
print("Level 3: + DWM extension (32px glass)")
print()
print("Click Trigger Repaint on each. Watch for white flash.")
print("The first level that flashes = root cause.")
print("Note: L2/L3 use app.processEvents() between delete+create")
print("       to simulate real-world timing conditions.")
print("=" * 50)

app.exec()
