"""设置弹窗 — QDialog 实现，替代 main.py 中的 _show_settings"""

import os, json
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                                QPushButton, QLineEdit, QGroupBox,
                                QScrollArea, QWidget, QComboBox)
from PySide6.QtCore import Qt
from ui_qt.styles import C
from ui_qt.widgets.controls import StyledComboBox
from ui_qt.widgets.tag_tree_editor import TagTreeEditor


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

        # ── 关闭 ──
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        main_layout.addWidget(close_btn, alignment=Qt.AlignRight)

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
