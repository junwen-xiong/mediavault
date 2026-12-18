"""MediaVault Qt6 桌面应用入口

替代 main.py (Flet)，使用 PySide6 构建桌面 GUI。

启动: python main_qt.py
"""

import multiprocessing
import os
import sys
import threading
import traceback

# 确保项目根目录在 sys.path 中
sys.path.insert(0, os.path.dirname(__file__))
# 共享数据库组件（web-server/components/sqlite-store）：相对位置入 sys.path
sys.path.insert(0, os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "..", "components", "sqlite-store")))

from PySide6.QtWidgets import QApplication


def main():
    # ── PyInstaller freeze support（Windows 打包必需）──
    multiprocessing.freeze_support()

    # ── 全局线程异常钩子 ──
    _orig_hook = threading.excepthook

    def _log_hook(args):
        import logging
        _log = logging.getLogger("main")
        _log.error(
            f"Unhandled in thread {args.thread.name}:\n"
            f"{traceback.format_exc() if args.exc_traceback else str(args.exc_value)}"
        )
        _orig_hook(args)

    threading.excepthook = _log_hook

    # ── 主线程异常钩子 —— PySide6 信号槽异常默认直接终止进程，改为记录日志 ──
    _orig_excepthook = sys.excepthook

    def _qt_excepthook(exc_type, exc_value, exc_tb):
        import logging
        _log = logging.getLogger("main")
        _log.critical(
            "Unhandled exception in main thread:\n%s",
            "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
        )
        _orig_excepthook(exc_type, exc_value, exc_tb)

    sys.excepthook = _qt_excepthook

    # ── 初始化日志 ──
    from log import get_logger
    _log = get_logger("main_qt")
    _log.info("MediaVault Qt6 starting...")

    # ── Qt 应用 (Qt6 自动高DPI，无需手动设置) ──
    app = QApplication(sys.argv)
    app.setApplicationName("MediaVault")
    app.setStyle("Fusion")
    # Qt6 深色模式——窗口边框/标题栏原生暗色,不依赖 Win32 hack
    from PySide6.QtGui import QColor, QPalette
    dark_palette = QPalette()
    dark_palette.setColor(QPalette.ColorRole.Window, QColor(10, 14, 23))
    dark_palette.setColor(QPalette.ColorRole.WindowText, QColor(221, 228, 237))
    dark_palette.setColor(QPalette.ColorRole.Base, QColor(17, 24, 39))
    dark_palette.setColor(QPalette.ColorRole.AlternateBase, QColor(13, 19, 34))
    dark_palette.setColor(QPalette.ColorRole.Text, QColor(221, 228, 237))
    dark_palette.setColor(QPalette.ColorRole.Button, QColor(17, 24, 39))
    dark_palette.setColor(QPalette.ColorRole.ButtonText, QColor(221, 228, 237))
    dark_palette.setColor(QPalette.ColorRole.Highlight, QColor(0, 184, 148))
    dark_palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    app.setPalette(dark_palette)

    # ── 全局 QSS ──
    from ui.styles import QSS
    app.setStyleSheet(QSS)

    # 确保 Ctrl+C 能终止应用
    import signal
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    # ── 主窗口 ──
    from ui.main_window import MainWindow
    window = MainWindow()
    window.show()

    _log.info("MediaVault Qt6 started")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
