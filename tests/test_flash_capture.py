"""白闪捕捉——按钮点击前后连续截图，逐帧定位白闪来源。

每 16ms 截一张图存到 tests/flash_frames/，白闪发生后检查是哪个区域变白。
"""
import sys, os, json, tempfile, ctypes, time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_cap_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
for d in ["video/a", "image/a"]:
    os.makedirs(os.path.join(media_dir, d), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("captest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel, QFileDialog)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from ui.styles import C, QSS
from ui.title_bar import TitleBar

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(QSS)

OUT = os.path.join(os.path.dirname(__file__), "flash_frames")
os.makedirs(OUT, exist_ok=True)
for f in os.listdir(OUT):
    os.remove(os.path.join(OUT, f))

frame_idx = [0]
capturing = [False]

def capture():
    if not capturing[0]:
        return
    screen = app.primaryScreen()
    pix = screen.grabWindow(0)  # 0 = entire screen
    path = os.path.join(OUT, f"frame_{frame_idx[0]:04d}.png")
    pix.save(path)
    frame_idx[0] += 1

timer = QTimer()
timer.timeout.connect(capture)
timer.start(16)  # ~60fps

def make_win(title, action, x, y):
    win = QMainWindow()
    win.setWindowTitle(title)
    win.resize(500, 350)
    win.move(x, y)
    win.setWindowFlags(Qt.Window)
    win.setAttribute(Qt.WA_TranslucentBackground)

    outer = QWidget()
    outer.setStyleSheet(f"background-color: {C['bg']};")
    layout = QVBoxLayout(outer)
    layout.setContentsMargins(8, 8, 8, 8)

    tb = TitleBar()
    layout.addWidget(tb)

    info = QLabel(f"测试: {title}\n截图保存到 tests/flash_frames/")
    info.setStyleSheet(f"color: {C['text']}; font-size: 13px;")
    info.setWordWrap(True)
    layout.addWidget(info)

    def do_action():
        capturing[0] = True
        frame_idx[0] = 0
        action()
        QTimer.singleShot(2000, lambda: capturing.__setitem__(0, False))

    btn = QPushButton(f"触发并截图")
    btn.setStyleSheet(f"QPushButton {{ background:{C['accent']}; color:#fff; border:none; border-radius:6px; padding:10px 20px; font-weight:600; }}")
    btn.clicked.connect(do_action)
    layout.addWidget(btn)

    layout.addStretch()
    win.setCentralWidget(outer)
    win.show()
    return win

import ctypes as _ct
def fix_frameless(win):
    win.create()
    hwnd = int(win.winId())
    style = _ct.windll.user32.GetWindowLongW(hwnd, -16)
    style &= 0xFFFFFFFF
    style &= ~0x80000000; style &= ~0x00C00000; style |= 0x00040000
    _ct.windll.user32.SetWindowLongW(hwnd, -16, style & 0xFFFFFFFF)
    _ct.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)
    class MARGINS(_ct.Structure):
        _fields_ = [("cxLeft", _ct.c_int), ("cxRight", _ct.c_int),
                    ("cyTop", _ct.c_int), ("cyBottom", _ct.c_int)]
    _ct.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, _ct.byref(MARGINS(0, 0, 32, 0)))

w1 = make_win("os.startfile", lambda: os.startfile("http://localhost:8000/"), 0, 0)
fix_frameless(w1)
w2 = make_win("QFileDialog", lambda: QFileDialog.getOpenFileName(w1, "test", "", "All (*)"), 520, 0)
fix_frameless(w2)

print(f"截图目录: {OUT}")
print("点按钮触发操作，截图保存到 flash_frames/")
print("用图片查看器逐帧翻阅 frame_0000 到 frame_0120")
print("找到白闪那一帧，看白色区域在屏幕什么位置")
app.exec()
