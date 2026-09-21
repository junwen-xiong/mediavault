"""components/utils.py — 纯逻辑工具函数测试。

运行方式: pytest tests/test_utils.py -v
"""

import os

from components.utils import extract_episode, hex_to_rgba, paginate, safe_startfile

# ═══════════════════════════════════════════════════════════════
# extract_episode — 集数抽取
# ═══════════════════════════════════════════════════════════════


def test_extract_episode_arabic():
    """阿拉伯数字集数：'第01集-开场.mp4' → (1, 标题)。分隔符 '-' 被 strip 掉。"""
    num, title = extract_episode("第01集-开场.mp4")
    assert num == 1
    assert title == "开场.mp4"


def test_extract_episode_chinese_numeral():
    """中文数字集数：'第三集.mp4' → (3, '.mp4')。"""
    assert extract_episode("第三集.mp4") == (3, ".mp4")


def test_extract_episode_no_match():
    """无集数标识：返回 (0, 原文件名)（实现约定未匹配为 0）。"""
    assert extract_episode("notitle.mp4") == (0, "notitle.mp4")


def test_extract_episode_ep_prefix():
    """EP 前缀：'EP05-xxx.mp4' → (5, 'xxx.mp4')。"""
    assert extract_episode("EP05-xxx.mp4") == (5, "xxx.mp4")


def test_extract_episode_parenthesized():
    """括号数字：'(12)file.mp4' → (12, 'file.mp4')。"""
    assert extract_episode("(12)file.mp4") == (12, "file.mp4")


# ═══════════════════════════════════════════════════════════════
# hex_to_rgba — 颜色转换
# ═══════════════════════════════════════════════════════════════


def test_hex_to_rgba_default_alpha():
    """默认透明度 1.0。"""
    assert hex_to_rgba("#60a5fa") == "rgba(96, 165, 250, 1.0)"


def test_hex_to_rgba_custom_alpha():
    """指定透明度。"""
    assert hex_to_rgba("#60a5fa", 0.5) == "rgba(96, 165, 250, 0.5)"


def test_hex_to_rgba_handles_hsl():
    """hsl() 字符串（历史库 tag.color 存量数据）→ rgba。"""
    assert hex_to_rgba("hsl(120, 60%, 55%)") == "rgba(71, 209, 71, 1.0)"


def test_hex_to_rgba_handles_hsla():
    """hsla() 字符串 → rgba（透明度取参数，忽略字符串内 alpha）。"""
    assert hex_to_rgba("hsla(240, 100%, 50%, 0.5)", 0.5) == "rgba(0, 0, 255, 0.5)"


# ═══════════════════════════════════════════════════════════════
# paginate — 分页切片（page 为 0 基索引）
# ═══════════════════════════════════════════════════════════════


def test_paginate_first_page():
    """第 1 页（page=0）取前 2 项。"""
    assert paginate([1, 2, 3, 4, 5], 0, 2) == ([1, 2], 3)


def test_paginate_second_page():
    """第 2 页（page=1）取中间 2 项。"""
    assert paginate([1, 2, 3, 4, 5], 1, 2) == ([3, 4], 3)


def test_paginate_last_page():
    """最后一页只剩 1 项。"""
    assert paginate([1, 2, 3, 4, 5], 3, 2) == ([5], 3)


def test_paginate_empty():
    """空列表：切片为空，总页数至少为 1。"""
    assert paginate([], 0, 10) == ([], 1)


def test_paginate_page_out_of_range_clamped():
    """页码越界被钳制到最后一页。"""
    assert paginate([1, 2, 3], 99, 2) == ([3], 2)


# ═══════════════════════════════════════════════════════════════
# safe_startfile — 安全打开文件（mock os.startfile）
# ═══════════════════════════════════════════════════════════════


def test_safe_startfile_calls_os(monkeypatch):
    """正常路径：透传路径给 os.startfile。"""
    called = []
    monkeypatch.setattr(os, "startfile", lambda p: called.append(p))
    safe_startfile(r"D:\media\video.mp4")
    assert called == [r"D:\media\video.mp4"]


def test_safe_startfile_silent_on_oserror(monkeypatch):
    """OSError（文件已不存在）：静默忽略，不抛异常。"""

    def _boom(path):
        raise OSError("cannot open")

    monkeypatch.setattr(os, "startfile", _boom)
    # 不应抛出任何异常
    safe_startfile(r"D:\media\gone.mp4")
