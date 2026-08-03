"""数据库管理页面测试 — ui/db_page.py

覆盖:
  - 修复确认文案 _repair_confirm_msg（视频/图集/空选项）
  - 类型切换 / 列表渲染（视频行/图集行）
  - 删除勾选守卫 / 批量删除 _do_del
  - 修复入口守卫（目录缺失）、检查结果回填、录入完成回调
  UI 层测试带 QApplication 守卫（qapp fixture 为 None 时跳过）。
"""

import os
import re

import pytest
from PySide6.QtWidgets import QLabel

from conftest import make_test_file, make_test_video, wait_page_loader
from ui.db_page import DbPage, PAGE_SIZE


def _new_page(qapp, setup_library) -> DbPage:
    page = DbPage()
    wait_page_loader(page, qapp)
    return page


class _PdStub:
    """模拟进度弹窗：记录 finish() 消息。"""

    def __init__(self):
        self.msg = None

    def finish(self, msg):
        self.msg = msg


# ═══════════════════════════════════════════════════════════════
# 纯逻辑 — 修复确认文案
# ═══════════════════════════════════════════════════════════════

def test_repair_confirm_msg_video_full(qapp, setup_library):
    """视频修复选项全开: 文案包含各项目，不含 HLS。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    msg = page._repair_confirm_msg(
        {"path": True, "hash": True, "codec": True, "tags": True,
         "thumb": True, "hls": False})
    for item in ("同步文件路径", "补MD5/大小/时长", "补编码信息",
                 "补技术标签", "补截图封面"):
        assert item in msg
    assert "HLS切片" not in msg


def test_repair_confirm_msg_video_hls(qapp, setup_library):
    """勾选 HLS 时文案包含 HLS 切片+GPU转码。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    msg = page._repair_confirm_msg({"hls": True})
    assert "HLS切片+GPU转码" in msg


def test_repair_confirm_msg_image(qapp, setup_library):
    """图集修复选项: 文案包含四个项目。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._media_type = "image"
    msg = page._repair_confirm_msg(
        {"album_info": True, "image_sync": True, "cover": True, "thumb": True})
    for item in ("图集名称/张数/大小", "图片明细同步", "封面图", "缩略图(WebP)"):
        assert item in msg


def test_repair_confirm_msg_none(qapp, setup_library):
    """无选中项: 文案提示（无选中项）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    msg = page._repair_confirm_msg({})
    assert "（无选中项）" in msg


def test_page_size_constant():
    assert PAGE_SIZE == 100


# ═══════════════════════════════════════════════════════════════
# 类型切换
# ═══════════════════════════════════════════════════════════════

def test_type_switch_image(qapp, setup_library):
    """切到图集数据库: 类型与搜索占位符更新。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._on_type_switch(1)
    assert page._media_type == "image"
    assert page._search.placeholderText() == "搜索图集名..."
    wait_page_loader(page, qapp)


def test_type_switch_back_video(qapp, setup_library):
    """切回视频数据库: 占位符恢复。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._on_type_switch(1)
    page._on_type_switch(0)
    assert page._media_type == "video"
    assert page._search.placeholderText() == "搜索文件名..."
    wait_page_loader(page, qapp)


# ═══════════════════════════════════════════════════════════════
# 渲染
# ═══════════════════════════════════════════════════════════════

def test_show_header_format(qapp, setup_library):
    """列表头部显示 共 N 条 | 第x/y页。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._show()
    header = page._list_layout.itemAt(0).widget()
    assert isinstance(header, QLabel)
    assert re.match(r"共 \d+ 条 \| 第\d+/\d+页", header.text())


def test_show_check_filter_empty(qapp, setup_library):
    """检查筛选无问题记录: 显示"未发现问题记录"。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._check_filter_ids = set()
    page._show()
    header = page._list_layout.itemAt(0).widget()
    assert header.text() == "未发现问题记录"


