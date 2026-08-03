"""测试基础设施 — 临时库环境，不碰真实数据。

pytest fixtures:
    data_dir         临时数据目录（模拟 D:\\ProgramData\\MediaVault\\）
    media_dir        临时媒体目录（模拟 HDD 桶目录）
    setup_library    创建测试库并切换（session 级，返回 lib dict）

辅助函数:
    make_test_file / make_test_video — 生成测试用伪文件
"""

import json
import os
import sys

import pytest

# 确保项目根目录在 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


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

    # monkey-patch DATA_DIR
    library.DATA_DIR = data_dir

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
