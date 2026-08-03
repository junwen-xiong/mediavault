"""components/backup.py — JSON 备份/恢复测试。

运行方式: pytest tests/test_backup.py -v

覆盖：
  dump_video/dump_image/dump_tags/dump_all 的 JSON 结构
  restore_video / restore_image / restore_all 往返恢复
  缺失 JSON 文件时返回 0
"""

import json
import os

from conftest import make_test_file, make_test_video


def _video_backup_data(setup_library, media_dir):
    """建 2 条带标签的视频并 dump，返回 (lid, vid1, vid2, md5s, tag_names)。"""
    from components import backup
    from components.database.video import add_one, set_tags
    from components.hashing import file_hash

    lid = setup_library["id"]
    fp1 = make_test_video(os.path.join(media_dir, "video", "a"), "bk_v1.mp4")
    fp2 = make_test_video(os.path.join(media_dir, "video", "a"), "bk_v2.mp4")
    h1, h2 = file_hash(fp1), file_hash(fp2)
    vid1 = add_one(fp1, h1, id="v_bk_001", duration_min=3.5, file_size=102400)
    vid2 = add_one(fp2, h2, id="v_bk_002", notes="原始备注")
    set_tags(h1, ["__bk_tag1__"], tag_type="user")
    set_tags(h2, ["__bk_tag2__"], tag_type="user")
    backup.dump_video(lid)
    return lid, vid1, vid2, (h1, h2), ("__bk_tag1__", "__bk_tag2__")


def _cleanup_video_tags(tag_names):
    """删除标签并保持两库 tag id 对称。"""
    from components.tagger import tag_delete, tag_get

    for name in tag_names:
        info = tag_get(name)
        if info:
            tag_delete(info["id"])


# ═══════════════════════════════════════════════════════════════
# dump — JSON 结构
# ═══════════════════════════════════════════════════════════════

def test_dump_video_json_structure(setup_library, media_dir, data_dir):
    """dump_video 写出 videos/tags/video_tags 三层结构。"""
    from components.database.video import delete_one

    lid, vid1, vid2, (h1, h2), tag_names = _video_backup_data(setup_library, media_dir)

    fp = os.path.join(data_dir, lid, "video.json")
    assert os.path.exists(fp)
    with open(fp, encoding="utf-8") as f:
        data = json.load(f)
    assert {"videos", "tags", "video_tags"} == set(data)

    videos = {v["id"]: v for v in data["videos"]}
    assert videos[vid1]["md5"] == h1
    assert videos[vid1]["duration_min"] == 3.5
    assert videos[vid1]["tags"] == ["__bk_tag1__"]
    assert videos[vid2]["notes"] == "原始备注"

    tag_ids = {t["name"]: t for t in data["tags"]}
    assert tag_ids["__bk_tag1__"]["tag_type"] == "user"
    assert "__bk_tag1__" in tag_ids
    assert any(link["video_md5"] == h1 and
               link["tag_id"] == tag_ids["__bk_tag1__"]["id"]
               for link in data["video_tags"])

    delete_one(vid1)
    delete_one(vid2)
    _cleanup_video_tags(tag_names)


def test_dump_image_json_structure(setup_library, media_dir, data_dir):
    """dump_image 写出 albums/image_files/tags/album_tags 四层结构。"""
    from components import backup
    from components.database.image import (
        add_images_batch,
        add_one,
        delete_one,
        set_tags,
    )
    from components.hashing import album_fingerprint, file_hash
    from components.tagger import tag_delete, tag_get

    lid = setup_library["id"]
    d = os.path.join(media_dir, "image", "a", "__bk_album__")
    make_test_file(d, "01.jpg", size_kb=5)
    make_test_file(d, "02.jpg", size_kb=8)
    fp = album_fingerprint(d)
    aid = add_one(d, "__bk_album__", fp, image_count=2, file_size=13312)
    set_tags(fp, ["__bk_itag__"])
    img_hashes = [file_hash(os.path.join(d, f"{i:02d}.jpg")) for i in range(2)]
    add_images_batch(aid, [
        {"filename": "01.jpg", "file_hash": img_hashes[0],
         "file_size": 5120, "width": 100, "height": 200, "format": "jpg",
         "sort_order": 1},
        {"filename": "02.jpg", "file_hash": img_hashes[1],
         "file_size": 8192, "width": 200, "height": 100, "format": "jpg",
         "sort_order": 2},
    ])
    backup.dump_image(lid)

    fp_json = os.path.join(data_dir, lid, "image.json")
    assert os.path.exists(fp_json)
    with open(fp_json, encoding="utf-8") as f:
        data = json.load(f)
    assert {"albums", "image_files", "tags", "album_tags"} == set(data)

    # 库中可能还有其它测试遗留的图集，按 id/name 定位自己的数据
    albums = {a["id"]: a for a in data["albums"]}
    assert aid in albums
    album = albums[aid]
    assert album["fingerprint"] == fp
    assert album["image_count"] == 2

    my_files = [img for img in data["image_files"] if img["album_id"] == aid]
    assert len(my_files) == 2
    assert {img["filename"] for img in my_files} == {"01.jpg", "02.jpg"}

    tags = {t["name"]: t for t in data["tags"]}
    assert "__bk_itag__" in tags
    tag = tags["__bk_itag__"]
    assert any(link["album_fingerprint"] == fp and link["tag_id"] == tag["id"]
               for link in data["album_tags"])

    delete_one(aid)
    info = tag_get("__bk_itag__")
    if info:
        tag_delete(info["id"])


