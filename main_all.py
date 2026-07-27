"""MediaVault 统一入口 — PySide6 桌面端 + FastAPI Web 服务
用于 PyInstaller 打包，同时启动两个服务。
"""
import sys, os, threading, multiprocessing, traceback

sys.path.insert(0, os.path.dirname(__file__))


def _start_fastapi():
    """在后台线程启动 FastAPI 服务。"""
    import uvicorn
    from components.server.app import app
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")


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
    _web_thread = threading.Thread(target=_start_fastapi, daemon=True, name="fastapi")
    _web_thread.start()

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
