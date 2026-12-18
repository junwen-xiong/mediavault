"""测试基础设施 — 临时库环境，不碰真实数据。

pytest fixtures:
    data_dir         临时数据目录（模拟 D:\\ProgramData\\MediaVault\\）
    media_dir        临时媒体目录（模拟 HDD 桶目录）
    setup_library    创建测试库并切换（session 级，返回 lib dict）
    qapp             session 级 QApplication（无则创建，失败返回 None 供测试跳过）

辅助函数:
    make_test_file / make_test_video — 生成测试用伪文件
"""

import contextlib
import json
import os
import sys

import pytest

# 确保项目根目录在 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# 共享后端组件（web-server/components/platform/backend）：相对位置入 sys.path
sys.path.insert(0, os.path.abspath(os.path.join(
    os.path.dirname(__file__), '..', '..', '..', 'components', 'platform', 'backend')))
# 共享数据库组件（web-server/components/sqlite-store）：相对位置入 sys.path
sys.path.insert(0, os.path.abspath(os.path.join(
    os.path.dirname(__file__), '..', '..', '..', 'components', 'sqlite-store')))


def wait_page_loader(page, qapp, settle: float = 0.15):
    """等待页面延迟启动的后台加载线程结束。

    页面 __init__ 里用 QTimer.singleShot 延迟触发 _start_async_load，
    这里先给定时器时间成熟，再等待 QThread 完成，避免
    "QThread: Destroyed while thread is still running" 告警。

    清理步骤（防止页面析构时 shiboken abort）:
      - 先断开 finished 连接: 去掉 queued 的 finished->deleteLater 事件，
        否则 deleteLater 执行后 page._loader 挂悬空包装，页面析构即崩溃
      - processEvents 投递 loaded 事件（页面仍存活，槽正常执行）
      - 再断开 loaded 并释放 _loader 引用: 消除遗留 queued 事件在
        页面 C++ 对象销毁后仍投递到 lambda 槽的风险
    """
    import time

    time.sleep(settle)
    qapp.processEvents()
    loader = getattr(page, "_loader", None)
    if loader is not None:
        try:
            running = loader.isRunning()
        except RuntimeError:
            running = False  # 线程已 finished + deleteLater，C++ 对象已销毁
        if running:
            loader.wait(3000)
        with contextlib.suppress(RuntimeError, TypeError):
            loader.finished.disconnect()
        qapp.processEvents()
        with contextlib.suppress(RuntimeError, TypeError):
            loader.loaded.disconnect()
        with contextlib.suppress(AttributeError):
            page._loader = None


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory) -> str:
    """临时数据目录（模拟 D:\\ProgramData\\MediaVault\\）。"""
    root = tmp_path_factory.mktemp("mv_test_")
    d = os.path.join(str(root), "ProgramData", "MediaVault")
    os.makedirs(d, exist_ok=True)
    return d


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory) -> str:
    """临时媒体目录（模拟 HDD 桶目录）。"""
    root = str(tmp_path_factory.mktemp("mv_media_"))
    os.makedirs(os.path.join(root, "video", "a"), exist_ok=True)
    os.makedirs(os.path.join(root, "image", "a"), exist_ok=True)
    return root


@pytest.fixture(scope="session")
def setup_library(data_dir: str, media_dir: str) -> dict:
    """创建测试库并切换。返回 lib dict。

    通过 monkey-patch library.DATA_DIR 把整个库环境隔离到临时目录，
    不触碰真实数据目录。session 级：整场测试共用同一个库。
    """
    # 环境变量优先重定向到临时目录（library._resolve_data_dir 在 import 时读它）
    os.environ["MV_DATA_DIR"] = data_dir

    from components import library

    # 把「全局数据根」指到临时目录（不要直接赋值 library.DATA_DIR，
    # 那是 PEP 562 动态属性，赋值会遮蔽并永久钉死）
    library.set_global_data_dir(data_dir)

    # 确保 libraries.json 存在
    libfile = os.path.join(data_dir, "libraries.json")
    if not os.path.exists(libfile):
        with open(libfile, "w") as f:
            json.dump({}, f)

    # 同名库已存在则直接切换（幂等）
    for lib in library.list_all():
        if lib["name"] == "testdb":
            library.switch(lib["id"])
            return library.current()

    lib = library.create("testdb", media_dir)
    library.switch(lib["id"])
    return library.current()


@pytest.fixture(scope="session")
def qapp():
    """session 级 QApplication — 无则创建，创建失败返回 None（测试自行跳过）。

    UI 层测试（worker/控件/页面）声明本 fixture，并保留
    `if qapp is None: pytest.skip("No QApplication instance")` 守卫，
    保证无 Qt 环境下测试跳过而非报错。offscreen 平台保证无头环境可跑。
    """
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            app = QApplication([])
        return app
    except Exception:
        return None


def make_test_file(dirpath: str, filename: str, size_kb: int = 10,
                   content: bytes | None = None) -> str:
    """创建测试用文件。返回文件路径。"""
    os.makedirs(dirpath, exist_ok=True)
    fp = os.path.join(dirpath, filename)
    if content is None:
        content = os.urandom(size_kb * 1024)
    with open(fp, "wb") as f:
        f.write(content)
    return fp


def make_test_video(dirpath: str, filename: str = "test.mp4",
                    size_kb: int = 100) -> str:
    """创建伪视频文件（无有效视频流，仅供 hash/入库测试）。"""
    return make_test_file(dirpath, filename, size_kb)
