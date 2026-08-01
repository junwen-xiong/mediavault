"""对比 QMainWindow vs QWidget 是否触发白闪"""
import sys, os, json, tempfile, ctypes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_wtest_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
for d in ["video/a", "image/a"]:
    os.makedirs(os.path.join(media_dir, d), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("wtest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel, QScrollArea)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from ui.styles import C, QSS
from ui.title_bar import TitleBar

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(QSS)

def fix_frameless(win):
    win.create()
    hwnd = int(win.winId())
    style = ctypes.windll.user32.GetWindowLongW(hwnd, -16)
    style &= 0xFFFFFFFF
    style &= ~0x80000000
    style &= ~0x00C00000
    style |= 0x00040000
    ctypes.windll.user32.SetWindowLongW(hwnd, -16, style & 0xFFFFFFFF)
    ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)
    class MARGINS(ctypes.Structure):
        _fields_ = [("cxLeft", ctypes.c_int), ("cxRight", ctypes.c_int),
                    ("cyTop", ctypes.c_int), ("cyBottom", ctypes.c_int)]
    m = MARGINS(0, 0, 0, 0)
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))
    DWMWA_USE_IMMERSIVE_DARK_MODE = 20
    dark = ctypes.c_int(1)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(
        hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), ctypes.sizeof(dark))
    return hwnd

def build_content(parent, label):
    outer = QWidget()
    outer.setStyleSheet(f"background-color: {C['bg']};")
    outer.setAutoFillBackground(True)
    layout = QVBoxLayout(outer)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(4)

    tb = TitleBar()
    layout.addWidget(tb)

    count = [0]
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    container = QWidget()
    cl = QVBoxLayout(container)
    cl.setAlignment(Qt.AlignTop)
    scroll.setWidget(container)
    layout.addWidget(scroll, 1)

    def trigger():
        count[0] += 1
        while cl.count() > 0:
            w = cl.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i in range(30):
            btn = QPushButton(f"Item {count[0]}-{i}")
            btn.setStyleSheet(f"QPushButton {{ background:transparent; border:1px solid {C['border']}; color:{C['text']}; font-size:12px; border-radius:4px; padding:4px 8px; }}")
            cl.addWidget(btn)
        cl.addStretch()
        print(f"  {label} rebuild #{count[0]}")

    btn = QPushButton(f"Trigger Repaint ({label})")
    btn.setStyleSheet(f"QPushButton {{ background:{C['accent']}; color:#fff; border:none; border-radius:6px; padding:8px 16px; font-weight:600; }}")
    btn.clicked.connect(trigger)
    layout.insertWidget(1, btn)

    if parent is not None:
        parent.setCentralWidget(outer)
    return outer

# Test 1: QMainWindow
print("=== Test A: QMainWindow ===")
win_a = QMainWindow()
win_a.setWindowTitle("QMainWindow")
win_a.resize(600, 400)
win_a.move(0, 0)
win_a.setWindowFlags(Qt.Window)
win_a.setAutoFillBackground(True)
pal = win_a.palette()
pal.setColor(pal.ColorRole.Window, QColor(C["bg"]))
pal.setColor(pal.ColorRole.Base, QColor(C["bg"]))
win_a.setPalette(pal)
build_content(win_a, "QMainWindow")
fix_frameless(win_a)
win_a.show()

# Test 2: QWidget as top-level (no QMainWindow)
print("=== Test B: QWidget (no QMainWindow) ===")
win_b = QWidget()
win_b.setWindowTitle("QWidget")
win_b.resize(600, 400)
win_b.move(620, 0)
win_b.setWindowFlags(Qt.Window)
win_b.setAutoFillBackground(True)
pal_b = win_b.palette()
pal_b.setColor(pal_b.ColorRole.Window, QColor(C["bg"]))
pal_b.setColor(pal_b.ColorRole.Base, QColor(C["bg"]))
win_b.setPalette(pal_b)
outer_b = build_content(None, "QWidget")
b_layout = QVBoxLayout(win_b)
b_layout.setContentsMargins(0, 0, 0, 0)
b_layout.addWidget(outer_b)
fix_frameless(win_b)
win_b.show()

print("=" * 50)
print("A: QMainWindow (left)")
print("B: QWidget (right)")
print("Click Trigger Repaint on each. Does B also flash?")
print("If B doesn't flash → QMainWindow internal layout is the culprit.")
print("If both flash → issue is deeper (WS_THICKFRAME / DWM).")

app.exec()
