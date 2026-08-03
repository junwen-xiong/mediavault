"""components/database/image.py — 图集 CRUD + ImageFile CRUD + 系列测试。

运行方式: pytest tests/test_image.py -v

覆盖：
  albums: add_one/add_batch/get_album/get_by_fingerprint/find_albums/
          update_one/update_album_tags/album_stats
  image_file: add_images_batch/get_album_images/find_duplicate_hashes/
              find_dup_details/get_covers_by_ids/update_thumb/
              update_image_status/delete_image/delete_album_images
  sync_image_files/fix_cover
  delete_one/delete_albums_batch（回收站）
  系列（image）
"""

import os

from conftest import make_test_file


def _make_album(media_dir: str, name: str, files: list[str], **kw):
    """建伪图集文件夹并入库，返回 (folder, fingerprint, aid)。

    指纹由「相对路径+文件大小」构成且不含外层文件夹名——不同图集必须用
    不同的文件名或大小，否则指纹撞车导致 add_one 返回 None。
    """
    from components.database.image import add_one
    from components.hashing import album_fingerprint

    d = os.path.join(media_dir, "image", "a", name)
    for i, fn in enumerate(files):
        # 大小按图集名+序号变化，保证不同图集指纹互不相同
        size_kb = 5 + (sum((name + fn).encode()) + i) % 40
        make_test_file(d, fn, size_kb=size_kb)
    fp = album_fingerprint(d)
    kw.setdefault("image_count", len(files))
    aid = add_one(d, name, fp, **kw)
    return d, fp, aid


# ═══════════════════════════════════════════════════════════════
# albums — CREATE
# ═══════════════════════════════════════════════════════════════

def test_add_one_with_metadata(setup_library, media_dir):
    """add_one 写入图集元数据并可读回。"""
    from components.database.image import delete_one, get_album

    d, fp, aid = _make_album(media_dir, "__ialb_meta__", ["01.jpg", "02.jpg"],
                             id="a_mtest_meta_01", file_size=10240,
                             cover_image_id=7)
    assert aid == "a_mtest_meta_01"
    a = get_album(aid)
    assert a["path"] == d
    assert a["fingerprint"] == fp
    assert a["image_count"] == 2
    assert a["file_size"] == 10240
    assert a["cover_image_id"] == 7
    delete_one(aid)


def test_add_one_duplicate_fingerprint(setup_library, media_dir):
    """重复指纹入库返回 None（去重）。"""
    from components.database.image import add_one, delete_one
    from components.hashing import album_fingerprint

    d = os.path.join(media_dir, "image", "a", "__ialb_dup__")
    make_test_file(d, "a.jpg", size_kb=5)
    fp = album_fingerprint(d)
    aid1 = add_one(d, "__ialb_dup__", fp)
    assert aid1 is not None
    aid2 = add_one(d, "__ialb_dup2__", fp)
    assert aid2 is None
    delete_one(aid1)


def test_add_batch(setup_library, media_dir):
    """add_batch 批量插入图集，返回成功数。"""
    from components.database.image import add_batch, delete_albums_batch, get_album
    from components.hashing import album_fingerprint

    items = []
    for i in range(2):
        d = os.path.join(media_dir, "image", "a", f"__ialb_batch_{i}__")
        make_test_file(d, f"batch{i}.jpg", size_kb=5 + i)
        items.append({"id": f"a_mtest_batch_{i}", "name": f"__ialb_batch_{i}__",
                      "path": d, "fingerprint": album_fingerprint(d),
                      "image_count": 1})
    assert add_batch(items) == 2
    for item in items:
        assert get_album(item["id"]) is not None
    delete_albums_batch([item["id"] for item in items])


def test_add_batch_empty(setup_library):
    """add_batch 空列表返回 0。"""
    from components.database.image import add_batch

    assert add_batch([]) == 0


# ═══════════════════════════════════════════════════════════════
# albums — READ
# ═══════════════════════════════════════════════════════════════

