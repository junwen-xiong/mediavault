"""媒体管理页面测试 — ui/media_page.py

覆盖:
  - 类型切换（视频/图集）/ 搜索模式切换 / 清除筛选
  - 分页查询 _do_query / 勾选项回查 _checked_entries
  - 标签批量应用 / 标签合并（monkeypatch merge_tags）
  - 行渲染 _create_row / _create_image_row
  UI 层测试带 QApplication 守卫（qapp fixture 为 None 时跳过）。
"""

import os

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from conftest import make_test_video, wait_page_loader
from ui.media_page import MediaPage, PAGE_SIZE
from ui.widgets.tag_picker import TagPicker


def _new_page(qapp, setup_library) -> MediaPage:
    page = MediaPage()
    wait_page_loader(page, qapp)
    return page


def _combo_items(combo) -> list:
    return [combo.itemText(i) for i in range(combo.count())]


class _DlgStub:
    """模拟对话框：记录 accept() 是否被调用。"""

    def __init__(self):
        self.accepted = False

    def accept(self):
        self.accepted = True


# ═══════════════════════════════════════════════════════════════
# 基础 / 切换
# ═══════════════════════════════════════════════════════════════

def test_page_size_constant():
    assert PAGE_SIZE == 100


def test_init_media_type_video(qapp, setup_library):
    """默认视频模式，搜索模式为 文件名/标签。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    assert page._media_type == "video"
    assert _combo_items(page.search_mode) == ["文件名", "标签"]


def test_type_switch_to_image(qapp, setup_library):
    """切到图集: 模式名/占位符更新，数据清空。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._on_type_switch(1)
    assert page._media_type == "image"
    assert _combo_items(page.search_mode) == ["名称", "标签"]
    assert page.search_field.placeholderText() == "搜索图集名称..."
    assert page._entries == []
    assert page._page == 0
    wait_page_loader(page, qapp)


def test_type_switch_back_to_video(qapp, setup_library):
    """切回视频: 模式名恢复。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._on_type_switch(1)
    page._on_type_switch(0)
    assert page._media_type == "video"
    assert _combo_items(page.search_mode) == ["文件名", "标签"]
    assert page.search_field.placeholderText() == "搜索文件名..."
    wait_page_loader(page, qapp)


def test_mode_change_tag(qapp, setup_library):
    """标签模式: 隐藏搜索框、显示三级筛选；文件名模式恢复。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._on_mode_change("标签")
    assert page.search_field.isHidden()
    assert not page.ft_lv1.isHidden()
    assert not page.ft_lv2.isHidden()
    assert not page.ft_lv3.isHidden()
    page._on_mode_change("文件名")
    assert not page.search_field.isHidden()
    assert page.ft_lv1.isHidden()


def test_clear_filter(qapp, setup_library):
    """清除筛选: 搜索框/级联/系列全部复位，回到第 0 页。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page.search_field.setText("任意关键词")
    page.ft_lv1.setCurrentText("全部")
    page._page = 5
    page._clear_filter()
    assert page.search_field.text() == ""
    assert page.ft_lv1.currentText() == "全部"
    assert page.ft_lv2.currentText() == "全部"
    assert page.ft_lv3.currentText() == "全部"
    assert page._series_filter.currentText() == "全部系列"
    assert page._page == 0


def test_go_empty_db_resets_page(qapp, setup_library):
    """空库翻页: 结果为空时 _page 自动回 0。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._go(2)
    assert page._page == 0  # 无数据 → 渲染时回退到第 0 页


# ═══════════════════════════════════════════════════════════════
# 查询 / 勾选
# ═══════════════════════════════════════════════════════════════

def test_do_query_empty_db(qapp, setup_library):
    """_do_query 返回 (list, int) 结构。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    entries, total = page._do_query()
    assert isinstance(entries, list)
    assert isinstance(total, int)


def test_do_query_finds_video(qapp, setup_library, media_dir):
    """视频入库后 _do_query 能查到该记录。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.video import add_one
    from components.hashing import file_hash
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "mv_query_xyz.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h, file_size=10240, duration_min=3.5)
    page = _new_page(qapp, setup_library)
    entries, total = page._do_query()
    assert any(e["id"] == vid for e in entries)
    assert total >= 1


