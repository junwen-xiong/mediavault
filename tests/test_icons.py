"""ui/icons.py — SVG 图标渲染与缓存测试。

需要 QApplication 实例（QPixmap 渲染）：声明 conftest 的 qapp fixture，
并用 `qapp is None` 守卫跳过。

运行方式: pytest tests/test_icons.py -v
"""

import pytest


def test_get_icon_known_name_renders(qapp):
    """已知图标名：返回指定尺寸的有效 pixmap。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.icons import get_icon

    pix = get_icon("video", "#60a5fa", 18)
    assert not pix.isNull()
    assert pix.width() == 18
    assert pix.height() == 18


def test_get_icon_unknown_name_returns_blank(qapp):
    """未知图标名：返回指定尺寸的空白 pixmap（不抛异常）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.icons import get_icon

    pix = get_icon("no_such_icon_xyz", "#ffffff", 16)
    assert pix.width() == 16
    assert pix.height() == 16


def test_get_icon_cache_reuses_pixmap(qapp):
    """同 key 重复调用命中缓存：返回同一 pixmap 对象。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.icons import get_icon

    p1 = get_icon("video", "#60a5fa", 18)
    p2 = get_icon("video", "#60a5fa", 18)
    assert p1 is p2


def test_get_icon_cache_keyed_by_color(qapp):
    """不同颜色是不同缓存 key。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.icons import get_icon

    p1 = get_icon("video", "#60a5fa", 18)
    p2 = get_icon("video", "#ff0000", 18)
    assert p1 is not p2


def test_get_all_icon_names_sorted(qapp):
    """图标名列表排序，且含窗口控制图标。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.icons import ICONS, get_all_icon_names

    names = get_all_icon_names()
    assert names == sorted(ICONS.keys())
    assert "close-win" in names
    assert "minimize" in names
    assert "maximize" in names
