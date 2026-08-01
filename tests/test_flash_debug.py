"""白闪调试——在主窗口 nativeEvent/paintEvent 加日志，捕获闪白时发生了什么。
运行后做会触发白闪的操作，看终端输出哪个消息在闪白时出现。
"""
import sys, os, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_debug_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
for d in ["video/a", "image/a"]:
    os.makedirs(os.path.join(media_dir, d), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("debugtest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from ui.styles import C, QSS

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(QSS)

# Monkey-patch MainWindow 的子类——注入日志
from ui.main_window import MainWindow

_orig_native = MainWindow.nativeEvent
def _logged_native(self, eventType, message):
    import ctypes, time as _t
    try:
        from ctypes import wintypes
        msg = wintypes.MSG.from_address(int(message))
        m = msg.message
        # 只记录关键消息
        names = {0x0014:"WM_ERASEBKGND", 0x000F:"WM_PAINT", 0x0086:"WM_NCACTIVATE",
                 0x0085:"WM_NCPAINT", 0x0005:"WM_SIZE", 0x0001:"WM_CREATE",
                 0x0083:"WM_NCCALCSIZE", 0x0024:"WM_GETMINMAXINFO"}
        name = names.get(m, f"0x{m:04X}")
        if m in names or m == 0x0084:  # WM_NCHITTEST too frequent, skip
            pass  # skip logging to avoid flood
        if m in (0x0014, 0x000F, 0x0086, 0x0085, 0x0005):
            print(f"[{_t.monotonic():.3f}] {name}")
    except Exception:
        pass
    return _orig_native(self, eventType, message)

_orig_paint = MainWindow.paintEvent
def _logged_paint(self, event):
    import time as _t
    print(f"[{_t.monotonic():.3f}] paintEvent rect=({event.rect().x()},{event.rect().y()},{event.rect().width()}x{event.rect().height()})")
    _orig_paint(self, event)

MainWindow.nativeEvent = _logged_native
MainWindow.paintEvent = _logged_paint

# 启动
from ui.main_window import MainWindow as MW
window = MW()
window.show()

print("=" * 50)
print("终端会输出 WM_PAINT / WM_ERASEBKGND / WM_NCACTIVATE 等消息")
print("做会触发白闪的操作（选标签 / 打开浏览器）")
print("观察白闪瞬间终端输出了什么消息")
print("Ctrl+C 或关闭窗口退出")
print("=" * 50)

app.exec()
