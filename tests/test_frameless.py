"""对比: 当前方案 vs FramelessWindowHint"""
import sys, os, json, tempfile, ctypes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_fl_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
os.makedirs(os.path.join(media_dir, "video", "a"), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("fltest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QPushButton, QLabel)
from PySide6.QtCore import Qt
from ui.styles import C, QSS

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(QSS)

def build(win, title):
    outer = QWidget()
    outer.setStyleSheet(f"background-color: {C['bg']};")
    lay = QVBoxLayout(outer)
    lay.setContentsMargins(20, 20, 20, 20)
    lay.addWidget(QLabel(title))
    btn = QPushButton("打开浏览器")
    btn.setStyleSheet(f"QPushButton {{ background:{C['accent']}; color:#fff; border:none; padding:10px; border-radius:6px; font-weight:600; }}")
    btn.clicked.connect(lambda: os.startfile("http://localhost:8000/"))
    lay.addWidget(btn)
    lay.addStretch()
    win.setCentralWidget(outer)

# A: FramelessWindowHint (不用 WS_THICKFRAME)
print("A: FramelessWindowHint")
wA = QMainWindow()
wA.setWindowTitle("A: Frameless")
wA.resize(500, 350)
wA.move(0, 0)
wA.setWindowFlags(Qt.FramelessWindowHint)
wA.setStyleSheet(f"QMainWindow {{ background-color: {C['bg']}; border: 2px solid {C['border']}; }}")
build(wA, "A: FramelessWindowHint\n无 WS_THICKFRAME 白边")
wA.show()

# B: Qt.Window + _fix_to_frameless (当前方案)
print("B: 当前方案")
wB = QMainWindow()
wB.setWindowTitle("B: 当前")
wB.resize(500, 350)
wB.move(520, 0)
wB.setWindowFlags(Qt.Window)
wB.setAttribute(Qt.WA_TranslucentBackground)
build(wB, "B: 当前方案\nQt.Window + fix_frameless")
wB.create()
hwnd = int(wB.winId())
style = ctypes.windll.user32.GetWindowLongW(hwnd, -16)
style &= 0xFFFFFFFF
style &= ~0x80000000; style &= ~0x00C00000; style |= 0x00040000
ctypes.windll.user32.SetWindowLongW(hwnd, -16, style & 0xFFFFFFFF)
ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)
class MARGINS(ctypes.Structure):
    _fields_ = [("cxLeft", ctypes.c_int), ("cxRight", ctypes.c_int),
                ("cyTop", ctypes.c_int), ("cyBottom", ctypes.c_int)]
ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 32, 0)))
wB.show()

# C: Qt.Window + 原生标题栏 (不调用 fix_frameless)
print("C: 原生标题栏")
wC = QMainWindow()
wC.setWindowTitle("C: 原生")
wC.resize(500, 350)
wC.move(0, 420)
wC.setWindowFlags(Qt.Window)
build(wC, "C: 原生标题栏\n什么都不改")
wC.show()

print("=" * 50)
print("A: FramelessWindowHint — 看顶部还有白边吗?")
print("B: 当前方案 — WS_THICKFRAME 无 CAPTION")
print("C: 原生 — 完整标题栏")
print()
print("A没白边→根因是WS_THICKFRAME→换方案")
print("A有白边→根因更深")
print("=" * 50)

app.exec()
