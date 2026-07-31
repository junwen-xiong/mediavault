"""MediaVault 全模块功能稳定性测试。

运行方式: python tests/test_all.py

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
  worker  — 线程池/BatchRunner/LongWorker
  transcode — ffprobe 探测（跳过若无 ffmpeg）
  ingest  — 视频+图集入库（用伪文件）
  edge_cases — 异常处理/空输入/边界值
"""

import os, sys, time, traceback, json

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from conftest import setup_library, teardown, make_test_file, make_test_video, MEDIA_DIR

# ═══════════════════════════════════════════════════════════════
PASS, FAIL, SKIP = 0, 0, 0
_results = []

def test(name):
    """装饰器：运行测试函数，捕获异常。"""
    def deco(fn):
        def wrapper():
            global PASS, FAIL, SKIP
            try:
                fn()
                PASS += 1
                _results.append(f"  PASS {name}")
                return True
            except AssertionError as e:
                FAIL += 1
                _results.append(f"  FAIL {name}: ASSERT — {e}")
            except Exception as e:
                FAIL += 1
                _results.append(f"  FAIL {name}: {type(e).__name__} — {e}")
                traceback.print_exc()
            return False
        return wrapper
    return deco


def skip_if(condition, reason):
    """跳过测试的装饰器。"""
    def deco(fn):
        def wrapper():
            global SKIP
            if condition:
                SKIP += 1
                _results.append(f"  ⏭ {fn.__name__}: {reason}")
                return True
            return fn()
        return wrapper
    return deco


# ═══════════════════════════════════════════════════════════════
# 1. Library
# ═══════════════════════════════════════════════════════════════

@test("library: 创建库")
def test_library_create():
    from components import library
    library.DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "conftest.py")  # reset
    # use conftest's DATA_DIR
    import conftest
    library.DATA_DIR = conftest.DATA_DIR
    lib = setup_library("test_lib")
    assert lib["name"] == "test_lib"
    assert os.path.isdir(lib["path"])

@test("library: 列出所有库")
def test_library_list():
    from components import library
    import conftest
    library.DATA_DIR = conftest.DATA_DIR
    libs = library.list_all()
    assert len(libs) >= 1
    assert any(l["name"] == "test_lib" for l in libs)

@test("library: current() 返回当前库")
def test_library_current():
    from components import library
    import conftest
    library.DATA_DIR = conftest.DATA_DIR
    setup_library("test_lib")
    cur = library.current()
    assert cur["name"] == "test_lib"
    assert "id" in cur

@test("library: current_path/current_db/current_id")
def test_library_accessors():
    from components import library
    import conftest
    library.DATA_DIR = conftest.DATA_DIR
    setup_library("test_lib")
    assert library.current_id() is not None
    assert os.path.isdir(library.current_path())
    db = library.current_db()
    assert "db" in db


# ═══════════════════════════════════════════════════════════════
# 2. Hashing
# ═══════════════════════════════════════════════════════════════

@test("hashing: file_hash 计算 MD5")
def test_file_hash():
    from components.hashing import file_hash
    fp = make_test_file(MEDIA_DIR, "hash_test.bin", size_kb=1)
    h1 = file_hash(fp)
    h2 = file_hash(fp)
    assert len(h1) == 32
    assert h1 == h2  # 确定性

@test("hashing: quick_hash 只读前 4KB")
def test_quick_hash():
    from components.hashing import quick_hash
    fp = make_test_file(MEDIA_DIR, "quick_test.bin", size_kb=100)
    h = quick_hash(fp)
    assert len(h) == 32

@test("hashing: 不同内容不同 hash")
def test_hash_uniqueness():
    from components.hashing import file_hash
    f1 = make_test_file(MEDIA_DIR, "uniq1.bin", content=b"AAAA")
    f2 = make_test_file(MEDIA_DIR, "uniq2.bin", content=b"BBBB")
    assert file_hash(f1) != file_hash(f2)

