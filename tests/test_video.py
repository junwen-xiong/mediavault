"""components/database/video.py — 视频 CRUD + 系列 + 修复辅助测试。

运行方式: pytest tests/test_video.py -v

覆盖：
  add_one/add_batch/get_one/get_by_md5/hashes_exist/quick_hashes_exist
  find（搜索/分页/标签AND/排序）
  update_one/update_tags_batch/set_tags/get_tags
  delete_one/delete_batch（回收站）
  系列（create/add/items/list/rename/reorder/remove/delete）
  _resolution_tag / stats
"""

import os

from conftest import make_test_video


def _add_video(media_dir: str, name: str, **kw):
    """创建伪视频并入库，返回 (path, md5, vid)。"""
    from components.database.video import add_one
    from components.hashing import file_hash

    fp = make_test_video(os.path.join(media_dir, "video", "a"), name)
    h = file_hash(fp)
    vid = add_one(fp, h, **kw)
    return fp, h, vid


# ═══════════════════════════════════════════════════════════════
# CREATE
# ═══════════════════════════════════════════════════════════════

def test_add_one_with_metadata(setup_library, media_dir):
    """add_one 写入全部元数据字段并可读回。"""
    from components.database.video import delete_one, get_one

    _, h, vid = _add_video(media_dir, "meta_video.mp4", id="v_mtest_meta_01",
                           file_size=102400, duration_min=2.5,
                           vcodec="h264", acodec="aac", width=1920, height=1080,
                           bitrate=3000000, has_audio=1, has_subtitle=1,
                           rotate=90, video_stream_count=2,
                           audio_stream_count=1, subtitle_stream_count=1)
    assert vid == "v_mtest_meta_01"
    v = get_one(vid)
    assert v["md5"] == h
    assert v["file_size"] == 102400
    assert v["duration_min"] == 2.5
    assert v["vcodec"] == "h264"
    assert v["acodec"] == "aac"
    assert v["width"] == 1920
    assert v["height"] == 1080
    assert v["bitrate"] == 3000000
    assert v["has_subtitle"] == 1
    assert v["rotate"] == 90
    assert v["video_stream_count"] == 2
    assert v["subtitle_stream_count"] == 1
    delete_one(vid)


def test_add_one_duplicate_md5_returns_none(setup_library, media_dir):
    """重复 MD5 入库返回 None（去重不覆盖）。"""
    from components.database.video import add_one, delete_one

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "dup_video.mp4")
    from components.hashing import file_hash

    h = file_hash(fp)
    vid1 = add_one(fp, h)
    assert vid1 is not None
    vid2 = add_one(fp + ".dup", h)  # 不同路径，同 MD5
    assert vid2 is None
    delete_one(vid1)


def test_add_batch(setup_library, media_dir):
    """add_batch 批量插入，返回成功数且均可读回。"""
    from components.database.video import add_batch, delete_batch, get_one

    items = []
    for i in range(3):
        fp = make_test_video(os.path.join(media_dir, "video", "a"),
                             f"batch_v{i}.mp4", size_kb=20)
        from components.hashing import file_hash

        items.append({"id": f"v_mtest_batch_{i}", "path": fp,
                      "md5": file_hash(fp), "duration_min": float(i + 1)})
    ok = add_batch(items)
    assert ok == 3
    for item in items:
        v = get_one(item["id"])
        assert v is not None
        assert v["duration_min"] == item["duration_min"]
    delete_batch([item["id"] for item in items])


def test_add_batch_empty(setup_library):
    """add_batch 空列表返回 0。"""
    from components.database.video import add_batch

    assert add_batch([]) == 0


# ═══════════════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════════════

def test_get_by_md5(setup_library, media_dir):
    """get_by_md5 按哈希查回记录。"""
    from components.database.video import delete_one, get_by_md5

    _, h, vid = _add_video(media_dir, "md5_lookup.mp4")
    v = get_by_md5(h)
    assert v is not None
    assert v["id"] == vid
    assert get_by_md5("z" * 32) is None
    delete_one(vid)


def test_get_one_missing(setup_library):
    """get_one 不存在的 ID 返回 None。"""
    from components.database.video import get_one

    assert get_one("v_nonexistent_999") is None


def test_hashes_exist(setup_library, media_dir):
    """hashes_exist 返回库中已存在的 MD5 集合。"""
    from components.database.video import delete_one, hashes_exist

    _, h, vid = _add_video(media_dir, "exist_check.mp4")
    assert hashes_exist([h]) == {h}
    assert hashes_exist([h, "a" * 32]) == {h}
    assert hashes_exist(["b" * 32]) == set()
    assert hashes_exist([]) == set()
    delete_one(vid)