def test_do_query_finds_album(qapp, setup_library, media_dir):
    """图集入库后 _do_query 能查到该记录。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.image import add_one
    from components.hashing import album_fingerprint
    d = os.path.join(media_dir, "image", "a", "mv_album_xyz")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "01.jpg"), "wb") as f:
        f.write(b"album_xyz_unique")
    aid = add_one(d, "mv_album_xyz", album_fingerprint(d), image_count=1)
    page = _new_page(qapp, setup_library)
    page._on_type_switch(1)
    entries, total = page._do_query()
    assert any(e["id"] == aid for e in entries)
    assert total >= 1
    wait_page_loader(page, qapp)


def test_checked_entries_unknown_id(qapp, setup_library):
    """勾选不存在的 ID: _checked_entries 返回空列表。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._check_mgr.toggle("v_nonexistent_999", True)
    assert page._checked_entries() == []


def test_checked_entries_real_record(qapp, setup_library, media_dir):
    """勾选已入库视频: _checked_entries 返回 DB 记录。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.video import add_one
    from components.hashing import file_hash
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "mv_checked_xyz.mp4")
    vid = add_one(fp, file_hash(fp), file_size=10240)
    page = _new_page(qapp, setup_library)
    page._check_mgr.toggle(vid, True)
    entries = page._checked_entries()
    assert len(entries) == 1
    assert entries[0]["id"] == vid


# ═══════════════════════════════════════════════════════════════
# 标签操作
# ═══════════════════════════════════════════════════════════════

def test_apply_batch_video_tags(qapp, setup_library, media_dir):
    """视频批量改标签: 写入 DB 并提示更新数量。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.video import add_one
    from components.hashing import file_hash
    from components.tagger import get_tags_for_video
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "mv_batch_xyz.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h, file_size=10240)
    page = _new_page(qapp, setup_library)
    page._batch_picker = TagPicker([])
    page._batch_picker.set_values(["喜欢", "3D"])
    checked = [{"id": vid, "md5": h}]
    dlg = _DlgStub()
    page._apply_batch(checked, dlg)
    names = {t["name"] for t in get_tags_for_video(h)}
    assert {"喜欢", "3D"} <= names
    assert dlg.accepted is True
    assert page.st.text().startswith("共 ")  # _reload 渲染后覆盖提示文案


def test_apply_batch_empty_tags_skips(qapp, setup_library, media_dir):
    """批量改标签空选择: 不写 DB，提示 0 项。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.video import add_one
    from components.hashing import file_hash
    from components.tagger import get_tags_for_video
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "mv_batch_empty.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h, file_size=10240)
    page = _new_page(qapp, setup_library)
    page._batch_picker = TagPicker([])
    checked = [{"id": vid, "md5": h}]
    dlg = _DlgStub()
    page._apply_batch(checked, dlg)
    assert get_tags_for_video(h) == []
    assert page.st.text().startswith("共 ")  # 空选择未写标签，仅重渲染


def test_apply_tag_video(qapp, setup_library, media_dir):
    """单条改标签（视频）: 写入 DB 并提示。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.video import add_one, get_one
    from components.hashing import file_hash
    from components.tagger import get_tags_for_video
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "mv_tag_one.mp4")
    h = file_hash(fp)
    vid = add_one(fp, h, file_size=10240)
    entry = get_one(vid)
    page = _new_page(qapp, setup_library)
    picker = TagPicker([])
    picker.set_values(["真人"])
    dlg = _DlgStub()
    page._apply_tag(entry, picker, dlg)
    names = {t["name"] for t in get_tags_for_video(h)}
    assert "真人" in names
    assert dlg.accepted is True
    assert page.st.text() == "标签已更新"


