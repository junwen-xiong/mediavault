"""来源选择器 — 按钮 + 路径标签，所有入库页面统一使用

用于选择文件/文件夹来源目录。点击按钮弹出目录选择对话框，
用户选择后自动更新标签文本并保存偏好。

使用场景:
    视频入库（选择视频来源目录）、图片入库（选择图集来源目录）

API:
    SourcePicker(label, pref_key, default_path, on_changed=None)
        .path() -> str                       — 当前路径
        .set_path(str)                      — 设置路径
        .setEnabled(bool)                   — 启用/禁用

信号:
    path_changed(str)  — 用户选择新路径后触发

示例:
    picker = SourcePicker("视频来源", "last_source_path")
    picker.path_changed.connect(lambda p: print(f"选择了: {p}"))
"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QLabel
from PySide6.QtCore import Signal, Qt
from components.config import pick_dir, get_pref
from ui.styles import C
import os


class SourcePicker(QWidget):
    """来源目录选择器 — 按钮 + 路径标签。

    点击按钮弹出目录选择器，自动从偏好加载初始路径
    并在选择后保存偏好。
    """

    path_changed = Signal(str)

    def __init__(self, label: str = "来源", pref_key: str = "",
                 default_path: str = "", parent=None):
        """创建来源选择器。

        Args:
            label: 按钮文本，如 "视频来源"、"图集来源"。
            pref_key: 偏好键名，用于自动加载/保存路径。
            default_path: 初始路径（为空时从 pref_key 读取）。
            parent: 父控件。
        """
        super().__init__(parent)
        self._pref_key = pref_key
        self._path = os.path.normpath(default_path or get_pref(pref_key, ""))
        if self._path == ".":
            self._path = ""

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignTop)

        self._btn = QPushButton(label)
        self._btn.clicked.connect(self._pick)
        layout.addWidget(self._btn)

        self._label = QLabel(self._path or "未选择")
        self._label.setStyleSheet(
            f"color: {'white' if self._path else '#5a6a7e'}; font-size: 12px;")
        layout.addWidget(self._label)

        layout.addStretch()

    def path(self) -> str:
        """返回当前选择的路径"""
        return self._path

    def set_path(self, path: str):
        """手动设置路径（不弹出对话框）"""
        self._path = os.path.normpath(path)
        self._label.setText(self._path)
        self._label.setStyleSheet(
            f"color: {'white' if self._path else '#5a6a7e'}; font-size: 12px;")

    def _pick(self):
        """弹出目录选择对话框"""
        d = pick_dir("选择目录", self._pref_key, self._path)
        if not d:
            return
        self._path = os.path.normpath(d)
        self._label.setText(self._path)
        self._label.setStyleSheet("color: white; font-size: 12px;")
        self.path_changed.emit(self._path)
