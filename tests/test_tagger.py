"""components/tagger.py — 标签 CRUD + 关联 + 统计 + 合并测试。

运行方式: pytest tests/test_tagger.py -v

覆盖：
  _auto_color / _auto_slug 自动生成
  tag_create/tag_get/tag_find_or_create/tag_list/tag_search/tag_update/tag_delete
  set_tags_for_video/get_tags_for_video、set_tags_for_album/get_tags_for_album
  tag_usage_stats / merge_tags
"""

import os

from conftest import make_test_file, make_test_video

# ═══════════════════════════════════════════════════════════════
# 自动颜色 / slug
# ═══════════════════════════════════════════════════════════════


def test_auto_color_builtin():
    """预设标签有固定颜色。"""
    from components.tagger import _auto_color

    assert _auto_color("喜欢") == "#00b894"
    assert _auto_color("横屏") == "#60a5fa"
    assert _auto_color("AI制作") == "#e17055"


def test_auto_color_unknown_is_hex():
    """非预设标签生成 #RRGGBB 十六进制颜色且确定性强。"""
    from components.tagger import _auto_color

    c1 = _auto_color("自定义标签甲")
    c2 = _auto_color("自定义标签甲")
    assert c1 == c2
    assert len(c1) == 7 and c1.startswith("#")
    int(c1[1:], 16)  # 合法 6 位 hex，不会抛 ValueError


def test_auto_slug_builtin():
    """预设标签有固定 slug。"""
    from components.tagger import _auto_slug

    assert _auto_slug("喜欢") == "like"
    assert _auto_slug("AI制作") == "ai"
    assert _auto_slug("3D") == "3d"
    assert _auto_slug("竖屏") == "portrait"


def test_auto_slug_ascii_name():
    """ASCII 名称转小写 + 空格转横杠。"""
    from components.tagger import _auto_slug

    assert _auto_slug("My Tag") == "my-tag"
    assert _auto_slug("HDR") == "hdr"


def test_auto_slug_keep_non_ascii():
    """非 ASCII 名称保留原样。"""
    from components.tagger import _auto_slug

    assert _auto_slug("自定义") == "自定义"


# ═══════════════════════════════════════════════════════════════
# 标签 CRUD
# ═══════════════════════════════════════════════════════════════


def test_tag_create_with_fields(setup_library):
    """tag_create 自定义 slug/color/icon 可读回，双库同步。"""
    from components.tagger import tag_create, tag_delete, tag_get

    t = tag_create("__tcreate__", slug="c-slug", color="#123456", icon="i")
    assert t["slug"] == "c-slug"
    info = tag_get("__tcreate__")
    assert info["slug"] == "c-slug"
    assert info["color"] == "#123456"
    assert info["icon"] == "i"
    assert info["tag_type"] == "user"
    tag_delete(info["id"])


def test_tag_create_auto_fields(setup_library):
    """tag_create 不传 slug/color 时自动生成。"""
    from components.tagger import tag_create, tag_delete, tag_get

    tag_create("AI制作")
    info = tag_get("AI制作")
    assert info["slug"] == "ai"
    assert info["color"] == "#e17055"
    tag_delete(info["id"])


def test_tag_create_duplicate_name_returns_existing(setup_library):
    """同名创建返回已有标签，不重复插入。"""
    from components.tagger import tag_create, tag_delete, tag_get

    tag_create("__tdup__")
    info1 = tag_get("__tdup__")
    tag_create("__tdup__")
    info2 = tag_get("__tdup__")
    assert info1["id"] == info2["id"]
    tag_delete(info1["id"])


def test_tag_create_technical_upgrades_type(setup_library):
    """technical 类型创建可把已有 user 标签升级为 technical。"""
    from components.tagger import tag_create, tag_delete, tag_get

    tag_create("__tupgrade__")
    assert tag_get("__tupgrade__")["tag_type"] == "user"
    tag_create("__tupgrade__", tag_type="technical")
    assert tag_get("__tupgrade__")["tag_type"] == "technical"
    tag_delete(tag_get("__tupgrade__")["id"])


def test_tag_get_missing(setup_library):
    """tag_get 不存在的名称返回 None。"""
    from components.tagger import tag_get

    assert tag_get("__t_missing_name_xyz__") is None


def test_tag_find_or_create(setup_library):
    """tag_find_or_create：已存在返回原标签，不存在自动创建。"""
    from components.tagger import tag_create, tag_delete, tag_find_or_create, tag_get

    tag_create("__tfind__")
    t1 = tag_find_or_create("__tfind__")
    assert t1["id"] == tag_get("__tfind__")["id"]
    t2 = tag_find_or_create("__tfind_new__")
    assert t2["name"] == "__tfind_new__"
    tag_delete(t1["id"])
    tag_delete(t2["id"])


