"""Web 服务页面 — QWidget 实现，替代 main.py 中的 ServerPage"""

import os, sys, subprocess, shutil
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                                QLabel, QPushButton, QFrame, QComboBox,
                                QFileDialog, QMessageBox)
from PySide6.QtCore import Qt
from ui_qt.styles import C
from components.config import load_prefs, save_pref


class ServerPage(QWidget):
    """Web 服务管理面板 — 启停 FastAPI 服务器"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._server = None  # subprocess.Popen

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignTop)

        # ── 标题 ──
        title = QLabel("Web 服务")
        title.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {C['server']};")
        layout.addWidget(title)

        desc = QLabel("启动后局域网内任意设备浏览器访问媒体库")
        desc.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
        layout.addWidget(desc)

        layout.addSpacing(8)

        # ── 状态卡片 ──
        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 10px;
                padding: 16px;
            }}
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(6)

        status_row = QHBoxLayout()
        self._status_dot = QLabel()
        self._status_dot.setFixedSize(10, 10)
        self._status_dot.setStyleSheet(
            f"background-color: {C['muted']}; border-radius: 5px;")
        status_row.addWidget(self._status_dot)

        self._status_text = QLabel("服务未启动")
        self._status_text.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")
        status_row.addWidget(self._status_text)
        status_row.addStretch()
        card_layout.addLayout(status_row)

        self._url_text = QLabel("")
        self._url_text.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
        self._url_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        card_layout.addWidget(self._url_text)

        lan = QLabel("局域网: http://你的电脑IP:8000")
        lan.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        card_layout.addWidget(lan)

        layout.addWidget(card)

        # ── 皮肤设置卡片 ──
        skin_card = QFrame()
        skin_card.setStyleSheet(f"""
            QFrame {{
                background-color: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 10px;
                padding: 16px;
            }}
        """)
        skin_layout = QVBoxLayout(skin_card)
        skin_layout.setSpacing(10)

        skin_title = QLabel("Web 外观")
        skin_title.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {C['text']};")
        skin_layout.addWidget(skin_title)

        # 配色方案
        theme_row = QHBoxLayout()
        theme_label = QLabel("配色")
        theme_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px;")
        theme_row.addWidget(theme_label)

        self._theme_combo = QComboBox()
        self._theme_combo.addItems(["暗夜黑", "深海蓝", "墨绿", "暖棕", "浅灰"])
        self._theme_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {C['bg']}; border: 1px solid {C['border']};
                color: {C['text']}; padding: 6px 10px; border-radius: 6px;
                font-size: 12px; min-width: 120px;
            }}
            QComboBox:hover {{ border-color: {C['accent']}; }}
            QComboBox QAbstractItemView {{
                background-color: {C['card']}; color: {C['text']};
                border: 1px solid {C['border']}; selection-background-color: {C['accent']};
            }}
        """)
        theme_row.addWidget(self._theme_combo)
        theme_row.addStretch()
        skin_layout.addLayout(theme_row)

        # 背景
        bg_row = QHBoxLayout()
        bg_label = QLabel("背景")
        bg_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px;")
        bg_row.addWidget(bg_label)

        self._bg_combo = QComboBox()
        self._bg_combo.addItems(["无", "渐变", "网点", "网格", "自定义图片"])
        self._bg_combo.setStyleSheet(self._theme_combo.styleSheet())
        bg_row.addWidget(self._bg_combo)
        bg_row.addStretch()
        skin_layout.addLayout(bg_row)

        # 自定义图片行
        self._img_widget = QWidget()
        img_row = QHBoxLayout(self._img_widget)
        img_row.setContentsMargins(0, 0, 0, 0)
        img_label = QLabel("图片")
        img_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px;")
        img_row.addWidget(img_label)

        self._img_path_label = QLabel("未选择")
        self._img_path_label.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        img_row.addWidget(self._img_path_label)

        self._pick_img_btn = QPushButton("选择图片…")
        self._pick_img_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['card']}; color: {C['muted']}; "
            f"border: 1px solid {C['border']}; border-radius: 6px; padding: 4px 10px; font-size: 11px; }}"
            f"QPushButton:hover {{ border-color: {C['accent']}; color: {C['text']}; }}")
        self._pick_img_btn.clicked.connect(self._pick_bg_image)
        img_row.addWidget(self._pick_img_btn)
        img_row.addStretch()
        skin_layout.addWidget(self._img_widget)

        # 缩放模式
        fit_row = QHBoxLayout()
        fit_label = QLabel("缩放")
        fit_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px;")
        fit_row.addWidget(fit_label)
        self._fit_combo = QComboBox()
        self._fit_combo.addItems(["cover (裁剪填充)", "contain (完整显示)", "auto (原始大小)"])
        self._fit_combo.setStyleSheet(self._theme_combo.styleSheet())
        fit_row.addWidget(self._fit_combo)
        fit_row.addStretch()
        skin_layout.addLayout(fit_row)

        # 透明度
        op_row = QHBoxLayout()
        op_label = QLabel("透明度")
        op_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px;")
        op_row.addWidget(op_label)
        self._opacity_combo = QComboBox()
        self._opacity_combo.addItems(["10%", "15%", "20%", "25%", "30%", "40%", "50%"])
        self._opacity_combo.setStyleSheet(self._theme_combo.styleSheet())
        op_row.addWidget(self._opacity_combo)
        op_row.addStretch()
        skin_layout.addLayout(op_row)

        layout.addWidget(skin_card)
        layout.addSpacing(8)

        # ── 按钮行 ──
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        start_btn = QPushButton("启动服务")
        start_btn.setProperty("accent", True)
        start_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 8px 16px; font-weight: bold; }}"
            f"QPushButton:hover {{ background-color: #00d4a8; }}")
        start_btn.clicked.connect(self._start)
        btn_row.addWidget(start_btn)

        stop_btn = QPushButton("停止服务")
        stop_btn.setProperty("danger", True)
        stop_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['danger']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 8px 16px; font-weight: bold; }}"
            f"QPushButton:hover {{ background-color: #ff5a75; }}")
        stop_btn.clicked.connect(self._stop)
        btn_row.addWidget(stop_btn)

        open_btn = QPushButton("打开浏览器")
        open_btn.clicked.connect(lambda: os.startfile("http://localhost:8000"))
        btn_row.addWidget(open_btn)

        btn_row.addStretch()
        layout.addLayout(btn_row)
        layout.addStretch()

        # ── 加载皮肤偏好 ──
        self._loading = True
        _theme_map = {"dark": 0, "ocean": 1, "forest": 2, "amber": 3, "light": 4}
        _bg_map = {"none": 0, "gradient": 1, "dots": 2, "grid": 3, "image": 4}
        _prefs = load_prefs()
        saved_theme = _prefs.get("web_theme", "dark")
        saved_bg = _prefs.get("web_bg", "none")
        saved_img = _prefs.get("web_bg_image", "")
        saved_fit = _prefs.get("web_bg_fit", "cover")
        saved_opacity = _prefs.get("web_bg_opacity", 0.25)
        self._theme_combo.setCurrentIndex(_theme_map.get(saved_theme, 0))
        self._bg_combo.setCurrentIndex(_bg_map.get(saved_bg, 0))
        _fit_map = {"cover": 0, "contain": 1, "auto": 2}
        self._fit_combo.setCurrentIndex(_fit_map.get(saved_fit, 0))
        _opacity_opts = [0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5]
        try:
            self._opacity_combo.setCurrentIndex(_opacity_opts.index(saved_opacity))
        except ValueError:
            self._opacity_combo.setCurrentIndex(3)  # default 25%
        if saved_img:
            self._img_path_label.setText(os.path.basename(saved_img))
            self._img_path_label.setToolTip(saved_img)
        self._update_img_row()
        self._loading = False

        self._theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self._bg_combo.currentIndexChanged.connect(self._on_bg_changed)
        self._fit_combo.currentIndexChanged.connect(self._on_fit_changed)
        self._opacity_combo.currentIndexChanged.connect(self._on_opacity_changed)

    def _update_img_row(self):
        """根据当前背景选项显示/隐藏图片选择行"""
        if hasattr(self, '_img_widget'):
            self._img_widget.setVisible(self._bg_combo.currentIndex() == 4)

    def _on_theme_changed(self, idx):
        if getattr(self, '_loading', False):
            return
        _keys = ["dark", "ocean", "forest", "amber", "light"]
        if 0 <= idx < len(_keys):
            save_pref("web_theme", _keys[idx])

    def _on_bg_changed(self, idx):
        if getattr(self, '_loading', False):
            return
        _keys = ["none", "gradient", "dots", "grid", "image"]
        if 0 <= idx < len(_keys):
            save_pref("web_bg", _keys[idx])
        self._update_img_row()

    def _on_fit_changed(self, idx):
        if getattr(self, '_loading', False):
            return
        _keys = ["cover", "contain", "auto"]
        if 0 <= idx < len(_keys):
            save_pref("web_bg_fit", _keys[idx])

    def _on_opacity_changed(self, idx):
        if getattr(self, '_loading', False):
            return
        _opts = [0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5]
        if 0 <= idx < len(_opts):
            save_pref("web_bg_opacity", _opts[idx])

    def _pick_bg_image(self):
        fp, _ = QFileDialog.getOpenFileName(
            self, "选择背景图片", "",
            "图片 (*.jpg *.jpeg *.png *.webp *.bmp *.gif)")
        if not fp:
            return

        # 检测文件大小
        size_mb = os.path.getsize(fp) / (1024 * 1024)
        warnings = []
        if size_mb > 5:
            warnings.append(f"文件较大（{size_mb:.1f} MB），网页加载可能较慢")
        if size_mb > 2:
            warnings.append(f"建议压缩到 2MB 以内以获得最佳体验")

        # 检测图片尺寸
        try:
            from PIL import Image
            img = Image.open(fp)
            w, h = img.size
            if w > 2560 or h > 1440:
                warnings.append(f"图片分辨率较高（{w}x{h}），建议不超过 2560x1440\n可能显示不全，可使用 cover 模式裁剪")
            img.close()
        except ImportError:
            pass  # PIL 未安装，跳过尺寸检测

        if warnings:
            QMessageBox.warning(
                self, "背景图片提示",
                "⚠️ 该图片可能存在以下问题：\n\n" + "\n".join(f"• {w}" for w in warnings) +
                "\n\n图片仍可使用，但建议调整后重新选择。")

        # 复制到 web/static/bg/ 目录
        bg_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                              "web", "static", "bg")
        os.makedirs(bg_dir, exist_ok=True)
        ext = os.path.splitext(fp)[1] or ".jpg"
        dest = os.path.join(bg_dir, f"custom_bg{ext}")
        try:
            shutil.copy2(fp, dest)
            url_path = f"/static/bg/custom_bg{ext}"
            save_pref("web_bg_image", url_path)
            save_pref("web_bg", "image")
            self._bg_combo.setCurrentIndex(4)
            self._update_img_row()
            self._img_path_label.setText(f"custom_bg{ext}")
            self._img_path_label.setToolTip(url_path)
        except Exception as e:
            self._img_path_label.setText(f"失败: {e}")

    def _start(self):
        if self._server and self._server.poll() is None:
            return
        server_py = os.path.join(os.path.dirname(os.path.dirname(__file__)), "server.py")
        self._server = subprocess.Popen(
            [sys.executable, server_py],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._status_dot.setStyleSheet(
            f"background-color: {C['accent']}; border-radius: 5px;")
        self._status_text.setText("运行中")
        self._status_text.setStyleSheet(f"color: {C['accent']}; font-size: 13px;")
        self._url_text.setText("http://localhost:8000")
        self._url_text.setStyleSheet(f"color: {C['text']}; font-size: 12px;")

    def _stop(self):
        if self._server and self._server.poll() is None:
            self._server.terminate()
        self._status_dot.setStyleSheet(
            f"background-color: {C['muted']}; border-radius: 5px;")
        self._status_text.setText("服务未启动")
        self._status_text.setStyleSheet(f"color: {C['muted']}; font-size: 13px;")
        self._url_text.setText("")
        self._url_text.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