def test_get_by_fingerprint(setup_library, media_dir):
    """get_by_fingerprint 按指纹查回图集。"""
    from components.database.image import delete_one, get_by_fingerprint

    _, fp, aid = _make_album(media_dir, "__ialb_fp__", ["01.jpg"])
    a = get_by_fingerprint(fp)
    assert a is not None
    assert a["id"] == aid
    assert get_by_fingerprint("z" * 32) is None
    delete_one(aid)


def test_get_album_missing(setup_library):
    """get_album 不存在的 ID 返回 None。"""
    from components.database.image import get_album

    assert get_album("a_nonexistent_999") is None


def test_find_albums_pagination(setup_library, media_dir):
    """find_albums 分页：search 隔离记录，页码不重叠。"""
    from components.database.image import delete_albums_batch, find_albums

    aids = []
    for i in range(4):
        _, _, aid = _make_album(media_dir, f"__ialb_page_{i}__", ["01.jpg"])
        aids.append(aid)

    page1, total = find_albums(page=1, limit=2, search="__ialb_page_")
    page2, _ = find_albums(page=2, limit=2, search="__ialb_page_")
    assert total == 4
    assert len(page1) == 2
    assert len(page2) == 2
    assert {a["id"] for a in page1}.isdisjoint({a["id"] for a in page2})
    delete_albums_batch(aids)


def test_find_albums_sort_count(setup_library, media_dir):
    """find_albums 按图片数降序排序。"""
    from components.database.image import delete_albums_batch, find_albums

    _, _, aid_small = _make_album(media_dir, "__ialb_cnt_1__", ["01.jpg"],
                                  image_count=1)
    _, _, aid_big = _make_album(media_dir, "__ialb_cnt_3__", ["01.jpg", "02.jpg", "03.jpg"],
                                image_count=3)

    entries, _ = find_albums(page=1, limit=10, search="__ialb_cnt_", sort="count")
    assert entries[0]["id"] == aid_big
    assert entries[-1]["id"] == aid_small
    delete_albums_batch([aid_small, aid_big])


def test_find_albums_tag_filter(setup_library, media_dir):
    """find_albums 标签 AND 筛选。"""
    from components.database.image import delete_albums_batch, find_albums, set_tags

    _, fp1, aid1 = _make_album(media_dir, "__ialb_tag_a__", ["01.jpg"])
    _, fp2, aid2 = _make_album(media_dir, "__ialb_tag_ab__", ["01.jpg"])
    set_tags(fp1, ["__iat_x__"])
    set_tags(fp2, ["__iat_x__", "__iat_y__"])

    hits_x, _ = find_albums(page=1, limit=10, tags=["__iat_x__"])
    hits_xy, _ = find_albums(page=1, limit=10, tags=["__iat_x__", "__iat_y__"])
    assert {a["id"] for a in hits_x} == {aid1, aid2}
    assert {a["id"] for a in hits_xy} == {aid2}
    delete_albums_batch([aid1, aid2])


# ═══════════════════════════════════════════════════════════════
# albums — UPDATE
# ═══════════════════════════════════════════════════════════════

def test_update_one(setup_library, media_dir):
    """update_one 更新白名单字段，fingerprint 不可改。"""
    from components.database.image import delete_one, get_album, update_one

    _, fp, aid = _make_album(media_dir, "__ialb_upd__", ["01.jpg"])
    update_one(aid, name="改名图集", notes="备注", favorite=1, image_count=5)
    a = get_album(aid)
    assert a["name"] == "改名图集"
    assert a["notes"] == "备注"
    assert a["favorite"] == 1
    assert a["image_count"] == 5
    assert a["fingerprint"] == fp  # 白名单外字段忽略
    delete_one(aid)


def test_update_album_tags_replace_and_clear(setup_library, media_dir):
    """update_album_tags 替换全部标签 / 清空。"""
    from components.database.image import delete_one, get_tags, update_album_tags

    _, fp, aid = _make_album(media_dir, "__ialb_tags__", ["01.jpg"])
    assert update_album_tags(aid, ["写真", "漫画"]) is True
    assert {t["name"] for t in get_tags(fp)} == {"写真", "漫画"}
    assert update_album_tags(aid, ["cosplay"]) is True
    assert [t["name"] for t in get_tags(fp)] == ["cosplay"]
    assert update_album_tags(aid, []) is True  # 清空
    assert get_tags(fp) == []
    delete_one(aid)