def test_dump_tags_json_structure(setup_library, media_dir, data_dir):
    """dump_tags 写出 tag.json 标签列表。"""
    from components import backup
    from components.database.video import add_one, delete_one, set_tags
    from components.hashing import file_hash
    from components.tagger import tag_delete, tag_get

    lid = setup_library["id"]
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "bk_tagdump.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h)
    set_tags(h, ["__bk_tagdump__"])
    backup.dump_tags(lid)

    tag_json = os.path.join(data_dir, lid, "tag.json")
    assert os.path.exists(tag_json)
    with open(tag_json, encoding="utf-8") as f:
        tags = json.load(f)
    assert any(t["name"] == "__bk_tagdump__" for t in tags)

    delete_one(vid)
    tag_delete(tag_get("__bk_tagdump__")["id"])


# ═══════════════════════════════════════════════════════════════
# restore — 往返恢复
# ═══════════════════════════════════════════════════════════════

def test_restore_video_roundtrip(setup_library, media_dir):
    """restore_video 恢复被删视频与原始字段，标签关联重建。"""
    from components import backup
    from components.database.video import (
        delete_one,
        get_one,
        update_one,
    )

    lid, vid1, vid2, (h1, h2), tag_names = _video_backup_data(setup_library, media_dir)

    # dump 内容为当前库全部视频（可能含其它测试遗留），按 JSON 长度断言
    from components import library

    with open(os.path.join(library.DATA_DIR, lid, "video.json"),
              encoding="utf-8") as f:
        video_count = len(json.load(f)["videos"])
    assert video_count >= 2

    # 篡改库：删除 vid1、修改 vid2 备注
    delete_one(vid1)
    update_one(vid2, notes="被篡改")

    n = backup.restore_video(lid)
    assert n == video_count

    v1 = get_one(vid1)
    assert v1 is not None
    assert v1["md5"] == h1
    assert v1["duration_min"] == 3.5
    assert v1["file_size"] == 102400
    assert set(v1["tags"]) == {"__bk_tag1__"}  # to_dict 里 tags 是名称列表

    v2 = get_one(vid2)
    assert v2["notes"] == "原始备注"  # 已恢复
    assert set(v2["tags"]) == {"__bk_tag2__"}
    assert get_one(vid2)["md5"] == h2

    delete_one(vid1)
    delete_one(vid2)
    _cleanup_video_tags(tag_names)


def test_restore_image_roundtrip(setup_library, media_dir, data_dir):
    """restore_image 恢复图集 + image_file 明细 + 标签关联。"""
    from components import backup
    from components.database.image import (
        add_images_batch,
        add_one,
        delete_one,
        get_album,
        get_album_images,
        set_tags,
    )
    from components.hashing import album_fingerprint, file_hash
    from components.tagger import tag_delete, tag_get

    lid = setup_library["id"]
    d = os.path.join(media_dir, "image", "a", "__bk_album__")
    make_test_file(d, "01.jpg", size_kb=5)
    make_test_file(d, "02.jpg", size_kb=8)
    fp = album_fingerprint(d)
    aid = add_one(d, "__bk_album__", fp, image_count=2, file_size=13312)
    set_tags(fp, ["__bk_itag__"])
    img_hashes = [file_hash(os.path.join(d, f"{i:02d}.jpg")) for i in range(2)]
    add_images_batch(aid, [
        {"filename": "01.jpg", "file_hash": img_hashes[0],
         "file_size": 5120, "width": 100, "height": 200, "format": "jpg",
         "sort_order": 1},
        {"filename": "02.jpg", "file_hash": img_hashes[1],
         "file_size": 8192, "width": 200, "height": 100, "format": "jpg",
         "sort_order": 2},
    ])
    backup.dump_image(lid)
    with open(os.path.join(data_dir, lid, "image.json"), encoding="utf-8") as f:
        album_count = len(json.load(f)["albums"])
    assert album_count >= 1
    delete_one(aid)

    n = backup.restore_image(lid)
    assert n == album_count

    a = get_album(aid)
    assert a is not None
    assert a["fingerprint"] == fp
    assert a["image_count"] == 2
    assert a["file_size"] == 13312

    images = get_album_images(aid)
    assert [img["filename"] for img in images] == ["01.jpg", "02.jpg"]
    assert [img["file_hash"] for img in images] == img_hashes
    assert [img["sort_order"] for img in images] == [1, 2]

    from components.database.image import get_tags

    assert {t["name"] for t in get_tags(fp)} == {"__bk_itag__"}

    delete_one(aid)
    info = tag_get("__bk_itag__")
    if info:
        tag_delete(info["id"])


