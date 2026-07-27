"""设计系统色板 + QSS 深色主题样式表 — 与 Web 端视觉语言对齐"""

# ═══════════════════════════════════════════════════════════════
# 基础色板
# ═══════════════════════════════════════════════════════════════
C = {
    # 背景层级
    "bg":         "#0a0e17",
    "sidebar":    "#0d1322",
    "card":       "#111827",
    "border":     "#1e2a3a",
    "border_hover": "#3a4a5a",

    # 文字
    "muted":      "#7a8a9e",
    "text":       "#dde4ed",
    "text_dim":   "#8899aa",
    "white":      "#ffffff",

    # 语义色
    "accent":     "#00b894",   # 青绿 — 主要操作/成功
    "danger":     "#e94560",   # 红色 — 删除/危险
    "warn":       "#e0a040",   # 橙色 — 警告

    # 场景色（与 Web 端保持一致）
    "scene_video":   "#60a5fa",   # 蓝 — 视频
    "scene_image":   "#e9a040",   # 琥珀金 — 图集
    "scene_music":   "#00b894",   # 青绿 — 音乐
    "scene_filter":  "#ff4088",   # 玫红 — 筛选/搜索
    "scene_tag":     "#a855f7",   # 紫 — 标签编辑

    # 信息卡四色（视频详情页）
    "info_tag":      "#e9a040",   # 标签 → 金
    "info_duration": "#60a5fa",   # 时长 → 蓝
    "info_size":     "#34d399",   # 大小 → 绿
    "info_date":     "#a78bfa",   # 日期 → 紫

    # 兼容旧 key
    "manage":    "#e9a040",
    "server":    "#60a5fa",
}

# ═══════════════════════════════════════════════════════════════
# RGBA 半透明变体（用于毛玻璃模拟）
# ═══════════════════════════════════════════════════════════════
RGBA = {
    "card_glass":    "rgba(17, 24, 39, 0.65)",
    "card_light":    "rgba(17, 24, 39, 0.45)",
    "sidebar_glass": "rgba(13, 19, 34, 0.72)",
    "white_04":      "rgba(255, 255, 255, 0.04)",
    "white_06":      "rgba(255, 255, 255, 0.06)",
    "white_08":      "rgba(255, 255, 255, 0.08)",
    "white_12":      "rgba(255, 255, 255, 0.12)",
    "accent_10":     "rgba(0, 184, 148, 0.10)",
    "accent_15":     "rgba(0, 184, 148, 0.15)",
    "accent_25":     "rgba(0, 184, 148, 0.25)",
    "video_10":      "rgba(96, 165, 250, 0.10)",
    "video_15":      "rgba(96, 165, 250, 0.15)",
    "video_25":      "rgba(96, 165, 250, 0.25)",
    "image_10":      "rgba(233, 160, 64, 0.10)",
    "image_15":      "rgba(233, 160, 64, 0.15)",
    "image_25":      "rgba(233, 160, 64, 0.25)",
    "danger_10":     "rgba(233, 69, 96, 0.10)",
    "danger_15":     "rgba(233, 69, 96, 0.15)",
    "filter_10":     "rgba(255, 64, 136, 0.10)",
    "filter_15":     "rgba(255, 64, 136, 0.15)",
    "tag_10":        "rgba(168, 85, 247, 0.10)",
    "tag_15":        "rgba(168, 85, 247, 0.15)",
}