def test_update_album_tags_missing(setup_library):
    """update_album_tags 不存在的图集返回 False。"""
    from components.database.image import update_album_tags

    assert update_album_tags("a_nonexistent_999", ["写真"]) is False


def test_set_get_tags_roundtrip(setup_library, media_dir):
    """set_tags/get_tags 图集标签往返（含 technical 类型）。"""
    from components.database.image import delete_one, get_tags, set_tags

    _, fp, aid = _make_album(media_dir, "__ialb_stag__", ["01.jpg"])
    set_tags(fp, ["写真"])
    assert [t["name"] for t in get_tags(fp)] == ["写真"]
    set_tags(fp, [], tag_type="technical")
    assert get_tags(fp) == []
    set_tags(fp, ["竖屏"], tag_type="technical")
    tag = get_tags(fp)[0]
    assert tag["tag_type"] == "technical"
    delete_one(aid)


# ═══════════════════════════════════════════════════════════════
# image_file — CRUD
# ═══════════════════════════════════════════════════════════════

def _make_album_with_images(media_dir, name, n=2):
    """建图集 + 批量图片明细，返回 (aid, image_records)。"""
    from components.database.image import add_images_batch
    from components.hashing import file_hash

    # 文件名绑定图集名，保证指纹唯一
    file_names = [f"{name}_{i:02d}.jpg" for i in range(n)]
    d, _, aid = _make_album(media_dir, name, file_names)
    images = []
    for i, fn in enumerate(file_names):
        images.append({
            "filename": fn,
            "file_hash": file_hash(os.path.join(d, fn)),
            "file_size": 5120, "width": 100 + i, "height": 200 - i,
            "orientation": 1, "format": "jpg", "sort_order": i + 1,
        })
    add_images_batch(aid, images)
    return aid, images


def test_add_images_batch_and_get(setup_library, media_dir):
    """add_images_batch 批量写图 + get_album_images 按 sort_order 排。"""
    from components.database.image import delete_one, get_album_images

    aid, images = _make_album_with_images(media_dir, "__iimg_batch__")
    rows = get_album_images(aid)
    assert len(rows) == 2
    assert [r["filename"] for r in rows] == [images[0]["filename"],
                                             images[1]["filename"]]
    assert [r["sort_order"] for r in rows] == [1, 2]
    assert rows[0]["width"] == 100
    assert rows[0]["format"] == "jpg"
    assert rows[0]["thumb_status"] == 0
    assert rows[0]["image_status"] == 0
    delete_one(aid)


def test_add_images_batch_empty(setup_library):
    """add_images_batch 空列表返回 0。"""
    from components.database.image import add_images_batch

    assert add_images_batch("a_nonexistent_999", []) == 0


def test_find_duplicate_hashes(setup_library, media_dir):
    """find_duplicate_hashes 全局查重命中已存在哈希。"""
    from components.database.image import delete_one, find_duplicate_hashes

    aid, images = _make_album_with_images(media_dir, "__iimg_dup__")
    dup = find_duplicate_hashes([images[0]["file_hash"], "y" * 32])
    assert images[0]["file_hash"] in dup
    assert "y" * 32 not in dup
    assert find_duplicate_hashes([]) == set()
    delete_one(aid)


def test_find_dup_details(setup_library, media_dir):
    """find_dup_details 返回重复图归属图集详情。"""
    from components.database.image import delete_one, find_dup_details

    aid, images = _make_album_with_images(media_dir, "__iimg_detail__")
    details = find_dup_details([images[0]["file_hash"]])
    assert len(details) == 1
    d = details[0]
    assert d["file_hash"] == images[0]["file_hash"]
    assert d["filename"] == images[0]["filename"]
    assert d["album_id"] == aid
    assert d["album_name"] == "__iimg_detail__"
    assert d["album_path"].endswith("__iimg_detail__")
    assert find_dup_details([]) == []
    delete_one(aid)


