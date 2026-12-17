"""ui/styles.py — 设计系统色板 + RGBA 变体 + QSS + 样式工厂函数测试。

纯字符串/颜色逻辑，不需要 QApplication。

运行方式: pytest tests/test_styles.py -v
"""

import re

from ui.styles import QSS, RGBA, C, glass_card_style, glass_input_style, scene_color

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_RGBA = re.compile(r"^rgba\(\d{1,3}, \d{1,3}, \d{1,3}, 0\.\d+\)$")

# ═══════════════════════════════════════════════════════════════
# C 色板
# ═══════════════════════════════════════════════════════════════

def test_palette_values_are_hex():
    """所有 C 色值都是 6 位十六进制颜色。"""
    for key, value in C.items():
        assert _HEX.match(value), f"{key}={value}"


def test_palette_scene_colors():
    """场景色与 Web 端保持一致。"""
    assert C["scene_video"] == "#60a5fa"
    assert C["scene_image"] == "#e9a040"
    assert C["scene_music"] == "#00b894"
    assert C["scene_filter"] == "#ff4088"
    assert C["scene_tag"] == "#a855f7"


def test_palette_semantic_colors():
    """语义色：accent 青绿 / danger 红 / warn 橙。"""
    assert C["accent"] == "#00b894"
    assert C["danger"] == "#e94560"
    assert C["warn"] == "#e0a040"


def test_palette_compat_keys():
    """兼容旧 key：manage=琥珀金（图集色），server=蓝（视频色）。"""
    assert C["manage"] == C["scene_image"]
    assert C["server"] == C["scene_video"]


# ═══════════════════════════════════════════════════════════════
# RGBA 半透明变体
# ═══════════════════════════════════════════════════════════════

def test_rgba_values_format():
    """所有 RGBA 值都是 rgba() 格式（透明度 0.x）。"""
    for key, value in RGBA.items():
        assert _RGBA.match(value), f"{key}={value}"


def test_rgba_known_values():
    """关键毛玻璃色值。"""
    assert RGBA["card_glass"] == "rgba(17, 24, 39, 0.65)"
    assert RGBA["accent_25"] == "rgba(0, 184, 148, 0.25)"
    assert RGBA["video_25"] == "rgba(96, 165, 250, 0.25)"


# ═══════════════════════════════════════════════════════════════
# 全局 QSS
# ═══════════════════════════════════════════════════════════════

def test_qss_interpolates_palette():
    """QSS 通过 f-string 注入色板值。"""
    assert C["bg"] in QSS
    assert C["card"] in QSS
    assert C["accent"] in QSS


def test_qss_interpolates_rgba():
    """QSS 注入 RGBA 半透明值。"""
    assert RGBA["accent_25"] in QSS
    assert RGBA["white_06"] in QSS


def test_qss_contains_global_font():
    """全局字体栈含 Microsoft YaHei。"""
    assert "Microsoft YaHei" in QSS


# ═══════════════════════════════════════════════════════════════
# 样式工厂函数
# ═══════════════════════════════════════════════════════════════

def test_glass_card_style_default():
    """默认毛玻璃卡片：card_glass 背景 + 默认边框色。"""
    qss = glass_card_style()
    assert RGBA["card_glass"] in qss
    assert f"1px solid {C['border']}" in qss


def test_glass_card_style_custom_border():
    """自定义边框色（如视频蓝）。"""
    qss = glass_card_style(border_color="#60a5fa")
    assert "1px solid #60a5fa" in qss


def test_glass_card_style_custom_bg():
    """自定义背景透明度覆盖。"""
    qss = glass_card_style(bg_alpha="rgba(1, 2, 3, 0.1)")
    assert "background-color: rgba(1, 2, 3, 0.1);" in qss


def test_glass_input_style_default():
    """默认输入框：card_light 背景 + accent 聚焦边框。"""
    qss = glass_input_style()
    assert RGBA["card_light"] in qss
    assert "border-color: #00b894;" in qss


def test_glass_input_style_custom_accent():
    """自定义聚焦边框色。"""
    qss = glass_input_style(accent_color="#60a5fa")
    assert "border-color: #60a5fa;" in qss


# ═══════════════════════════════════════════════════════════════
# scene_color
# ═══════════════════════════════════════════════════════════════

def test_scene_color_mapping():
    """video→蓝 / image→琥珀 / music→青绿。"""
    assert scene_color("video") == "#60a5fa"
    assert scene_color("image") == "#e9a040"
    assert scene_color("music") == "#00b894"


def test_scene_color_unknown_falls_back():
    """未知场景回退 accent。"""
    assert scene_color("unknown_scene") == C["accent"]
