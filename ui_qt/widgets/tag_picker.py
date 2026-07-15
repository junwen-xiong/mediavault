"""级联标签下拉选择器 — 支持3级(视频)和4级(图集)"""

from PySide6.QtWidgets import QHBoxLayout, QWidget
from PySide6.QtCore import Signal
from ui_qt.widgets.controls import StyledComboBox
from components.tagger import children
import json, os


class TagPicker(QWidget):
    """级联标签选择器。

    视频: 3级（lv1=喜好, lv2=类型, lv3=制作），lv4 自动判定
    图集: 4级（lv1=喜好, lv2=类型, lv3=子类, lv4=短/长）

    用法:
        picker = TagPicker(["喜欢","3D","漫画"], tree, levels=4)
        picker.tag_changed.connect(lambda lv, val: ...)
        picker.values() → ["喜欢","3D","漫画","短"]
    """

    tag_changed = Signal(int, str)  # level(0-3), value

    def __init__(self, selected: list = None, tree: dict = None,
                 levels: int = 3, parent=None):
        super().__init__(parent)
        self._tree = tree or {}
        self._levels = min(max(levels, 2), 4)
        selected = selected or []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        lv1_keys = list(self._tree.keys())
        v1 = selected[0] if len(selected) > 0 else (lv1_keys[0] if lv1_keys else "")
        v2 = selected[1] if len(selected) > 1 else ""
        v3 = selected[2] if len(selected) > 2 else ""
        v4 = selected[3] if len(selected) > 3 else ""

        self._lv1 = StyledComboBox()
        self._lv1.addItems(lv1_keys)
        self._lv1.setCurrentText(v1)
        self._lv1.setMinimumWidth(90)
        self._lv1.currentTextChanged.connect(lambda t: self._on_change(0, t))

        self._lv2 = StyledComboBox()
        self._lv2.setMinimumWidth(80)
        self._lv2.currentTextChanged.connect(lambda t: self._on_change(1, t))

        self._lv3 = StyledComboBox()
        self._lv3.setMinimumWidth(90)
        self._lv3.currentTextChanged.connect(lambda t: self._on_change(2, t))

        layout.addWidget(self._lv1)
        layout.addWidget(self._lv2)
        layout.addWidget(self._lv3)

        # 第四级（可选）
        self._lv4 = None
        if self._levels >= 4:
            self._lv4 = StyledComboBox()
            self._lv4.setMinimumWidth(60)
            self._lv4.currentTextChanged.connect(lambda t: self._on_change(3, t))
            layout.addWidget(self._lv4)

        # 初始化级联
        self._cascade(0, v1)
        if v2:
            self._lv2.setCurrentText(v2)
        if v3:
            self._lv3.setCurrentText(v3)
        if self._lv4 and v4:
            self._lv4.setCurrentText(v4)

    def values(self) -> list:
        result = [self._lv1.currentText(),
                  self._lv2.currentText(),
                  self._lv3.currentText()]
        if self._lv4:
            result.append(self._lv4.currentText())
        return result

    def set_values(self, tags: list):
        if len(tags) > 0 and tags[0]:
            self._lv1.setCurrentText(tags[0])
        if len(tags) > 1 and tags[1]:
            self._lv2.setCurrentText(tags[1])
        if len(tags) > 2 and tags[2]:
            self._lv3.setCurrentText(tags[2])
        if self._lv4 and len(tags) > 3 and tags[3]:
            self._lv4.setCurrentText(tags[3])

    def _on_change(self, level: int, value: str):
        self._cascade(level, value)
        self.tag_changed.emit(level, value)

    def _cascade(self, level: int, value: str):
        """从指定层级向下补全选项"""
        combos = [self._lv1, self._lv2, self._lv3]
        if self._lv4:
            combos.append(self._lv4)

        # 更新当前 level 以下的所有 combo
        for lv in range(level + 1, len(combos)):
            cb = combos[lv]
            cb.blockSignals(True)
            cb.clear()

            # 构建到当前 level 的路径
            path = [combos[i].currentText() for i in range(lv)]
            opts = children(self._tree, *path)
            cb.addItems(opts)

            cb.blockSignals(False)
            if cb.count() > 0:
                cb.setCurrentIndex(0)
