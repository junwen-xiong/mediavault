"""components/tag_manager.py — 标签管理适配层测试。

运行方式: pytest tests/test_tag_manager.py -v

覆盖：
  list_all / search / create / update / delete / merge / stats
  export_json / import_json
"""

import json
import os

from conftest import make_test_video


def _mk_tag(name, **kw):
    """经 tag_manager.create 建标签，返回 (name, id)。"""
    from components import tag_manager
    from components.tagger import tag_get

    created = tag_manager.create(name, **kw)
    assert created["name"] == name
    return name, tag_get(name)["id"]


# ═══════════════════════════════════════════════════════════════
# 查询
# ═══════════════════════════════════════════════════════════════

def test_list_all_includes_technical(setup_library):
    """list_all 返回全部标签（含 technical 自动标签）。"""
    from components import tag_manager
    from components.tagger import tag_create, tag_delete, tag_get

    tag_create("__tm_tech__", tag_type="technical")
    names = {t["name"] for t in tag_manager.list_all()}
    assert "__tm_tech__" in names
    tag_delete(tag_get("__tm_tech__")["id"])


def test_list_all_entries_have_count(setup_library, media_dir):
    """list_all 每条含使用计数 count。"""
    from components import tag_manager
    from components.database.video import add_one, delete_one, set_tags
    from components.hashing import file_hash
    from components.tagger import tag_delete

    _, tid = _mk_tag("__tm_count__")
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "tm_count.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h)
    set_tags(h, ["__tm_count__"])

    entry = next(t for t in tag_manager.list_all() if t["name"] == "__tm_count__")
    assert entry["count"] == 1

    delete_one(vid)
    tag_delete(tid)


def test_search(setup_library):
    """search 按名称或 slug 模糊搜索。"""
    from components import tag_manager
    from components.tagger import tag_delete

    _, tid = _mk_tag("__tm_search__", slug="tm-search-slug")
    hits = tag_manager.search("tm-search")
    assert any(t["name"] == "__tm_search__" for t in hits)
    hits2 = tag_manager.search("__tm_search")
    assert any(t["name"] == "__tm_search__" for t in hits2)
    tag_delete(tid)


# ═══════════════════════════════════════════════════════════════
# 写操作（委托给 tagger）
# ═══════════════════════════════════════════════════════════════

def test_create_roundtrip(setup_library):
    """create 建标签并可从 tag_get 读回。"""
    from components.tagger import tag_get

    name, tid = _mk_tag("__tm_create__", slug="c1", color="#111111")
    info = tag_get(name)
    assert info["slug"] == "c1"
    assert info["color"] == "#111111"
    from components.tagger import tag_delete

    tag_delete(tid)


def test_update(setup_library):
    """update 修改标签元数据。"""
    from components import tag_manager
    from components.tagger import tag_delete, tag_get

    name, tid = _mk_tag("__tm_update__")
    tag_manager.update(tid, color="#222222", slug="upd2")
    info = tag_get(name)
    assert info["color"] == "#222222"
    assert info["slug"] == "upd2"
    tag_delete(tid)


def test_delete(setup_library):
    """delete 删除后查不到。"""
    from components import tag_manager
    from components.tagger import tag_get

    name, tid = _mk_tag("__tm_delete__")
    tag_manager.delete(tid)
    assert tag_get(name) is None


def test_merge(setup_library, media_dir):
    """merge 合并旧标签引用到新标签。"""
    from components import tag_manager
    from components.database.video import add_one, delete_one, get_tags, set_tags
    from components.hashing import file_hash
    from components.tagger import tag_delete, tag_get

    _, old_id = _mk_tag("__tm_merge_old__")
    _, new_id = _mk_tag("__tm_merge_new__")

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "tm_merge.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h)
    set_tags(h, ["__tm_merge_old__"])

    tag_manager.merge("__tm_merge_old__", "__tm_merge_new__")

    assert tag_get("__tm_merge_old__") is None
    assert [t["name"] for t in get_tags(h)] == ["__tm_merge_new__"]

    delete_one(vid)
    tag_delete(new_id)


# ═══════════════════════════════════════════════════════════════
# 统计
# ═══════════════════════════════════════════════════════════════

def test_stats_structure(setup_library, media_dir):
    """stats 返回 total/video_count/image_count/tags（含真实使用量）。"""
    from components import tag_manager
    from components.database.video import add_one, delete_one, set_tags
    from components.hashing import file_hash
    from components.tagger import tag_delete

    _, tid = _mk_tag("__tm_stats__")
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "tm_stats.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h)
    set_tags(h, ["__tm_stats__"])

    s = tag_manager.stats()
    assert {"total", "video_count", "image_count", "tags"} <= set(s)
    assert isinstance(s["total"], int)
    assert s["total"] >= 1
    assert s["video_count"] >= 1

    delete_one(vid)
    tag_delete(tid)


def test_stats_sorted_by_usage(setup_library, media_dir):
    """stats.tags 按使用次数降序排列。"""
    from components import tag_manager
    from components.database.video import add_one, delete_one, set_tags
    from components.hashing import file_hash
    from components.tagger import tag_delete

    _, tid_used = _mk_tag("__tm_sort_used__")
    _, tid_idle = _mk_tag("__tm_sort_idle__")

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "tm_sort.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h)
    set_tags(h, ["__tm_sort_used__"])

    s = tag_manager.stats()
    assert s["video_count"] >= 1
    totals = [t["total"] for t in s["tags"]]
    assert totals == sorted(totals, reverse=True)
    assert s["tags"][0]["total"] >= 1

    delete_one(vid)
    tag_delete(tid_used)
    tag_delete(tid_idle)


# ═══════════════════════════════════════════════════════════════
# JSON 导入导出
# ═══════════════════════════════════════════════════════════════

def test_export_json(setup_library, tmp_path):
    """export_json 写出含全部标签的 JSON 列表。"""
    from components import tag_manager
    from components.tagger import tag_delete

    _, tid = _mk_tag("__tm_export__")
    out = tmp_path / "tags_export.json"
    tag_manager.export_json(str(out))
    data = json.loads(out.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert any(t["name"] == "__tm_export__" for t in data)
    tag_delete(tid)


def test_import_json(setup_library, tmp_path):
    """import_json 导入标签并落库。"""
    from components import tag_manager
    from components.tagger import tag_delete, tag_get

    src = tmp_path / "tags_import.json"
    src.write_text(json.dumps([
        {"name": "__tm_import_1__", "slug": "imp1", "color": "#333333", "icon": ""},
        {"name": "__tm_import_2__", "slug": "imp2", "color": "#444444", "icon": ""},
    ], ensure_ascii=False), encoding="utf-8")

    n = tag_manager.import_json(str(src))
    assert n == 2
    assert tag_get("__tm_import_1__")["slug"] == "imp1"
    assert tag_get("__tm_import_2__") is not None

    tag_delete(tag_get("__tm_import_1__")["id"])
    tag_delete(tag_get("__tm_import_2__")["id"])


def test_import_json_missing_file(setup_library, tmp_path):
    """import_json 文件不存在返回 0。"""
    from components import tag_manager

    assert tag_manager.import_json(str(tmp_path / "no_such_tags.json")) == 0