def test_get_covers_by_ids(setup_library, media_dir):
    """get_covers_by_ids 批量映射 image_file.id → thumb_path。"""
    from components.database.image import (
        delete_one,
        get_album_images,
        get_covers_by_ids,
        update_thumb,
    )

    aid, _ = _make_album_with_images(media_dir, "__iimg_cover_ids__")
    imgs = get_album_images(aid)
    update_thumb(imgs[0]["id"], r"D:\thumbs\c1.webp", 1)
    covers = get_covers_by_ids([imgs[0]["id"], imgs[1]["id"], 999999])
    assert covers[imgs[0]["id"]] == r"D:\thumbs\c1.webp"
    assert covers[imgs[1]["id"]] == ""  # 无缩略图 → 空串
    assert 999999 not in covers  # 不存在的 id 不出现
    assert get_covers_by_ids([]) == {}
    delete_one(aid)


def test_update_thumb_and_status(setup_library, media_dir):
    """update_thumb / update_image_status 更新单张图字段。"""
    from components.database.image import (
        delete_one,
        get_album_images,
        update_image_status,
        update_thumb,
    )

    aid, _ = _make_album_with_images(media_dir, "__iimg_status__")
    imgs = get_album_images(aid)
    update_thumb(imgs[0]["id"], r"D:\thumbs\t.webp", 1)
    update_image_status(imgs[1]["id"], 1)
    after = {r["id"]: r for r in get_album_images(aid)}
    assert after[imgs[0]["id"]]["thumb_path"] == r"D:\thumbs\t.webp"
    assert after[imgs[0]["id"]]["thumb_status"] == 1
    assert after[imgs[1]["id"]]["image_status"] == 1
    delete_one(aid)


# ═══════════════════════════════════════════════════════════════
# image_file — DELETE
# ═══════════════════════════════════════════════════════════════

def test_delete_image_removes_thumb_and_updates_count(setup_library, media_dir):
    """delete_image 删缩略图文件 + 删记录 + 更新图集计数。"""
    from components.database.image import (
        delete_image,
        delete_one,
        get_album,
        get_album_images,
        update_thumb,
    )

    aid, _ = _make_album_with_images(media_dir, "__iimg_del1__")
    imgs = get_album_images(aid)
    thumb = os.path.join(media_dir, "tmp_thumb_del1.webp")
    with open(thumb, "wb") as f:
        f.write(b"thumb")
    update_thumb(imgs[0]["id"], thumb, 1)

    assert delete_image(imgs[0]["id"]) is True
    assert not os.path.exists(thumb)  # 缩略图被删
    remaining = get_album_images(aid)
    assert [r["id"] for r in remaining] == [imgs[1]["id"]]
    assert get_album(aid)["image_count"] == 1
    delete_image(imgs[1]["id"])
    assert get_album(aid)["image_count"] == 0
    delete_one(aid)


def test_delete_image_switches_cover(setup_library, media_dir):
    """删除封面图后 cover_image_id 自动切到下一张有缩略图的图。"""
    from components.database.image import (
        delete_image,
        delete_one,
        get_album,
        get_album_images,
        update_one,
        update_thumb,
    )

    aid, _ = _make_album_with_images(media_dir, "__iimg_cover_switch__")
    imgs = get_album_images(aid)
    thumb = os.path.join(media_dir, "tmp_thumb_cs.webp")
    with open(thumb, "wb") as f:
        f.write(b"thumb")
    update_thumb(imgs[0]["id"], thumb, 1)
    update_thumb(imgs[1]["id"], thumb, 1)
    update_one(aid, cover_image_id=imgs[0]["id"])
    assert get_album(aid)["cover_image_id"] == imgs[0]["id"]

    delete_image(imgs[0]["id"])
    assert get_album(aid)["cover_image_id"] == imgs[1]["id"]
    delete_image(imgs[1]["id"])
    assert get_album(aid)["cover_image_id"] is None
    delete_one(aid)


def test_delete_image_missing(setup_library):
    """delete_image 不存在的图片返回 False。"""
    from components.database.image import delete_image

    assert delete_image(999999) is False


