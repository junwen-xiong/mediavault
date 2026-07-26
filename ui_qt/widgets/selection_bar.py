"""
勾选模块 — CheckManager + SelectionBar + CheckCell，统一全选/取消/单选行为。

规则：全选只操作 set_filtered_ids() 传入的 ID 列表（搜索/筛选后的可见项），
     绝不对全量数据遍历。

用法：
    # 页面 init
    self._mgr = CheckManager()
    self._sel_bar = SelectionBar(self._mgr)
    self._sel_bar.selection_changed.connect(self._render)
    action_row.addWidget(self._sel_bar)

    # 页面 render
    visible_ids = [e["id"] for e in filtered_entries]
    self._sel_bar.set_filtered_ids(visible_ids)

    # 列表每行
    cb = CheckCell(self._mgr, entry["id"])
    row_layout.addWidget(cb)

    # 获取勾选项
    checked = [e for e in self._entries if self._mgr.is_checked(e["id"])]
"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QCheckBox
from PySide6.QtCore import Signal, QObject


class CheckManager(QObject):
    """勾选状态管理器。变更时发出 changed 信号。"""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._checks: dict[str, bool] = {}

    def is_checked(self, item_id: str) -> bool:
        return self._checks.get(item_id, False)

    def toggle(self, item_id: str, checked: bool):
        self._checks[item_id] = checked
        self.changed.emit()

    def toggle_all(self, ids: list[str], checked: bool):
        for iid in ids:
            self._checks[iid] = checked
        self.changed.emit()

    def checked_ids(self) -> list[str]:
        return [iid for iid, v in self._checks.items() if v]

    def checked_count(self) -> int:
        return sum(1 for v in self._checks.values() if v)

    def clear(self):
        self._checks.clear()


class CheckCell(QCheckBox):
    """单行勾选框 — 绑定 CheckManager，自动同步状态。"""

    def __init__(self, manager: CheckManager, item_id: str, text: str = "", parent=None):
        super().__init__(text, parent)
        self._mgr = manager
        self._item_id = item_id
        self.setChecked(manager.is_checked(item_id))
        self.stateChanged.connect(self._on_toggle)

    def _on_toggle(self, state: int):
        self._mgr.toggle(self._item_id, bool(state))

    def sync(self):
        """外部修改 mgr 后同步 UI 状态。"""
        self.blockSignals(True)
        self.setChecked(self._mgr.is_checked(self._item_id))
        self.blockSignals(False)


class SelectionBar(QWidget):
    """全选 / 取消 按钮栏。持有 CheckManager + 筛选 ID 列表。"""

    selection_changed = Signal()

    def __init__(self, manager: CheckManager = None, parent=None):
        super().__init__(parent)
        self._mgr = manager or CheckManager()
        self._filtered_ids: list[str] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        from ui_qt.styles import C
        border = C.get("border", "#1e2a3a")

        btn_css = (
            "QPushButton { background: transparent; border: 1px solid %s;"
            "border-radius: 4px; padding: 4px 12px; color: %s; font-size: 12px; }"
            "QPushButton:hover { border-color: %s; }"
        )
        text = C.get("text", "#ccd6e0")
        accent = C.get("accent", "#60a5fa")

        self._sel_all = QPushButton("全选")
        self._sel_all.setStyleSheet(btn_css % (border, text, accent))
        self._sel_all.clicked.connect(self._on_select_all)
        layout.addWidget(self._sel_all)

        self._desel_all = QPushButton("取消")
        self._desel_all.setStyleSheet(btn_css % (border, text, accent))
        self._desel_all.clicked.connect(self._on_deselect_all)
        layout.addWidget(self._desel_all)

    def set_filtered_ids(self, ids: list[str]):
        self._filtered_ids = list(ids)

    def _on_select_all(self):
        self._mgr.toggle_all(self._filtered_ids, True)
        self.selection_changed.emit()

    def _on_deselect_all(self):
        self._mgr.toggle_all(self._filtered_ids, False)
        self.selection_changed.emit()

    @property
    def manager(self) -> CheckManager:
        return self._mgr
