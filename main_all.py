"""MediaVault 统一入口 — PySide6 桌面端 + FastAPI Web 服务
用于 PyInstaller 打包，同时启动两个服务。
"""
import multiprocessing
import os
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(__file__))
# 共享数据库组件（web-server/components/sqlite-store）：相对位置入 sys.path
sys.path.insert(0, os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "..", "components", "sqlite-store")))

_web_thread = None
_web_server = None


def _start_fastapi():
    """在后台线程启动 FastAPI 服务。"""
    global _web_server
    import uvicorn

    from components.server.app import app
    _web_server = uvicorn.Server(uvicorn.Config(
        app, host=os.environ.get("MV_HOST", "127.0.0.1"), port=8000,
        log_level="warning"))
    try:
        _web_server.run()
    finally:
        _web_server = None


def start_server():
    """（重新）启动内嵌 Web 服务线程。"""
    global _web_thread
    _web_thread = threading.Thread(target=_start_fastapi, daemon=True, name="fastapi")
    _web_thread.start()


def restart_server(timeout: float = 3.0):
    """切换库后重启内嵌 Web 服务。

    桌面端和服务端在同一进程里，library._current 本来就是共享的；这里重启主要是
    让服务端重新走一遍 startup，并把旧端口/旧连接干净地关掉。
    """
    global _web_thread
    srv = _web_server
    if srv is not None:
        srv.should_exit = True
    t = _web_thread
    if t is not None and t.is_alive():
        t.join(timeout)
    start_server()


def main():
    multiprocessing.freeze_support()

    # 全局线程异常钩子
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

    # 启动 FastAPI 后台线程
    start_server()

    # ── Qt 应用 ──
    from PySide6.QtWidgets import QApplication

    from ui.styles import QSS

    app = QApplication(sys.argv)
    app.setApplicationName("MediaVault")
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)

    import signal
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    from ui.main_window import MainWindow
    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