def test_quick_hashes_exist(setup_library, media_dir):
    """quick_hashes_exist 按前4KB哈希查重（含分批查询路径）。"""
    from components.database.video import delete_one, quick_hashes_exist

    qh = "q" * 32
    from components.database.video import add_one

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "qh_check.mp4")
    from components.hashing import file_hash

    vid = add_one(fp, file_hash(fp), quick_hash=qh)
    assert quick_hashes_exist([qh]) == {qh}
    assert quick_hashes_exist(["r" * 32]) == set()
    assert quick_hashes_exist([]) == set()
    # 分批查询：超过 CHUNK(500) 时按块处理，不崩溃
    big = [f"x{i}" * 32 for i in range(600)]
    result = quick_hashes_exist(big)
    assert isinstance(result, set)
    delete_one(vid)


# ═══════════════════════════════════════════════════════════════
# find — 分页/搜索/标签/排序
# ═══════════════════════════════════════════════════════════════

def test_find_pagination(setup_library, media_dir):
    """find 分页：search 隔离记录，页码不重叠。"""
    from components.database.video import delete_batch, find

    vids = []
    for i in range(5):
        _, _, vid = _add_video(media_dir, f"__vpage_{i}.mp4")
        vids.append(vid)

    page1, total = find(page=1, limit=2, search="__vpage_")
    page2, _ = find(page=2, limit=2, search="__vpage_")
    page3, _ = find(page=3, limit=2, search="__vpage_")
    assert total == 5
    assert len(page1) == 2
    assert len(page2) == 2
    assert len(page3) == 1
    ids1 = {v["id"] for v in page1}
    ids2 = {v["id"] for v in page2}
    ids3 = {v["id"] for v in page3}
    assert ids1.isdisjoint(ids2)
    assert ids1.isdisjoint(ids3)
    assert ids2.isdisjoint(ids3)
    delete_batch(vids)


def test_find_search_no_match(setup_library):
    """find 搜索无命中返回空列表与 0。"""
    from components.database.video import find

    entries, total = find(page=1, limit=10, search="__no_such_video_xyz__")
    assert entries == []
    assert total == 0


def test_find_tag_and_filter(setup_library, media_dir):
    """find 多标签 AND 筛选：同时含两个标签才命中。"""
    from components.database.video import (
        delete_batch,
        find,
        get_one,
        set_tags,
    )

    _, _, vid_a = _add_video(media_dir, "__vtag_a.mp4")
    _, _, vid_ab = _add_video(media_dir, "__vtag_ab.mp4")
    set_tags(get_one(vid_a)["md5"], ["__vtag_x__"])
    set_tags(get_one(vid_ab)["md5"], ["__vtag_x__", "__vtag_y__"])

    hits_x, _ = find(page=1, limit=10, tags=["__vtag_x__"])
    hits_xy, _ = find(page=1, limit=10, tags=["__vtag_x__", "__vtag_y__"])
    assert {v["id"] for v in hits_x} == {vid_a, vid_ab}
    assert {v["id"] for v in hits_xy} == {vid_ab}
    delete_batch([vid_a, vid_ab])


def test_find_sort_duration(setup_library, media_dir):
    """find 按时长升序排序。"""
    from components.database.video import delete_batch, find

    _, _, vid_short = _add_video(media_dir, "__vsort_short.mp4", duration_min=1.0)
    _, _, vid_long = _add_video(media_dir, "__vsort_long.mp4", duration_min=5.0)

    entries, _ = find(page=1, limit=10, search="__vsort_", sort="duration")
    assert entries[0]["id"] == vid_short
    assert entries[-1]["id"] == vid_long
    delete_batch([vid_short, vid_long])


def test_find_sort_size(setup_library, media_dir):
    """find 按文件大小降序排序。"""
    from components.database.video import delete_batch, find

    _, _, vid_small = _add_video(media_dir, "__vsize_small.mp4", file_size=100)
    _, _, vid_big = _add_video(media_dir, "__vsize_big.mp4", file_size=9000)

    entries, _ = find(page=1, limit=10, search="__vsize_", sort="size")
    assert entries[0]["id"] == vid_big
    assert entries[-1]["id"] == vid_small
    delete_batch([vid_small, vid_big])


# ═══════════════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════════════