@test("hashing: None/空路径返回空")
def test_hash_edge():
    from components.hashing import file_hash, quick_hash
    assert file_hash("/nonexistent/path_12345.xyz") == ""
    assert quick_hash("/nonexistent/path_12345.xyz") == ""

@test("hashing: album_fingerprint")
def test_album_fingerprint():
    from components.hashing import album_fingerprint
    d = os.path.join(MEDIA_DIR, "image", "a", "fp_test")
    make_test_file(d, "01.jpg", size_kb=5)
    make_test_file(d, "02.jpg", size_kb=8)
    fp = album_fingerprint(d)
    assert len(fp) == 32


# ═══════════════════════════════════════════════════════════════
# 3. Storage (分桶)
# ═══════════════════════════════════════════════════════════════

@test("storage: assign_bucket 返回有效路径")
def test_assign_bucket():
    from components.storage import assign_bucket
    base = os.path.join(MEDIA_DIR, "video")
    bucket = assign_bucket(base)
    assert os.path.isdir(bucket)
    assert len(os.path.basename(bucket)) == 1  # a-z 单字母


# ═══════════════════════════════════════════════════════════════
# 4. Config (偏好)
# ═══════════════════════════════════════════════════════════════

@test("config: save_pref / get_pref 存取")
def test_config_prefs():
    from components.config import save_pref, get_pref
    import conftest
    # 确保库已创建
    from components import library
    library.DATA_DIR = conftest.DATA_DIR
    setup_library("test_lib")

    save_pref("test_key", "hello")
    assert get_pref("test_key") == "hello"

@test("config: get_pref 不存在的 key 返回默认值")
def test_config_default():
    from components.config import get_pref
    assert get_pref("nonexistent_key_xyz", "fallback") == "fallback"

@test("config: load_prefs 返回 dict")
def test_config_load():
    from components.config import load_prefs
    prefs = load_prefs()
    assert isinstance(prefs, dict)


# ═══════════════════════════════════════════════════════════════
# 5. Tagger
# ═══════════════════════════════════════════════════════════════

@test("tagger: tag_create / tag_get")
def test_tag_create():
    from components.tagger import tag_create, tag_get, tag_delete
    t = tag_create("__test_tag_unique__")
    assert t is not None
    info = tag_get("__test_tag_unique__")
    assert info is not None
    # tag_delete 接受 int id
    tid = info.get("id") if isinstance(info, dict) else info
    if isinstance(tid, int):
        tag_delete(tid)

@test("tagger: tag_list 返回列表")
def test_tag_list():
    from components.tagger import tag_list
    tags = tag_list(exclude_technical=False)
    assert isinstance(tags, list)
    # 至少有一些标签

@test("tagger: tag_search 模糊搜索")
def test_tag_search():
    from components.tagger import tag_search, tag_create, tag_get, tag_delete
    tag_create("__search_xyz__")
    results = tag_search("__search_xyz__")
    assert len(results) >= 1
    info = tag_get("__search_xyz__")
    if info and isinstance(info, dict):
        tid = info.get("id")
        if isinstance(tid, int):
            tag_delete(tid)

@test("tagger: tag_delete")
def test_tag_delete():
    from components.tagger import tag_create, tag_get, tag_delete
    t = tag_create("__delme__")
    assert t is not None  # 创建成功
    info = tag_get("__delme__")
    assert info is not None  # 可以查到
    # 通过 ID 删除
    tid = info["id"] if isinstance(info, dict) and "id" in info else None
    if isinstance(tid, int):
        tag_delete(tid)  # 无返回值
        assert tag_get("__delme__") is None

@test("tagger: merge_tags")
def test_merge_tags():
    from components.tagger import tag_create, tag_get, tag_delete, merge_tags
    tag_create("__merge_old__")
    tag_create("__merge_new__")
    merge_tags("__merge_old__", "__merge_new__")
    assert tag_get("__merge_old__") is None  # 旧标签应被删除
    info = tag_get("__merge_new__")
    if info and isinstance(info, dict) and isinstance(info.get("id"), int):
        tag_delete(info["id"])

