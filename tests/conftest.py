"""测试基础设施 — 临时库环境，不碰真实数据。"""
import os, sys, tempfile, shutil, json

# 确保项目根目录在 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# 临时数据目录（模拟 D:\ProgramData\MediaVault\）
_TMP_ROOT = tempfile.mkdtemp(prefix="mv_test_")
DATA_DIR = os.path.join(_TMP_ROOT, "ProgramData", "MediaVault")
os.makedirs(DATA_DIR, exist_ok=True)

# 临时媒体目录（模拟 HDD 桶目录）
MEDIA_DIR = os.path.join(_TMP_ROOT, "media")
os.makedirs(os.path.join(MEDIA_DIR, "video", "a"), exist_ok=True)
os.makedirs(os.path.join(MEDIA_DIR, "image", "a"), exist_ok=True)


def setup_library(name="testdb", path=None):
    """创建测试库并切换。返回 lib dict。"""
    from components import library
    if path is None:
        path = MEDIA_DIR

    # monkey-patch DATA_DIR
    library.DATA_DIR = DATA_DIR

    # 确保 libraries.json 存在
    libfile = os.path.join(DATA_DIR, "libraries.json")
    if not os.path.exists(libfile):
        with open(libfile, "w") as f:
            json.dump({}, f)

    # 创建测试库
    existing = library.list_all()
    for lib in existing:
        if lib["name"] == name:
            library.switch(lib["id"])
            return lib

    lib = library.create(name, path)
    library.switch(lib["id"])
    return library.current()


def teardown():
    """清理所有临时文件。"""
    try:
        shutil.rmtree(_TMP_ROOT)
    except OSError:
        pass


def make_test_file(dirpath: str, filename: str, size_kb: int = 10,
                   content: bytes = None) -> str:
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