def test_update_one_allowed_fields(setup_library, media_dir):
    """update_one 更新白名单字段（路径/备注/收藏/编码等）。"""
    from components.database.video import delete_one, get_one, update_one

    _, h, vid = _add_video(media_dir, "upd_video.mp4", id="v_mtest_upd_01")
    update_one(vid, notes="备注", favorite=1, vcodec="hevc", width=2560,
               height=1440, file_size=2048)
    v = get_one(vid)
    assert v["notes"] == "备注"
    assert v["favorite"] == 1
    assert v["vcodec"] == "hevc"
    assert v["width"] == 2560
    assert v["height"] == 1440
    assert v["file_size"] == 2048
    assert v["md5"] == h
    delete_one(vid)


def test_update_one_ignores_disallowed_fields(setup_library, media_dir):
    """update_one 忽略白名单外字段（md5/id/tags 不可改）。"""
    from components.database.video import delete_one, get_one, update_one

    _, h, vid = _add_video(media_dir, "upd_block.mp4", id="v_mtest_upd_02")
    update_one(vid, md5="h" * 32, id="v_mtest_hacked", tags=["x"])
    v = get_one(vid)
    assert v["md5"] == h  # md5 未变
    assert v["id"] == "v_mtest_upd_02"  # id 未变
    delete_one(vid)


def test_update_one_missing_video(setup_library):
    """update_one 不存在的记录不崩溃。"""
    from components.database.video import update_one

    update_one("v_nonexistent_999", notes="x")


def test_set_tags_get_tags_roundtrip(setup_library, media_dir):
    """set_tags 替换全部标签（含 technical 类型）。"""
    from components.database.video import delete_one, get_one, get_tags, set_tags

    _, h, vid = _add_video(media_dir, "tag_video.mp4")
    set_tags(h, ["喜欢", "3D", "AI制作"])
    assert {t["name"] for t in get_tags(h)} == {"喜欢", "3D", "AI制作"}

    # 替换全部
    set_tags(h, ["无感"])
    assert [t["name"] for t in get_tags(h)] == ["无感"]

    # 清空
    set_tags(h, [])
    assert get_tags(h) == []

    # technical 类型标签
    set_tags(h, ["h265"], tag_type="technical")
    tag = get_tags(h)[0]
    assert tag["name"] == "h265"
    assert tag["tag_type"] == "technical"
    assert get_one(vid)["tags"] == ["h265"]  # to_dict 也带标签
    delete_one(vid)


def test_update_tags_batch(setup_library, media_dir):
    """update_tags_batch 批量替换多视频标签。"""
    from components.database.video import (
        add_one,
        delete_batch,
        get_tags,
        update_tags_batch,
    )
    from components.hashing import file_hash

    vids = []
    md5s = []
    for i in range(2):
        fp = make_test_video(os.path.join(media_dir, "video", "a"),
                             f"updtag_{i}.mp4", size_kb=20)
        h = file_hash(fp)
        md5s.append(h)
        vids.append(add_one(fp, h))

    n = update_tags_batch(vids, ["4K", "h264"])
    assert n == 2
    for md5 in md5s:
        assert {t["name"] for t in get_tags(md5)} == {"4K", "h264"}

    # 空入参短路
    assert update_tags_batch([], ["4K"]) == 0
    assert update_tags_batch(vids, []) == 0
    assert update_tags_batch(["v_nonexistent_999"], ["4K"]) == 0
    delete_batch(vids)


# ═══════════════════════════════════════════════════════════════
# DELETE — 回收站
# ═══════════════════════════════════════════════════════════════

def test_delete_one_moves_file_to_recycling(setup_library, media_dir):
    """delete_one 删记录并把原文件移入回收站。"""
    from components import library
    from components.database.video import delete_one, get_one

    fp, _, vid = _add_video(media_dir, "recycle_video.mp4", id="v_mtest_rc_01")
    delete_one(vid)
    assert get_one(vid) is None
    recycled = os.path.join(library.recycling_dir(), "video", "recycle_video.mp4")
    assert os.path.exists(recycled)
    assert not os.path.exists(fp)


def test_delete_one_missing_file(setup_library, media_dir):
    """delete_one 原文件已缺失：只删记录，不崩溃。"""
    from components.database.video import add_one, delete_one, get_one

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "gone_video.mp4")
    from components.hashing import file_hash

    vid = add_one(fp, file_hash(fp), id="v_mtest_gone_01")
    os.remove(fp)  # 模拟文件丢失
    delete_one(vid)
    assert get_one(vid) is None


def test_delete_one_missing_record(setup_library):
    """delete_one 不存在的 ID 返回 None 不崩溃。"""
    from components.database.video import delete_one

    assert delete_one("v_nonexistent_999") is None


