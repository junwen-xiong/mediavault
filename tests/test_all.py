"""MediaVault 全模块功能稳定性测试。

运行方式: pytest tests/test_all.py -v

覆盖：
  library — 库管理（创建/切换/列表）
  hashing — MD5/快速哈希/图集指纹
  storage — 分桶分配
  config  — 偏好存取
  tagger  — 标签 CRUD + 统计
  video_db — 视频 CRUD + 查找/分页/统计
  image_db — 图集 CRUD + ImageFile + 查找/分页/统计
  series  — 系列绑定/解绑/批量查询
  fileops — 安全移动/重命名
  worker  — 线程池/BatchRunner/LongWorker（无 QApplication 时跳过）
  transcode — ffprobe 探测（跳过若无 ffprobe 二进制）
  ingest  — 视频+图集入库（用伪文件）
  edge_cases — 异常处理/空输入/边界值
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from conftest import make_test_file, make_test_video

# ═══════════════════════════════════════════════════════════════
# 1. Library
# ═══════════════════════════════════════════════════════════════

def test_library_create(setup_library):
    """创建库：返回的 lib 信息完整，路径真实存在。"""
    lib = setup_library
    assert lib["name"] == "testdb"
    assert lib["id"].startswith("db")
    assert os.path.isdir(lib["path"])


def test_library_list(setup_library):
    """列出所有库：至少包含当前测试库。"""
    from components import library
    libs = library.list_all()
    assert len(libs) >= 1
    assert any(lib["name"] == "testdb" for lib in libs)


def test_library_current(setup_library):
    """current() 返回当前库信息。"""
    from components import library
    cur = library.current()
    assert cur["name"] == "testdb"
    assert cur["id"] == setup_library["id"]


def test_library_accessors(setup_library):
    """current_path/current_db/current_id 访问器。"""
    from components import library
    assert library.current_id() == setup_library["id"]
    assert os.path.isdir(library.current_path())
    db = library.current_db()
    assert db.endswith(".db")


# ═══════════════════════════════════════════════════════════════
# 2. Hashing
# ═══════════════════════════════════════════════════════════════

def test_file_hash(media_dir):
    """file_hash 计算 MD5：长度 32，确定性。"""
    from components.hashing import file_hash
    fp = make_test_file(media_dir, "hash_test.bin", size_kb=1)
    h1 = file_hash(fp)
    h2 = file_hash(fp)
    assert len(h1) == 32
    assert h1 == h2


def test_quick_hash(media_dir):
    """quick_hash 返回 32 位哈希。"""
    from components.hashing import quick_hash
    fp = make_test_file(media_dir, "quick_test.bin", size_kb=100)
    h = quick_hash(fp)
    assert len(h) == 32


def test_hash_uniqueness(media_dir):
    """不同内容产生不同 hash。"""
    from components.hashing import file_hash
    f1 = make_test_file(media_dir, "uniq1.bin", content=b"AAAA")
    f2 = make_test_file(media_dir, "uniq2.bin", content=b"BBBB")
    assert file_hash(f1) != file_hash(f2)


def test_hash_edge():
    """None/空路径返回空串。"""
    from components.hashing import file_hash, quick_hash
    assert file_hash("/nonexistent/path_12345.xyz") == ""
    assert quick_hash("/nonexistent/path_12345.xyz") == ""


def test_album_fingerprint(media_dir):
    """图集指纹：内容指纹长度 32。"""
    from components.hashing import album_fingerprint
    d = os.path.join(media_dir, "image", "a", "fp_test")
    make_test_file(d, "01.jpg", size_kb=5)
    make_test_file(d, "02.jpg", size_kb=8)
    fp = album_fingerprint(d)
    assert len(fp) == 32


# ═══════════════════════════════════════════════════════════════
# 3. Storage (分桶)
# ═══════════════════════════════════════════════════════════════

def test_assign_bucket(media_dir):
    """assign_bucket 返回有效的数字桶目录。"""
    from components.storage import assign_bucket
    base = os.path.join(media_dir, "video")
    bucket = assign_bucket(base)
    assert os.path.isdir(bucket)
    assert os.path.basename(bucket).isdigit()


# ═══════════════════════════════════════════════════════════════
# 4. Config (偏好)
# ═══════════════════════════════════════════════════════════════

def test_config_prefs(setup_library):
    """save_pref / get_pref 存取往返。"""
    from components.config import get_pref, save_pref
    save_pref("test_key", "hello")
    assert get_pref("test_key") == "hello"


def test_config_default(setup_library):
    """get_pref 不存在的 key 返回默认值。"""
    from components.config import get_pref
    assert get_pref("nonexistent_key_xyz", "fallback") == "fallback"


def test_config_load(setup_library):
    """load_prefs 返回 dict。"""
    from components.config import load_prefs
    prefs = load_prefs()
    assert isinstance(prefs, dict)


# ═══════════════════════════════════════════════════════════════
# 5. Tagger
# ═══════════════════════════════════════════════════════════════

def test_tag_create(setup_library):
    """tag_create / tag_get / tag_delete 完整往返。"""
    from components.tagger import tag_create, tag_delete, tag_get
    created = tag_create("__test_tag_unique__")
    assert created is not None
    info = tag_get("__test_tag_unique__")
    assert info is not None
    assert info["name"] == "__test_tag_unique__"
    tid = info["id"]
    assert isinstance(tid, int)
    tag_delete(tid)
    assert tag_get("__test_tag_unique__") is None


def test_tag_list(setup_library):
    """tag_list 返回标签列表。"""
    from components.tagger import tag_list
    tags = tag_list(exclude_technical=False)
    assert isinstance(tags, list)
    assert all(isinstance(t, dict) for t in tags)


def test_tag_search(setup_library):
    """tag_search 模糊搜索命中。"""
    from components.tagger import tag_create, tag_delete, tag_get, tag_search
    tag_create("__search_xyz__")
    results = tag_search("__search_xyz__")
    assert any(t["name"] == "__search_xyz__" for t in results)
    info = tag_get("__search_xyz__")
    assert info is not None
    tag_delete(info["id"])


def test_tag_delete(setup_library):
    """tag_delete 删除后查不到。"""
    from components.tagger import tag_create, tag_delete, tag_get
    t = tag_create("__delme__")
    assert t is not None
    info = tag_get("__delme__")
    assert info is not None
    tag_delete(info["id"])
    assert tag_get("__delme__") is None


def test_merge_tags(setup_library):
    """merge_tags 合并后旧标签删除、新标签保留。"""
    from components.tagger import merge_tags, tag_create, tag_delete, tag_get
    tag_create("__merge_old__")
    tag_create("__merge_new__")
    merge_tags("__merge_old__", "__merge_new__")
    assert tag_get("__merge_old__") is None
    info = tag_get("__merge_new__")
    assert info is not None
    tag_delete(info["id"])


def test_tag_empty_name(setup_library):
    """空名称标签：tag_create 返回 dict 且可被 tag_get 查回。"""
    from components.tagger import tag_create, tag_delete, tag_get
    created = tag_create("")
    assert isinstance(created, dict)
    assert created["name"] == ""
    info = tag_get("")
    assert isinstance(info, dict)
    assert info["name"] == ""
    tag_delete(info["id"])


# ═══════════════════════════════════════════════════════════════
# 6. Video DB
# ═══════════════════════════════════════════════════════════════

def test_video_add_get(setup_library, media_dir):
    """视频 add_one / get_one 往返。"""
    from components.database.video import add_one, delete_one, get_one
    from components.hashing import file_hash
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "v1.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h, file_size=102400, duration_min=1.5)
    assert vid is not None
    v = get_one(vid)
    assert v["md5"] == h
    delete_one(vid)


def test_video_dup(setup_library, media_dir):
    """add_one 重复 MD5 返回 None（去重）。"""
    from components.database.video import add_one, delete_one
    from components.hashing import file_hash
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "v_dup.mp4")
    h = file_hash(fp)
    vid1 = add_one(fp, h)
    vid2 = add_one(fp + ".dup", h)  # 不同路径，同 MD5
    assert vid1 is not None
    assert vid2 is None
    delete_one(vid1)


def test_video_find(setup_library):
    """find 分页查询返回 (列表, 总数)。"""
    from components.database.video import find
    entries, total = find(page=1, limit=10)
    assert isinstance(entries, list)
    assert isinstance(total, int)


def test_video_stats(setup_library):
    """stats 返回统计 dict。"""
    from components.database.video import stats
    s = stats()
    assert "total" in s


def test_hashes_exist(setup_library):
    """hashes_exist 对不存在的 MD5 返回空集合。"""
    from components.database.video import hashes_exist
    result = hashes_exist(["nonexistent_md5_1234567890ab"])
    assert result == set()


def test_video_get_none(setup_library):
    """get_one 不存在的 ID 返回 None。"""
    from components.database.video import get_one
    assert get_one("v_nonexistent_id_99") is None


def test_video_delete_none(setup_library):
    """delete_one 不存在的 ID 不崩溃，返回 None。"""
    from components.database.video import delete_one
    assert delete_one("v_nonexistent_id_99") is None


# ═══════════════════════════════════════════════════════════════
# 7. Image DB
# ═══════════════════════════════════════════════════════════════

def test_image_add(setup_library, media_dir):
    """图集 add_one / get_album 往返。"""
    from components.database.image import add_one, delete_one, get_album
    from components.hashing import album_fingerprint
    d = os.path.join(media_dir, "image", "a", "album_test")
    make_test_file(d, "01.jpg", 5)
    make_test_file(d, "02.jpg", 8)
    fp = album_fingerprint(d)
    aid = add_one(d, "album_test", fp, image_count=2, file_size=13312)
    assert aid is not None
    album = get_album(aid)
    assert album["name"] == "album_test"
    delete_one(aid)


def test_image_dup(setup_library, media_dir):
    """add_one 重复指纹返回 None（去重）。"""
    from components.database.image import add_one, delete_one, get_album
    from components.hashing import album_fingerprint
    d = os.path.join(media_dir, "image", "a", "album_dup_test")
    make_test_file(d, "a.jpg", 5)
    fp = album_fingerprint(d)
    aid1 = add_one(d, "album_dup_test", fp)
    aid2 = add_one(d, "album_dup_test2", fp)
    assert aid1 is not None
    assert aid2 is None
    a = get_album(aid1)
    assert a is not None
    delete_one(aid1)


def test_image_find(setup_library):
    """find_albums 分页查询返回 (列表, 总数)。"""
    from components.database.image import find_albums
    entries, total = find_albums(page=1, limit=10)
    assert isinstance(entries, list)
    assert isinstance(total, int)


def test_album_stats(setup_library):
    """album_stats 返回统计 dict。"""
    from components.database.image import album_stats
    s = album_stats()
    assert "total" in s


def test_image_get_none(setup_library):
    """get_album 不存在的 ID 返回 None。"""
    from components.database.image import get_album
    assert get_album("a_nonexistent_99") is None


def test_image_file(setup_library, media_dir):
    """ImageFile CRUD：批量写入 → 查询 → 全局查重 → 删图集。"""
    from components.database.image import (
        add_images_batch,
        find_duplicate_hashes,
        get_album_images,
    )
    from components.database.image import add_one as album_add
    from components.database.image import delete_one as album_del
    from components.hashing import album_fingerprint, file_hash
    d = os.path.join(media_dir, "image", "a", "imgfile_test")
    make_test_file(d, "01.jpg", 10)
    make_test_file(d, "02.jpg", 15)
    fp = album_fingerprint(d)
    aid = album_add(d, "imgfile_test", fp, image_count=2, file_size=25000)
    assert aid is not None

    images = [
        {"filename": "01.jpg", "file_hash": file_hash(os.path.join(d, "01.jpg")),
         "file_size": 10240, "width": 800, "height": 600,
         "orientation": "横屏", "format": "jpg", "sort_order": 1},
        {"filename": "02.jpg", "file_hash": file_hash(os.path.join(d, "02.jpg")),
         "file_size": 15360, "width": 600, "height": 800,
         "orientation": "竖屏", "format": "jpg", "sort_order": 2},
    ]
    cnt = add_images_batch(aid, images)
    assert cnt == 2

    imgs = get_album_images(aid)
    assert len(imgs) == 2

    dup = find_duplicate_hashes([images[0]["file_hash"]])
    assert images[0]["file_hash"] in dup

    album_del(aid)


# ═══════════════════════════════════════════════════════════════
# 8. Series
# ═══════════════════════════════════════════════════════════════

def test_video_series(setup_library, media_dir):
    """视频系列：create/list/add_to/remove/delete 全流程。"""
    from components.database.video import (
        add_one,
        add_to_series,
        create_series,
        delete_series,
        get_series_items,
        list_series,
        remove_from_series,
    )
    from components.database.video import delete_one as video_del
    from components.hashing import file_hash

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "s_vid.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h, file_size=10240)
    assert vid is not None

    sid = create_series("测试系列")
    assert sid is not None
    assert add_to_series(sid, vid, 1) is True

    items = get_series_items(sid)
    assert len(items) == 1
    assert items[0]["item_id"] == vid

    series_list = list_series()
    assert any(s["name"] == "测试系列" for s in series_list)

    remove_from_series(sid, vid)
    assert delete_series(sid) >= 0
    video_del(vid)


def test_image_series(setup_library, media_dir):
    """图集系列：create/list/add_to/remove/delete 全流程。"""
    from components.database.image import (
        add_one,
        add_to_series,
        create_series,
        delete_series,
        get_series_items,
        list_series,
        remove_from_series,
    )
    from components.database.image import delete_one as album_del
    from components.hashing import album_fingerprint

    d = os.path.join(media_dir, "image", "a", "s_album")
    make_test_file(d, "01.jpg", 5)
    fp = album_fingerprint(d)
    aid = add_one(d, "s_album", fp, image_count=1, file_size=5120)
    assert aid is not None

    sid = create_series("图集系列测试")
    assert sid is not None
    assert add_to_series(sid, aid, 1) is True

    items = get_series_items(sid)
    assert len(items) == 1
    assert items[0]["item_id"] == aid

    series_list = list_series()
    assert any(s["name"] == "图集系列测试" for s in series_list)

    remove_from_series(sid, aid)
    assert delete_series(sid) >= 0
    album_del(aid)


def test_series_batch(setup_library):
    """get_items_series_batch 批量查询：空列表与不存在 ID。"""
    from components.database.series import get_items_series_batch
    assert get_items_series_batch([], "video") == {}
    assert get_items_series_batch(["v_nonexistent_99999"], "video") == \
        {"v_nonexistent_99999": []}


# ═══════════════════════════════════════════════════════════════
# 9. FileOps
# ═══════════════════════════════════════════════════════════════

def test_safe_move(media_dir):
    """safe_move 移动文件：返回新路径且源文件消失。"""
    from components.fileops import safe_move
    src = make_test_file(media_dir, "move_src.bin", 5)
    dst_dir = os.path.join(media_dir, "move_dst")
    os.makedirs(dst_dir, exist_ok=True)
    result = safe_move(src, dst_dir)
    assert result is not None
    assert not os.path.exists(src)
    assert os.path.exists(result)


def test_safe_move_dup_creates_copy(media_dir):
    """目标路径已存在：生成 _副本 文件，不覆盖原目标。"""
    from components.fileops import safe_move
    src = make_test_file(media_dir, "move_src2.bin", 5, content=b"unique_src")
    dst_dir = os.path.join(media_dir, "move_dst2")
    os.makedirs(dst_dir, exist_ok=True)
    existing = os.path.join(dst_dir, "move_src2.bin")
    with open(existing, "wb") as f:
        f.write(b"existing")
    result = safe_move(src, dst_dir)
    assert result is not None
    assert "副本" in os.path.basename(result)
    assert os.path.exists(result)
    assert os.path.exists(existing)  # 原目标文件未被覆盖


def test_safe_move_dup_removes_src(media_dir):
    """目标路径已存在：源文件仍被移走。"""
    from components.fileops import safe_move
    src = make_test_file(media_dir, "move_src3.bin", 5, content=b"unique_src3")
    dst_dir = os.path.join(media_dir, "move_dst3")
    os.makedirs(dst_dir, exist_ok=True)
    with open(os.path.join(dst_dir, "move_src3.bin"), "wb") as f:
        f.write(b"existing")
    result = safe_move(src, dst_dir)
    assert result is not None
    assert not os.path.exists(src)


def test_compute_name():
    """compute_name 前缀/去前缀/后缀规则。"""
    from components.fileops import compute_name
    assert compute_name("video.mp4", "pre_", "", "", "", "") == "pre_video.mp4"
    assert compute_name("pre_video.mp4", "", "pre_", "", "", "") == "video.mp4"
    assert compute_name("video.mp4", "", "", "_suf", "", "") == "video_suf.mp4"
    result = compute_name("video", "", "", "_suffix", "", "")
    assert "suffix" in result


# ═══════════════════════════════════════════════════════════════
# 10. Worker (线程模型 — 无 QApplication 时跳过)
# ═══════════════════════════════════════════════════════════════

def test_long_worker():
    """LongWorker 正常完成任务。"""
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        pytest.skip("No QApplication instance")
    import time as _time

    from ui.worker import LongWorker

    results = []
    errors = []

    def task(report):
        report(0, 5, "start")
        for i in range(5):
            _time.sleep(0.01)
            report(i + 1, 5, f"step {i+1}")
        return "DONE"

    worker = LongWorker(task)
    worker.signals.progress.connect(lambda d, t, m: results.append((d, t)))
    worker.signals.finished.connect(lambda r: results.append(("finish", r)))
    worker.signals.error.connect(lambda e: errors.append(e))
    worker.start()
    worker.wait(3000)
    QApplication.instance().processEvents()

    assert len(errors) == 0
    finish_values = [r[1] for r in results if len(r) >= 2 and r[0] == "finish"]
    assert len(finish_values) >= 1
    assert finish_values[-1] == "DONE"


def test_long_worker_error():
    """LongWorker 任务抛异常被 error 信号捕获。"""
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        pytest.skip("No QApplication instance")
    from ui.worker import LongWorker

    errors = []

    def bad_task(report):
        raise ValueError("test_error_xyz")

    worker = LongWorker(bad_task)
    worker.signals.error.connect(lambda e: errors.append(e))
    worker.start()
    worker.wait(3000)
    QApplication.instance().processEvents()

    assert len(errors) >= 1
    assert "test_error_xyz" in str(errors[0])


def test_batch_runner():
    """BatchRunner 并行任务完成后触发 finished。"""
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        pytest.skip("No QApplication instance")
    import time as _time

    from ui.worker import BatchRunner

    def make_task(n):
        def task():
            _time.sleep(0.02)
            return n * 2
        return task

    tasks = [make_task(i) for i in range(8)]
    finished = []
    runner = BatchRunner(tasks)
    runner.finished.connect(lambda s: finished.append(s))
    runner.start()
    _time.sleep(1)
    QApplication.instance().processEvents()
    _time.sleep(0.5)
    QApplication.instance().processEvents()

    assert len(finished) >= 1
    assert finished[0]["total"] == 8


def test_long_worker_empty():
    """LongWorker 空 task 不崩溃。"""
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        pytest.skip("No QApplication instance")
    from ui.worker import LongWorker
    errors = []

    def noop(report):
        report(1, 1, "done")

    worker = LongWorker(noop)
    worker.signals.error.connect(lambda e: errors.append(e))
    worker.start()
    worker.wait(3000)
    assert len(errors) == 0


def test_batch_runner_empty():
    """BatchRunner 空任务列表不触发 finished。"""
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        pytest.skip("No QApplication instance")
    from ui.worker import BatchRunner
    runner = BatchRunner([])
    finished = []
    runner.finished.connect(lambda s: finished.append(s))
    runner.start()
    assert len(finished) == 0  # 空任务不触发 finished（已知行为）


# ═══════════════════════════════════════════════════════════════
# 11. Transcode (ffprobe)
# ═══════════════════════════════════════════════════════════════

def test_probe_missing_file():
    """probe 不存在的文件返回 None（ffprobe 报错被吞掉）。"""
    from components.transcode import probe
    try:
        result = probe("/nonexistent/file_xyz.mp4")
    except FileNotFoundError:
        pytest.skip("ffprobe 二进制不可用")
    assert result is None


def test_browser_compat():
    """is_browser_compatible 编码/容器兼容判断。"""
    from components.transcode import is_browser_compatible
    assert is_browser_compatible("h264", "aac", ".mp4") is True
    assert is_browser_compatible("hevc", "aac", ".mp4") is False
    assert is_browser_compatible("", "", ".mp4") is False
    # mpegts 伪装 .mp4 → 必须传 format_name 才能识别为不兼容
    assert is_browser_compatible("h264", "aac", ".mp4", "mpegts") is False
    assert is_browser_compatible("h264", "aac", ".mp4", "mpegts,mov") is False
    # 真实 mp4 容器 → 兼容
    assert is_browser_compatible("h264", "aac", ".mp4",
                                 "mov,mp4,m4a,3gp,3g2,mj2") is True
    # 非 mp4 扩展名直接不兼容，format_name 不影响
    assert is_browser_compatible("h264", "aac", ".mkv", "matroska") is False


# ═══════════════════════════════════════════════════════════════
# 12. Ingest (入库 — 用伪文件)
# ═══════════════════════════════════════════════════════════════

def test_video_ingest(setup_library, media_dir):
    """视频入库：伪文件走通完整流程，状态计数守恒。"""
    from components.app import ingest_files
    fp = make_test_video(os.path.join(media_dir, "video", "a"),
                         "ingest_test.mp4", size_kb=200)
    results = {}

    def on_file(done, total, info):
        results[info.get("filename", "?")] = info["status"]

    r = ingest_files(
        [{"path": fp, "tags": ["喜欢", "3D", "AI制作"]}],
        on_file=on_file,
    )
    assert r["total"] == 1
    # 伪视频无法通过 check_video_valid，所以 invalid 或 error 是预期结果
    assert r["ok"] + r["dup"] + r["invalid"] + r["error"] == r["total"]


def test_video_ingest_invalid_name(setup_library, media_dir):
    """视频入库：非法文件名被计为 invalid。"""
    from components.app import ingest_files
    fp = make_test_file(media_dir, "test#invalid.mp4", 10)
    r = ingest_files([{"path": fp, "tags": []}])
    assert r["invalid"] == 1


def test_video_ingest_empty(setup_library):
    """视频入库：空列表返回全零统计。"""
    from components.app import ingest_files
    r = ingest_files([])
    assert r == {"ok": 0, "dup": 0, "invalid": 0, "error": 0, "moved": 0, "total": 0}


def test_image_ingest(setup_library, media_dir):
    """图集入库：伪图集文件夹走通完整流程，状态计数守恒。"""
    from components.app import ingest_albums
    d = os.path.join(media_dir, "image", "a", "ingest_album")
    make_test_file(d, "01.jpg", size_kb=10)
    make_test_file(d, "02.jpg", size_kb=15)

    results = {}

    def on_album(done, total, info):
        results[info.get("name", "?")] = info["status"]

    r = ingest_albums(
        [{"path": d, "name": "ingest_album", "tags": ["写真"]}],
        on_album=on_album,
    )
    assert r["total"] == 1
    assert r["ok"] + r["dup"] + r["invalid"] + r["error"] == r["total"]


def test_image_ingest_empty(setup_library):
    """图集入库：空列表返回全零统计。"""
    from components.app import ingest_albums
    r = ingest_albums([])
    assert r == {"ok": 0, "dup": 0, "invalid": 0, "error": 0, "total": 0}


# ═══════════════════════════════════════════════════════════════
# 13. Edge cases
# ═══════════════════════════════════════════════════════════════

def test_large_file_hash(media_dir):
    """大文件 hash 不崩溃。"""
    from components.hashing import file_hash, quick_hash
    fp = make_test_file(media_dir, "large.bin", size_kb=500)
    h = file_hash(fp)
    assert len(h) == 32
    qh = quick_hash(fp)
    assert len(qh) == 32


def test_tag_usage_stats(setup_library):
    """tag_usage_stats 返回统计 dict。"""
    from components.tagger import tag_usage_stats
    stats = tag_usage_stats()
    assert isinstance(stats, dict)


def test_db_concurrent(setup_library, media_dir):
    """多个快速 DB 操作不应崩溃。"""
    from components.database.video import add_one, delete_one, get_one
    from components.hashing import file_hash

    vids = []
    for i in range(10):
        fp = make_test_video(os.path.join(media_dir, "video", "a"),
                             f"conc_{i}.mp4", size_kb=20)
        h = file_hash(fp)
        vid = add_one(fp, h, file_size=20480)
        if vid:
            vids.append(vid)

    for vid in vids:
        v = get_one(vid)
        assert v is not None

    for vid in vids:
        delete_one(vid)


def test_special_chars(setup_library, media_dir):
    """特殊字符文件名入库不崩溃。"""
    from components.database.video import add_one, delete_one, get_one
    from components.hashing import file_hash
    fp = make_test_file(media_dir, "test's file (1) [copy].mp4", 10)
    h = file_hash(fp)
    vid = add_one(fp, h)
    if vid:
        v = get_one(vid)
        assert v is not None
        delete_one(vid)


def test_library_dup_create(setup_library):
    """同名库重复创建：create 不查重，总是新建独立 dbN 并返回 dict。"""
    from components import library
    before = {lib["id"] for lib in library.list_all()}
    result = library.create("testdb", setup_library["path"])
    assert isinstance(result, dict)
    assert result["name"] == "testdb"
    assert result["id"] not in before  # 同名重复创建 = 新建库
    assert os.path.isdir(result["path"])
    # create 会把当前库切到新库，恢复原库避免影响后续测试
    library.switch(setup_library["id"])


def test_library_no_current():
    """未开库时 config 不崩溃（load_prefs 模板兜底，save_pref 静默忽略）。"""
    from components import library
    from components.config import load_prefs, save_pref

    # 现在的「当前库」按数据根分桶存在 _states 里（用户隔离），
    # 这里把当前数据根的状态临时清空 = 模拟未开库
    state = library._states[library._root_key()]
    saved = dict(state)
    state["id"] = ""
    try:
        prefs = load_prefs()
        assert isinstance(prefs, dict)
        save_pref("__no_lib__", 1)  # 未开库不写入
    finally:
        state.clear()
        state.update(saved)

    from components.config import get_pref
    assert get_pref("__no_lib__", "default") == "default"