def test_show_with_video_entry(qapp, setup_library, media_dir):
    """库中有视频时 _show 渲染出记录行。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.video import add_one
    from components.hashing import file_hash
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "dbp_row_xyz.mp4")
    add_one(fp, file_hash(fp), file_size=10240)
    page = _new_page(qapp, setup_library)
    page._show()
    assert page._list_layout.count() >= 3  # header + 行 + stretch


def test_build_video_row(qapp, setup_library):
    """视频行: 截断 hash / 时长 / 大小 / 状态图标。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    row = page._build_video_row({
        "id": "v1",
        "path": r"D:\Media\db_video.mp4",
        "md5": "abcd1234efgh5678ijkl9012mnop3456",
        "duration_min": 2.5,
        "file_size": 5242880,
    }, missing=False)
    texts = [lbl.text() for lbl in row.findChildren(QLabel)]
    assert any("abcd1234..." in t for t in texts)
    assert any("2.5min" in t for t in texts)
    assert "✅" in texts


def test_build_video_row_missing(qapp, setup_library):
    """视频行缺失文件: 状态图标为 ❌。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    row = page._build_video_row({
        "id": "v1",
        "path": r"D:\Media\db_missing.mp4",
        "md5": "",
        "duration_min": 0,
        "file_size": 0,
    }, missing=True)
    texts = [lbl.text() for lbl in row.findChildren(QLabel)]
    assert any("无hash" in t for t in texts)
    assert "❌" in texts


def test_build_image_row(qapp, setup_library):
    """图集行: 名称/张数/指纹缺失标记。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    row = page._build_image_row({
        "id": "a1",
        "path": r"D:\Albums\db_album",
        "name": "db_album",
        "fingerprint": "",
        "image_count": 20,
        "file_size": 1048576,
    }, missing=False)
    texts = [lbl.text() for lbl in row.findChildren(QLabel)]
    assert "db_album" in texts
    assert any("无指纹" in t for t in texts)
    assert any("20张" in t for t in texts)
    assert "✅" in texts


def test_build_image_row_missing(qapp, setup_library):
    """图集行缺失文件夹: 状态图标为 ❌。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    row = page._build_image_row({
        "id": "a1",
        "path": r"D:\Albums\db_missing_album",
        "name": "db_missing_album",
        "image_count": 0,
    }, missing=True)
    texts = [lbl.text() for lbl in row.findChildren(QLabel)]
    assert "❌" in texts


# ═══════════════════════════════════════════════════════════════
# 删除
# ═══════════════════════════════════════════════════════════════

def test_del_checked_none(qapp, setup_library):
    """未勾选时删除: 提示，不弹确认窗。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._del_checked()
    assert page._st.text() == "请勾选要删除的记录!"


def test_del_checked_unknown_id(qapp, setup_library):
    """勾选不存在记录: 同样提示。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._mgr.toggle("v_nonexistent_999", True)
    page._del_checked()
    assert page._st.text() == "请勾选要删除的记录!"


def test_do_del_video(qapp, setup_library, media_dir):
    """删除视频记录: DB 中消失。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.video import add_one, get_one
    from components.hashing import file_hash
    fp = make_test_video(os.path.join(media_dir, "video", "a"), "dbp_del_xyz.mp4")
    vid = add_one(fp, file_hash(fp), file_size=10240)
    page = _new_page(qapp, setup_library)
    page._do_del([{"id": vid}])
    assert get_one(vid) is None


def test_do_del_image(qapp, setup_library, media_dir):
    """删除图集记录: DB 中消失。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.database.image import add_one, get_album
    from components.hashing import album_fingerprint
    d = os.path.join(media_dir, "image", "a", "dbp_del_album")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "01.jpg"), "wb") as f:
        f.write(b"dbp_del_album_unique")
    aid = add_one(d, "dbp_del_album", album_fingerprint(d), image_count=1)
    assert aid is not None  # 指纹冲突时 add_one 返回 None，测试前提不成立
    page = _new_page(qapp, setup_library)
    page._media_type = "image"
    page._do_del([{"id": aid}])
    assert get_album(aid) is None


# ═══════════════════════════════════════════════════════════════
# 修复入口守卫
# ═══════════════════════════════════════════════════════════════

def test_repair_missing_video_dir(qapp, setup_library, media_dir):
    """视频目录缺失时修复: 提示且不启动线程。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._root = os.path.join(media_dir, "no_such_lib_dir")
    page._repair()
    assert page._st.text() == "视频目录不存在!"