def test_tag_list_excludes_technical_by_default(setup_library):
    """tag_list 默认排除 technical 标签，exclude_technical=False 包含。"""
    from components.tagger import tag_create, tag_delete, tag_list

    tag_create("__tuser__", tag_type="user")
    tag_create("__ttech__", tag_type="technical")

    user_only = {t["name"] for t in tag_list()}
    assert "__tuser__" in user_only
    assert "__ttech__" not in user_only

    all_tags = {t["name"] for t in tag_list(exclude_technical=False)}
    assert "__ttech__" in all_tags

    full_list = tag_list(exclude_technical=False)
    for name in ("__tuser__", "__ttech__"):
        tag_delete(next(t["id"] for t in full_list if t["name"] == name))


def test_tag_list_includes_count(setup_library, media_dir):
    """tag_list 返回使用计数 count。"""
    from components.database.video import add_one, delete_one
    from components.hashing import file_hash
    from components.tagger import tag_create, tag_delete, tag_get, tag_list

    tag_create("__tcount__")
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "tagcount.mp4")
    from components.database.video import set_tags

    h = file_hash(fp)
    vid = add_one(fp, h)
    set_tags(h, ["__tcount__"])

    entry = [t for t in tag_list(exclude_technical=False) if t["name"] == "__tcount__"][0]
    assert entry["count"] == 1
    delete_one(vid)
    tag_delete(tag_get("__tcount__")["id"])


def test_tag_search_by_name_and_slug(setup_library):
    """tag_search 按名称或 slug 模糊搜索。"""
    from components.tagger import tag_create, tag_delete, tag_search

    tag_create("__tsearch__", slug="search-slug-probe")
    hits = tag_search("search-slug")
    assert any(t["name"] == "__tsearch__" for t in hits)
    hits2 = tag_search("__tsearch")
    assert any(t["name"] == "__tsearch__" for t in hits2)
    tid = tag_search("__tsearch")[0]["id"]
    tag_delete(tid)


def test_tag_update(setup_library):
    """tag_update 同步更新两个库的元数据。"""
    from components.tagger import tag_create, tag_delete, tag_get, tag_update

    tag_create("__tupdate__")
    tid = tag_get("__tupdate__")["id"]
    tag_update(tid, color="#abcdef", slug="upd-slug")
    info = tag_get("__tupdate__")
    assert info["color"] == "#abcdef"
    assert info["slug"] == "upd-slug"
    tag_update(tid, bogus_field=1)  # 白名单外字段忽略
    assert tag_get("__tupdate__")["color"] == "#abcdef"
    tag_delete(tid)


def test_tag_delete_clears_links(setup_library, media_dir):
    """tag_delete 先清视频/图集关联再删标签。"""
    from components.database.image import (
        add_one as album_add,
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
        set_tags as video_set_tags,
    )
    from components.hashing import album_fingerprint, file_hash
    from components.tagger import (
        get_tags_for_album,
        get_tags_for_video,
        tag_create,
        tag_delete,
        tag_get,
    )

    tag_create("__tlinkdel__")
    tid = tag_get("__tlinkdel__")["id"]

    fp_v = make_test_video(os.path.join(media_dir, "video", "a"), "linkdel.mp4")
    h = file_hash(fp_v)
    vid = video_add(fp_v, h)
    video_set_tags(h, ["__tlinkdel__"])

    d = os.path.join(media_dir, "image", "a", "__tlinkdel_album__")
    make_test_file(d, "01.jpg", size_kb=5)
    from components.database.image import set_tags as album_set_tags

    aid = album_add(d, "__tlinkdel_album__", album_fingerprint(d))
    album_set_tags(album_fingerprint(d), ["__tlinkdel__"])

    assert len(get_tags_for_video(h)) == 1
    assert len(get_tags_for_album(album_fingerprint(d))) == 1

    tag_delete(tid)
    assert get_tags_for_video(h) == []
    assert get_tags_for_album(album_fingerprint(d)) == []
    assert tag_get("__tlinkdel__") is None

    video_del(vid)
    album_del(aid)


# ═══════════════════════════════════════════════════════════════
# 素材-标签关联
# ═══════════════════════════════════════════════════════════════


def test_set_get_tags_for_video(setup_library, media_dir):
    """set_tags_for_video/get_tags_for_video 往返，替换与清空。"""
    from components.database.video import add_one, delete_one
    from components.hashing import file_hash
    from components.tagger import (
        get_tags_for_video,
        set_tags_for_video,
        tag_delete,
        tag_get,
    )

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "tvideo.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h)

    set_tags_for_video(h, ["喜欢", "2D"])
    assert {t["name"] for t in get_tags_for_video(h)} == {"喜欢", "2D"}

    set_tags_for_video(h, ["实拍"], tag_type="technical")
    assert [t["name"] for t in get_tags_for_video(h)] == ["实拍"]
    assert get_tags_for_video(h)[0]["tag_type"] == "technical"

    set_tags_for_video(h, [])
    assert get_tags_for_video(h) == []

    delete_one(vid)
    tag_delete(tag_get("喜欢")["id"])
    tag_delete(tag_get("2D")["id"])
    tag_delete(tag_get("实拍")["id"])


