"""标签树编辑器 — 在设置中使用，让用户自定义 4 级标签体系

支持操作:
  - 添加一级标签(喜好级)
  - 添加二级标签(类型级)
  - 添加三级标签(子类级)
  - 删除标签(含子标签)

标签树存储在 config.json 的 tag_tree 字段，格式:
  {"喜欢": {"3D": {"漫画":true, "写真":true}, "2D":{}, "真人":{}}, ...}

UI 布局:
  ┌─ 标签树配置 ────────────────────────────────┐
  │  [喜欢] [✕]                                   │
  │    [3D] [✕]  → 漫画 写真 [+添加] [✕]          │
  │    [2D] [✕]  → [+添加子标签] [✕]              │
  │    [+添加]                                     │
  │  [无感] [✕]                                    │
  │  ...                                          │
  │  [+添加一级标签]                                │
  │  [保存] [状态]                                  │
  └───────────────────────────────────────────────┘
"""

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                                QPushButton, QLabel, QLineEdit,
                                QScrollArea)
from PySide6.QtCore import Signal
from ui_qt.styles import C
from components.tagger import add_tag, delete_tag


class TagTreeEditor(QWidget):
    """可编辑的标签树控件"""

    tree_saved = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tree: dict = {}
        self._pending_adds: dict = {}  # (parent_path) -> QLineEdit

        self._build_ui()

    def load_tree(self, tree: dict):
        """加载标签树并渲染"""
        self._tree = tree
        self._render()

    def get_tree(self) -> dict:
        return self._tree

    # ── UI 构建 ────────────────────────────────

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # 滚动区域
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: #0d1220;
                border: 1px solid {C['border']};
                border-radius: 8px;
            }}
        """)

        self._content = QWidget()
        self._content.setStyleSheet("background-color: transparent;")
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(12, 12, 12, 12)
        self._content_layout.setSpacing(6)
        self._content_layout.setAlignment(5)  # AlignTop

        self._scroll.setWidget(self._content)
        layout.addWidget(self._scroll, 1)

    # ── 渲染 ──────────────────────────────────

    def _render(self):
        self._clear_content()

        if not self._tree:
            self._content_layout.addWidget(QLabel("暂无标签，请添加"))

        # 按层级渲染：lv1 → lv2 → lv3
        for lv1 in list(self._tree.keys()):
            lv1_block = self._build_lv1_block(lv1)
            self._content_layout.addWidget(lv1_block)

        # 添加一级标签按钮
        add_lv1_btn = QPushButton("＋ 添加一级标签")
        add_lv1_btn.setStyleSheet(self._add_btn_style())
        add_lv1_btn.clicked.connect(lambda: self._show_add_input(()))
        self._content_layout.addWidget(add_lv1_btn)

        self._content_layout.addStretch()

    def _clear_content(self):
        while self._content_layout.count():
            item = self._content_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._pending_adds.clear()

    # ── 一级标签块 ────────────────────────────

    def _build_lv1_block(self, lv1: str) -> QWidget:
        """构建一级标签行: [标签名] [✕删除]"""
        block = QWidget()
        block.setStyleSheet(
            f"background-color: {C['card']}; border-radius: 6px; "
            f"border-left: 3px solid {C['accent']};")
        block_layout = QVBoxLayout(block)
        block_layout.setContentsMargins(10, 6, 10, 6)
        block_layout.setSpacing(4)

        # 一级标签头
        header = QHBoxLayout()

        lv1_btn = QPushButton(lv1)
        lv1_btn.setStyleSheet(self._tag_style(C['accent']))
        header.addWidget(lv1_btn)

        del_btn = QPushButton("✕")
        del_btn.setFixedSize(22, 22)
        del_btn.setToolTip(f"删除「{lv1}」及其所有子标签")
        del_btn.setStyleSheet(self._del_btn_style())
        del_btn.clicked.connect(lambda: self._delete_lv1(lv1))
        header.addWidget(del_btn)

        header.addStretch()
        block_layout.addLayout(header)

        # 二级标签
        lv2_dict = self._tree.get(lv1, {})
        lv2_layout = QVBoxLayout()
        lv2_layout.setContentsMargins(24, 2, 0, 2)
        lv2_layout.setSpacing(3)

        for lv2 in list(lv2_dict.keys()):
            lv2_row = self._build_lv2_row(lv1, lv2)
            lv2_layout.addWidget(lv2_row)

        # 添加二级标签
        add_lv2_btn = QPushButton("＋ 添加子类型")
        add_lv2_btn.setStyleSheet(self._add_btn_style())
        add_lv2_btn.clicked.connect(lambda: self._show_add_input((lv1,)))
        lv2_layout.addWidget(add_lv2_btn)

        block_layout.addLayout(lv2_layout)
        return block

    # ── 二级标签行 ─────────────────────────────

    def _build_lv2_row(self, lv1: str, lv2: str) -> QWidget:
        """构建二级标签行: [标签名] → lv3标签1 lv3标签2 [+添加] [✕删除]"""
        row = QWidget()
        row.setStyleSheet("background-color: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 2, 0, 2)
        row_layout.setSpacing(6)

        lv2_btn = QPushButton(lv2)
        lv2_btn.setStyleSheet(self._tag_style("#00b894"))
        row_layout.addWidget(lv2_btn)

        # 三级标签列表
        lv3_dict = self._tree.get(lv1, {}).get(lv2, {})
        for lv3 in list(lv3_dict.keys()):
            lv3_chip = QLabel(lv3)
            lv3_chip.setStyleSheet(
                f"color: #e9a040; font-size: 11px; "
                f"background-color: rgba(233,160,64,0.1); "
                f"border-radius: 4px; padding: 2px 6px;")
            row_layout.addWidget(lv3_chip)

            lv3_del = QPushButton("✕")
            lv3_del.setFixedSize(16, 16)
            lv3_del.setToolTip(f"删除「{lv3}」")
            lv3_del.setStyleSheet(
                "QPushButton { background: transparent; border: none; "
                "color: #5a6a7e; font-size: 9px; }"
                "QPushButton:hover { color: #e94560; }")
            lv3_del.clicked.connect(
                lambda checked, l1=lv1, l2=lv2, l3=lv3: self._delete_lv3(l1, l2, l3))
            row_layout.addWidget(lv3_del)

        # 添加三级标签
        add_lv3_btn = QPushButton("＋")
        add_lv3_btn.setFixedSize(24, 24)
        add_lv3_btn.setToolTip(f"在 {lv2} 下添加子分类")
        add_lv3_btn.setStyleSheet(self._add_btn_style())
        add_lv3_btn.clicked.connect(lambda: self._show_add_input((lv1, lv2)))
        row_layout.addWidget(add_lv3_btn)

        row_layout.addStretch()

        # 删除二级标签
        del_lv2_btn = QPushButton("✕")
        del_lv2_btn.setFixedSize(20, 20)
        del_lv2_btn.setToolTip(f"删除「{lv2}」及其子标签")
        del_lv2_btn.setStyleSheet(self._del_btn_style())
        del_lv2_btn.clicked.connect(lambda: self._delete_lv2(lv1, lv2))
        row_layout.addWidget(del_lv2_btn)

        return row

    # ── 添加标签弹窗 ───────────────────────────

    def _show_add_input(self, parent_path: tuple):
        """在指定路径下显示添加输入框"""
        key = parent_path

        # 如果已经有输入框在等待，先清理
        if key in self._pending_adds:
            self._pending_adds[key].deleteLater()
            del self._pending_adds[key]
            return

        level_names = {0: "一级标签", 1: "二级标签", 2: "三级标签"}
        level = len(parent_path)
        hint = level_names.get(level, "标签")

        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 4, 0, 4)
        row_layout.setSpacing(4)

        inp = QLineEdit()
        inp.setPlaceholderText(f"输入{ hint }名称后回车")
        inp.setFixedWidth(160)
        inp.setStyleSheet(f"""
            QLineEdit {{
                background-color: #0a0f18; color: white;
                border: 1px solid {C['accent']}; border-radius: 4px;
                padding: 4px 8px; font-size: 12px;
            }}
        """)
        inp.returnPressed.connect(lambda: self._do_add(parent_path, inp, row))
        row_layout.addWidget(inp)

        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet("""
            QPushButton { background: transparent; color: #5a6a7e;
            border: none; font-size: 11px; }
            QPushButton:hover { color: #e94560; }
        """)
        cancel_btn.clicked.connect(lambda: self._cancel_add(key, row))
        row_layout.addWidget(cancel_btn)
        row_layout.addStretch()

        # 插入到合适位置
        self._pending_adds[key] = inp

        # 找到插入位置：一级加在末尾，二级加在对应lv1块内
        if level == 0:
            # 一级：插在最后一个 lv1 块和 "+添加一级标签" 按钮之前
            idx = self._content_layout.count() - 2  # 减去 stretch 和 add_lv1 btn
            if idx < 0:
                idx = 0
            self._content_layout.insertWidget(idx, row)
        else:
            self._content_layout.addWidget(row)  # 简化：加在末尾
            self._render()  # 重新渲染让输入框出现在正确位置

        inp.setFocus()

    def _cancel_add(self, key: tuple, row: QWidget):
        self._pending_adds.pop(key, None)
        row.deleteLater()

    def _do_add(self, parent_path: tuple, inp: QLineEdit, row: QWidget):
        name = inp.text().strip()
        if not name:
            return
        add_tag(self._tree, parent_path, name)
        self._pending_adds.pop(parent_path, None)
        row.deleteLater()
        self._render()

    # ── 删除操作 ──────────────────────────────

    def _delete_lv1(self, lv1: str):
        delete_tag(self._tree, (lv1,))
        self._render()

    def _delete_lv2(self, lv1: str, lv2: str):
        delete_tag(self._tree, (lv1, lv2))
        self._render()

    def _delete_lv3(self, lv1: str, lv2: str, lv3: str):
        delete_tag(self._tree, (lv1, lv2, lv3))
        self._render()

    # ── 样式 ──────────────────────────────────

    def _tag_style(self, color: str) -> str:
        return f"""
            QPushButton {{
                background-color: rgba(0,0,0,0.2);
                color: {color}; font-weight: 600; font-size: 13px;
                border: none; border-radius: 4px;
                padding: 4px 12px;
            }}
            QPushButton:hover {{ background-color: rgba(255,255,255,0.05); }}
        """

    def _add_btn_style(self) -> str:
        return """
            QPushButton {
                background-color: transparent;
                color: #5a6a7e; font-size: 11px;
                border: 1px dashed #2a3a4a; border-radius: 4px;
                padding: 2px 8px;
            }
            QPushButton:hover {
                color: #00b894;
                border-color: #00b894;
            }
        """

    def _del_btn_style(self) -> str:
        return """
            QPushButton { background: transparent; border: none;
            color: #5a6a7e; font-size: 12px; }
            QPushButton:hover { color: #e94560; }
        """
