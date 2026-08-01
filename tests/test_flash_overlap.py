"""测试白闪是否来自重叠窗口——把窗口放在不同位置观察白闪位置。"""
import sys, os, json, tempfile, ctypes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_over_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
for d in ["video/a", "image/a"]:
    os.makedirs(os.path.join(media_dir, d), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("overtest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QPushButton, QLabel, QFileDialog)
from PySide6.QtCore import Qt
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
    ex = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
    ex &= ~0x00000080
    ctypes.windll.user32.SetWindowLongW(hwnd, -20, ex)
    ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)
    class MARGINS(ctypes.Structure):
        _fields_ = [("cxLeft", ctypes.c_int), ("cxRight", ctypes.c_int),
                    ("cyTop", ctypes.c_int), ("cyBottom", ctypes.c_int)]
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 32, 0)))

def build(win, label, action, x, y):
    outer = QWidget()
    outer.setStyleSheet(f"background-color: {C['bg']};")
    layout = QVBoxLayout(outer)
    layout.setContentsMargins(20, 20, 20, 20)
    layout.setSpacing(10)
    tb = TitleBar(); layout.addWidget(tb)
    layout.addWidget(QLabel(label))
    btn = QPushButton("点我触发")
    btn.setStyleSheet(f"QPushButton {{ background:{C['accent']}; color:#fff; border:none; border-radius:6px; padding:10px 20px; font-weight:600; }}")
    btn.clicked.connect(action)
    layout.addWidget(btn)
    layout.addStretch()
    win.setCentralWidget(outer)

# 窗口1: 左上角
w1 = QMainWindow(); w1.setWindowTitle("左上角"); w1.resize(400, 300)
w1.move(0, 0); w1.setWindowFlags(Qt.Window)
w1.setAttribute(Qt.WA_TranslucentBackground)
build(w1, "os.startfile — 白闪在窗口位置还是浏览器位置?",
      lambda: os.startfile("http://localhost:8000/"), 0, 0)
fix_frameless(w1); w1.show()

# 窗口2: 右下角 (离浏览器远)
w2 = QMainWindow(); w2.setWindowTitle("右下角"); w2.resize(400, 300)
w2.move(900, 600); w2.setWindowFlags(Qt.Window)
w2.setAttribute(Qt.WA_TranslucentBackground)
build(w2, "QFileDialog — 白闪在窗口位置还是屏幕中央?",
      lambda: QFileDialog.getOpenFileName(w2, "test", "", "All (*)"), 900, 600)
fix_frameless(w2); w2.show()

print("=" * 50)
print("关键测试: 白闪出现在哪个位置?")
print("  - 如果白闪出现在主窗口位置 → 是主窗口自己的问题")
print("  - 如果白闪出现在浏览器/对话框位置 → 是重叠窗口")
print("=" * 50)

app.exec()
