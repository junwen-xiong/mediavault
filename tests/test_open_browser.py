"""单独测试「打开浏览器」按钮——完全复制 server_page 的按钮代码。"""
import sys, os, json, tempfile, ctypes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_ob_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
os.makedirs(os.path.join(media_dir, "video", "a"), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("obtest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel)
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
    style &= ~0x80000000; style &= ~0x00C00000; style |= 0x00040000
    ctypes.windll.user32.SetWindowLongW(hwnd, -16, style & 0xFFFFFFFF)
    ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)
    class MARGINS(ctypes.Structure):
        _fields_ = [("cxLeft", ctypes.c_int), ("cxRight", ctypes.c_int),
                    ("cyTop", ctypes.c_int), ("cyBottom", ctypes.c_int)]
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 32, 0)))

print("=== Test A: 不带 WA_TranslucentBackground ===")
wA = QMainWindow()
wA.setWindowTitle("A: 无 TranslucentBackground")
wA.resize(500, 350)
wA.move(0, 0)
wA.setWindowFlags(Qt.Window)
# NO WA_TranslucentBackground
outerA = QWidget()
outerA.setStyleSheet(f"background-color: {C['bg']};")
layA = QVBoxLayout(outerA)
layA.setContentsMargins(8, 8, 8, 8)
layA.addWidget(TitleBar())
btnA = QPushButton("打开浏览器")
btnA.setCursor(Qt.PointingHandCursor)
btnA.setStyleSheet(f"""
    QPushButton {{ background: transparent; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 6px;
        padding: 6px 16px; font-size: 13px; }}
    QPushButton:hover {{ border-color: {C['scene_video']}; color: {C['scene_video']}; }}
""")
btnA.clicked.connect(lambda: os.startfile("http://localhost:8000/"))
layA.addWidget(btnA)
layA.addStretch()
wA.setCentralWidget(outerA)
fix_frameless(wA)
wA.show()

print("=== Test B: 带 WA_TranslucentBackground ===")
wB = QMainWindow()
wB.setWindowTitle("B: 有 TranslucentBackground")
wB.resize(500, 350)
wB.move(520, 0)
wB.setWindowFlags(Qt.Window)
wB.setAttribute(Qt.WA_TranslucentBackground)
outerB = QWidget()
outerB.setStyleSheet(f"background-color: {C['bg']};")
layB = QVBoxLayout(outerB)
layB.setContentsMargins(8, 8, 8, 8)
layB.addWidget(TitleBar())
btnB = QPushButton("打开浏览器")
btnB.setCursor(Qt.PointingHandCursor)
btnB.setStyleSheet(f"""
    QPushButton {{ background: transparent; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 6px;
        padding: 6px 16px; font-size: 13px; }}
    QPushButton:hover {{ border-color: {C['scene_video']}; color: {C['scene_video']}; }}
""")
btnB.clicked.connect(lambda: os.startfile("http://localhost:8000/"))
layB.addWidget(btnB)
layB.addStretch()
wB.setCentralWidget(outerB)
fix_frameless(wB)
wB.show()

print("=== Test C: 不用 _fix_to_frameless，原生窗口 ===")
wC = QMainWindow()
wC.setWindowTitle("C: 原生窗口")
wC.resize(500, 350)
wC.move(0, 400)
wC.setStyleSheet(f"QMainWindow {{ background-color: {C['bg']}; }}")
outerC = QWidget()
outerC.setStyleSheet(f"background-color: {C['bg']};")
layC = QVBoxLayout(outerC)
layC.setContentsMargins(8, 8, 8, 8)
btnC = QPushButton("打开浏览器")
btnC.setCursor(Qt.PointingHandCursor)
btnC.setStyleSheet(f"""
    QPushButton {{ background: transparent; color: {C['text']};
        border: 1px solid {C['border']}; border-radius: 6px;
        padding: 6px 16px; font-size: 13px; }}
    QPushButton:hover {{ border-color: {C['scene_video']}; color: {C['scene_video']}; }}
""")
btnC.clicked.connect(lambda: os.startfile("http://localhost:8000/"))
layC.addWidget(btnC)
layC.addStretch()
wC.setCentralWidget(outerC)
wC.show()

print("=" * 50)
print("A: 无 WA_TranslucentBackground + _fix_to_frameless")
print("B: 有 WA_TranslucentBackground + _fix_to_frameless (当前)")
print("C: 原生窗口(无任何修改)")
print()
print("逐一点「打开浏览器」，哪个白闪？")
print("如果只有B闪 → WA_TranslucentBackground 是根因")
print("如果A和B都闪 → _fix_to_frameless 是根因")
print("如果C也闪 → 不是我们代码的问题")
print("=" * 50)

app.exec()