def test_delete_album_images(setup_library, media_dir):
    """delete_album_images 删全部图片 + 缩略图，重置计数与封面。"""
    from components.database.image import (
        delete_album_images,
        delete_one,
        get_album,
        get_album_images,
        update_one,
        update_thumb,
    )

    aid, _ = _make_album_with_images(media_dir, "__iimg_delall__")
    imgs = get_album_images(aid)
    thumb = os.path.join(media_dir, "tmp_thumb_delall.webp")
    with open(thumb, "wb") as f:
        f.write(b"thumb")
    update_thumb(imgs[0]["id"], thumb, 1)
    update_one(aid, cover_image_id=imgs[0]["id"])

    n = delete_album_images(aid)
    assert n == 2
    assert not os.path.exists(thumb)
    assert get_album_images(aid) == []
    a = get_album(aid)
    assert a["image_count"] == 0
    assert a["cover_image_id"] is None
    delete_one(aid)


# ═══════════════════════════════════════════════════════════════
# sync_image_files / fix_cover（修复工作流辅助）
# ═══════════════════════════════════════════════════════════════

def test_sync_image_files_add_new(setup_library, media_dir):
    """sync_image_files 补录扫描到的新图片。"""
    from components.database.image import (
        delete_one,
        get_album_images,
        sync_image_files,
    )

    aid, images = _make_album_with_images(media_dir, "__isync_add__", n=1)
    d = os.path.join(media_dir, "image", "a", "__isync_add__")
    make_test_file(d, "01.jpg", size_kb=5)  # 磁盘新增第 2 张

    scanned = images + [{
        "filename": "01.jpg",
        "file_hash": "h" * 32, "file_size": 5120,
        "width": 300, "height": 200, "format": "jpg",
    }]
    new_cnt, miss_cnt, thumb_ok = sync_image_files(
        aid, d, scanned, do_sync=True, do_thumb=False)
    assert (new_cnt, miss_cnt, thumb_ok) == (1, 0, 0)
    assert len(get_album_images(aid)) == 2
    delete_one(aid)


def test_sync_image_files_mark_missing(setup_library, media_dir):
    """sync_image_files 标记磁盘已删除的图片为缺失。"""
    from components.database.image import (
        delete_one,
        get_album_images,
        sync_image_files,
    )

    aid, images = _make_album_with_images(media_dir, "__isync_miss__", n=2)
    d = os.path.join(media_dir, "image", "a", "__isync_miss__")
    # 扫描结果只含第二张（磁盘第一张已删）
    scanned = [{
        "filename": images[1]["filename"],
        "file_hash": "h" * 32, "file_size": 5120,
        "width": 300, "height": 200, "format": "jpg",
    }]
    new_cnt, miss_cnt, thumb_ok = sync_image_files(
        aid, d, scanned, do_sync=True, do_thumb=False)
    assert (new_cnt, miss_cnt, thumb_ok) == (0, 1, 0)
    by_fn = {r["filename"]: r for r in get_album_images(aid)}
    assert by_fn[images[0]["filename"]]["image_status"] == 1  # 缺失
    assert by_fn[images[1]["filename"]]["image_status"] == 0
    delete_one(aid)


def test_sync_image_files_no_change(setup_library, media_dir):
    """sync_image_files 无变化时全零返回。"""
    from components.database.image import (
        delete_one,
        sync_image_files,
    )

    aid, images = _make_album_with_images(media_dir, "__isync_noop__", n=1)
    d = os.path.join(media_dir, "image", "a", "__isync_noop__")
    new_cnt, miss_cnt, thumb_ok = sync_image_files(
        aid, d, images, do_sync=True, do_thumb=False)
    assert (new_cnt, miss_cnt, thumb_ok) == (0, 0, 0)
    delete_one(aid)


def test_fix_cover_picks_first_thumbed_image(setup_library, media_dir):
    """fix_cover 把第一张有缩略图的 image_file 设为封面。"""
    from components.database.image import (
        delete_one,
        fix_cover,
        get_album,
        get_album_images,
        update_thumb,
    )

    aid, _ = _make_album_with_images(media_dir, "__ifix_cover__", n=2)
    imgs = get_album_images(aid)
    update_thumb(imgs[0]["id"], r"D:\thumbs\t.webp", 1)  # 只有第一张有缩略图
    fix_cover(aid, os.path.join(media_dir, "image", "a", "__ifix_cover__"),
              [{"filename": imgs[0]["filename"]}])
    assert get_album(aid)["cover_image_id"] == imgs[0]["id"]
    delete_one(aid)


