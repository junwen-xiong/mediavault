"""标签管理 — 增删改查 + 合并 + 统计 + 导入导出"""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from components.tag_manager import (
    create,
    delete,
    export_json,
    import_json,
    list_all,
    merge,
    stats,
    update,
)
from ui.styles import C
from ui.widgets.confirm_dialog import show_confirm

COLOR_PALETTE = [
    "#e17055", "#d63031", "#fd79a8", "#e84393", "#6c5ce7",
    "#0984e3", "#60a5fa", "#00b894", "#55efc4", "#fdcb6e",
    "#e9a040", "#ff7675", "#a29bfe", "#74b9ff", "#636e72", "#b2bec3",
]


class TagManagePage(QWidget):
    """标签管理页面 — 增删改查 + 合并 + 导入导出"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tags: list[dict] = []
        self._build_ui()
        # 延迟加载避免阻塞UI
        from PySide6.QtCore import QTimer
        QTimer.singleShot(50, self.refresh)

    def refresh(self):
        try:
            self._tags = list_all()
        except Exception as e:
            self._tags = []
            self._stats_label.setText(f"加载失败: {e}")
        self._render_table()
        self._render_stats()

    # ── UI 构建 ────────────────────────────────

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        # 标题栏
        title_row = QHBoxLayout()
        title = QLabel("🏷 标签管理")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #cdd6e0;")
        title_row.addWidget(title)
        title_row.addStretch()

        self._search = QLineEdit()
        self._search.setPlaceholderText("🔍 搜索标签...")
        self._search.setFixedWidth(200)
        self._search.setStyleSheet(f"""
            QLineEdit {{ background-color: {C['card']}; color: #cdd6e0;
            border: 1px solid {C['border']}; border-radius: 6px;
            padding: 6px 12px; font-size: 13px; }}
            QLineEdit:focus {{ border-color: {C['accent']}; }}
        """)
        self._search.textChanged.connect(self._render_table)
        title_row.addWidget(self._search)

        create_btn = QPushButton("＋ 新建标签")
        create_btn.setStyleSheet(self._accent_btn())
        create_btn.clicked.connect(self._create_tag)
        title_row.addWidget(create_btn)

        layout.addLayout(title_row)

        # 表格
        self._table = QTableWidget()
        self._table.setColumnCount(6)
        self._table.setHorizontalHeaderLabels(["标签名", "Slug", "颜色", "视频", "图集", "操作"])
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(False)
        self._table.setShowGrid(False)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Fixed)
        self._table.setColumnWidth(5, 130)
        self._table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {C['card']};
                border: 1px solid {C['border']};
                border-radius: 8px;
                gridline-color: transparent;
                alternate-background-color: rgba(255,255,255,0.03);
            }}
            QTableWidget::item {{
                padding: 6px 8px;
                color: #cdd6e0;
                font-size: 13px;
                background-color: transparent;
                border: none;
            }}
            QTableWidget::item:selected {{
                background-color: {C['accent']}33;
                color: #ffffff;
            }}
            QHeaderView::section {{
                background-color: #0d1220;
                color: #8899aa;
                border: none;
                padding: 8px;
                font-size: 11px;
                font-weight: 600;
                text-transform: uppercase;
            }}
            QTableCornerButton::section {{
                background-color: #0d1220;
                border: none;
            }}
        """)
        self._table.setAlternatingRowColors(True)
        layout.addWidget(self._table, 1)

        # 底部操作栏
        bottom = QHBoxLayout()
        bottom.setSpacing(8)

        merge_btn = QPushButton("🔄 合并标签")
        merge_btn.setToolTip("将一个标签合并到另一个")
        merge_btn.setStyleSheet(self._btn_style())
        merge_btn.clicked.connect(self._merge_tags)
        bottom.addWidget(merge_btn)

        export_btn = QPushButton("📤 导出")
        export_btn.setToolTip("导出标签到 JSON 文件")
        export_btn.setStyleSheet(self._btn_style())
        export_btn.clicked.connect(self._export_tags)
        bottom.addWidget(export_btn)

        import_btn = QPushButton("📥 导入")
        import_btn.setToolTip("从 JSON 文件导入标签")
        import_btn.setStyleSheet(self._btn_style())
        import_btn.clicked.connect(self._import_tags)
        bottom.addWidget(import_btn)

        bottom.addStretch()

        self._stats_label = QLabel()
        self._stats_label.setStyleSheet("color: #5a6a7e; font-size: 11px;")
        bottom.addWidget(self._stats_label)

        layout.addLayout(bottom)

    # ── 表格渲染 ──────────────────────────────

    def _render_table(self):
        filt = self._search.text().strip().lower()
        tags = self._tags
        if filt:
            tags = [t for t in tags if filt in t["name"].lower() or filt in t.get("slug", "").lower()]

        self._table.setRowCount(len(tags))
        for i, t in enumerate(tags):
            color = t.get("color", "#636e72")

            # 标签名
            name_item = QTableWidgetItem(t["name"])
            name_item.setForeground(QColor(color))
            font = name_item.font()
            font.setBold(True)
            name_item.setFont(font)
            self._table.setItem(i, 0, name_item)

            # Slug
            self._table.setItem(i, 1, QTableWidgetItem(t.get("slug", "")))

            # 颜色圆点
            color_item = QTableWidgetItem("●")
            color_item.setForeground(QColor(color))
            color_item.setTextAlignment(Qt.AlignCenter)
            color_item.setToolTip(color)
            self._table.setItem(i, 2, color_item)

            # 计数
            v_cnt = t.get("video_count", 0)
            a_cnt = t.get("album_count", 0)
            self._table.setItem(i, 3, QTableWidgetItem(str(v_cnt)))
            self._table.setItem(i, 4, QTableWidgetItem(str(a_cnt)))

            # 操作按钮
            btn_widget = QWidget()
            btn_layout = QHBoxLayout(btn_widget)
            btn_layout.setContentsMargins(0, 0, 0, 0)
            btn_layout.setSpacing(4)

            edit_btn = QPushButton("✎")
            edit_btn.setFixedSize(28, 24)
            edit_btn.setToolTip("编辑")
            edit_btn.setStyleSheet(self._icon_btn())
            # 细胞按钮用 pressed 信号（clicked 在 setCellWidget 内有信号重载 bug）
            edit_btn.pressed.connect(lambda tag=t: self._edit_tag(tag))
            btn_layout.addWidget(edit_btn)

            in_use = (v_cnt + a_cnt) > 0
            del_btn = QPushButton("✕")
            del_btn.setFixedSize(28, 24)
            del_btn.setToolTip(
                f"删除（{v_cnt + a_cnt}个素材使用中）" if in_use else "删除")
            del_btn.setStyleSheet(self._icon_btn_danger() if not in_use else
                "QPushButton { background: transparent; border: none; color: #e17055; font-size: 14px; font-weight: bold; }"
                "QPushButton:hover { color: #ff4444; }")
            del_btn.pressed.connect(lambda tag=t: self._delete_tag(tag))
            btn_layout.addWidget(del_btn)

            btn_layout.addStretch()
            self._table.setCellWidget(i, 5, btn_widget)

    def _render_stats(self):
        s = stats()
        self._stats_label.setText(
            f"共 {s['total']} 个 | 视频标签 {s['video_count']} 个 | 图集标签 {s['image_count']} 个")

    # ── 操作 ──────────────────────────────────

    def _create_tag(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("新建标签")
        dlg.setFixedSize(520, 280)
        dlg.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; border: 1px solid {C['border']}; border-radius: 10px; }}
            QLabel {{ color: #8899aa; font-size: 12px; }}
            QLineEdit {{ background-color: #0a0f18; color: white; border: 1px solid {C['border']}; border-radius: 4px; padding: 6px 10px; font-size: 13px; }}
        """)

        layout = QVBoxLayout(dlg)
        layout.setSpacing(8)
        layout.setContentsMargins(20, 20, 20, 16)

        layout.addWidget(QLabel("标签名："))
        name_inp = QLineEdit()
        name_inp.setPlaceholderText("中文标签名")
        layout.addWidget(name_inp)

        layout.addWidget(QLabel("Slug（留空自动生成）："))
        slug_inp = QLineEdit()
        slug_inp.setPlaceholderText("英文/拼音")
        layout.addWidget(slug_inp)

        layout.addWidget(QLabel("颜色："))
        color_grid = QHBoxLayout()
        color_grid.setSpacing(4)
        self._sel_color = COLOR_PALETTE[0]
        self._color_btns = []

        for clr in COLOR_PALETTE:  # 显示全部 16 色
            btn = QPushButton()
            btn.setFixedSize(24, 24)
            btn.setStyleSheet(
                f"background-color:{clr};border:2px solid transparent;border-radius:12px;")
            btn.clicked.connect(lambda checked, c=clr, b=btn: self._on_color_pick(c, b))
            color_grid.addWidget(btn)
            self._color_btns.append(btn)

        # 自定义取色器
        custom_btn = QPushButton("🎨")
        custom_btn.setFixedSize(28, 24)
        custom_btn.setToolTip("自定义颜色...")
        custom_btn.setStyleSheet(
            "background:transparent;border:1px dashed #5a6a7e;border-radius:4px;color:#8899aa;font-size:12px;")
        custom_btn.clicked.connect(self._pick_custom_color)
        color_grid.addWidget(custom_btn)
        self._custom_color_btn = custom_btn

        color_grid.addStretch()
        layout.addLayout(color_grid)

        layout.addSpacing(8)
        btn_layout = QHBoxLayout()
        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet(self._btn_style())
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)
        btn_layout.addStretch()
        ok_btn = QPushButton("创建")
        ok_btn.setStyleSheet(self._accent_btn())
        ok_btn.clicked.connect(dlg.accept)
        btn_layout.addWidget(ok_btn)
        layout.addLayout(btn_layout)

        name_inp.setFocus()
        if dlg.exec() == QDialog.DialogCode.Accepted:
            name = name_inp.text().strip()
            if name:
                create(name, slug_inp.text().strip(), self._sel_color, "")
                self.refresh()

    def _pick_custom_color(self):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self._sel_color), self, "选择颜色")
        if c.isValid():
            self._sel_color = c.name()
            # 取消所有预设选中
            for b in self._color_btns:
                b.setStyleSheet(b.styleSheet().replace("border:2px solid white;", "border:2px solid transparent;"))
            # 更新自定义按钮显示
            self._custom_color_btn.setStyleSheet(
                f"background-color:{self._sel_color};border:2px solid white;border-radius:4px;color:transparent;font-size:0px;")

    def _on_color_pick(self, color: str, btn: QPushButton):
        self._sel_color = color
        for b in self._color_btns:
            b.setStyleSheet(b.styleSheet().replace("border:2px solid white;", "border:2px solid transparent;"))
        btn.setStyleSheet(btn.styleSheet().replace("border:2px solid transparent;", "border:2px solid white;"))
        # 自定义按钮恢复默认样式
        self._custom_color_btn.setStyleSheet(
            "background:transparent;border:1px dashed #5a6a7e;border-radius:4px;color:#8899aa;font-size:12px;")

    def _edit_tag(self, tag: dict):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"编辑「{tag['name']}」")
        dlg.setFixedSize(520, 220)
        dlg.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; border: 1px solid {C['border']}; border-radius: 10px; }}
            QLabel {{ color: #8899aa; font-size: 12px; }}
            QLineEdit {{ background-color: #0a0f18; color: white; border: 1px solid {C['border']}; border-radius: 4px; padding: 6px 10px; font-size: 13px; }}
        """)

        layout = QVBoxLayout(dlg)
        layout.setSpacing(8)
        layout.setContentsMargins(20, 20, 20, 16)

        layout.addWidget(QLabel("Slug："))
        slug_inp = QLineEdit(tag.get("slug", ""))
        layout.addWidget(slug_inp)

        self._sel_color = tag.get("color", "#636e72")
        layout.addWidget(QLabel("颜色："))
        color_grid = QHBoxLayout()
        color_grid.setSpacing(4)
        self._color_btns = []
        for clr in COLOR_PALETTE:  # 显示全部 16 色
            btn = QPushButton()
            btn.setFixedSize(24, 24)
            border = "2px solid white" if clr == self._sel_color else "2px solid transparent"
            btn.setStyleSheet(f"background-color:{clr};border:{border};border-radius:12px;")
            btn.clicked.connect(lambda checked, c=clr, b=btn: self._on_color_pick(c, b))
            color_grid.addWidget(btn)
            self._color_btns.append(btn)

        # 自定义取色器
        custom_btn = QPushButton("🎨")
        custom_btn.setFixedSize(28, 24)
        custom_btn.setToolTip("自定义颜色...")
        custom_btn.setStyleSheet(
            "background:transparent;border:1px dashed #5a6a7e;border-radius:4px;color:#8899aa;font-size:12px;")
        custom_btn.clicked.connect(self._pick_custom_color)
        color_grid.addWidget(custom_btn)
        self._custom_color_btn = custom_btn

        color_grid.addStretch()
        layout.addLayout(color_grid)

        layout.addSpacing(8)
        btn_layout = QHBoxLayout()
        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet(self._btn_style())
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)
        btn_layout.addStretch()
        ok_btn = QPushButton("保存")
        ok_btn.setStyleSheet(self._accent_btn())
        ok_btn.clicked.connect(dlg.accept)
        btn_layout.addWidget(ok_btn)
        layout.addLayout(btn_layout)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            update(tag["id"], slug=slug_inp.text().strip(), color=self._sel_color)
            self.refresh()

    def _delete_tag(self, tag: dict):
        v_cnt = tag.get("video_count", 0)
        a_cnt = tag.get("album_count", 0)
        total = v_cnt + a_cnt

        if total > 0:
            QMessageBox.warning(
                self, "无法删除",
                f"「{tag['name']}」正在被 {v_cnt} 个视频、{a_cnt} 个图集使用，无法删除。\n\n"
                f"请先解除所有素材的标签关联，或使用「合并标签」将该标签合并到其他标签。")
            return

        def _do_delete():
            delete(tag["id"])
            self.refresh()
        show_confirm(self, "⚠ 删除标签",
                     f"确认删除「{tag['name']}」？此操作不可撤销。", _do_delete)

    def _merge_tags(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("合并标签")
        dlg.setFixedSize(380, 180)
        dlg.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; border: 1px solid {C['border']}; border-radius: 10px; }}
            QLabel {{ color: #8899aa; font-size: 12px; }}
        """)

        from ui.widgets.controls import StyledComboBox
        layout = QVBoxLayout(dlg)
        layout.setSpacing(10)
        layout.setContentsMargins(20, 20, 20, 16)

        layout.addWidget(QLabel("将旧标签合并到新标签（旧标签将被删除）："))
        names = [t["name"] for t in self._tags]

        layout.addWidget(QLabel("旧标签（源）："))
        old_cb = StyledComboBox()
        old_cb.addItems(names)
        layout.addWidget(old_cb)

        layout.addWidget(QLabel("新标签（目标）："))
        new_cb = StyledComboBox()
        new_cb.addItems(names)
        layout.addWidget(new_cb)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dlg.reject)
        btn_layout.addWidget(cancel_btn)
        ok_btn = QPushButton("执行合并")
        ok_btn.setStyleSheet(self._accent_btn())
        ok_btn.clicked.connect(dlg.accept)
        btn_layout.addWidget(ok_btn)
        layout.addLayout(btn_layout)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            old, new = old_cb.currentText(), new_cb.currentText()
            if old and new and old != new:
                merge(old, new)
                self.refresh()

    def _export_tags(self):
        fp, _ = QFileDialog.getSaveFileName(self, "导出标签", "tags_export.json", "JSON (*.json)")
        if not fp:
            return
        try:
            export_json(fp)
            self._stats_label.setText(f"已导出到 {os.path.basename(fp)}")
            self._stats_label.setStyleSheet("color: #00b894; font-size: 11px;")
        except Exception as e:
            self._stats_label.setText(f"导出失败: {e}")
            self._stats_label.setStyleSheet("color: red; font-size: 11px;")

    def _import_tags(self):
        fp, _ = QFileDialog.getOpenFileName(self, "导入标签", "", "JSON (*.json)")
        if not fp:
            return
        try:
            n = import_json(fp)
            self.refresh()
            self._stats_label.setText(f"已导入 {n} 个标签")
            self._stats_label.setStyleSheet("color: #00b894; font-size: 11px;")
        except Exception as e:
            self._stats_label.setText(f"导入失败: {e}")
            self._stats_label.setStyleSheet("color: red; font-size: 11px;")

    # ── 样式 ──────────────────────────────────

    def _accent_btn(self) -> str:
        return f"""
            QPushButton {{ background-color: {C['accent']}; color: #000;
            border: none; border-radius: 6px; padding: 6px 16px;
            font-size: 12px; font-weight: 600; }}
            QPushButton:hover {{ background-color: #00d4a0; }}
        """

    def _btn_style(self) -> str:
        return """
            QPushButton { background: rgba(255,255,255,0.03); color: #8899aa;
            border: 1px solid #2a3a4a; border-radius: 6px; padding: 6px 14px; font-size: 12px; }
            QPushButton:hover { color: #cdd6e0; border-color: #4a5a6a; }
        """

    def _icon_btn(self) -> str:
        return """
            QPushButton { background: transparent; border: none; color: #5a6a7e; font-size: 12px; }
            QPushButton:hover { color: #00b894; }
        """

    def _icon_btn_danger(self) -> str:
        return """
            QPushButton { background: transparent; border: none; color: #5a6a7e; font-size: 12px; }
            QPushButton:hover { color: #e94560; }
        """