def test_apply_tag_image(qapp, setup_library, media_dir):
    """单条改标签（图集）: 写入 DB 并提示。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.image import add_one, get_album
    from components.hashing import album_fingerprint
    from components.tagger import get_tags_for_album
    d = os.path.join(media_dir, "image", "a", "mv_tag_album")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "01.jpg"), "wb") as f:
        f.write(b"tag_album_unique_xyz")
    fp = album_fingerprint(d)
    aid = add_one(d, "mv_tag_album", fp, image_count=1)
    assert aid is not None  # 指纹冲突时 add_one 返回 None，测试前提不成立
    page = _new_page(qapp, setup_library)
    page._on_type_switch(1)
    entry = get_album(aid)
    picker = TagPicker([])
    picker.set_values(["写真"])
    dlg = _DlgStub()
    page._apply_tag(entry, picker, dlg)
    names = {t["name"] for t in get_tags_for_album(fp)}
    assert "写真" in names
    assert dlg.accepted is True
    wait_page_loader(page, qapp)


# ═══════════════════════════════════════════════════════════════
# 标签合并
# ═══════════════════════════════════════════════════════════════

def test_do_merge_same_tags(monkeypatch, qapp, setup_library):
    """合并同名标签: 直接返回，不调用 merge_tags。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui import media_page as mp
    page = _new_page(qapp, setup_library)
    calls = []
    monkeypatch.setattr(mp, "merge_tags", lambda *a: calls.append(a))
    dlg = _DlgStub()
    page._do_merge("相同标签", "相同标签", dlg)
    assert calls == []
    assert dlg.accepted is False


def test_do_merge_empty_names(monkeypatch, qapp, setup_library):
    """合并空名称: 直接返回。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui import media_page as mp
    page = _new_page(qapp, setup_library)
    calls = []
    monkeypatch.setattr(mp, "merge_tags", lambda *a: calls.append(a))
    dlg = _DlgStub()
    page._do_merge("", "新标签", dlg)
    page._do_merge("旧标签", "", dlg)
    assert calls == []
    assert dlg.accepted is False


def test_do_merge_valid(monkeypatch, qapp, setup_library):
    """合法合并: 调用 merge_tags(tree, old, new) + 关闭弹窗 + 提示。

    注: _do_merge 实际传 3 个参数（tag_tree + old + new），而
    components.tagger.merge_tags 签名只有 (old_name, new_name)——
    页面层调用与数据层签名不一致，属既有缺陷，此处只验证页面流程。
    """
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui import media_page as mp
    page = _new_page(qapp, setup_library)
    calls = []
    monkeypatch.setattr(mp, "merge_tags", lambda *args: calls.append(args))
    dlg = _DlgStub()
    page._do_merge("旧标签", "新标签", dlg)
    assert len(calls) == 1
    assert calls[0][1:] == ("旧标签", "新标签")  # 第 1 个参数是 tag_tree
    assert dlg.accepted is True
    assert page.st.text().startswith("共 ")  # _reload 渲染后覆盖提示文案


# ═══════════════════════════════════════════════════════════════
# 行渲染
# ═══════════════════════════════════════════════════════════════

def test_create_row_video(qapp, setup_library):
    """视频行渲染: 含文件名/时长/大小/未分类。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    row = page._create_row({
        "id": "v1",
        "path": r"D:\Media\示例视频.mp4",
        "tags": [],
        "duration_min": 3.5,
        "file_size": 1048576,
    })
    texts = [lbl.text() for lbl in row.findChildren(QLabel)]
    assert "示例视频.mp4" in texts
    assert any("3.5min" in t for t in texts)
    assert "未分类" in texts


def test_create_row_video_missing(qapp, setup_library):
    """视频行缺失文件: 文件名仍渲染（红色由样式控制）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    row = page._create_row({
        "id": "v1",
        "path": r"D:\Media\丢失视频.mp4",
        "tags": ["喜欢"],
        "duration_min": 0,
        "file_size": 0,
    }, missing=True)
    texts = [lbl.text() for lbl in row.findChildren(QLabel)]
    assert "丢失视频.mp4" in texts
    assert "喜欢" in texts


def test_create_image_row(qapp, setup_library):
    """图集行渲染: 名称/张数/大小。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    row = page._create_image_row({
        "id": "a1",
        "path": r"D:\Albums\写真集",
        "name": "写真集",
        "tags": ["写真"],
        "image_count": 20,
        "file_size": 2097152,
    })
    texts = [lbl.text() for lbl in row.findChildren(QLabel)]
    assert "写真集" in texts
    assert any("20张" in t for t in texts)
    assert any("2.0MB" in t for t in texts)


# ═══════════════════════════════════════════════════════════════
# 系列下拉
# ═══════════════════════════════════════════════════════════════

def test_refresh_series_filter_ui(qapp, setup_library):
    """系列下拉刷新: 全部系列 + 系列名列表。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._series_list = [{"id": "s1", "name": "系列A"}, {"id": "s2", "name": "系列B"}]
    page._refresh_series_filter_ui()
    assert _combo_items(page._series_filter) == ["全部系列", "系列A", "系列B"]
