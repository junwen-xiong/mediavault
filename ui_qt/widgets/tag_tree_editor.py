"""标签树编辑器 v2 — 支持新格式标签树（slug/color/icon/children）

功能:
  - 增/删/重命名标签（任意深度）
  - 上下移动调整同级顺序
  - 颜色选择（12色预设调色板）
  - slug 编辑（自动生成 + 手动修改）
  - emoji 图标输入
  - 路径预览
  - 标签使用统计
  - 展开/折叠全部
  - 保存到 config.json

标签树格式:
  {"喜欢": {"slug":"like","color":"#00b894","icon":"❤️","children":{
    "3D": {"slug":"3d","color":"#60a5fa","icon":"🧊","children":{...}}
  }}}
"""

from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout,
                                QPushButton, QLabel, QLineEdit,
                                QScrollArea, QFrame, QDialog,
                                QGridLayout, QSizePolicy)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QFont
from ui_qt.styles import C
from components.tagger import (add_tag, delete_tag, rename_tag, move_tag,
                                update_tag_meta, children_nodes, tag_usage_stats,
                                _auto_slug, is_leaf)

# 预设调色板
COLOR_PALETTE = [
    "#e17055", "#d63031", "#fd79a8", "#e84393",
    "#6c5ce7", "#0984e3", "#60a5fa", "#00b894",
    "#55efc4", "#fdcb6e", "#e9a040", "#ff7675",
    "#a29bfe", "#74b9ff", "#636e72", "#b2bec3",
]