def test_set_get_tags_for_album(setup_library, media_dir):
    """set_tags_for_album/get_tags_for_album 往返。"""
    from components.database.image import add_one, delete_one
    from components.hashing import album_fingerprint
    from components.tagger import (
        get_tags_for_album,
        set_tags_for_album,
        tag_delete,
        tag_get,
    )

    d = os.path.join(media_dir, "image", "a", "__ttags_album__")
    make_test_file(d, "01.jpg", size_kb=5)
    fp = album_fingerprint(d)
    aid = add_one(d, "__ttags_album__", fp)

    set_tags_for_album(fp, ["漫画"])
    assert [t["name"] for t in get_tags_for_album(fp)] == ["漫画"]
    set_tags_for_album(fp, [])
    assert get_tags_for_album(fp) == []

    delete_one(aid)
    tag_delete(tag_get("漫画")["id"])


# ═══════════════════════════════════════════════════════════════
# 统计与合并
# ═══════════════════════════════════════════════════════════════


def test_tag_usage_stats(setup_library, media_dir):
    """tag_usage_stats 统计标签在视频和图集中的使用次数。"""
    from components.database.image import (
        add_one as album_add,
    )
    from components.database.image import (
        delete_one as album_del,
    )
    from components.database.image import (
        set_tags as album_set_tags,
    )
    from components.database.video import (
        add_one as video_add,
    )
    from components.database.video import (
        delete_one as video_del,
    )
    from components.database.video import (
        set_tags as video_set_tags,
    )
    from components.hashing import album_fingerprint, file_hash
    from components.tagger import tag_create, tag_delete, tag_get, tag_usage_stats

    tag_create("__tustats__")

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "ustats.mp4")
    h = file_hash(fp)
    vid = video_add(fp, h)
    video_set_tags(h, ["__tustats__"])

    d = os.path.join(media_dir, "image", "a", "__tustats_album__")
    make_test_file(d, "01.jpg", size_kb=5)
    a_fp = album_fingerprint(d)
    aid = album_add(d, "__tustats_album__", a_fp)
    album_set_tags(a_fp, ["__tustats__"])

    stats = tag_usage_stats()
    entry = stats["__tustats__"]
    assert entry["videos"] == 1
    assert entry["albums"] == 1
    assert entry["total"] == 2

    video_del(vid)
    album_del(aid)
    tag_delete(tag_get("__tustats__")["id"])


def test_merge_tags_moves_usage(setup_library, media_dir):
    """merge_tags 把旧标签的全部引用迁移到新标签并删除旧标签。"""
    from components.database.video import add_one, delete_one, get_tags
    from components.hashing import file_hash
    from components.tagger import (
        merge_tags,
        tag_create,
        tag_delete,
        tag_get,
        tag_usage_stats,
    )

    tag_create("__tmergeold__")
    tag_create("__tmergenew__")

    fp = make_test_video(os.path.join(media_dir, "video", "a"), "tmerge.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h)
    from components.database.video import set_tags

    # 视频同时打新旧两个标签：合并时应迁移旧引用且不产生重复新引用
    set_tags(h, ["__tmergeold__", "__tmergenew__"])

    merge_tags("__tmergeold__", "__tmergenew__")

    assert tag_get("__tmergeold__") is None
    assert {t["name"] for t in get_tags(h)} == {"__tmergenew__"}
    assert tag_usage_stats()["__tmergenew__"]["videos"] == 1

    delete_one(vid)
    tag_delete(tag_get("__tmergenew__")["id"])


def test_merge_tags_missing_names(setup_library):
    """merge_tags 两个标签都不存在时静默返回。"""
    from components.tagger import merge_tags

    merge_tags("__t_ghost_old__", "__t_ghost_new__")  # 不抛异常


def test_merge_tags_creates_new_if_missing(setup_library):
    """merge_tags 新标签不存在时自动创建。"""
    from components.tagger import merge_tags, tag_create, tag_delete, tag_get

    tag_create("__tmergeauto_old__")
    merge_tags("__tmergeauto_old__", "__tmergeauto_new__")
    assert tag_get("__tmergeauto_old__") is None
    assert tag_get("__tmergeauto_new__") is not None
    tag_delete(tag_get("__tmergeauto_new__")["id"])
