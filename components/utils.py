"""通用工具函数 — 纯逻辑，零 UI 依赖。

可被 ui/ 和 components/ 任意引用，不依赖 PySide6 / FastAPI 等框架。

模块来源:
    safe_startfile      ← ui/import_page.py + ui/media_page.py（2 处重复）
    hex_to_rgba          ← ui/main_window.py / series_dialog.py / tag_picker.py（4 处重复）
    extract_episode      ← ui/widgets/series_dialog.py（含中文数字解析，比 series_page.py 版本更全）
    paginate             ← ui/widgets/page_nav.py
"""

import contextlib
import os
import re

from components.config import PAGE_SIZE

# ═══════════════════════════════════════════════════════════════
# safe_startfile
# ═══════════════════════════════════════════════════════════════


def safe_startfile(path: str):
    """安全打开文件/文件夹，失败时静默忽略（文件可能已被移动或删除）。"""
    with contextlib.suppress(OSError):
        os.startfile(path)


# ═══════════════════════════════════════════════════════════════
# hex_to_rgba — 合并 _parse_color / _rgba / _rgb 的 4 处重复
# ═══════════════════════════════════════════════════════════════


def _hsl_to_rgb(h: int, s: float, light: float) -> tuple[int, int, int]:
    """HSL → RGB 标准算法（CSS 规范）。

    Args:
        h: 色相角度，[0, 360)
        s: 饱和度，[0, 1]
        light: 亮度，[0, 1]

    Returns:
        (r, g, b) 0-255 整数
    """
    c = (1 - abs(2 * light - 1)) * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = light - c / 2
    if h < 60:
        r, g, b = c, x, 0.0
    elif h < 120:
        r, g, b = x, c, 0.0
    elif h < 180:
        r, g, b = 0.0, c, x
    elif h < 240:
        r, g, b = 0.0, x, c
    elif h < 300:
        r, g, b = x, 0.0, c
    else:
        r, g, b = c, 0.0, x
    return round((r + m) * 255), round((g + m) * 255), round((b + m) * 255)


def hex_to_rgba(color: str, alpha: float = 1.0) -> str:
    """#RRGGBB 或 hsl(H,S%,L%) → rgba(r, g, b, alpha)

    防御性兼容：历史库中 tag.color 存过 hsl() 字符串，直接 int() 解析会抛 ValueError。
    """
    c = color.strip()
    if c.startswith("hsl"):
        m = re.match(r"hsla?\((\d+),\s*(\d+)%,\s*(\d+)%", c)
        if m:
            hue, sat, lit = int(m.group(1)), int(m.group(2)), int(m.group(3))
            r, g, b = _hsl_to_rgb(hue, sat / 100, lit / 100)
            return f"rgba({r}, {g}, {b}, {alpha})"
    h = c.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha})"


# ═══════════════════════════════════════════════════════════════
# extract_episode — 从文件名抽取集数序号
# ═══════════════════════════════════════════════════════════════

_CN_NUM = {
    "零": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
    "百": 100,
    "千": 1000,
    "万": 10000,
}
_CN_EP = re.compile(r"第\s*([一二三四五六七八九十百千万零]+)\s*[集话卷章节回]")
_EP_PATTERNS = [
    re.compile(r"第\s*(\d+)\s*[集话卷章节回]"),
    re.compile(r"[Ee][Pp]?\s*(\d+)"),
    re.compile(r"[\[\(（](\d+)[\]\)）]"),
    re.compile(r"^(\d+)[\.\-\s_]"),
    re.compile(r"[\.\-\s_](\d+)$"),
]


def _cn_to_int(cn: str) -> int:
    """中文数字 → 整数"""
    total = unit = 0
    for ch in cn:
        n = _CN_NUM.get(ch)
        if n is None:
            continue
        if n >= 10:
            unit = max(unit or 1, 1) * n
            total += unit
            unit = 0
        else:
            unit = n
    return total + unit


def extract_episode(name: str) -> tuple[int, str]:
    """从文件名抽取序号和标题。支持阿拉伯数字 + 中文数字。

    Returns:
        (episode_number, clean_title) — 未匹配时返回 (0, name)
    """
    base, ext = name, ""
    dot = name.rfind(".")
    if dot > 0 and dot > name.rfind("/") and dot > name.rfind("\\"):
        base, ext = name[:dot], name[dot:]

    m = _CN_EP.search(base)
    if m:
        num = _cn_to_int(m.group(1))
        title = _CN_EP.sub("", base).strip(" .-_（）()[]") + ext
        return num, title

    for pat in _EP_PATTERNS:
        m = pat.search(base)
        if m:
            num = int(m.group(1))
            title = pat.sub("", base).strip(" .-_（）()[]") + ext
            return num, title
    return 0, name


# ═══════════════════════════════════════════════════════════════
# paginate — 分页切片
# ═══════════════════════════════════════════════════════════════


def paginate(items: list, page: int, page_size: int = PAGE_SIZE) -> tuple:
    """分页切片。

    Returns:
        (sliced_items, total_pages)
    """
    total_pages = max(1, (len(items) + page_size - 1) // page_size)
    page = max(0, min(page, total_pages - 1))
    start = page * page_size
    return items[start : start + page_size], total_pages
