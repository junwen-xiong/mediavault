"""SVG 图标模块 — 替代 emoji，与 Web 端设计系统一致

用法:
    from ui.icons import get_icon
    label.setPixmap(get_icon("video", "#60a5fa", 24))

所有 SVG 使用 currentColor 继承颜色，与 Web 端 inline SVG 同款形状。
"""

from PySide6.QtSvg import QSvgRenderer
from PySide6.QtGui import QPixmap, QPainter
from PySide6.QtCore import QByteArray, Qt

# ═══════════════════════════════════════════════════════════════
# SVG 图标定义（viewBox="0 0 24 24"，currentColor 占位）
# ═══════════════════════════════════════════════════════════════

ICONS: dict[str, str] = {
    # ── 场景图标 ──
    "video": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M8 5.5v13l11-6.5L8 5.5z" fill="currentColor"/>
    </svg>""",

    "image": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <rect x="3" y="3" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="14" y="3" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="3" y="14" width="7" height="7" rx="1.5" fill="currentColor"/>
        <rect x="14" y="14" width="7" height="7" rx="1.5" fill="currentColor"/>
    </svg>""",

    "music": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M9 18V6.5l10-2.5v11" stroke="currentColor" stroke-width="2"
              stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        <circle cx="6.5" cy="18" r="2.5" fill="currentColor"/>
        <circle cx="15.5" cy="15" r="2.5" fill="currentColor"/>
    </svg>""",

    "clock": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="2" fill="none"/>
        <path d="M12 6v6l4 2" stroke="currentColor" stroke-width="2"
              stroke-linecap="round" stroke-linejoin="round"/>
    </svg>""",

    # ── 导航图标 ──
    "import": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4" stroke="currentColor"
              stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        <polyline points="7,10 12,15 17,10" stroke="currentColor" stroke-width="2"
                  stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        <line x1="12" y1="15" x2="12" y2="3" stroke="currentColor" stroke-width="2"
              stroke-linecap="round"/>
    </svg>""",

    "manage": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2v11z"
              stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" fill="none"/>
    </svg>""",

    "database": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <ellipse cx="12" cy="5" rx="9" ry="3" stroke="currentColor" stroke-width="1.8" fill="none"/>
        <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" stroke="currentColor" stroke-width="1.8" fill="none"/>
        <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" stroke="currentColor" stroke-width="1.8" fill="none"/>
    </svg>""",

    "preprocess": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="2" fill="none"/>
        <path d="M12 1v4M12 19v4M4.22 4.22l2.83 2.83M16.95 16.95l2.83 2.83
                 M1 12h4M19 12h4M4.22 19.78l2.83-2.83M16.95 7.05l2.83-2.83"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
    </svg>""",

    "server": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="1.8" fill="none"/>
        <ellipse cx="12" cy="12" rx="4" ry="10" stroke="currentColor" stroke-width="1.5" fill="none"/>
        <line x1="2" y1="12" x2="22" y2="12" stroke="currentColor" stroke-width="1.5"/>
        <line x1="12" y1="2" x2="12" y2="22" stroke="currentColor" stroke-width="1.5" opacity="0.5"/>
    </svg>""",

    # ── 操作图标 ──
    "settings": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="2" fill="none"/>
        <path d="M12 1v4M12 19v4M4.22 4.22l2.83 2.83M16.95 16.95l2.83 2.83
                 M1 12h4M19 12h4M4.22 19.78l2.83-2.83M16.95 7.05l2.83-2.83"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
    </svg>""",

    "log": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <rect x="3" y="3" width="18" height="18" rx="2" stroke="currentColor"
              stroke-width="1.8" fill="none"/>
        <line x1="8" y1="8" x2="16" y2="8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
        <line x1="8" y1="12" x2="16" y2="12" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
        <line x1="8" y1="16" x2="12" y2="16" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
    </svg>""",

    "search": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2" fill="none"/>
        <line x1="16.5" y1="16.5" x2="21" y2="21" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
    </svg>""",

    "star": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polygon points="12,2 15,9 22,9 16,14 18,21 12,17 6,21 8,14 2,9 9,9"
                 stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" fill="none"/>
    </svg>""",

    "star-filled": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polygon points="12,2 15,9 22,9 16,14 18,21 12,17 6,21 8,14 2,9 9,9"
                 fill="currentColor" stroke="currentColor" stroke-width="1" stroke-linejoin="round"/>
    </svg>""",

    "check": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polyline points="4,12 10,18 20,6" stroke="currentColor" stroke-width="3"
                  stroke-linecap="round" stroke-linejoin="round" fill="none"/>
    </svg>""",

    "close": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <line x1="6" y1="6" x2="18" y2="18" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
        <line x1="18" y1="6" x2="6" y2="18" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
    </svg>""",

    "folder": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M2 6a2 2 0 012-2h5l2 3h9a2 2 0 012 2v10a2 2 0 01-2 2H4a2 2 0 01-2-2V6z"
              stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" fill="none"/>
    </svg>""",

    "layers": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <rect x="3" y="3" width="18" height="13" rx="2" stroke="currentColor" stroke-width="1.8" fill="none"/>
        <rect x="5" y="7" width="18" height="13" rx="2" stroke="currentColor" stroke-width="1.8" fill="none"/>
        <rect x="1" y="1" width="18" height="13" rx="2" stroke="currentColor" stroke-width="1.8" fill="none"/>
    </svg>""",

    "edit": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7"
              stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/>
        <path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"
              stroke-linejoin="round" fill="none"/>
    </svg>""",

    "trash": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polyline points="3,6 5,6 21,6" stroke="currentColor" stroke-width="2"
                  stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        <path d="M19 6v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6m3 0V4a2 2 0 012-2h4a2 2 0 012 2v2"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"
              stroke-linejoin="round" fill="none"/>
        <line x1="10" y1="11" x2="10" y2="17" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
        <line x1="14" y1="11" x2="14" y2="17" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
    </svg>""",

    "play": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polygon points="6,4 20,12 6,20" stroke="currentColor" stroke-width="2"
                 stroke-linejoin="round" fill="none"/>
    </svg>""",

    "play-filled": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polygon points="6,4 20,12 6,20" fill="currentColor"/>
    </svg>""",

    "refresh": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polyline points="1,4 1,10 7,10" stroke="currentColor" stroke-width="2"
                  stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        <polyline points="23,20 23,14 17,14" stroke="currentColor" stroke-width="2"
                  stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        <path d="M20.49 9A9 9 0 005.64 5.64L1 10M3.51 15A9 9 0 0018.36 18.36L23 14"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"
              stroke-linejoin="round" fill="none"/>
    </svg>""",

    "tag": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M20.59 13.41l-7.17 7.17a2 2 0 01-2.83 0L2 12V2h10l8.59 8.59a2 2 0 010 2.82z"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"
              stroke-linejoin="round" fill="none"/>
        <circle cx="7" cy="7" r="1.5" fill="currentColor"/>
    </svg>""",

    "filter": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polygon points="22,3 2,3 10,12.46 10,19 14,21 14,12.46 22,3"
                 stroke="currentColor" stroke-width="2" stroke-linecap="round"
                 stroke-linejoin="round" fill="none"/>
    </svg>""",

    "arrow-left": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polyline points="15,18 9,12 15,6" stroke="currentColor" stroke-width="2.5"
                  stroke-linecap="round" stroke-linejoin="round" fill="none"/>
    </svg>""",

    "arrow-right": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <polyline points="9,18 15,12 9,6" stroke="currentColor" stroke-width="2.5"
                  stroke-linecap="round" stroke-linejoin="round" fill="none"/>
    </svg>""",

    "plus": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <line x1="12" y1="5" x2="12" y2="19" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
        <line x1="5" y1="12" x2="19" y2="12" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
    </svg>""",

    "minimize": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <line x1="5" y1="12" x2="19" y2="12" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
    </svg>""",

    "maximize": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <rect x="5" y="5" width="14" height="14" rx="1" stroke="currentColor"
              stroke-width="2" fill="none"/>
    </svg>""",

    "restore": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <rect x="8" y="8" width="12" height="12" rx="1" stroke="currentColor"
              stroke-width="2" fill="none"/>
        <rect x="4" y="4" width="12" height="12" rx="1" stroke="currentColor"
              stroke-width="2" fill="currentColor" opacity="0.3"/>
    </svg>""",

    "close-win": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <line x1="6" y1="6" x2="18" y2="18" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
        <line x1="18" y1="6" x2="6" y2="18" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
    </svg>""",

    "copy": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <rect x="9" y="9" width="13" height="13" rx="2" stroke="currentColor"
              stroke-width="2" fill="none"/>
        <path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"
              stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/>
    </svg>""",

    "warn": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"
              stroke-linejoin="round" fill="none"/>
        <line x1="12" y1="9" x2="12" y2="13" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        <circle cx="12" cy="17" r="0.5" fill="currentColor"/>
    </svg>""",

    "eye": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">
        <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"
              stroke-linejoin="round" fill="none"/>
        <circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="2" fill="none"/>
    </svg>""",
}


# ── 图标缓存：避免反复 SVG→QPixmap 渲染 ──
_ICON_CACHE: dict[tuple[str, str, int], QPixmap] = {}


def get_icon(name: str, color: str = "#ffffff", size: int = 20) -> QPixmap:
    """获取 SVG 图标渲染后的 QPixmap（带缓存）。

    Args:
        name: 图标名（见 ICONS keys）
        color: 图标颜色（#RRGGBB 或任何 CSS 颜色）
        size: 输出像素尺寸（正方形）

    Returns:
        渲染好的 QPixmap，失败时返回空白 QPixmap
    """
    key = (name, color, size)
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached

    svg = ICONS.get(name, "")
    if not svg:
        return QPixmap(size, size)

    # 替换 currentColor → 实际颜色
    svg = svg.replace("currentColor", color)

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)

    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        return pixmap

    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()

    _ICON_CACHE[key] = pixmap
    return pixmap


def get_all_icon_names() -> list[str]:
    """返回所有可用图标名"""
    return sorted(ICONS.keys())
