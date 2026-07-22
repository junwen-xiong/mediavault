"""设置弹窗 v3 — QDialog 实现"""

import os, json
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                                QPushButton, QLineEdit, QGroupBox,
                                QScrollArea, QWidget, QComboBox,
                                QMessageBox)
from PySide6.QtCore import Qt
from ui_qt.styles import C
from ui_qt.widgets.controls import StyledComboBox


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
    """统一设置弹窗 — 库管理 + 时长阈值 + 服务密码"""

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

        self._lib_status = QLabel(
            f"当前: {cur.get('name','')} ({cur['path']})" if cur.get('name') else "未打开任何库")
        self._lib_status.setStyleSheet(f"color: {C['accent'] if cur.get('name') else C['muted']}; font-size: 12px;")
        lib_layout.addWidget(self._lib_status)

        if libs:
            for lib in libs:
                is_cur = lib["id"] == cur["id"]
                marker = "●" if is_cur else "○"
                color = C['accent'] if is_cur else C['muted']
                lt = lib.get("type", "video")
                icon = "🎬" if lt == "video" else "🖼"
                row = QLabel(f"  {marker} {icon} {lib['id']} - {lib['name']}  ({lib['path']})")
                row.setStyleSheet(f"color: {color}; font-size: 11px;")
                lib_layout.addWidget(row)

        # ── 数据目录 ──
        data_row = QHBoxLayout()
        data_lbl = QLabel(f"数据目录: {library.DATA_DIR}")
        data_lbl.setStyleSheet(f"color: {C['muted']}; font-size: 11px;")
        data_lbl.setWordWrap(True)
        data_row.addWidget(data_lbl, 1)

        change_data_btn = QPushButton("更改...")
        change_data_btn.setFixedWidth(60)
        change_data_btn.setStyleSheet(
            "QPushButton { font-size: 11px; padding: 2px 8px; }")
        change_data_btn.clicked.connect(
            lambda: self._change_data_dir(data_lbl))
        data_row.addWidget(change_data_btn)
        lib_layout.addLayout(data_row)

        create_row = QHBoxLayout()
        self._name_field = QLineEdit()
        self._name_field.setPlaceholderText("库名(英文)")
        self._name_field.setFixedWidth(130)
        create_row.addWidget(self._name_field)

        create_btn = QPushButton("新建库")
        create_btn.clicked.connect(self._create_lib)
        create_row.addWidget(create_btn)
        create_row.addStretch()
        lib_layout.addLayout(create_row)

        main_layout.addWidget(lib_group)

        # ── 时长阈值 ──
        dur_group = QGroupBox("时长阈值（≤阈值=短, >阈值=长）")
        dur_layout = QVBoxLayout(dur_group)
        dur_layout.setSpacing(8)

        from components.tagger import load_duration, save_duration
        self._dur_config = load_duration()
        self._dur_fields = {}
        dur_row = QHBoxLayout()
        for pt, threshold in self._dur_config.items():
            val = str(threshold).replace("min", "")
            field = QLineEdit(val)
            field.setFixedWidth(80)
            field.setPlaceholderText(pt)
            self._dur_fields[pt] = field
            dur_row.addWidget(QLabel(pt))
            dur_row.addWidget(field)
        dur_row.addStretch()
        dur_layout.addLayout(dur_row)

        dur_btn_row = QHBoxLayout()
        self._dur_msg = QLabel("")
        self._dur_msg.setStyleSheet(f"font-size: 11px; color: {C['muted']};")
        save_dur_btn = QPushButton("保存时长配置")
        save_dur_btn.clicked.connect(self._save_dur)
        dur_btn_row.addWidget(save_dur_btn)
        dur_btn_row.addWidget(self._dur_msg)
        dur_btn_row.addStretch()
        dur_layout.addLayout(dur_btn_row)

        main_layout.addWidget(dur_group)

        # ── 图集张数阈值 ──
        img_group = QGroupBox("图集张数阈值（≤阈值=短, >阈值=长）")
        img_layout = QVBoxLayout(img_group)
        img_layout.setSpacing(8)

        from components.tagger import load_image_scale, save_image_scale
        self._img_scale_config = load_image_scale()
        self._img_scale_fields = {}
        img_row = QHBoxLayout()
        for cat, threshold in self._img_scale_config.items():
            field = QLineEdit(str(threshold))
            field.setFixedWidth(60)
            field.setPlaceholderText(cat)
            self._img_scale_fields[cat] = field
            img_row.addWidget(QLabel(cat))
            img_row.addWidget(field)
        img_row.addStretch()
        img_layout.addLayout(img_row)

        img_btn_row = QHBoxLayout()
        self._img_scale_msg = QLabel("")
        self._img_scale_msg.setStyleSheet(f"font-size: 11px; color: {C['muted']};")
        save_img_btn = QPushButton("保存张数配置")
        save_img_btn.clicked.connect(self._save_img_scale)
        img_btn_row.addWidget(save_img_btn)
        img_btn_row.addWidget(self._img_scale_msg)
        img_btn_row.addStretch()
        img_layout.addLayout(img_btn_row)

        main_layout.addWidget(img_group)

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
        from PySide6.QtWidgets import QFileDialog
        from components import library
        d = QFileDialog.getExistingDirectory(self, "选择媒体存放目录")
        if not d:
            return
        name = self._name_field.text().strip() or os.path.basename(d.rstrip("/\\"))
        try:
            library.create(name, d)
            _save_pref("library_path", d)
            self.accept()
            SettingsDialog(self.parent()).exec()
        except ValueError as ex:
            self._lib_status.setText(str(ex))
            self._lib_status.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")

    def _save_dur(self):
        from components.tagger import save_duration
        for pt, f in self._dur_fields.items():
            try:
                self._dur_config[pt] = f"{int(f.text())}min"
            except ValueError:
                pass
        save_duration(self._dur_config)
        self._dur_msg.setText("已保存")
        self._dur_msg.setStyleSheet(f"color: {C['accent']}; font-size: 11px;")

    def _save_img_scale(self):
        from components.tagger import save_image_scale
        for cat, f in self._img_scale_fields.items():
            try:
                self._img_scale_config[cat] = int(f.text())
            except ValueError:
                pass
        save_image_scale(self._img_scale_config)
        self._img_scale_msg.setText("已保存")
        self._img_scale_msg.setStyleSheet(f"color: {C['accent']}; font-size: 11px;")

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
