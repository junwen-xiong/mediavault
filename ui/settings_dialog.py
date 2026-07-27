"""设置弹窗 v3 — QDialog 实现"""

import os, json
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                                QPushButton, QLineEdit, QGroupBox,
                                QScrollArea, QWidget, QComboBox,
                                QCheckBox, QMessageBox)
from PySide6.QtCore import Qt
from ui.styles import C
from ui.widgets.controls import StyledComboBox


PREFS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "prefs.json")


def _load_prefs() -> dict:
    try:
        with open(PREFS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_pref(key: str, value: str):
    prefs = _load_prefs()
    prefs[key] = value
    os.makedirs(os.path.dirname(PREFS), exist_ok=True)
    with open(PREFS, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)


class SettingsDialog(QDialog):
    """统一设置弹窗 — 库管理 + GPU增强 + 服务密码"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(520)
        self.setMaximumHeight(800)
        self.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(12)
        main_layout.setContentsMargins(20, 20, 20, 16)

        # ── 库管理 ──
        lib_group = QGroupBox("库管理")
        lib_layout = QVBoxLayout(lib_group)
        lib_layout.setSpacing(8)

        from components import library
        libs = library.list_all()
        cur = library.current()

        switch_row = QHBoxLayout()
        switch_lbl = QLabel("切换库:")
        switch_lbl.setStyleSheet(f"color: {C['text']}; font-size: 12px;")
        switch_row.addWidget(switch_lbl)

        self._lib_switcher = StyledComboBox()
        self._lib_switcher.setMinimumWidth(250)
        for lib in libs:
            self._lib_switcher.addItem(f"{lib['id']} — {lib['name']} （{lib['path']}）", lib["id"])
        idx = self._lib_switcher.findData(cur.get("id", ""))
        if idx >= 0:
            self._lib_switcher.setCurrentIndex(idx)
        self._lib_switcher.currentIndexChanged.connect(self._on_settings_lib_switch)
        switch_row.addWidget(self._lib_switcher, 1)
        lib_layout.addLayout(switch_row)

        data_row = QHBoxLayout()
        self._lib_status = QLabel(f"数据目录: {library.DATA_DIR}")
        self._lib_status.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        data_row.addWidget(self._lib_status, 1)
        switch_data_btn = QPushButton("切换目录")
        switch_data_btn.setFixedWidth(70)
        switch_data_btn.setStyleSheet("QPushButton { font-size: 11px; padding: 2px 6px; }")
        switch_data_btn.clicked.connect(self._switch_data_dir)
        data_row.addWidget(switch_data_btn)
        lib_layout.addLayout(data_row)

        create_row = QHBoxLayout()
        create_btn = QPushButton("新建库")
        create_btn.setStyleSheet(
            f"QPushButton {{ background: {C['accent']}; color: #000; "
            "border-radius: 4px; padding: 4px 14px; font-weight: bold; }")
        create_btn.clicked.connect(self._create_lib)
        create_row.addWidget(create_btn)
        create_row.addStretch()
        lib_layout.addLayout(create_row)

        main_layout.addWidget(lib_group)

        # ── GPU 视频增强 ──
        gpu_group = QGroupBox("GPU 视频增强（转码缓存时应用，需 NVIDIA 显卡）")
        gpu_layout = QVBoxLayout(gpu_group)
        gpu_layout.setSpacing(6)

        from components.config import GPU_ENHANCE_DEFAULTS, get_pref, save_pref
        saved = get_pref("gpu_enhance") or {}
        self._gpu_cfg = {**GPU_ENHANCE_DEFAULTS, **saved}

        self._gpu_enabled_cb = QCheckBox("启用 GPU 视频增强")
        self._gpu_enabled_cb.setChecked(self._gpu_cfg["enabled"])
        self._gpu_enabled_cb.toggled.connect(self._on_gpu_toggle)
        gpu_layout.addWidget(self._gpu_enabled_cb)

        hint = QLabel("    转码缓存时自动应用以下滤镜（不影响原片）")
        hint.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        gpu_layout.addWidget(hint)

        self._gpu_sharpen_cb = QCheckBox("锐化    提升画面清晰度")
        self._gpu_deband_cb  = QCheckBox("去色带  平滑天空/暗部渐变色块")
        self._gpu_denoise_cb = QCheckBox("去噪    减少颗粒噪点")
        self._gpu_old_cb     = QCheckBox("老番模式 强去噪+去块，适合老动画/老视频")
        self._gpu_fi_cb      = QCheckBox("补帧    24→60fps 更流畅（耗时长，慎用）")

        for cb in (self._gpu_sharpen_cb, self._gpu_deband_cb, self._gpu_denoise_cb,
                    self._gpu_old_cb, self._gpu_fi_cb):
            gpu_layout.addWidget(cb)

        self._gpu_sharpen_cb.setChecked(self._gpu_cfg["sharpen"])
        self._gpu_deband_cb.setChecked(self._gpu_cfg["deband"])
        self._gpu_denoise_cb.setChecked(self._gpu_cfg["denoise"])
        self._gpu_old_cb.setChecked(self._gpu_cfg["old_mode"])
        self._gpu_fi_cb.setChecked(self._gpu_cfg["frame_interp"])
        self._on_gpu_toggle(self._gpu_cfg["enabled"])

        save_gpu_btn = QPushButton("保存 GPU 设置")
        save_gpu_btn.clicked.connect(self._save_gpu)
        self._gpu_msg = QLabel("")
        self._gpu_msg.setStyleSheet(f"font-size: 11px; color: {C['muted']};")
        gpu_row = QHBoxLayout()
        gpu_row.addWidget(save_gpu_btn)
        gpu_row.addWidget(self._gpu_msg)
        gpu_row.addStretch()
        gpu_layout.addLayout(gpu_row)

        main_layout.addWidget(gpu_group)

        # ── 服务密码 ──
        pwd_group = QGroupBox("服务密码")
        pwd_layout = QVBoxLayout(pwd_group)
        pwd_layout.setSpacing(8)

        pwd_label = QLabel("Web 浏览器访问时的登录密码")
        pwd_label.setStyleSheet(f"color: {C['muted']}; font-size: 12px;")
        pwd_layout.addWidget(pwd_label)

        pwd_row = QHBoxLayout()
        self._pwd_field = QLineEdit(_load_prefs().get("server_password", "admin"))
        self._pwd_field.setEchoMode(QLineEdit.Password)
        self._pwd_field.setFixedWidth(200)
        pwd_row.addWidget(self._pwd_field)

        self._pwd_msg = QLabel("")
        self._pwd_msg.setStyleSheet(f"font-size: 11px;")
        save_pwd_btn = QPushButton("保存密码")
        save_pwd_btn.clicked.connect(self._save_pwd)
        pwd_row.addWidget(save_pwd_btn)
        pwd_row.addWidget(self._pwd_msg)
        pwd_row.addStretch()
        pwd_layout.addLayout(pwd_row)

        main_layout.addWidget(pwd_group)

        # ── 标签管理 ──
        tag_group = QGroupBox("标签管理")
        tag_layout = QVBoxLayout(tag_group)
        tag_layout.setSpacing(6)

        tag_hint = QLabel("标签为扁平多对多模型，素材可绑定任意数量标签")
        tag_hint.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        tag_layout.addWidget(tag_hint)

        tag_btn_row = QHBoxLayout()
        tag_btn_row.setSpacing(8)

        tag_list_btn = QPushButton("📋 管理标签")
        tag_list_btn.setToolTip("查看/编辑/删除标签（桌面端可删除标签本体）")
        tag_list_btn.clicked.connect(self._show_tag_manager)
        tag_btn_row.addWidget(tag_list_btn)

        tag_btn_row.addStretch()
        tag_layout.addLayout(tag_btn_row)
        main_layout.addWidget(tag_group)

        # ── 备份 ──
        backup_group = QGroupBox("数据备份")
        backup_layout = QVBoxLayout(backup_group)
        backup_layout.setSpacing(6)

        backup_hint = QLabel("将数据库完整导出为 video.json / image.json")
        backup_hint.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        backup_layout.addWidget(backup_hint)

        backup_btn_row = QHBoxLayout()
        backup_btn_row.setSpacing(8)

        export_btn = QPushButton("📤 导出备份")
        export_btn.setToolTip("导出 video.json + image.json 到库目录")
        export_btn.clicked.connect(self._export_backup)
        backup_btn_row.addWidget(export_btn)

        restore_btn = QPushButton("📥 恢复备份")
        restore_btn.setToolTip("从 video.json + image.json 恢复数据库")
        restore_btn.clicked.connect(self._restore_backup)
        backup_btn_row.addWidget(restore_btn)

        backup_btn_row.addStretch()
        backup_layout.addLayout(backup_btn_row)
        main_layout.addWidget(backup_group)

        self._backup_msg = QLabel("")
        self._backup_msg.setStyleSheet(f"font-size: 11px;")
        main_layout.addWidget(self._backup_msg)

        # ── 关闭 ──
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        main_layout.addWidget(close_btn, alignment=Qt.AlignRight)

    def _change_data_dir(self, label: QLabel):
        """更改数据库存储目录（需重启生效）。"""
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from components.library import DATA_DIR, save_data_dir

        path = QFileDialog.getExistingDirectory(
            self, "选择数据存储目录", DATA_DIR)
        if not path:
            return

        save_data_dir(path)
        label.setText(f"数据目录: {path}")
        QMessageBox.information(
            self, "已保存",
            f"数据目录已更改为:\n{path}\n\n重启应用后生效。")

    def _create_lib(self):
        from PySide6.QtWidgets import QFileDialog, QInputDialog
        from components import library

        # 第1步：选择媒体存放目录（HDD）
        media_dir = QFileDialog.getExistingDirectory(self, "第1步：选择媒体存放目录（HDD）")
        if not media_dir:
            return

        # 第2步：选择数据库存放目录（SSD），默认用当前 DATA_DIR
        from components.library import DATA_DIR
        data_dir = QFileDialog.getExistingDirectory(
            self, "第2步：选择数据库存放目录（SSD，用于.db/缩略图/日志）",
            DATA_DIR)
        if not data_dir:
            return

        # 3. 库名
        name, ok = QInputDialog.getText(
            self, "新建库", "库名：",
            text=os.path.basename(media_dir.rstrip("/\\")))
        if not ok or not name.strip():
            return

        try:
            # 如果改了 DATA_DIR，先保存
            if os.path.normpath(data_dir) != os.path.normpath(DATA_DIR):
                from components.library import save_data_dir
                save_data_dir(data_dir)
            library.create(name.strip(), media_dir)
            self.accept()
            SettingsDialog(self.parent()).exec()
        except ValueError as ex:
            self._lib_status.setText(str(ex))
            self._lib_status.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")

    def _switch_data_dir(self):
        """切换数据库存放目录——用于打开旧库或迁移数据。"""
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from components.library import DATA_DIR, save_data_dir

        path = QFileDialog.getExistingDirectory(
            self, "选择数据存储目录（需包含 dbN 子目录）", DATA_DIR)
        if not path:
            return

        # 校验目录是否包含有效数据库
        valid = False
        if os.path.isdir(path):
            for fn in os.listdir(path):
                d = os.path.join(path, fn)
                if fn.startswith("db") and os.path.isdir(d):
                    if os.path.exists(os.path.join(d, "video.db")) or \
                       os.path.exists(os.path.join(d, "image.db")):
                        valid = True
                        break
        if not valid:
            QMessageBox.warning(
                self, "无效目录",
                f"所选目录不包含任何数据库文件（dbN/video.db 或 dbN/image.db）\n\n请选择正确的数据目录。")
            return

        save_data_dir(path)
        QMessageBox.information(
            self, "已切换",
            f"数据目录已更改为:\n{path}\n\n点击确定后将重新加载库列表。")

        self.accept()
        SettingsDialog(self.parent()).exec()

    def _on_settings_lib_switch(self, index: int):
        lib_id = self._lib_switcher.currentData()
        if not lib_id:
            return
        from components import library
        if lib_id == library.current()["id"]:
            return
        from components.library import switch
        self._lib_switcher.setEnabled(False)
        switch(lib_id)
        _save_pref("last_library_id", lib_id)
        self._lib_switcher.setEnabled(True)
        self._lib_status.setText(f"数据目录: {library.DATA_DIR}")

    def _on_gpu_toggle(self, enabled):
        for cb in (self._gpu_sharpen_cb, self._gpu_deband_cb,
                    self._gpu_denoise_cb, self._gpu_old_cb, self._gpu_fi_cb):
            cb.setEnabled(enabled)

    def _save_gpu(self):
        from components.config import save_pref
        cfg = {
            "enabled": self._gpu_enabled_cb.isChecked(),
            "sharpen": self._gpu_sharpen_cb.isChecked(),
            "deband": self._gpu_deband_cb.isChecked(),
            "denoise": self._gpu_denoise_cb.isChecked(),
            "old_mode": self._gpu_old_cb.isChecked(),
            "frame_interp": self._gpu_fi_cb.isChecked(),
        }
        save_pref("gpu_enhance", cfg)
        self._gpu_msg.setText("已保存")
        self._gpu_msg.setStyleSheet(f"color: {C['accent']}; font-size: 11px;")

    def _save_pwd(self):
        _save_pref("server_password", self._pwd_field.text())
        self._pwd_msg.setText("已保存")
        self._pwd_msg.setStyleSheet(f"color: {C['accent']}; font-size: 11px;")

    def _export_backup(self):
        """导出 video.json + image.json"""
        try:
            from components.backup import dump_all
            dump_all()
            self._backup_msg.setText("已导出 video.json + image.json")
            self._backup_msg.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
        except Exception as e:
            self._backup_msg.setText(f"导出失败: {e}")
            self._backup_msg.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")

    def _restore_backup(self):
        """从 video.json + image.json 恢复数据库"""
        reply = QMessageBox.question(
            self, "确认恢复",
            "将从 video.json 和 image.json 恢复数据库。\n当前数据将被覆盖！\n\n确认恢复？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        try:
            from components.backup import restore_all
            from components import library
            lid = library.current_id()
            result = restore_all(lid)
            self._backup_msg.setText(
                f"已恢复: {result['video']} 视频, {result['image']} 图集")
            self._backup_msg.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
        except Exception as e:
            self._backup_msg.setText(f"恢复失败: {e}")
            self._backup_msg.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")

    def _show_tag_manager(self):
        """打开标签管理弹窗"""
        dlg = QDialog(self)
        dlg.setWindowTitle("标签管理")
        dlg.setMinimumSize(500, 400)
        dlg.setStyleSheet(f"QDialog {{ background-color: {C['bg']}; }}")

        layout = QVBoxLayout(dlg)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(4)

        from components.tagger import tag_list, tag_delete, tag_update

        tags = tag_list()
        for t in tags:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(4, 2, 4, 2)
            row_layout.setSpacing(8)

            color = t.get("color", "#636e72")
            icon = t.get("icon", "")
            count = t.get("count", 0)
            label = QLabel(f"{icon} {t['name']} ({count})" if icon else f"{t['name']} ({count})")
            label.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 600;")
            label.setMinimumWidth(180)
            row_layout.addWidget(label)

            slug_label = QLabel(t.get("slug", ""))
            slug_label.setStyleSheet("color: #5a6a7e; font-size: 10px;")
            row_layout.addWidget(slug_label)

            row_layout.addStretch()

            del_btn = QPushButton("✕")
            del_btn.setFixedSize(24, 24)
            del_btn.setToolTip(f"删除「{t['name']}」")
            del_btn.setStyleSheet(
                "QPushButton { background: transparent; border: none; color: #5a6a7e; }"
                "QPushButton:hover { color: #e94560; }")
            del_btn.clicked.connect(lambda checked, tid=t["id"]: self._do_delete_tag(tid, dlg))
            row_layout.addWidget(del_btn)

            content_layout.addWidget(row)

        content_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)

        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(dlg.accept)
        layout.addWidget(close_btn, alignment=Qt.AlignRight)

        dlg.exec()

    def _do_delete_tag(self, tag_id: int, parent_dlg: QDialog):
        from components.tagger import tag_delete
        reply = QMessageBox.question(
            self, "确认删除",
            "删除标签将从所有素材中移除该标签。\n此操作不可撤销！\n\n确认删除？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            tag_delete(tag_id)
            parent_dlg.accept()
            self._show_tag_manager()  # 刷新
