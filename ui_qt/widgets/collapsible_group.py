"""可折叠分组控件 — 所有列表页统一使用（替代 Flet 版 ui/components/collapsible_group.py）

生成一个带标题头 + 可折叠内容区的分组。点击标题上的箭头按钮切换展开/折叠。

使用场景:
    入库页（视频分组）、管理页、图片入库页等所有需要分组展示数据的页面。

API:
    CollapsibleGroup(header_widget, content_widget, expanded=True)
        .set_expanded(bool)   — 切换展开/折叠
        .is_expanded() -> bool

示例:
    header = QWidget()
    # ... add stuff to header ...
    content = QWidget()
    # ... add file rows to content ...
    group = CollapsibleGroup(header, content, expanded=True)
    parent_layout.addWidget(group)
"""

from PySide6.QtWidgets import QWidget, QVBoxLayout, QPushButton
from ui_qt.styles import C


class CollapsibleGroup(QWidget):
    """可折叠分组控件。

    与 Flet 版 collapsible_group() 函数不同，这是 Qt 原生的 QWidget，
    可直接 addWidget 到任何布局中，无需解包。
    """

    def __init__(self, header_widget: QWidget,
                 content_widget: QWidget, expanded: bool = True, parent=None):
        """创建可折叠分组。

        Args:
            header_widget: 标题头控件，内部会添加一个 ▼/▶ 箭头按钮。
                           标题头应包含分组名称、标签选择器等。
            content_widget: 内容控件，展开时显示在标题下方。
            expanded: 初始是否展开。
            parent: 父控件。
        """
        super().__init__(parent)
        self._expanded = expanded

        self.setStyleSheet(f"""
            CollapsibleGroup {{
                background-color: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 8px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header_widget.setStyleSheet("""
            background-color: transparent;
            border-top-left-radius: 8px;
            border-top-right-radius: 8px;
        """)
        layout.addWidget(header_widget)

        self._header = header_widget
        self._content = content_widget
        self._content.setStyleSheet("background-color: transparent;")
        self._content.setVisible(expanded)
        layout.addWidget(self._content)

    def set_expanded(self, expanded: bool):
        """切换展开/折叠状态。

        Args:
            expanded: True 展开，False 折叠。
        """
        self._expanded = expanded
        self._content.setVisible(expanded)
        # 更新箭头按钮
        for btn in self._header.findChildren(QPushButton):
            if btn.text() in ("▼", "▶"):
                btn.setText("▼" if expanded else "▶")
                break

    def is_expanded(self) -> bool:
        return self._expanded