# ═══════════════════════════════════════════════════════════════
# 全局 QSS 样式表
# ═══════════════════════════════════════════════════════════════
QSS = f"""
/* ── 全局基础 ── */
QMainWindow {{
    background-color: {C['bg']};
}}
QWidget {{
    background-color: {C['bg']};
    color: {C['text']};
    font-size: 13px;
    font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
}}

/* ── 按钮 ── */
QPushButton {{
    background-color: {C['card']};
    color: {C['text']};
    border: 1px solid {C['border']};
    border-radius: 6px;
    padding: 6px 16px;
    min-height: 26px;
    font-size: 13px;
}}
QPushButton:hover {{
    background-color: #1a2740;
    border-color: {C['muted']};
}}
QPushButton:pressed {{
    background-color: #0d1525;
}}
QPushButton:disabled {{
    color: #3a4a5a;
    background-color: #0a0f18;
}}

/* ── 强调按钮（accent） ── */
QPushButton[accent="true"] {{
    background-color: {C['accent']};
    color: #fff;
    border: none;
    font-weight: 600;
}}
QPushButton[accent="true"]:hover {{
    background-color: #00d4a8;
}}

/* ── 危险按钮 ── */
QPushButton[danger="true"] {{
    background-color: {C['danger']};
    color: #fff;
    border: none;
    font-weight: 600;
}}
QPushButton[danger="true"]:hover {{
    background-color: #ff5a75;
}}

/* ── 输入框 ── */
QLineEdit {{
    background-color: {C['card']};
    color: {C['text']};
    border: 1px solid {C['border']};
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 20px;
}}
QLineEdit:focus {{
    border-color: {C['accent']};
}}

/* ── 下拉框 ── */
QComboBox {{
    background-color: {C['card']};
    color: {C['text']};
    border: 1px solid {C['border']};
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 22px;
}}
QComboBox:hover {{ border-color: {C['muted']}; }}
QComboBox::drop-down {{ border: none; width: 20px; subcontrol-origin: padding; subcontrol-position: right; }}
QComboBox::down-arrow {{
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 6px solid {C['muted']};
    margin-right: 6px;
}}
QComboBox QAbstractItemView {{
    background-color: {C['card']};
    color: {C['text']};
    border: 1px solid {C['border']};
    border-radius: 4px;
    selection-background-color: {RGBA['accent_25']};
    selection-color: {C['white']};
    outline: none;
    padding: 4px;
    font-size: 13px;
}}
QComboBox QAbstractItemView::item {{
    padding: 5px 8px;
    border-radius: 3px;
    min-height: 22px;
}}
QComboBox QAbstractItemView::item:hover {{
    background-color: {RGBA['white_06']};
}}
QComboBox QAbstractItemView::item:selected {{
    background-color: {RGBA['accent_25']};
    color: {C['white']};
}}

/* ── 复选框 ── */
QCheckBox {{
    spacing: 6px;
    color: {C['text']};
}}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {C['border']};
    border-radius: 3px;
    background-color: {C['card']};
}}
QCheckBox::indicator:checked {{
    background-color: {C['accent']};
    border-color: {C['accent']};
}}

/* ── 滚动区域 ── */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

/* ── 滚动条 ── */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background-color: #1e2a3a;
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background-color: #3a4a5a; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
}}
QScrollBar::handle:horizontal {{
    background-color: #1e2a3a;
    border-radius: 4px;
    min-width: 30px;
}}
QScrollBar::handle:horizontal:hover {{ background-color: #3a4a5a; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

/* ── 进度条 ── */
QProgressBar {{
    background-color: {C['card']};
    border: 1px solid {C['border']};
    border-radius: 4px;
    text-align: center;
    color: {C['text']};
    height: 12px;
    font-size: 10px;
}}
QProgressBar::chunk {{
    background-color: {C['accent']};
    border-radius: 3px;
}}

/* ── 对话框 ── */
QDialog {{
    background-color: {C['bg']};
}}

/* ── 分组框 ── */
QGroupBox {{
    border: 1px solid {C['border']};
    border-radius: 8px;
    margin-top: 12px;
    padding: 16px 12px 12px 12px;
    font-weight: bold;
    color: {C['text']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 8px;
}}

/* ── 标签页 ── */
QTabWidget::pane {{
    border: none;
    background-color: transparent;
}}
QTabBar::tab {{
    background-color: transparent;
    color: {C['muted']};
    padding: 8px 18px;
    border: none;
    border-bottom: 2px solid transparent;
    font-size: 12px;
}}
QTabBar::tab:selected {{
    color: {C['white']};
    border-bottom: 2px solid {C['accent']};
}}
QTabBar::tab:hover {{
    color: {C['text']};
}}

/* ── 列表 ── */
QListWidget {{
    background-color: transparent;
    border: none;
    outline: none;
}}
QListWidget::item {{
    padding: 0;
    background: transparent;
}}
QListWidget::item:selected {{
    background-color: transparent;
}}

/* ── 文本编辑 ── */
QTextEdit, QPlainTextEdit {{
    background-color: {C['card']};
    color: {C['text']};
    border: 1px solid {C['border']};
    border-radius: 6px;
    padding: 6px 8px;
}}
QTextEdit:focus, QPlainTextEdit:focus {{
    border-color: {C['accent']};
}}

/* ── 分割线 ── */
QSplitter::handle {{
    background-color: {C['border']};
    width: 1px;
}}

/* ── 工具提示 ── */
QToolTip {{
    background-color: {C['card']};
    color: {C['text']};
    border: 1px solid {C['border']};
    border-radius: 4px;
    padding: 4px 8px;
    font-size: 11px;
}}
"""


def glass_card_style(border_color: str = "", bg_alpha: str = "") -> str:
    """生成毛玻璃风格卡片 QSS。

    Args:
        border_color: 边框着色（如 C['scene_video']），为空则用默认边框
        bg_alpha: 背景透明度覆盖，默认 RGBA['card_glass']

    Returns:
        QSS 字符串用于 QFrame.setStyleSheet()
    """
    bg = bg_alpha or RGBA["card_glass"]
    bc = border_color or C["border"]
    return f"""
        QFrame {{
            background-color: {bg};
            border: 1px solid {bc};
            border-radius: 10px;
            padding: 16px;
        }}
    """


def glass_input_style(accent_color: str = "") -> str:
    """生成毛玻璃风格输入框 QSS"""
    ac = accent_color or C["accent"]
    return f"""
        QLineEdit {{
            background-color: {RGBA['card_light']};
            color: {C['text']};
            border: 1px solid {C['border']};
            border-radius: 8px;
            padding: 7px 12px;
            font-size: 13px;
        }}
        QLineEdit:focus {{
            border-color: {ac};
            background-color: rgba(17, 24, 39, 0.7);
        }}
    """


def scene_color(key: str) -> str:
    """根据场景类型获取主色。'video'→蓝, 'image'→琥珀, 'music'→青绿"""
    return {
        "video": C["scene_video"],
        "image": C["scene_image"],
        "music": C["scene_music"],
    }.get(key, C["accent"])