# ═══════════════════════════════════════════════════════════════
# DELETE — 回收站
# ═══════════════════════════════════════════════════════════════

def test_delete_one_moves_folder_to_recycling(setup_library, media_dir):
    """delete_one 删记录并把原图集文件夹移入回收站。"""
    from components import library
    from components.database.image import delete_one, get_album

    d, _, aid = _make_album(media_dir, "__ialb_recycle__", ["01.jpg"])
    delete_one(aid)
    assert get_album(aid) is None
    recycled = os.path.join(library.recycling_dir(), "image", "__ialb_recycle__")
    assert os.path.isdir(recycled)
    assert not os.path.exists(d)


def test_delete_one_missing_record(setup_library):
    """delete_one 不存在的图集不崩溃。"""
    from components.database.image import delete_one

    assert delete_one("a_nonexistent_999") is None


def test_delete_albums_batch(setup_library, media_dir):
    """delete_albums_batch 批量删除，文件夹进回收站。"""
    from components.database.image import delete_albums_batch, get_album

    aids = []
    names = []
    for i in range(2):
        _, _, aid = _make_album(media_dir, f"__ialb_delbatch_{i}__", ["01.jpg"])
        aids.append(aid)
        names.append(f"__ialb_delbatch_{i}__")
    n = delete_albums_batch(aids)
    assert n == 2
    for aid in aids:
        assert get_album(aid) is None
    recycle_image_dir = os.path.join(media_dir, "recycling_station", "image")
    for name in names:
        assert os.path.isdir(os.path.join(recycle_image_dir, name))


def test_delete_albums_batch_empty(setup_library):
    """delete_albums_batch 空列表返回 0。"""
    from components.database.image import delete_albums_batch

    assert delete_albums_batch([]) == 0


# ═══════════════════════════════════════════════════════════════
# 系列（image）
# ═══════════════════════════════════════════════════════════════

def test_series_full_flow(setup_library, media_dir):
    """图集系列全流程：创建→绑定→查询→重排→删除。"""
    from components.database.image import (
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

    _, _, aid1 = _make_album(media_dir, "__iaseries_1__", ["01.jpg"])
    _, _, aid2 = _make_album(media_dir, "__iaseries_2__", ["01.jpg"])

    sid = create_series("__iaseries__")
    assert sid is not None
    assert add_to_series(sid, aid1) is True
    assert add_to_series(sid, aid2) is True

    items = get_series_items(sid)
    assert [i["item_id"] for i in items] == [aid1, aid2]
    assert items[0]["sort_order"] == 1.0
    assert items[1]["sort_order"] == 2.0
    assert all(i["item_type"] == "image" for i in items)

    reorder_series(sid, [aid2, aid1])
    assert [i["item_id"] for i in get_series_items(sid)] == [aid2, aid1]

    assert any(s["name"] == "__iaseries__" and s["image_count"] == 2
               for s in list_series())
    assert rename_series(sid, "__iaseries_renamed__") is True
    assert rename_series(999999, "不存在") is False

    remove_from_series(sid, aid1)
    assert [i["item_id"] for i in get_series_items(sid)] == [aid2]

    assert delete_series(sid) == 1
    assert all(s["name"] != "__iaseries_renamed__" for s in list_series())

    delete_one(aid1)
    delete_one(aid2)


# ═══════════════════════════════════════════════════════════════
# 统计
# ═══════════════════════════════════════════════════════════════

def test_album_stats(setup_library, media_dir):
    """album_stats 返回统计键，张数累计生效。"""
    from components.database.image import album_stats, delete_one

    _, _, aid1 = _make_album(media_dir, "__istats_1__", ["01.jpg", "02.jpg"],
                             image_count=2)
    _, _, aid2 = _make_album(media_dir, "__istats_2__", ["01.jpg"],
                             image_count=1)
    s = album_stats()
    assert {"total", "broken", "total_images", "tags"} <= set(s)
    assert s["total"] >= 2
    assert s["total_images"] >= 3
    delete_one(aid1)
    delete_one(aid2)