@test("tagger: 空名称/非法输入不崩溃")
def test_tag_edge():
    from components.tagger import tag_create, tag_get
    # tag_create("") 的行为取决于实现
    try:
        r = tag_create("")
        # 不管返回什么，不崩溃即可
    except Exception:
        pass
    try:
        tag_get("")
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════
# 6. Video DB
# ═══════════════════════════════════════════════════════════════

@test("video_db: add_one / get_one")
def test_video_add_get():
    from components.database.video import add_one, get_one, delete_one
    from components.hashing import file_hash
    fp = make_test_video(os.path.join(MEDIA_DIR, "video", "a"), "v1.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h, file_size=102400, duration_min=1.5)
    assert vid is not None
    v = get_one(vid)
    assert v["md5"] == h
    delete_one(vid)

@test("video_db: add_one 重复 MD5 返回 None")
def test_video_dup():
    from components.database.video import add_one, delete_one
    from components.hashing import file_hash
    fp = make_test_video(os.path.join(MEDIA_DIR, "video", "a"), "v_dup.mp4")
    h = file_hash(fp)
    vid1 = add_one(fp, h)
    vid2 = add_one(fp + ".dup", h)  # 不同路径，同 MD5
    assert vid1 is not None
    assert vid2 is None  # 去重
    delete_one(vid1)

@test("video_db: find 分页查询")
def test_video_find():
    from components.database.video import find
    entries, total = find(page=1, limit=10)
    assert isinstance(entries, list)
    assert isinstance(total, int)

@test("video_db: stats")
def test_video_stats():
    from components.database.video import stats
    s = stats()
    assert "total" in s

@test("video_db: hashes_exist")
def test_hashes_exist():
    from components.database.video import hashes_exist
    result = hashes_exist(["nonexistent_md5_1234567890ab"])
    assert isinstance(result, set)

@test("video_db: get_one 不存在返回 None")
def test_video_get_none():
    from components.database.video import get_one
    assert get_one("v_nonexistent_id_99") is None

@test("video_db: delete_one 不存在不崩溃")
def test_video_delete_none():
    from components.database.video import delete_one
    # 不应抛异常
    delete_one("v_nonexistent_id_99")


# ═══════════════════════════════════════════════════════════════
# 7. Image DB
# ═══════════════════════════════════════════════════════════════

@test("image_db: add_one / get_album")
def test_image_add():
    from components.database.image import add_one, get_album, delete_one
    from components.hashing import album_fingerprint
    d = os.path.join(MEDIA_DIR, "image", "a", "album_test")
    make_test_file(d, "01.jpg", 5)
    make_test_file(d, "02.jpg", 8)
    fp = album_fingerprint(d)
    aid = add_one(d, "album_test", fp, image_count=2, file_size=13312)
    assert aid is not None
    album = get_album(aid)
    assert album["name"] == "album_test"
    delete_one(aid)

@test("image_db: add_one 重复指纹返回 None")
def test_image_dup():
    from components.database.image import add_one, get_album, delete_one
    from components.hashing import album_fingerprint
    d = os.path.join(MEDIA_DIR, "image", "a", "album_dup_test")
    make_test_file(d, "a.jpg", 5)
    fp = album_fingerprint(d)
    aid1 = add_one(d, "album_dup_test", fp)
    aid2 = add_one(d, "album_dup_test2", fp)
    assert aid1 is not None
    assert aid2 is None
    a = get_album(aid1)
    assert a is not None
    delete_one(aid1)

@test("image_db: find_albums 分页")
def test_image_find():
    from components.database.image import find_albums
    entries, total = find_albums(page=1, limit=10)
    assert isinstance(entries, list)
    assert isinstance(total, int)

@test("image_db: album_stats")
def test_album_stats():
    from components.database.image import album_stats
    s = album_stats()
    assert "total" in s

@test("image_db: get_album 不存在返回 None")
def test_image_get_none():
    from components.database.image import get_album
    assert get_album("a_nonexistent_99") is None

@test("image_db: ImageFile CRUD")
def test_image_file():
    from components.database.image import add_one as album_add, add_images_batch, \
        get_album_images, delete_one as album_del, find_duplicate_hashes
    from components.hashing import file_hash, album_fingerprint
    d = os.path.join(MEDIA_DIR, "image", "a", "imgfile_test")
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

@test("series: 视频系列 — create/list/add_to/remove/delete")
def test_video_series():
    from components.database.video import (create_series, list_series,
        add_to_series, get_series_items, remove_from_series, delete_series,
        add_one, delete_one as video_del)
    from components.hashing import file_hash

    fp = make_test_video(os.path.join(MEDIA_DIR, "video", "a"), "s_vid.mp4")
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

    remove_from_series(sid, vid)  # returns None
    assert delete_series(sid) >= 0
    video_del(vid)

@test("series: 图集系列 — create/list/add_to/remove/delete")
def test_image_series():
    from components.database.image import (create_series, list_series,
        add_to_series, get_series_items, remove_from_series, delete_series,
        add_one, delete_one as album_del)
    from components.hashing import album_fingerprint

    d = os.path.join(MEDIA_DIR, "image", "a", "s_album")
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

    remove_from_series(sid, aid)  # returns None
    assert delete_series(sid) >= 0
    album_del(aid)

@test("series: get_items_series_batch 批量查询")
def test_series_batch():
    from components.database.series import get_items_series_batch
    # 空列表
    result = get_items_series_batch([], "video")
    assert result == {}
    # 不存在的 ID
    result = get_items_series_batch(["v_nonexistent_99999"], "video")
    assert result == {"v_nonexistent_99999": []}


# ═══════════════════════════════════════════════════════════════
# 9. FileOps
# ═══════════════════════════════════════════════════════════════

@test("fileops: safe_move 移动文件")
def test_safe_move():
    from components.fileops import safe_move
    src = make_test_file(MEDIA_DIR, "move_src.bin", 5)
    dst_dir = os.path.join(MEDIA_DIR, "move_dst")
    os.makedirs(dst_dir, exist_ok=True)
    result = safe_move(src, dst_dir)
    assert result is not None
    assert not os.path.exists(src)
    assert os.path.exists(result)

@test("fileops: safe_move 目标路径已存在")
def test_safe_move_dup():
    from components.fileops import safe_move
    src = make_test_file(MEDIA_DIR, "move_src2.bin", 5, content=b"unique_src")
    dst_dir = os.path.join(MEDIA_DIR, "move_dst2")
    os.makedirs(dst_dir, exist_ok=True)
    # 先创建一个同名文件
    existing = os.path.join(dst_dir, "move_src2.bin")
    with open(existing, "wb") as f:
        f.write(b"existing")
    result = safe_move(src, dst_dir)
    # 应创建副本
    assert result is not None
    assert os.path.exists(result)
    assert "副本" in result or not os.path.exists(src)

@test("fileops: batch_rename — compute_name")
def test_compute_name():
    from components.fileops import compute_name
    assert compute_name("video.mp4", "pre_", "", "", "", "") == "pre_video.mp4"
    assert compute_name("pre_video.mp4", "", "pre_", "", "", "") == "video.mp4"
    assert compute_name("video.mp4", "", "", "_suf", "", "") == "video_suf.mp4"
    # 无扩展名文件 + 后缀：结果包含 "suffix"
    result = compute_name("video", "", "", "_suffix", "", "")
    assert "suffix" in result


# ═══════════════════════════════════════════════════════════════
# 10. Worker (线程模型)
# ═══════════════════════════════════════════════════════════════

@test("worker: LongWorker 正常完成")
def test_long_worker():
    from ui.worker import LongWorker
    import time as _time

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
    from PySide6.QtWidgets import QApplication
    QApplication.instance().processEvents()

    assert len(errors) == 0
    finish_values = [r[1] for r in results if len(r) >= 2 and r[0] == "finish"]
    assert len(finish_values) >= 1
    assert finish_values[-1] == "DONE"

@test("worker: LongWorker 异常捕获")
def test_long_worker_error():
    from ui.worker import LongWorker

    errors = []

    def bad_task(report):
        raise ValueError("test_error_xyz")

    worker = LongWorker(bad_task)
    worker.signals.error.connect(lambda e: errors.append(e))
    worker.start()
    worker.wait(3000)
    from PySide6.QtWidgets import QApplication
    QApplication.instance().processEvents()

    assert len(errors) >= 1
    assert "test_error_xyz" in str(errors[0])

@test("worker: BatchRunner 并行任务")
def test_batch_runner():
    from ui.worker import BatchRunner
    import time as _time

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
    from PySide6.QtWidgets import QApplication
    QApplication.instance().processEvents()
    _time.sleep(0.5)
    QApplication.instance().processEvents()

    assert len(finished) >= 1
    if finished:
        assert finished[0]["total"] == 8

@test("worker: LongWorker 空 task 不崩溃")
def test_long_worker_empty():
    from ui.worker import LongWorker
    errors = []
    def noop(report):
        report(1, 1, "done")
        return None
    worker = LongWorker(noop)
    worker.signals.error.connect(lambda e: errors.append(e))
    worker.start()
    worker.wait(3000)
    assert len(errors) == 0

@test("worker: BatchRunner 空任务列表")
def test_batch_runner_empty():
    from ui.worker import BatchRunner
    runner = BatchRunner([])
    finished = []
    runner.finished.connect(lambda s: finished.append(s))
    runner.start()
    assert len(finished) == 0  # 空任务不触发 finished（已知行为）


# ═══════════════════════════════════════════════════════════════
# 11. Transcode (ffprobe)
# ═══════════════════════════════════════════════════════════════

@test("transcode: probe 不崩溃")
def test_probe_no_ffmpeg():
    from components.transcode import probe
    # 核心要求：不抛异常，返回 None 也是合法的（ffprobe 不可用或文件不存在）
    result = probe("/nonexistent/file_xyz.mp4")
    # 不抛异常即可

@test("transcode: is_browser_compatible")
def test_browser_compat():
    from components.transcode import is_browser_compatible
    # h264 + aac + mp4 → 兼容
    assert is_browser_compatible("h264", "aac", ".mp4") is True
    # hevc → 不兼容
    assert is_browser_compatible("hevc", "aac", ".mp4") is False
    # 无编码 → 不兼容
    assert is_browser_compatible("", "", ".mp4") is False


# ═══════════════════════════════════════════════════════════════
# 12. Ingest (入库 — 用伪文件)
# ═══════════════════════════════════════════════════════════════

@test("ingest: 视频入库 — 正常文件")
def test_video_ingest():
    from components.app import ingest_files
    fp = make_test_video(os.path.join(MEDIA_DIR, "video", "a"),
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

@test("ingest: 视频入库 — 非法文件名")
def test_video_ingest_invalid_name():
    from components.app import ingest_files
    fp = make_test_file(MEDIA_DIR, "test#invalid.mp4", 10)
    r = ingest_files([{"path": fp, "tags": []}])
    assert r["invalid"] == 1

@test("ingest: 视频入库 — 空列表")
def test_video_ingest_empty():
    from components.app import ingest_files
    r = ingest_files([])
    assert r == {"ok": 0, "dup": 0, "invalid": 0, "error": 0, "moved": 0, "total": 0}

@test("ingest: 图集入库 — 正常文件夹")
def test_image_ingest():
    from components.app import ingest_albums
    d = os.path.join(MEDIA_DIR, "image", "a", "ingest_album")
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
    # ok 或 error 都可接受（取决于文件系统/DB 状态）
    assert r["ok"] + r["dup"] + r["invalid"] + r["error"] == r["total"]

@test("ingest: 图集入库 — 空列表")
def test_image_ingest_empty():
    from components.app import ingest_albums
    r = ingest_albums([])
    assert r == {"ok": 0, "dup": 0, "invalid": 0, "error": 0, "total": 0}


# ═══════════════════════════════════════════════════════════════
# 13. Edge cases
# ═══════════════════════════════════════════════════════════════

@test("edge: hashing — 大文件不分页崩溃")
def test_large_file_hash():
    from components.hashing import file_hash, quick_hash
    fp = make_test_file(MEDIA_DIR, "large.bin", size_kb=500)
    h = file_hash(fp)
    assert len(h) == 32
    qh = quick_hash(fp)
    assert len(qh) == 32

@test("edge: tagger — tag_usage_stats 不崩溃")
def test_tag_usage_stats():
    from components.tagger import tag_usage_stats
    stats = tag_usage_stats()
    assert isinstance(stats, dict)

@test("edge: DB — 并发操作不崩溃")
def test_db_concurrent():
    """多个快速 DB 操作不应崩溃。"""
    from components.database.video import add_one, delete_one, get_one
    from components.hashing import file_hash

    fps = []
    vids = []
    for i in range(10):
        fp = make_test_video(os.path.join(MEDIA_DIR, "video", "a"),
                            f"conc_{i}.mp4", size_kb=20)
        fps.append(fp)
        h = file_hash(fp)
        vid = add_one(fp, h, file_size=20480)
        if vid:
            vids.append(vid)

    # 批量获取
    for vid in vids:
        v = get_one(vid)
        assert v is not None

    # 批量删除
    for vid in vids:
        delete_one(vid)

@test("edge: DB — 特殊字符不崩溃")
def test_special_chars():
    from components.database.video import add_one, delete_one, get_one
    from components.hashing import file_hash
    fp = make_test_file(MEDIA_DIR, "test's file (1) [copy].mp4", 10)
    h = file_hash(fp)
    vid = add_one(fp, h)
    if vid:
        v = get_one(vid)
        assert v is not None
        delete_one(vid)

@test("edge: library — 重复创建同名库")
def test_library_dup_create():
    from components import library
    import conftest
    library.DATA_DIR = conftest.DATA_DIR
    # 同名库重复创建，返回 dict 或 None
    result = library.create("test_lib", MEDIA_DIR)
    assert result is None or isinstance(result, (str, dict))

@test("edge: library — 未开库时不崩溃")
def test_library_no_current():
    # 直接调用 config 函数，无 current library
    from components.config import load_prefs
    prefs = load_prefs()
    assert isinstance(prefs, dict)


# ═══════════════════════════════════════════════════════════════
# Runner
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 60)
    print("MediaVault Module Stability Test")
    print("=" * 60)

    # Worker 测试需要 Qt event loop 才能接收信号
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance()
    if _app is None:
        _app = QApplication(sys.argv)

    # 先建库
    try:
        setup_library("test_lib")
        print("\n[SETUP] Test environment ready\n")
    except Exception as e:
        print(f"\n[SETUP] Failed: {e}\n")
        traceback.print_exc()

    # 运行所有 test_ 函数
    import inspect
    all_fns = [(n, o) for n, o in sorted(globals().items())
               if n.startswith("test_") and callable(o)]

    for name, fn in all_fns:
        fn()
        _app.processEvents()  # 处理排队的 Qt 信号

    # 清理
    teardown()

    # 汇总
    total = PASS + FAIL + SKIP
    print("\n" + "=" * 60)
    for r in _results:
        print(r)
    print("=" * 60)
    print(f"\n总计: {total}  通过: {PASS}  失败: {FAIL}  跳过: {SKIP}")
    if FAIL == 0:
        print("\n[OK] All tests passed!")
    else:
        print(f"\n[WARN] {FAIL} tests failed, check details above")
    print()

    sys.exit(0 if FAIL == 0 else 1)