def test_delete_batch(setup_library, media_dir):
    """delete_batch 批量删除，记录消失且文件进回收站。"""
    from components.database.video import delete_batch, get_one

    vids = []
    names = []
    for i in range(2):
        _, _, vid = _add_video(media_dir, f"delbatch_{i}.mp4")
        vids.append(vid)
        names.append(f"delbatch_{i}.mp4")
    n = delete_batch(vids)
    assert n == 2
    for vid in vids:
        assert get_one(vid) is None
    recycle_video_dir = os.path.join(media_dir, "recycling_station", "video")
    for name in names:
        assert os.path.exists(os.path.join(recycle_video_dir, name))


def test_delete_batch_empty(setup_library):
    """delete_batch 空列表返回 0。"""
    from components.database.video import delete_batch

    assert delete_batch([]) == 0


# ═══════════════════════════════════════════════════════════════
# 系列
# ═══════════════════════════════════════════════════════════════

def test_series_full_flow(setup_library, media_dir):
    """系列全流程：创建→绑定→查询→重排→解绑→删除。"""
    from components.database.video import (
        add_to_series,
        create_series,
        delete_one,
        delete_series,
        get_series_items,
        list_series,
        remove_from_series,
        rename_series,
        reorder_series,
    )

    _, _, vid1 = _add_video(media_dir, "series_v1.mp4")
    _, _, vid2 = _add_video(media_dir, "series_v2.mp4")

    sid = create_series("__vseries__")
    assert sid is not None
    assert add_to_series(sid, vid1) is True
    assert add_to_series(sid, vid2) is True

    items = get_series_items(sid)
    assert [i["item_id"] for i in items] == [vid1, vid2]
    assert items[0]["sort_order"] == 1.0  # 自动递增
    assert items[1]["sort_order"] == 2.0
    assert all(i["item_type"] == "video" for i in items)
    assert all(i["filename"] for i in items)

    # 重排：vid2 排到前面
    reorder_series(sid, [vid2, vid1])
    assert [i["item_id"] for i in get_series_items(sid)] == [vid2, vid1]

    # 列表含计数
    assert any(s["name"] == "__vseries__" and s["video_count"] == 2
               for s in list_series())

    # 重命名
    assert rename_series(sid, "__vseries_renamed__") is True
    assert any(s["name"] == "__vseries_renamed__" for s in list_series())

    # 解绑一条
    remove_from_series(sid, vid1)
    assert [i["item_id"] for i in get_series_items(sid)] == [vid2]

    # 删除系列
    deleted = delete_series(sid)
    assert deleted == 1
    assert all(s["name"] != "__vseries_renamed__" for s in list_series())

    delete_one(vid1)
    delete_one(vid2)


def test_series_add_duplicate_binding(setup_library, media_dir):
    """重复绑定同一视频到系列：允许（series_item 无唯一约束），生成两行。"""
    from components.database.video import (
        add_to_series,
        create_series,
        delete_one,
        delete_series,
        get_series_items,
    )

    _, _, vid = _add_video(media_dir, "series_dup.mp4")
    sid = create_series("__vseries_dup__")
    assert add_to_series(sid, vid, 1) is True
    # 实测行为：series_item 无 (series_id, video_id) 唯一约束，重复绑定成功并追加行
    assert add_to_series(sid, vid, 2) is True
    assert len(get_series_items(sid)) == 2
    delete_series(sid)
    delete_one(vid)


def test_series_rename_missing(setup_library):
    """重命名不存在的系列返回 False。"""
    from components.database.video import rename_series

    assert rename_series(999999, "不存在") is False


# ═══════════════════════════════════════════════════════════════
# 工具与统计
# ═══════════════════════════════════════════════════════════════

def test_resolution_tag():
    """_resolution_tag 分辨率映射：4K/2K/1080p/720p/SD/空。"""
    from components.database.video import _resolution_tag

    assert _resolution_tag(3840, 2160) == "4K"
    assert _resolution_tag(4096, 2160) == "4K"
    assert _resolution_tag(2560, 1440) == "2K"
    assert _resolution_tag(1920, 1080) == "1080p"
    assert _resolution_tag(1280, 720) == "720p"
    assert _resolution_tag(640, 360) == "SD"
    assert _resolution_tag(0, 0) == ""
    assert _resolution_tag(0, 1080) == ""


def test_stats(setup_library, media_dir):
    """stats 返回统计键，时长累计生效。"""
    from components.database.video import delete_one, stats

    _, _, vid1 = _add_video(media_dir, "stats_v1.mp4", duration_min=2.5)
    _, _, vid2 = _add_video(media_dir, "stats_v2.mp4", duration_min=1.0)
    s = stats()
    assert {"total", "broken", "total_duration", "tags"} <= set(s)
    assert s["total"] >= 2
    assert s["total_duration"] >= 3.5
    delete_one(vid1)
    delete_one(vid2)