def test_restore_video_missing_json(setup_library, data_dir):
    """video.json 不存在时 restore_video 返回 0。"""
    from components import backup

    ghost = "db_ghost_backup"
    assert not os.path.exists(os.path.join(data_dir, ghost, "video.json"))
    assert backup.restore_video(ghost) == 0


def test_restore_image_missing_json(setup_library, data_dir):
    """image.json 不存在时 restore_image 返回 0。"""
    from components import backup

    ghost = "db_ghost_backup"
    assert not os.path.exists(os.path.join(data_dir, ghost, "image.json"))
    assert backup.restore_image(ghost) == 0


# ═══════════════════════════════════════════════════════════════
# dump_all / restore_all
# ═══════════════════════════════════════════════════════════════

def test_dump_all_writes_three_files(setup_library, media_dir, data_dir):
    """dump_all 写出 tag.json + video.json + image.json。"""
    from components import backup

    lid = setup_library["id"]
    backup.dump_all(lid)
    for fn in ("tag.json", "video.json", "image.json"):
        assert os.path.exists(os.path.join(data_dir, lid, fn))


def test_restore_all_roundtrip(setup_library, media_dir, data_dir):
    """restore_all 同时恢复视频库与图集库。"""
    from components import backup
    from components.database.image import (
        add_images_batch,
        add_one,
        get_album,
        get_album_images,
    )
    from components.database.image import (
        delete_one as album_del,
    )
    from components.database.video import (
        add_one as video_add,
    )
    from components.database.video import (
        delete_one as video_del,
    )
    from components.database.video import (
        get_one,
    )
    from components.database.video import (
        set_tags as video_set_tags,
    )
    from components.hashing import album_fingerprint, file_hash
    from components.tagger import tag_delete, tag_get

    lid = setup_library["id"]

    # 视频
    vfp = make_test_video(os.path.join(media_dir, "video", "a"), "bk_all_v.mp4")
    h = file_hash(vfp)
    vid = video_add(vfp, h, id="v_bk_all_01")
    video_set_tags(h, ["__bk_alltag__"])

    # 图集
    d = os.path.join(media_dir, "image", "a", "__bk_all_album__")
    make_test_file(d, "01.jpg", size_kb=5)
    fp = album_fingerprint(d)
    aid = add_one(d, "__bk_all_album__", fp, image_count=1)
    add_images_batch(aid, [{
        "filename": "01.jpg", "file_hash": file_hash(os.path.join(d, "01.jpg")),
        "file_size": 5120, "width": 100, "height": 100, "format": "jpg",
        "sort_order": 1,
    }])

    backup.dump_all(lid)
    with open(os.path.join(data_dir, lid, "video.json"), encoding="utf-8") as f:
        vc = len(json.load(f)["videos"])
    with open(os.path.join(data_dir, lid, "image.json"), encoding="utf-8") as f:
        ic = len(json.load(f)["albums"])
    assert vc >= 1
    assert ic >= 1
    video_del(vid)
    album_del(aid)

    r = backup.restore_all(lid)
    assert r == {"video": vc, "image": ic}

    v = get_one(vid)
    assert v is not None
    assert v["md5"] == h
    assert set(v["tags"]) == {"__bk_alltag__"}

    a = get_album(aid)
    assert a is not None
    assert a["fingerprint"] == fp
    assert len(get_album_images(aid)) == 1

    video_del(vid)
    album_del(aid)
    info = tag_get("__bk_alltag__")
    if info:
        tag_delete(info["id"])
