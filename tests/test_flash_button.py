"""白闪按钮隔离——逐个测触发白闪的按钮。"""
import sys, os, json, tempfile, ctypes, subprocess as _subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_btn_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
for d in ["video/a", "image/a"]:
    os.makedirs(os.path.join(media_dir, d), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("btntest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel, QFileDialog)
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
    ex = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
    ex &= ~0x00000080
    ctypes.windll.user32.SetWindowLongW(hwnd, -20, ex)
    ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0002 | 0x0004 | 0x0020)
    class MARGINS(ctypes.Structure):
        _fields_ = [("cxLeft", ctypes.c_int), ("cxRight", ctypes.c_int),
                    ("cyTop", ctypes.c_int), ("cyBottom", ctypes.c_int)]
    m = MARGINS(0, 0, 32, 0)
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))

def build(win, btn_label, btn_action, x, y):
    """构建统一的主窗口，只有一个测试按钮"""
    outer = QWidget()
    outer.setStyleSheet(f"background-color: {C['bg']};")
    layout = QVBoxLayout(outer)
    layout.setContentsMargins(20, 20, 20, 20)
    layout.setSpacing(10)

    tb = TitleBar()
    layout.addWidget(tb)

    info = QLabel(f"测试: {btn_label}")
    info.setStyleSheet(f"color: {C['text']}; font-size: 14px;")
    layout.addWidget(info)

    hint = QLabel("点按钮后观察是否白闪")
    hint.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
    layout.addWidget(hint)

    btn = QPushButton(btn_label)
    btn.setStyleSheet(f"""QPushButton {{ background:{C['accent']}; color:#fff;
        border:none; border-radius:6px; padding:10px 20px; font-weight:600; font-size:14px; }}""")
    btn.clicked.connect(btn_action)
    layout.addWidget(btn)

    layout.addStretch()
    win.setCentralWidget(outer)

# ═══════════════════════════════════════════════════════════
# 测试1: os.startfile (模拟"打开浏览器")
# ═══════════════════════════════════════════════════════════
w1 = QMainWindow()
w1.setWindowTitle("Test1: os.startfile")
w1.resize(500, 350)
w1.move(0, 0)
w1.setWindowFlags(Qt.Window)
w1.setAttribute(Qt.WA_TranslucentBackground)
build(w1, "os.startfile('http://localhost/')", lambda: os.startfile("http://localhost/"), 0, 0)
fix_frameless(w1)
w1.show()

# ═══════════════════════════════════════════════════════════
# 测试2: QFileDialog (模拟"选图片来源")
# ═══════════════════════════════════════════════════════════
w2 = QMainWindow()
w2.setWindowTitle("Test2: QFileDialog")
w2.resize(500, 350)
w2.move(520, 0)
w2.setWindowFlags(Qt.Window)
w2.setAttribute(Qt.WA_TranslucentBackground)
def open_filedialog():
    QFileDialog.getOpenFileName(w2, "选择文件", "", "所有文件 (*)")
build(w2, "QFileDialog.getOpenFileName()", open_filedialog, 520, 0)
fix_frameless(w2)
w2.show()

# ═══════════════════════════════════════════════════════════
# 测试3: 用 subprocess 打开 notepad (对比)
# ═══════════════════════════════════════════════════════════
w3 = QMainWindow()
w3.setWindowTitle("Test3: subprocess notepad")
w3.resize(500, 350)
w3.move(0, 400)
w3.setWindowFlags(Qt.Window)
w3.setAttribute(Qt.WA_TranslucentBackground)
build(w3, "subprocess.Popen('notepad')", lambda: _subprocess.Popen("notepad.exe"), 0, 400)
fix_frameless(w3)
w3.show()

# ═══════════════════════════════════════════════════════════
# 测试4: 纯失焦 (最小化再还原)
# ═══════════════════════════════════════════════════════════
w4 = QMainWindow()
w4.setWindowTitle("Test4: minimize/restore")
w4.resize(500, 350)
w4.move(520, 400)
w4.setWindowFlags(Qt.Window)
w4.setAttribute(Qt.WA_TranslucentBackground)
def test4_action():
    w4.showMinimized()
    QTimer.singleShot(3000, w4.showNormal)
build(w4, "showMinimized (3s后自动还原)", test4_action, 520, 400)
fix_frameless(w4)
w4.show()

print("=" * 50)
print("4个按钮隔离测试:")
print("  Test1: os.startfile → 模拟「打开浏览器」")
print("  Test2: QFileDialog → 模拟「选图片来源」")
print("  Test3: subprocess.Popen notepad → 外部进程")
print("  Test4: 最小化→还原 → 纯失焦")
print()
print("逐一点击，看哪个触发白闪。")
print("=" * 50)

app.exec()
