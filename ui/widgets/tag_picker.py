"""统一标签选择器 v4 — 按钮 + 弹出全标签面板 + 选中高亮 + 点击切换

公共组件，所有页面共用。

用法:
    picker = TagPicker(["喜欢","3D"])
    picker.tag_changed.connect(lambda: print(picker.values()))
    picker.values() → ["喜欢","3D"]
    picker.set_values(["写真"])
"""

from PySide6.QtWidgets import (QHBoxLayout, QVBoxLayout, QWidget, QPushButton,
                                QLabel, QLineEdit, QFrame, QScrollArea,
                                QDialog, QGridLayout, QSizePolicy, QApplication)
from PySide6.QtCore import Signal, Qt, QPoint, QTimer
from ui.styles import C


def _rgb(hex_color: str) -> str:
    """#e17055 → 225, 112, 85"""
    c = hex_color.lstrip("#")
    if len(c) == 6:
        return f"{int(c[0:2],16)}, {int(c[2:4],16)}, {int(c[4:6],16)}"
    return "255, 255, 255"


class TagPicker(QWidget):
    """统一标签选择器。

    显示为一个按钮，点击弹出全标签面板。
    已选标签高亮（实心），未选标签暗色（空心），点击切换。
    """

    tag_changed = Signal()

    def __init__(self, selected: list = None, tree: dict = None,
                 levels: int = 0, parent=None):
        super().__init__(parent)
        self._selected: list[str] = list(selected) if selected else []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._btn = QPushButton(self._btn_text())
        self._btn.setStyleSheet(f"""
            QPushButton {{
                background-color: rgba(255,255,255,0.04);
                color: #8899aa; font-size: 12px;
                border: 1px solid #2a3a4a; border-radius: 4px;
                padding: 4px 10px;
            }}
            QPushButton:hover {{
                border-color: {C['accent']}; color: {C['accent']};
            }}
        """)
        self._btn.clicked.connect(self._show_popup)
        layout.addWidget(self._btn)
        layout.addStretch()

    def values(self) -> list[str]:
        return list(self._selected)

    def set_values(self, tags: list):
        self._selected = list(tags) if tags else []
        self._btn.setText(self._btn_text())

    def _btn_text(self) -> str:
        n = len(self._selected)
        if n == 0:
            return "🏷 标签"
        return f"🏷 {n}个"

    def _show_popup(self):
        popup = _TagPopup(self._selected, self._btn, self)
        popup.tags_confirmed.connect(self._on_confirm)
        pos = self._btn.mapToGlobal(QPoint(0, self._btn.height() + 4))
        popup.move(pos)
        popup.show()

    def _on_confirm(self, tags: list[str]):
        self._selected = list(tags)
        self._btn.setText(self._btn_text())
        self.tag_changed.emit()


