"""入库页面测试 — ui/import_page.py

覆盖:
  - 分组分页纯函数 _paginate_groups / _norm / _safe_size
  - ImportPage 状态逻辑（来源切换/分组/展开/标签批量应用/删除守卫）
  UI 层测试带 QApplication 守卫（qapp fixture 为 None 时跳过）。
"""

import os

from conftest import make_test_file

from ui.import_page import ImportPage, _norm, _paginate_groups, _safe_size

# ═══════════════════════════════════════════════════════════════
# 纯函数 — 无需 Qt
# ═══════════════════════════════════════════════════════════════


def test_paginate_groups_empty():
    """空列表: 返回空页 + total_pages=1。"""
    items, total = _paginate_groups([], 0)
    assert items == []
    assert total == 1


def test_paginate_groups_first_page():
    """第一页取前 GROUP_PAGE_SIZE 个。"""
    items = list(range(25))
    page, total = _paginate_groups(items, 0)
    assert page == list(range(10))
    assert total == 3


def test_paginate_groups_last_page():
    """最后一页取剩余项。"""
    items = list(range(25))
    page, total = _paginate_groups(items, 2)
    assert page == list(range(20, 25))
    assert total == 3


def test_paginate_groups_clamps_negative():
    """page < 0 收敛到第一页（0 基索引）。"""
    items = list(range(15))
    page, total = _paginate_groups(items, -3)
    assert page == list(range(10))
    assert total == 2


def test_paginate_groups_clamps_overflow():
    """page 越界收敛到最后一页。"""
    items = list(range(15))
    page, total = _paginate_groups(items, 99)
    assert page == list(range(10, 15))
    assert total == 2


def test_norm_path_separators():
    """_norm 统一路径分隔符。"""
    assert _norm("C:/Media/Videos/a.mp4") == os.path.normpath("C:/Media/Videos/a.mp4")
    assert _norm(r"C:\Media\Videos\a.mp4") == os.path.normpath(r"C:\Media\Videos\a.mp4")


def test_safe_size_existing(media_dir):
    """存在的文件返回真实字节数。"""
    fp = make_test_file(media_dir, "size_check.bin", size_kb=3)
    assert _safe_size(fp) == 3 * 1024


def test_safe_size_missing():
    """不存在的文件返回 0。"""
    fp = os.path.join(os.sep, "nonexistent_dir_xyz", "file_xyz.bin")
    assert _safe_size(fp) == 0


# ═══════════════════════════════════════════════════════════════
# ImportPage 状态逻辑 — 需 QApplication
# ═══════════════════════════════════════════════════════════════


def test_import_page_init(qapp, setup_library):
    """初始化: 库已加载，扫描结果为空。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    assert page._db_ready is True
    assert page._files == []
    assert page._groups == {}
    assert page._expanded == set()
    assert page._page == 0


def test_on_video_src_changed(qapp, setup_library):
    """视频来源变更: 更新 _src 并允许重新扫描。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._scan_busy = True
    page._on_video_src_changed("D:/Media/源目录")
    assert page._src == "D:/Media/源目录"  # 原样存储，不规范化
    assert page._scan_busy is False


def test_on_image_src_changed(qapp, setup_library):
    """图集来源变更: 更新 _img_src。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._on_image_src_changed("D:/Media/图集源")
    assert page._img_src == "D:/Media/图集源"  # 原样存储，不规范化


def test_scan_albums_no_src(qapp, setup_library):
    """未选图集来源时扫描: 提示且不启动线程。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._img_src = ""
    page._scan_albums()
    assert page._img_st.text() == "请先选择图集来源目录!"
    assert page._img_scan_busy is False


def test_build_groups(qapp, setup_library):
    """按文件所在目录分组。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._files = [
        {"path": r"D:\Media\src1\a.mp4"},
        {"path": r"D:\Media\src1\b.mp4"},
        {"path": r"D:\Media\src2\c.mp4"},
    ]
    page._build_groups()
    assert set(page._groups.keys()) == {r"D:\Media\src1", r"D:\Media\src2"}
    assert page._groups[r"D:\Media\src1"] == [0, 1]
    assert page._groups[r"D:\Media\src2"] == [2]


def test_toggle_expand(qapp, setup_library):
    """展开/折叠切换。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._toggle_expand("D:/Media/src1")
    assert "D:/Media/src1" in page._expanded
    page._toggle_expand("D:/Media/src1")
    assert "D:/Media/src1" not in page._expanded


def test_go(qapp, setup_library):
    """翻页: 更新 _page 并触发延迟渲染。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._go(3)
    assert page._page == 3
    assert page._show_pending is True


def test_copy_path(qapp, setup_library):
    """复制路径到剪贴板。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._copy_path("D:/Media/copy_test.mp4")
    assert qapp.clipboard().text() == "D:/Media/copy_test.mp4"


def test_run_no_files(qapp, setup_library):
    """无新文件时入库: 提示且不弹确认窗。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._files = []
    page._run()
    assert page._st.text() == "没有可入库的新文件!"


def test_delete_missing_file(qapp, setup_library):
    """删除不存在的文件: 提示且不弹确认窗。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._files = [{"path": "D:/nonexistent_dir_xyz/missing.mp4"}]
    page._delete_file(0)
    assert page._st.text() == "文件不存在"


def test_apply_batch_tags_only_checked(qapp, setup_library):
    """批量打标签只应用到勾选文件。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    f1 = {"path": "D:/Media/1.mp4", "exists": False, "tags": []}
    f2 = {"path": "D:/Media/2.mp4", "exists": False, "tags": []}
    page._files = [f1, f2]
    page._video_mgr.toggle(f1["path"], True)
    page._batch_picker.set_values(["喜欢", "3D", "AI制作"])
    page._apply_batch_tags()
    assert f1["tags"] == ["喜欢", "3D", "AI制作"]
    assert f2["tags"] == []


def test_apply_batch_album_tags(qapp, setup_library):
    """图集批量打标签只应用到勾选图集。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    a1 = {"path": "D:/Albums/A", "name": "A"}
    a2 = {"path": "D:/Albums/B", "name": "B"}
    page._albums = [a1, a2]
    page._album_tags = {a1["path"]: [], a2["path"]: []}
    page._album_mgr.toggle(a1["path"], True)
    page._img_batch_picker.set_values(["写真", "cosplay"])
    page._apply_batch_album_tags()
    assert page._album_tags[a1["path"]] == ["写真", "cosplay"]
    assert page._album_tags[a2["path"]] == []


def test_do_show_renders_groups(qapp, setup_library):
    """_do_show 渲染分组列表（新文件+已入库文件混排不崩溃）。"""
    if qapp is None:
        import pytest
        pytest.skip("No QApplication instance")
    page = ImportPage()
    page._files = [
        {"path": "D:/Media/src1/a.mp4", "exists": False, "size": 102400, "tags": []},
        {"path": "D:/Media/src1/b.mp4", "exists": True, "size": 204800},
    ]
    page._src = "D:/Media"
    page._build_groups()
    page._page = 0
    page._do_show()
    assert page._file_list_layout.count() > 0
