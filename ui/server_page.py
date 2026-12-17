"""Web 服务页面 — QWidget 实现，替代 main.py 中的 ServerPage"""

import os, sys, subprocess, shutil, threading, json, time
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                                QLabel, QPushButton, QFrame,
                                QMessageBox,
                                QGraphicsDropShadowEffect, QListWidget, QListWidgetItem)
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from ui.widgets.controls import StyledComboBox, styled_button, GlassFrame
from ui.widgets.labels import page_title, muted_label
from ui.styles import C, RGBA
from ui.icons import get_icon
from components.config import load_prefs, save_pref


def _nginx_running() -> bool:
    """检测 nginx 是否在运行。

    后端只在 MV_NGINX=1 时走 X-Accel-Redirect，把实际文件交给 nginx 发送（sendfile 加速）。
    如果 nginx 没跑却设了这个标志，/thumb /album_thumb /stream 等接口会返回 200 + 空响应体，
    浏览器里所有缩略图和视频都变成破图（方块）。所以必须按实际情况判断。
    """
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq nginx.exe", "/NH"],
            capture_output=True, text=True, timeout=3,
        ).stdout
        return "nginx.exe" in out.lower()
    except Exception:
        return False


class ServerPage(QWidget):
    """Web 服务管理面板 — 启停 FastAPI 服务器"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._server = None          # subprocess.Popen (dev) or None (frozen)
        self._server_thread = None   # Thread (frozen mode)
        self._uvicorn_srv = None     # uvicorn.Server (frozen mode)

        # 异步 HTTP 客户端（替代阻塞的 urllib）
        self._nam = QNetworkAccessManager(self)
        self._nam.finished.connect(self._on_http_reply)
        self._speed_results = []  # 测速累积结果

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignTop)

        # ── 标题 ──
        title_row = QHBoxLayout()
        title_icon = QLabel()
        title_icon.setPixmap(get_icon("server", C["scene_video"], 28))
        title_icon.setStyleSheet("background: transparent;")
        title_row.addWidget(title_icon)

        title_row.addWidget(page_title("Web 服务", C["scene_video"]))
        title_row.addStretch()
        layout.addLayout(title_row)

        desc = QLabel("启动后局域网内任意设备浏览器访问媒体库")
        desc.setStyleSheet(f"color: {C['muted']}; font-size: 12px; background: transparent;")
        layout.addWidget(desc)

        # ── 状态卡片（毛玻璃） ──
        status_card = GlassFrame(border_color=C["scene_video"])
        card_layout = QVBoxLayout(status_card)
        card_layout.setSpacing(8)

        status_row = QHBoxLayout()
        self._status_dot = QLabel()
        self._status_dot.setFixedSize(12, 12)
        self._status_dot.setStyleSheet(
            f"background-color: {C['muted']}; border-radius: 6px;")
        self._dot_glow = QGraphicsDropShadowEffect(self._status_dot)
        self._dot_glow.setBlurRadius(12)
        self._dot_glow.setColor(QColor(C["muted"]))
        self._dot_glow.setOffset(0, 0)
        self._dot_glow.setEnabled(False)
        self._status_dot.setGraphicsEffect(self._dot_glow)
        status_row.addWidget(self._status_dot)

        self._status_text = QLabel("服务未启动")
        self._status_text.setStyleSheet(
            f"color: {C['muted']}; font-size: 14px; font-weight: 500; background: transparent;")
        status_row.addWidget(self._status_text)
        status_row.addStretch()
        card_layout.addLayout(status_row)

        self._url_text = QLabel("")
        self._url_text.setStyleSheet(f"color: {C['muted']}; font-size: 12px; background: transparent;")
        self._url_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        card_layout.addWidget(self._url_text)

        lan = QLabel("局域网: http://你的电脑IP:8000")
        lan.setStyleSheet(f"color: {C['text_dim']}; font-size: 11px; background: transparent;")
        card_layout.addWidget(lan)

        layout.addWidget(status_card)

        # ── 在线设备 ──
        dev_title = QLabel("在线设备")
        dev_title.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {C['text']}; background: transparent;")
        layout.addWidget(dev_title)

        self._device_list = QListWidget()
        self._device_list.setMaximumHeight(140)
        self._device_list.setStyleSheet(f"""
            QListWidget {{
                background: {C['card']}; border: 1px solid {C['border']};
                border-radius: 6px; color: {C['text_dim']}; font-size: 11px;
            }}
            QListWidget::item {{ padding: 4px 8px; }}
        """)
        layout.addWidget(self._device_list)

        # 测速按钮行
        speed_row = QHBoxLayout()
        speed_row.setSpacing(8)
        self._speed_btn = styled_button("⚡ 测速 (10s平均)", small=True)
        self._speed_btn.clicked.connect(self._speed_test)
        speed_row.addWidget(self._speed_btn)
        self._speed_label = QLabel("")
        self._speed_label.setStyleSheet(f"color: {C['text_dim']}; font-size: 11px; background: transparent;")
        speed_row.addWidget(self._speed_label)
        speed_row.addStretch()
        layout.addLayout(speed_row)

        self._device_timer = QTimer(self)
        self._device_timer.timeout.connect(self._poll_devices)
        self._device_timer.start(10000)
        self._poll_devices()

        # 页面销毁时安全清理
        self.destroyed.connect(self._cleanup)

        # ── 按钮行 ──
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        start_btn = styled_button("启动服务", scene="video", glow=True)
        start_btn.clicked.connect(self._start)
        btn_row.addWidget(start_btn)

        stop_btn = styled_button("停止服务", danger=True)
        stop_btn.clicked.connect(self._stop)
        btn_row.addWidget(stop_btn)

        open_btn = QPushButton("打开浏览器")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C['text']};
                border: 1px solid {C['border']}; border-radius: 6px;
                padding: 6px 16px; font-size: 13px;
            }}
            QPushButton:hover {{ border-color: {C['scene_video']}; color: {C['scene_video']}; }}
        """)
        open_btn.clicked.connect(lambda: os.startfile("http://localhost:8000/"))
        btn_row.addWidget(open_btn)

        btn_row.addStretch()
        layout.addLayout(btn_row)

        layout.addSpacing(8)

        # ── 皮肤设置卡片（毛玻璃） ──
        skin_card = GlassFrame()
        skin_layout = QVBoxLayout(skin_card)
        skin_layout.setSpacing(12)

        skin_title = QLabel("Web 外观")
        skin_title.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {C['text']}; background: transparent;")
        skin_layout.addWidget(skin_title)

        # 配色方案
        theme_row = QHBoxLayout()
        theme_label = QLabel("配色")
        theme_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px; background: transparent;")
        theme_row.addWidget(theme_label)

        self._theme_combo = StyledComboBox()
        self._theme_combo.addItems(["暗夜黑", "深海蓝", "墨绿", "暖棕", "浅灰"])
        self._theme_combo.setMinimumWidth(140)
        theme_row.addWidget(self._theme_combo)
        theme_row.addStretch()
        skin_layout.addLayout(theme_row)

        # 背景
        bg_row = QHBoxLayout()
        bg_label = QLabel("背景")
        bg_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px; background: transparent;")
        bg_row.addWidget(bg_label)

        self._bg_combo = StyledComboBox()
        self._bg_combo.addItems(["无", "渐变", "网点", "网格", "自定义图片"])
        bg_row.addWidget(self._bg_combo)
        bg_row.addStretch()
        skin_layout.addLayout(bg_row)

        # 自定义图片行
        self._img_widget = QWidget()
        self._img_widget.setStyleSheet("background: transparent;")
        img_row = QHBoxLayout(self._img_widget)
        img_row.setContentsMargins(0, 0, 0, 0)
        img_label = QLabel("图片")
        img_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px; background: transparent;")
        img_row.addWidget(img_label)

        self._img_path_label = QLabel("未选择")
        self._img_path_label.setStyleSheet(f"color: {C['muted']}; font-size: 11px; background: transparent;")
        img_row.addWidget(self._img_path_label)

        self._pick_img_btn = styled_button("选择图片...", small=True)
        self._pick_img_btn.clicked.connect(self._pick_bg_image)
        img_row.addWidget(self._pick_img_btn)
        img_row.addStretch()
        skin_layout.addWidget(self._img_widget)

        # 缩放模式
        fit_row = QHBoxLayout()
        fit_label = QLabel("缩放")
        fit_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px; background: transparent;")
        fit_row.addWidget(fit_label)
        self._fit_combo = StyledComboBox()
        self._fit_combo.addItems(["cover (裁剪填充)", "contain (完整显示)", "auto (原始大小)"])
        fit_row.addWidget(self._fit_combo)
        fit_row.addStretch()
        skin_layout.addLayout(fit_row)

        # 透明度
        op_row = QHBoxLayout()
        op_label = QLabel("透明度")
        op_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px; min-width: 40px; background: transparent;")
        op_row.addWidget(op_label)
        self._opacity_combo = StyledComboBox()
        self._opacity_combo.addItems(["10%", "15%", "20%", "25%", "30%", "40%", "50%"])
        op_row.addWidget(self._opacity_combo)
        op_row.addStretch()
        skin_layout.addLayout(op_row)

        layout.addWidget(skin_card)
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
            self._opacity_combo.setCurrentIndex(3)
        if saved_img:
            self._img_path_label.setText(os.path.basename(saved_img))
            self._img_path_label.setToolTip(saved_img)
        self._update_img_row()
        self._loading = False

        self._theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self._bg_combo.currentIndexChanged.connect(self._on_bg_changed)
        self._fit_combo.currentIndexChanged.connect(self._on_fit_changed)
        self._opacity_combo.currentIndexChanged.connect(self._on_opacity_changed)

    def _cleanup(self):
        """停止定时器，防止页面销毁后 timer 触发。"""
        if hasattr(self, '_device_timer'):
            self._device_timer.stop()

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
        from components.config import pick_files
        files = pick_files("选择背景图片",
                           filter_str="图片 (*.jpg *.jpeg *.png *.webp *.bmp *.gif)")
        if not files:
            return
        fp = files[0]

        size_mb = os.path.getsize(fp) / (1024 * 1024)
        warnings = []
        if size_mb > 5:
            warnings.append(f"文件较大（{size_mb:.1f} MB），网页加载可能较慢")
        if size_mb > 2:
            warnings.append("建议压缩到 2MB 以内以获得最佳体验")

        try:
            from PIL import Image
            img = Image.open(fp)
            w, h = img.size
            if w > 2560 or h > 1440:
                warnings.append(f"图片分辨率较高（{w}x{h}），建议不超过 2560x1440\n可能显示不全，可使用 cover 模式裁剪")
            img.close()
        except ImportError:
            pass

        if warnings:
            QMessageBox.warning(
                self, "背景图片提示",
                "⚠️ 该图片可能存在以下问题：\n\n" + "\n".join(f"• {w}" for w in warnings) +
                "\n\n图片仍可使用，但建议调整后重新选择。")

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

    def _poll_devices(self):
        """轮询 /api/devices 获取在线设备列表（异步，不阻塞 UI）。"""
        self._nam.get(QNetworkRequest(QUrl("http://localhost:8000/api/devices")))

    def _on_http_reply(self, reply: QNetworkReply):
        """HTTP 响应统一分发。"""
        path = reply.url().path()
        if path == "/api/devices":
            self._on_devices_reply(reply)
        elif path == "/api/ping":
            self._on_speed_ping_reply(reply)

    def _on_devices_reply(self, reply: QNetworkReply):
        """处理 /api/devices 响应。"""
        if reply.error() != QNetworkReply.NoError:
            if self._device_list.count() == 0:
                item = QListWidgetItem("服务未启动")
                item.setForeground(QColor(C["muted"]))
                self._device_list.addItem(item)
            reply.deleteLater()
            return
        try:
            data = json.loads(reply.readAll().data().decode("utf-8"))
            self._device_list.clear()
            if not data.get("devices"):
                item = QListWidgetItem("暂无设备连接")
                item.setForeground(QColor(C["muted"]))
                self._device_list.addItem(item)
            else:
                for d in data["devices"]:
                    rtt = d.get('rtt_ms', 0)
                    rtt_str = f"  延迟{rtt}ms" if rtt else ""
                    item = QListWidgetItem(f"{d['name']}  {d['ip']}  {d['last_seen']}s前{rtt_str}")
                    item.setForeground(QColor(C["accent"] if rtt < 50 else (C["warn"] if rtt < 150 else C["danger"])))
                    self._device_list.addItem(item)
        except Exception:
            if self._device_list.count() == 0:
                item = QListWidgetItem("服务未启动")
                item.setForeground(QColor(C["muted"]))
                self._device_list.addItem(item)
        reply.deleteLater()

    def _speed_test(self):
        """本地延时测试：10 次异步 ping 取平均（非阻塞）。"""
        self._speed_btn.setEnabled(False)
        self._speed_label.setText("测试中...")
        self._speed_results = []
        self._speed_ping_count = 0
        self._do_speed_ping()

    def _do_speed_ping(self):
        """发送一次异步 ping 请求。"""
        self._speed_ping_start = time.time()
        self._nam.get(QNetworkRequest(QUrl("http://localhost:8000/api/ping")))

    def _on_speed_ping_reply(self, reply: QNetworkReply):
        """处理单次 ping 响应。"""
        elapsed = (time.time() - self._speed_ping_start) * 1000
        if reply.error() == QNetworkReply.NoError:
            self._speed_results.append(elapsed)
        reply.deleteLater()

        self._speed_ping_count += 1
        if self._speed_ping_count < 10:
            QTimer.singleShot(1000, self._do_speed_ping)
        else:
            self._speed_btn.setEnabled(True)
            if self._speed_results:
                avg = sum(self._speed_results) / len(self._speed_results)
                self._speed_label.setText(
                    f"平均 {avg:.0f}ms  最大 {max(self._speed_results):.0f}ms  "
                    f"最小 {min(self._speed_results):.0f}ms  ({len(self._speed_results)}次)")
            else:
                self._speed_label.setText("测试失败")

    def _start(self):
        if getattr(sys, 'frozen', False):
            # frozen 模式：检测服务是否已在运行
            import socket
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if s.connect_ex(('127.0.0.1', 8000)) == 0:
                s.close()
                return  # main_all.py 已启动，端口已监听
            s.close()
            # 手动启动
            import uvicorn
            from components.server.app import app
            cfg = uvicorn.Config(app, host=os.environ.get("MV_HOST", "127.0.0.1"),
                                 port=8000, log_level="warning")
            self._uvicorn_srv = uvicorn.Server(cfg)
            self._server_thread = threading.Thread(
                target=self._uvicorn_srv.run, daemon=True)
            self._server_thread.start()
        else:
            if self._server and self._server.poll() is None:
                return
            # 清理旧的 log file handle
            if getattr(self, '_log_file', None):
                try:
                    self._log_file.close()
                except Exception:
                    pass
                self._log_file = None
            # 清理旧的僵尸子进程
            if self._server and self._server.poll() is not None:
                try:
                    self._server.wait(timeout=1)
                except Exception:
                    pass

            # ── 启动 FastAPI（端口 8000）──
            _root = os.path.dirname(os.path.dirname(__file__))
            server_py = os.path.join(_root, "server.py")
            from components.library import DATA_DIR
            log_file = os.path.join(DATA_DIR, "logs", "server.log")
            os.makedirs(os.path.dirname(log_file), exist_ok=True)
            log_fh = open(log_file, "a", encoding="utf-8")
            env = os.environ.copy()
            # 仅当 nginx 真正在运行时才启用 X-Accel；否则文件接口会返回空 body（破图方块）
            if _nginx_running():
                env["MV_NGINX"] = "1"
            else:
                env.pop("MV_NGINX", None)
            self._server = subprocess.Popen(
                [sys.executable, server_py],
                stdout=log_fh, stderr=log_fh, env=env)
            self._log_file = log_fh
        self._status_dot.setStyleSheet(
            f"background-color: {C['accent']}; border-radius: 6px;")
        self._dot_glow.setColor(QColor(C["accent"]))
        self._dot_glow.setEnabled(True)
        self._status_text.setText("运行中")
        self._status_text.setStyleSheet(
            f"color: {C['accent']}; font-size: 14px; font-weight: 500; background: transparent;")
        self._url_text.setText("http://localhost:8000/")
        self._url_text.setStyleSheet(f"color: {C['text']}; font-size: 12px; background: transparent;")

    def _stop(self):
        if getattr(sys, 'frozen', False):
            if self._uvicorn_srv:
                self._uvicorn_srv.should_exit = True
            if self._server_thread and self._server_thread.is_alive():
                self._server_thread.join(timeout=5)
            self._server_thread = None
            self._uvicorn_srv = None
        else:
            if self._server and self._server.poll() is None:
                self._server.terminate()
            if getattr(self, '_log_file', None):
                try: self._log_file.close()
                except Exception: pass
                self._log_file = None
        self._status_dot.setStyleSheet(
            f"background-color: {C['muted']}; border-radius: 6px;")
        self._dot_glow.setColor(QColor(C["muted"]))
        self._dot_glow.setEnabled(False)
        self._status_text.setText("服务未启动")
        self._status_text.setStyleSheet(
            f"color: {C['muted']}; font-size: 14px; font-weight: 500; background: transparent;")
        self._url_text.setText("")
        self._url_text.setStyleSheet(f"color: {C['muted']}; font-size: 12px; background: transparent;")