class ColorPickerPopup(QDialog):
    """简易颜色选择弹窗"""
    color_selected = Signal(str)

    def __init__(self, current_color: str, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setFixedSize(220, 150)
        self.setStyleSheet(f"background-color:#1a1f2e;border:1px solid {C['border']};border-radius:8px;")

        layout = QGridLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)

        for i, clr in enumerate(COLOR_PALETTE):
            btn = QPushButton()
            btn.setFixedSize(28, 28)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {clr};
                    border: 2px solid {'white' if clr == current_color else 'transparent'};
                    border-radius: 14px;
                }}
                QPushButton:hover {{ border: 2px solid #8899aa; }}
            """)
            btn.clicked.connect(lambda checked, c=clr: self._pick(c))
            layout.addWidget(btn, i // 8, i % 8)

    def _pick(self, color: str):
        self.color_selected.emit(color)
        self.accept()


class TagTreeEditor(QWidget):
    """可编辑的标签树控件 v2"""

    tree_saved = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tree: dict = {}
        self._stats: dict = {}
        self._expanded: set = set()  # 已展开的节点路径
        self._editing_path: tuple | None = None  # 正在重命名的节点

        self._build_ui()

    def load_tree(self, tree: dict):
        """加载标签树并渲染"""
        self._tree = tree
        self._load_stats()
        self._render()

    def get_tree(self) -> dict:
        return self._tree

    # ── UI 构建 ────────────────────────────────

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # 顶部工具栏
        toolbar = QHBoxLayout()
        self._expand_btn = QPushButton("⊕ 展开全部")
        self._expand_btn.setStyleSheet(self._toolbar_btn_style())
        self._expand_btn.clicked.connect(self._expand_all)
        toolbar.addWidget(self._expand_btn)

        self._collapse_btn = QPushButton("⊖ 折叠全部")
        self._collapse_btn.setStyleSheet(self._toolbar_btn_style())
        self._collapse_btn.clicked.connect(self._collapse_all)
        toolbar.addWidget(self._collapse_btn)

        toolbar.addStretch()

        self._path_label = QLabel("路径预览")
        self._path_label.setStyleSheet("color: #5a6a7e; font-size: 11px;")
        toolbar.addWidget(self._path_label)

        layout.addLayout(toolbar)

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
        self._content_layout.setAlignment(Qt.AlignTop)

        self._scroll.setWidget(self._content)
        layout.addWidget(self._scroll, 1)

    # ── 渲染 ──────────────────────────────────

    def _render(self):
        self._clear_content()

        if not self._tree:
            empty = QLabel("暂无标签，请添加")
            empty.setStyleSheet("color: #5a6a7e; font-size: 12px; padding: 12px;")
            self._content_layout.addWidget(empty)

        # 渲染一级标签
        for name, node in self._tree.items():
            block = self._build_node_block(name, node, (), 0)
            self._content_layout.addWidget(block)

        # 添加一级标签按钮
        add_root = QPushButton("＋ 添加一级标签")
        add_root.setStyleSheet(self._add_btn_style())
        add_root.clicked.connect(lambda: self._show_add_input(()))
        self._content_layout.addWidget(add_root)

        self._content_layout.addStretch()

    def _clear_content(self):
        while self._content_layout.count():
            item = self._content_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    # ── 节点块 ────────────────────────────────

    def _build_node_block(self, name: str, node: dict, parent_path: tuple,
                          depth: int) -> QWidget:
        """构建一个标签节点块（含元数据头部 + 子节点列表）。"""
        path = parent_path + (name,)
        slug = node.get("slug", "")
        color = node.get("color", "")
        icon = node.get("icon", "")
        children = node.get("children", {})
        is_expanded = path in self._expanded or depth < 1

        block = QWidget()
        border_color = color if color else C['border']
        block.setStyleSheet(
            f"background-color: {C['card']}; border-radius: 6px; "
            f"border-left: 3px solid {border_color}; "
            f"margin-left: {depth * 12}px;")
        block_layout = QVBoxLayout(block)
        block_layout.setContentsMargins(8, 4, 8, 4)
        block_layout.setSpacing(2)

        # ── 头部行 ──
        header = QHBoxLayout()
        header.setSpacing(4)

        # 展开/折叠按钮
        if children:
            toggle = QPushButton("▾" if is_expanded else "▸")
            toggle.setFixedSize(18, 18)
            toggle.setStyleSheet(
                "QPushButton { background: transparent; border: none; "
                "color: #667788; font-size: 10px; }"
                "QPushButton:hover { color: #cdd6e0; }")
            toggle.clicked.connect(lambda: self._toggle_expand(path))
            header.addWidget(toggle)
        else:
            spacer = QWidget()
            spacer.setFixedWidth(18)
            header.addWidget(spacer)

        # 颜色圆点
        color_dot = QPushButton()
        color_dot.setFixedSize(12, 12)
        dot_color = color or "#636e72"
        color_dot.setStyleSheet(
            f"QPushButton {{ background-color: {dot_color}; "
            f"border-radius: 6px; border: none; }}")
        color_dot.setToolTip("点击更换颜色")
        color_dot.clicked.connect(lambda: self._pick_color(path, color, dot_color))
        header.addWidget(color_dot)

        # 图标
        if icon:
            icon_label = QLabel(icon)
            icon_label.setFixedWidth(20)
            icon_label.setStyleSheet("background:transparent; font-size:13px;")
            header.addWidget(icon_label)

        # 标签名（可双击重命名）
        if self._editing_path == path:
            name_edit = QLineEdit(name)
            name_edit.setStyleSheet(f"""
                QLineEdit {{
                    background-color: #0a0f18; color: white;
                    border: 1px solid {C['accent']}; border-radius: 4px;
                    padding: 2px 6px; font-size: 13px; font-weight: 600;
                }}
            """)
            name_edit.setFixedWidth(120)
            name_edit.returnPressed.connect(
                lambda edit=name_edit, p=path: self._do_rename(p, edit))
            # 失焦时取消编辑
            name_edit.focusOutEvent_original = name_edit.focusOutEvent
            def _on_focus_out(event, p=path, edit=name_edit):
                self._editing_path = None
                self._render()
            name_edit.focusOutEvent = _on_focus_out
            header.addWidget(name_edit)
        else:
            usage = self._stats.get(name, {}).get("total", 0)
            usage_text = f" ({usage})" if usage > 0 else ""
            name_btn = QPushButton(f"{name}{usage_text}")
            name_btn.setStyleSheet(self._name_btn_style(color, depth))
            name_btn.setCursor(Qt.PointingHandCursor)
            name_btn.clicked.connect(lambda: self._start_rename(path))
            header.addWidget(name_btn)

        # slug 显示
        if depth > 0 and slug:
            slug_label = QLabel(f"/{slug}")
            slug_label.setStyleSheet(
                "color: #5a6a7e; font-size: 10px; background:transparent;")
            header.addWidget(slug_label)

        header.addStretch()

        # 元数据编辑按钮（小图标）
        edit_btn = QPushButton("✎")
        edit_btn.setFixedSize(22, 22)
        edit_btn.setToolTip("编辑元数据（slug/图标）")
        edit_btn.setStyleSheet(self._icon_btn_style())
        edit_btn.clicked.connect(lambda: self._edit_metadata(path))
        header.addWidget(edit_btn)

        # 上移
        up_btn = QPushButton("▲")
        up_btn.setFixedSize(22, 22)
        up_btn.setToolTip("上移")
        up_btn.setStyleSheet(self._icon_btn_style())
        up_btn.clicked.connect(lambda: self._move_tag(path, -1))
        header.addWidget(up_btn)

        # 下移
        down_btn = QPushButton("▼")
        down_btn.setFixedSize(22, 22)
        down_btn.setToolTip("下移")
        down_btn.setStyleSheet(self._icon_btn_style())
        down_btn.clicked.connect(lambda: self._move_tag(path, 1))
        header.addWidget(down_btn)

        # 删除
        del_btn = QPushButton("✕")
        del_btn.setFixedSize(22, 22)
        del_btn.setToolTip(f"删除「{name}」及其子标签")
        del_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; "
            "color: #5a6a7e; font-size: 12px; }"
            "QPushButton:hover { color: #e94560; }")
        del_btn.clicked.connect(lambda: self._delete_tag(path))
        header.addWidget(del_btn)

        block_layout.addLayout(header)

        # ── 子节点 ──
        if children and is_expanded:
            child_container = QWidget()
            child_container.setStyleSheet("background-color: transparent;")
            child_layout = QVBoxLayout(child_container)
            child_layout.setContentsMargins(0, 2, 0, 2)
            child_layout.setSpacing(3)

            for child_name, child_node in children.items():
                child_block = self._build_node_block(child_name, child_node, path, depth + 1)
                child_layout.addWidget(child_block)

            # 添加子标签
            add_child = QPushButton(f"＋ 添加子标签")
            add_child.setStyleSheet(self._add_btn_style())
            add_child.clicked.connect(lambda p=path: self._show_add_input(p))
            child_layout.addWidget(add_child)

            block_layout.addWidget(child_container)

        return block

    # ── 操作 ──────────────────────────────────

    def _start_rename(self, path: tuple):
        self._editing_path = path
        self._render()

    def _do_rename(self, path: tuple, edit: QLineEdit):
        new_name = edit.text().strip()
        self._editing_path = None
        if new_name and path[-1] != new_name:
            rename_tag(self._tree, path, new_name)
        self._render()

    def _delete_tag(self, path: tuple):
        delete_tag(self._tree, path)
        self._render()

    def _move_tag(self, path: tuple, direction: int):
        move_tag(self._tree, path, direction)
        self._render()

    def _toggle_expand(self, path: tuple):
        if path in self._expanded:
            self._expanded.discard(path)
        else:
            self._expanded.add(path)
        self._render()

    def _expand_all(self):
        def _add_all(nodes: dict, path_prefix: tuple):
            for name, node in nodes.items():
                p = path_prefix + (name,)
                if node.get("children"):
                    self._expanded.add(p)
                    _add_all(node["children"], p)
        _add_all(self._tree, ())
        self._render()

    def _collapse_all(self):
        self._expanded.clear()
        self._render()

    def _pick_color(self, path: tuple, current_color: str, source_btn):
        popup = ColorPickerPopup(current_color, source_btn)
        popup.color_selected.connect(lambda c: self._apply_color(path, c))
        # 定位弹窗在按钮下方
        pos = source_btn.mapToGlobal(source_btn.rect().bottomLeft())
        popup.move(pos)
        popup.exec()

    def _apply_color(self, path: tuple, color: str):
        update_tag_meta(self._tree, path, color=color)
        self._render()

    def _edit_metadata(self, path: tuple):
        """弹出元数据编辑弹窗（slug + icon）。"""
        node = self._get_node(path)
        if not node:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("编辑元数据")
        dlg.setFixedSize(320, 180)
        dlg.setStyleSheet(f"""
            QDialog {{ background-color: #121826; border: 1px solid {C['border']}; border-radius: 10px; }}
            QLabel {{ color: #8899aa; font-size: 12px; }}
            QLineEdit {{ background-color: #0a0f18; color: white; border: 1px solid {C['border']}; border-radius: 4px; padding: 4px 8px; font-size: 13px; }}
        """)

        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        # Slug
        layout.addWidget(QLabel("Slug（路径用，英文/拼音）："))
        slug_inp = QLineEdit(node.get("slug", ""))
        layout.addWidget(slug_inp)

        # Icon
        layout.addWidget(QLabel("图标（emoji）："))
        icon_inp = QLineEdit(node.get("icon", ""))
        icon_inp.setPlaceholderText("如 🤖")
        layout.addWidget(icon_inp)

        # 按钮
        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("确定")
        ok_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['accent']}; color: #000;
            border: none; border-radius: 4px; padding: 6px 20px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #00d4a0; }}
        """)
        ok_btn.clicked.connect(dlg.accept)
        btn_layout.addWidget(ok_btn)

        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet("""
            QPushButton { background: transparent; color: #8899aa; border: 1px solid #2a3a4a;
            border-radius: 4px; padding: 6px 20px; }
            QPushButton:hover { color: #cdd6e0; }
        """)
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            update_tag_meta(self._tree, path,
                            slug=slug_inp.text().strip(),
                            icon=icon_inp.text().strip())
            self._render()

    def _show_add_input(self, parent_path: tuple):
        """在指定路径下内联添加标签。"""
        name, ok = _get_text_input(self, f"添加{'子' if parent_path else '一级'}标签", "标签名")
        if ok and name.strip():
            slug = _auto_slug(name.strip())
            add_tag(self._tree, parent_path, name.strip(), slug=slug)
            # 自动展开父路径
            if parent_path:
                self._expanded.add(parent_path)
            self._render()

    # ── 辅助 ──────────────────────────────────

    def _get_node(self, path: tuple) -> dict | None:
        node = self._tree
        for name in path:
            if name not in node:
                return None
            node = node[name]
        return node

    def _load_stats(self):
        try:
            self._stats = tag_usage_stats()
        except Exception:
            self._stats = {}

    # ── 样式 ──────────────────────────────────

    def _toolbar_btn_style(self) -> str:
        return """
            QPushButton {
                background-color: rgba(255,255,255,0.03);
                color: #8899aa; font-size: 11px;
                border: 1px solid #2a3a4a; border-radius: 4px;
                padding: 4px 10px;
            }
            QPushButton:hover {
                color: #cdd6e0; border-color: #4a5a6a;
            }
        """

    def _name_btn_style(self, color: str, depth: int) -> str:
        text_color = color if color else ("#cdd6e0" if depth == 0 else "#e9a040")
        font_size = 13 if depth == 0 else 12
        return f"""
            QPushButton {{
                background-color: transparent;
                color: {text_color}; font-weight: 600; font-size: {font_size}px;
                border: none; padding: 2px 4px; text-align: left;
            }}
            QPushButton:hover {{ background-color: rgba(255,255,255,0.05); border-radius: 4px; }}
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
                color: #00b894; border-color: #00b894;
            }
        """

    def _icon_btn_style(self) -> str:
        return """
            QPushButton { background: transparent; border: none;
            color: #5a6a7e; font-size: 10px; }
            QPushButton:hover { color: #8899aa; }
        """


def _get_text_input(parent: QWidget, title: str, label: str) -> tuple[str, bool]:
    """简易文本输入弹窗。返回 (text, ok)"""
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setFixedSize(280, 120)
    dlg.setStyleSheet(f"""
        QDialog {{ background-color: #121826; border: 1px solid {C['border']}; border-radius: 10px; }}
        QLabel {{ color: #8899aa; font-size: 12px; }}
        QLineEdit {{ background-color: #0a0f18; color: white; border: 1px solid {C['border']}; border-radius: 4px; padding: 6px 10px; font-size: 14px; }}
    """)

    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(8)
    layout.addWidget(QLabel(label))
    inp = QLineEdit()
    layout.addWidget(inp)

    btn_layout = QHBoxLayout()
    ok_btn = QPushButton("确定")
    ok_btn.setStyleSheet(f"""
        QPushButton {{ background-color: {C['accent']}; color: #000;
        border: none; border-radius: 4px; padding: 6px 16px; font-weight: 600; }}
    """)
    ok_btn.clicked.connect(dlg.accept)
    btn_layout.addWidget(ok_btn)

    cancel_btn = QPushButton("取消")
    cancel_btn.setStyleSheet("""
        QPushButton { background: transparent; color: #8899aa; border: 1px solid #2a3a4a; border-radius: 4px; padding: 6px 16px; }
    """)
    cancel_btn.clicked.connect(dlg.reject)
    btn_layout.addWidget(cancel_btn)
    layout.addLayout(btn_layout)

    inp.setFocus()
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return inp.text(), True
    return "", False