def test_repair_missing_image_dir(qapp, setup_library, media_dir):
    """图集目录缺失时修复: 提示且不启动线程。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    page._root = os.path.join(media_dir, "no_such_lib_dir")
    page._media_type = "image"
    page._repair()
    assert page._st.text() == "图集目录不存在!"


def test_repair_worker_running_guard(qapp, setup_library):
    """修复已在运行时: 提示等待，不重复启动。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    fake = type("Fake", (), {"isRunning": lambda self: True})()
    page._repair_worker = fake
    page._repair()
    assert page._st.text() == "修复已在运行中，请等待完成"


# ═══════════════════════════════════════════════════════════════
# 检查 / 录入回调
# ═══════════════════════════════════════════════════════════════

def _check_result_video() -> dict:
    return {
        "total": 3, "ok": 1,
        "missing_file": [{"id": "v1"}, {"id": "v2"}],
        "try_find": [], "corrupted": [],
        "missing_hash": [], "missing_duration": [], "missing_thumb": [],
        "missing_size": [], "missing_codec": [], "missing_resolution": [],
        "missing_bitrate": [],
    }


def test_on_check_done_video(qapp, setup_library):
    """视频检查完成: 汇总文案 + 问题记录筛选回填。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    pd = _PdStub()
    page._on_check_done_video(pd, _check_result_video())
    assert pd.msg.startswith("总记录: 3")
    assert "文件丢失: 2" in pd.msg
    assert page._check_filter_ids == {"v1", "v2"}
    assert page._st.text() == "已筛选 2 条问题记录"


def test_on_check_done_image(qapp, setup_library):
    """图集检查完成: 汇总文案 + 问题记录筛选回填。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    pd = _PdStub()
    result = {
        "total": 2, "ok": 0,
        "missing_file": [{"id": "a1"}],
        "try_find": [], "corrupted": [],
        "missing_cover": [], "missing_size": [], "missing_count": [],
    }
    page._on_check_done_image(pd, result)
    assert pd.msg.startswith("总记录: 2")
    assert "文件夹丢失: 1" in pd.msg
    assert page._check_filter_ids == {"a1"}
    assert page._st.text() == "已筛选 1 条问题记录"


def test_import_done_ok(qapp, setup_library):
    """录入完成（正常）: 提示成功/重复/失败计数。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    pd = _PdStub()
    page._import_done(pd, {"ok": 1, "dup": 2, "error": 0})
    assert pd.msg == "录入: 1成功 2重复 0失败"
    assert page._st.text() == "录入: 1成功 2重复 0失败"


def test_import_done_error(qapp, setup_library):
    """录入完成（异常）: 提示失败。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    pd = _PdStub()
    page._import_done(pd, "数据库锁定")
    assert pd.msg == "录入失败: 数据库锁定"
    assert page._st.text() == "录入失败: 数据库锁定"


# ═══════════════════════════════════════════════════════════════
# 单条操作守卫
# ═══════════════════════════════════════════════════════════════

def test_rename_file_missing(qapp, setup_library):
    """重命名不存在的记录: 静默返回，状态不变。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    before = page._st.text()  # 统计线程可能已写入 共 N 条
    page._rename_file("v_nonexistent_999")
    assert page._st.text() == before


def test_fix_container_missing(qapp, setup_library):
    """容器修复不存在的记录: 静默返回，状态不变。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library)
    before = page._st.text()
    page._fix_container("v_nonexistent_999")
    assert page._st.text() == before
