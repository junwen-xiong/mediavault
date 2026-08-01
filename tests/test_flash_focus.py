"""白闪根因排除 — 测试 focus/activation 变化是否触发白闪

主窗口白闪触发场景:
1. 选标签 → TagPicker popup (Qt.Tool 窗口) 打开/关闭
2. 打开浏览器 → os.startfile → 窗口失焦

这个测试不重建 widget，只测试窗口激活/失焦。
"""
import sys, os, json, tempfile, ctypes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_focus_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
for d in ["video/a", "image/a"]:
    os.makedirs(os.path.join(media_dir, d), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("focustest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel, QFrame)
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QColor
from ui.styles import C, QSS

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

def build_win(title, x, y, with_frameless=True, with_translucent=True):
    """构建一个与主界面配置一致的测试窗口"""
    win = QMainWindow()
    win.setWindowTitle(title)
    win.resize(500, 350)
    win.move(x, y)
    win.setWindowFlags(Qt.Window)
    if with_translucent:
        win.setAttribute(Qt.WA_TranslucentBackground)

    outer = QWidget()
    outer.setStyleSheet(f"background-color: {C['bg']};")
    layout = QVBoxLayout(outer)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(4)

    from ui.title_bar import TitleBar
    tb = TitleBar()
    layout.addWidget(tb)

    label = QLabel(f"点击下方按钮测试：\n1. 打开 Popup → 关闭\n2. 失焦 → 回来\n3. 模拟打开浏览器")
    label.setStyleSheet(f"color: {C['text']}; font-size: 13px; padding: 8px;")
    label.setWordWrap(True)
    layout.addWidget(label)

    # 按钮1: 打开/关闭 popup (模拟 TagPicker)
    def open_popup():
        popup = QFrame(win, Qt.Tool | Qt.FramelessWindowHint)
        popup.setFixedSize(300, 200)
        popup.setStyleSheet(f"background: #121826; border: 1px solid {C['border']}; border-radius: 8px;")
        pl = QVBoxLayout(popup)
        close_btn = QPushButton("关闭 (模拟选标签后关闭弹窗)")
        close_btn.clicked.connect(popup.close)
        pl.addWidget(close_btn)
        # 位置在窗口旁边
        gpos = win.mapToGlobal(QPoint(50, 100))
        popup.move(gpos)
        popup.show()
        print(f"  [{title}] Popup opened")

    btn1 = QPushButton("打开 Popup (模拟标签弹窗)")
    btn1.setStyleSheet(f"""QPushButton {{ background:{C['accent']}; color:#fff;
        border:none; border-radius:6px; padding:8px; font-weight:600; }}""")
    btn1.clicked.connect(open_popup)
    layout.addWidget(btn1)

    # 按钮2: 模拟失焦 (打开记事本)
    def lose_focus():
        import subprocess
        subprocess.Popen("notepad.exe")
        print(f"  [{title}] Focus lost to notepad")

    btn2 = QPushButton("失焦 (打开记事本)")
    btn2.setStyleSheet(f"""QPushButton {{ background:{C['warn']}; color:#fff;
        border:none; border-radius:6px; padding:8px; font-weight:600; }}""")
    btn2.clicked.connect(lose_focus)
    layout.addWidget(btn2)

    # 按钮3: 列表重建 (模拟 _render)
    def rebuild():
        print(f"  [{title}] Rebuild trigger")

    btn3 = QPushButton("列表重建 (无操作)")
    btn3.clicked.connect(rebuild)
    layout.addWidget(btn3)

    layout.addStretch()
    win.setCentralWidget(outer)

    if with_frameless:
        fix_frameless(win)

    win.show()
    return win

# 4个窗口: 对照 translucent + frameless 两个变量
build_win("Both (Translucent+Frameless)", 0, 0, True, True)
build_win("Frameless only (no Translucent)", 520, 0, True, False)
build_win("Translucent only (no Frameless)", 0, 420, False, True)
build_win("Neither (native)", 520, 420, False, False)

print("=" * 50)
print("4种配置对比:")
print("  Both: WA_TranslucentBackground + _fix_to_frameless (主窗口当前)")
print("  Frameless only: 去掉标题栏，无透明")
print("  Translucent only: 透明，原生标题栏")
print("  Neither: 原生标题栏 + 无透明")
print()
print("依次测试:")
print("  1. 点「打开 Popup」→ 关闭弹窗 → 看主窗口边框是否白闪")
print("  2. 点「失焦」→ 切回主窗口 → 看是否白闪")
print("=" * 50)

app.exec()