class _TagPopup(QFrame):
    """全标签弹出面板 — 搜索 + 标签网格 + 点击切换"""

    tags_confirmed = Signal(list)

    def __init__(self, selected: list[str], anchor=None, parent=None):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, False)
        self._selected = set(selected)
        self._all_tags: list[dict] = []
        self._tag_btns: dict[str, QPushButton] = {}

        self.setFixedSize(400, 360)
        self.setStyleSheet(f"""
            _TagPopup {{
                background-color: #121826;
                border: 1px solid {C['border']};
                border-radius: 10px;
            }}
        """)

        self._build_ui()
        self._load_tags()

    def focusOutEvent(self, event):
        pass  # 不自动关闭，由确定按钮关闭
    def changeEvent(self, event):
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.ActivationChange and not self.isActiveWindow():
            self.close()
        super().changeEvent(event)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        # 搜索
        self._search = QLineEdit()
        self._search.setPlaceholderText("🔍 搜索或输入新标签...")
        self._search.setStyleSheet(f"""
            QLineEdit {{ background-color: #0a0f18; color: white;
            border: 1px solid {C['border']}; border-radius: 6px;
            padding: 6px 10px; font-size: 13px; }}
            QLineEdit:focus {{ border-color: {C['accent']}; }}
        """)
        self._search.textChanged.connect(self._on_search)
        self._search.returnPressed.connect(self._create_tag)
        layout.addWidget(self._search)

        # 已选标签行
        self._selected_row = QHBoxLayout()
        self._selected_row.setSpacing(4)
        layout.addLayout(self._selected_row)

        # 标签滚动区
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self._grid_container = QWidget()
        self._grid_container.setStyleSheet("background: transparent;")
        self._grid = QGridLayout(self._grid_container)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(4)
        self._grid.setAlignment(Qt.AlignTop)

        self._scroll.setWidget(self._grid_container)
        layout.addWidget(self._scroll, 1)

        # 按钮
        btn_row = QHBoxLayout()
        self._hint = QLabel("")
        self._hint.setStyleSheet("color: #5a6a7e; font-size: 11px;")
        btn_row.addWidget(self._hint)
        btn_row.addStretch()
        ok_btn = QPushButton("确定")
        ok_btn.setStyleSheet(f"""
            QPushButton {{ background-color: {C['accent']}; color: #000;
            border: none; border-radius: 4px; padding: 5px 18px; font-size: 12px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #00d4a0; }}
        """)
        ok_btn.clicked.connect(lambda: self.tags_confirmed.emit(list(self._selected)))
        ok_btn.clicked.connect(self.close)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

    def _load_tags(self):
        try:
            from components.tag_manager import list_all
            self._all_tags = list_all()
        except Exception:
            self._all_tags = []
        self._render_grid()

    def _render_grid(self, filter_text: str = ""):
        vbar = self._scroll.verticalScrollBar()
        saved_scroll = vbar.value()

        self.setUpdatesEnabled(False)
        # 清空
        for i in reversed(range(self._grid.count())):
            w = self._grid.itemAt(i).widget()
            if w:
                w.deleteLater()
        self._tag_btns.clear()

        # 已选标签行
        while self._selected_row.count():
            item = self._selected_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for tag in sorted(self._selected):
            chip = QLabel(f" {tag} ×")
            chip.setStyleSheet(
                "color:#cdd6e0;font-size:12px;font-weight:600;"
                "background:rgba(0,184,148,0.15);border-radius:4px;padding:3px 8px;")
            self._selected_row.addWidget(chip)

        # 过滤
        filt = filter_text.strip().lower()
        tags = self._all_tags
        if filt:
            tags = [t for t in tags if filt in t["name"].lower() or filt in t.get("slug", "").lower()]

        # 网格布局，每行约 6 个
        cols = 5
        for i, t in enumerate(tags):
            name = t["name"]
            color = t.get("color", "#636e72")
            is_sel = name in self._selected

            btn = QPushButton(name)
            btn.setToolTip(f"点击{'取消' if is_sel else '选中'}{name}")
            btn.setStyleSheet(self._btn_style(name, color))
            btn.clicked.connect(lambda checked, n=name: self._toggle(n))
            self._tag_btns[name] = btn
            self._grid.addWidget(btn, i // cols, i % cols)

        self._hint.setText(f"共 {len(tags)} 个标签")
        self.setUpdatesEnabled(True)
        vbar.setValue(saved_scroll)

    def _btn_style(self, name: str, color: str) -> str:
        """生成单个标签按钮的 QSS。"""
        is_sel = name in self._selected
        if is_sel:
            return f"""
                QPushButton {{
                    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
                        stop:0 rgba({_rgb(color)}, 0.35),
                        stop:1 rgba({_rgb(color)}, 0.15));
                    color: #ffffff; font-size: 13px; font-weight: 700;
                    border: 1px solid rgba({_rgb(color)}, 0.5);
                    border-radius: 8px; padding: 6px 14px;
                }}
                QPushButton:hover {{
                    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
                        stop:0 rgba({_rgb(color)}, 0.5),
                        stop:1 rgba({_rgb(color)}, 0.25));
                }}
            """
        else:
            return f"""
                QPushButton {{
                    background: rgba(255,255,255,0.03);
                    color: #8899aa; font-size: 13px;
                    border: 1px solid rgba(255,255,255,0.06);
                    border-radius: 8px; padding: 6px 14px;
                }}
                QPushButton:hover {{
                    background: rgba(255,255,255,0.06);
                    border-color: rgba({_rgb(color)}, 0.25);
                    color: {color};
                }}
            """

    def _refresh_selected_row(self):
        """刷新已选标签行（增量更新，不重建网格）。"""
        while self._selected_row.count():
            item = self._selected_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for tag in sorted(self._selected):
            chip = QLabel(f" {tag} x")
            chip.setStyleSheet(
                "color:#cdd6e0;font-size:12px;font-weight:600;"
                "background:rgba(0,184,148,0.15);border-radius:4px;padding:3px 8px;")
            self._selected_row.addWidget(chip)

    def _toggle(self, name: str):
        if name in self._selected:
            self._selected.discard(name)
        else:
            self._selected.add(name)
        # 只更新被点击按钮的样式 + 已选标签行，不重建整个网格
        btn = self._tag_btns.get(name)
        if btn:
            color = ""
            for t in self._all_tags:
                if t["name"] == name:
                    color = t.get("color", "#636e72")
                    break
            btn.setStyleSheet(self._btn_style(name, color))
        self._refresh_selected_row()
        self._hint.setText(f"共 {len(self._all_tags)} 个标签")

    def _on_search(self, text: str):
        self._render_grid(text)

    def _create_tag(self):
        text = self._search.text().strip()
        if not text or text in self._selected:
            return
        # 检查是否已存在
        for t in self._all_tags:
            if t["name"] == text:
                self._selected.add(text)
                self._search.clear()
                self._render_grid()
                return
        # 确认创建
        dlg = QDialog(self)
        dlg.setWindowTitle("新建标签")
        dlg.setFixedSize(260, 100)
        dlg.setStyleSheet(f"QDialog {{ background-color: #121826; border: 1px solid {C['border']}; border-radius: 8px; }}")
        dl = QVBoxLayout(dlg)
        dl.addWidget(QLabel(f"创建新标签「{text}」？"))
        dl.addWidget(QLabel(""))
        br = QHBoxLayout()
        ok = QPushButton("创建")
        ok.setStyleSheet(f"QPushButton {{ background-color: {C['accent']}; color:#000; border:none; border-radius:4px; padding:5px 16px; font-weight:600; }}")
        ok.clicked.connect(dlg.accept)
        br.addWidget(ok)
        cancel = QPushButton("取消")
        cancel.setStyleSheet("QPushButton { background:transparent; color:#8899aa; border:1px solid #2a3a4a; border-radius:4px; padding:5px 16px; }")
        cancel.clicked.connect(dlg.reject)
        br.addWidget(cancel)
        dl.addLayout(br)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            from components.tag_manager import create
            create(text)
            self._selected.add(text)
            self._search.clear()
            self._load_tags()
