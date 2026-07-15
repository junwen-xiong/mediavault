"""设计系统色板 + QSS 深色主题样式表"""

C = {
    "bg":       "#0a0e17",
    "sidebar":  "#0d1322",
    "card":     "#111827",
    "border":   "#1e2a3a",
    "muted":    "#7a8a9e",
    "text":     "#dde4ed",
    "white":    "#ffffff",
    "accent":   "#00b894",
    "manage":   "#e9a040",
    "warn":     "#e0a040",
    "danger":   "#e94560",
    "server":   "#60a5fa",
    "border_hover": "#3a4a5a",
    "text_dim":    "#8899aa",
}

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
    selection-background-color: rgba(0,184,148,0.25);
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
    background-color: rgba(255,255,255,0.06);
}}
QComboBox QAbstractItemView::item:selected {{
    background-color: rgba(0,184,148,0.25);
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
"""
