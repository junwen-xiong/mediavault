"""管理页面 — 浏览、搜索、筛选、修改媒体库记录标签

功能概述:
  1. 显示媒体库中所有记录的列表（分页，每页 100 条）
  2. 两种搜索/筛选模式：
     - 「文件名」模式：按文件名关键词模糊搜索
     - 「标签」模式：通过三级下拉框（喜好→类型→制作）筛选记录
  3. 单条记录标签编辑：打开级联标签选择弹窗，修改后自动更新数据库
     并移动文件到新的标签目录下
  4. 批量标签编辑：勾选多条记录后统一修改标签，自动重检测时长并移动文件

设计要点:
  - 数据直接从 SQLite 读取（通过 _connect()），不经过 core/database.py 的封装层
  - 每次修改标签后自动移动文件到 library/视频/<新标签>/ 目录下
  - 分页、全选/取消全选等基本操作
"""

import os, sys, json, shutil, flet as ft, logging

_log = logging.getLogger("manage")
from components.config import load_prefs, get_pref
from components.database.video import _connect
from components import library
from components.tagger import load_tree, load_duration
from ui.components.page_nav import PageNav, paginate
from ui.components.confirm_dialog import show_confirm, close_dialog
from ui.components.search_bar import search_mode_dd


class ManagePage(ft.Container):
    """媒体管理页面 — 浏览、搜索、修改标签、移动文件

    状态变量:
        _root (str): 媒体库根目录路径，从 prefs 加载
        _entries (list[dict]): 数据库所有记录，每项包含:
            id, path, hash, tags (JSON), tag1~tag4, duration_min, file_size, thumb
        _checks (dict[str, bool]): 记录 id → 勾选状态
        _page (int): 当前分页页码
        _tag_tree (dict): 三级标签树结构，从配置加载
        _dur_config (dict): 时长阈值配置

    UI 生命周期:
        __init__ → 构建 UI 控件
        did_mount → 初始化数据库连接 → 加载数据
        用户交互 → 筛选/搜索 → _load → _show
        修改标签 → _edit_tags / _batch_edit_tags → 更新 DB + 移动文件 → _load
    """

    PAGE_SIZE = 100  # 每页显示的记录数

    def __init__(self):
        """初始化管理页面：加载偏好设置、构建 UI 控件"""
        super().__init__(expand=True, padding=12)
        self._root = library.current()["path"]
        self._entries: list[dict] = []
        self._checks: dict[str, bool] = {}
        self._page = 0
        self._tag_tree: dict = {}
        self._dur_config: dict = {}
        self.content = self._build()

    def did_mount(self):
        """页面挂载回调：初始化数据库连接并加载数据

        在 Flet 页面首次显示时自动调用，确保数据库已就绪。
        """
        if self._root and os.path.isdir(self._root):
            self._init_config()
            self._load()

    # ── UI 构建 ─────────────────────────────────────────────

    def _build(self) -> ft.Column:
        """构建页面主布局

        包含: 标题、搜索/筛选行、操作按钮行、记录列表容器、分页导航行
        """
        self.st = ft.Text("", size=13, color="grey")
        self.lc = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO)

        # 搜索模式切换下拉框（文件名 / 标签）
        self.search_mode = search_mode_dd()
        self.search_mode.on_select = self._on_mode_change

        # 文件名搜索输入框
        self.search_field = ft.TextField(hint_text="搜索文件名...", width=250, text_size=14,
                                          on_change=self._on_search)
        # 标签筛选下拉框（初始隐藏，切换到「标签」模式时显示）
        self.ft_lv1 = ft.Dropdown(options=[], label="喜好", width=165, text_size=12,
                                   on_select=self._on_search, visible=False)
        self.ft_lv2 = ft.Dropdown(options=[], label="类型", width=165, text_size=12,
                                   on_select=self._on_search, visible=False)
        self.ft_lv3 = ft.Dropdown(options=[], label="制作", width=195, text_size=12,
                                   on_select=self._on_search, visible=False)

        self._page_nav = PageNav(on_change=lambda p: self._go(p))

        return ft.Column([
            ft.Text("媒体管理", size=24, weight=ft.FontWeight.BOLD, color="#e9a040"),
            ft.Row([
                self.search_mode, self.search_field,
                self.ft_lv1, self.ft_lv2, self.ft_lv3,
                ft.TextButton("清除", on_click=self._clear_filter),
            ], spacing=4),
            ft.Row([
                ft.TextButton("全选", on_click=lambda e: self._tg(True)),
                ft.TextButton("取消", on_click=lambda e: self._tg(False)),
                ft.FilledButton("批量改标签", on_click=self._batch_edit_tags),
            ], spacing=8),
            ft.Container(content=self.lc, expand=True, border_radius=8,
                         bgcolor="#0d1220", padding=8),
            ft.Row([self._page_nav.row, self.st]),
        ], spacing=6, expand=True)

    # ── 数据加载 ────────────────────────────────────────────

    def _init_config(self):
        """加载标签树和时长配置，填充筛选下拉框。"""
        self._tag_tree = load_tree()
        self._dur_config = load_duration()
        tree = self._tag_tree
        # 填充标签筛选下拉框：全部 + 各层级所有选项
        self.ft_lv1.options = [ft.dropdown.Option("全部")] + [ft.dropdown.Option(k) for k in tree.keys()]
        self.ft_lv1.value = "全部"
        # 收集所有二级和三级标签（跨一级标签去重）
        all_types = set(); all_methods = set()
        for types in tree.values():
            for t, methods in types.items():
                all_types.add(t)
                for m in methods: all_methods.add(m)
        self.ft_lv2.options = [ft.dropdown.Option("全部")] + [ft.dropdown.Option(k) for k in sorted(all_types)]
        self.ft_lv2.value = "全部"
        self.ft_lv3.options = [ft.dropdown.Option("全部")] + [ft.dropdown.Option(k) for k in sorted(all_methods)]
        self.ft_lv3.value = "全部"

    def _load(self):
        """从数据库加载所有记录"""
        from components.database.video import find
        rows, total = find(page=1, limit=999999, sort="newest")
        self._entries = rows
        _log.info("加载 %d 条记录", len(self._entries))
        for e in self._entries:
            if e["id"] not in self._checks:
                self._checks[e["id"]] = False
        self._show()

    # ── 筛选 ────────────────────────────────────────────────

    def _filtered(self) -> list[dict]:
        """根据当前搜索/筛选条件过滤记录

        两种模式:
          - 「文件名」: 按文件名关键词（大小写不敏感）模糊匹配
          - 「标签」: 按三个标签下拉框的值精确匹配数据库的 tag1/tag2/tag3 列

        Returns:
            list[dict]: 过滤后的记录列表
        """
        entries = self._entries
        mode = self.search_mode.value
        if mode == "文件名":
            kw = (self.search_field.value or "").strip().lower()
            if kw:
                entries = [e for e in entries if kw in os.path.basename(e["path"]).lower()]
        else:
            # 标签模式下，逐层筛选
            for lv, col in [(self.ft_lv1.value, "tag1"), (self.ft_lv2.value, "tag2"), (self.ft_lv3.value, "tag3")]:
                if lv and lv != "全部":
                    entries = [e for e in entries if (e.get(col) or "") == lv]
        return entries

    def _on_search(self, e=None):
        """搜索输入变更或标签筛选变更时的回调：重置到第一页并重新渲染"""
        self._page = 0; self._show()

    def _on_mode_change(self, e):
        """搜索模式切换回调：显示/隐藏对应的筛选控件

        「文件名」模式: 显示输入框，隐藏标签下拉
        「标签」模式: 隐藏输入框，显示标签下拉
        """
        mode = self.search_mode.value
        is_tag = mode == "标签"
        self.search_field.visible = not is_tag; self.search_field.update()
        self.ft_lv1.visible = is_tag; self.ft_lv1.update()
        self.ft_lv2.visible = is_tag; self.ft_lv2.update()
        self.ft_lv3.visible = is_tag; self.ft_lv3.update()

    def _clear_filter(self, e):
        """清除所有筛选条件：清空搜索框、重置标签下拉为「全部」、重置到第一页"""
        self.search_field.value = ""; self.search_field.update()
        self.ft_lv1.value = "全部"; self.ft_lv2.value = "全部"; self.ft_lv3.value = "全部"
        try: self.ft_lv1.update(); self.ft_lv2.update(); self.ft_lv3.update()
        except Exception: pass
        self._page = 0; self._show()

    # ── 渲染 ────────────────────────────────────────────────

    def _show(self):
        """渲染记录列表（分页）

        每行显示: 勾选框、文件名（文件不存在时标红）、标签、时长/大小、播放按钮、编辑按钮
        """
        self.lc.controls.clear()
        if not self._entries:
            self.lc.controls.append(ft.Text("库为空，请先入库", size=12, color="grey"))
            self.lc.update(); return

        entries = self._filtered()
        total = len(entries)
        total_pages = max(1, (total + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        if self._page >= total_pages: self._page = total_pages - 1
        page_entries, _ = paginate(entries, self._page)

        checked_cnt = sum(1 for e in entries if self._checks.get(e["id"]))
        kw = (self.search_field.value or "").strip()
        title = f"共 {len(self._entries)} 条"
        if kw: title += f" | 搜索: {total} 条"
        title += f" | 已选 {checked_cnt} | 第{self._page+1}/{total_pages}页"
        self.lc.controls.append(ft.Text(title, size=12, color="#8899aa"))

        for e in page_entries:
            tags = json.loads(e["tags"]) if e["tags"] else []
            tags_str = "/".join(tags) if tags else "未分类"
            dur = f"{e['duration_min']:.1f}min" if e.get("duration_min") else "?"
            sz = f"{e['file_size']/1024/1024:.1f}MB" if e.get("file_size") else "?"
            exists = os.path.exists(e["path"])
            color = None if exists else "#e94560"  # 文件失效标红
            fn = os.path.basename(e["path"])

            self.lc.controls.append(ft.Row([
                ft.Checkbox(value=self._checks.get(e["id"], False),
                            on_change=lambda ev, eid=e["id"]: self._checks.__setitem__(eid, ev.control.value)),
                ft.Text(fn, size=12, color=color, expand=True, max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS),
                ft.Text(tags_str, size=11, color="#e9a040", width=140),
                ft.Text(f"{dur} {sz}", size=10, color="grey", width=100),
                ft.IconButton(ft.Icons.PLAY_ARROW, icon_size=14, tooltip="播放",
                              on_click=lambda ev, p=e["path"]: os.startfile(p)),
                ft.TextButton("改", on_click=lambda ev, entry=e: self._edit_tags(entry),
                              style=ft.ButtonStyle(padding=ft.Padding.all(2))),
            ], spacing=2))

        self._page_nav.update(self._page, total_pages)
        self.st.value = f"共 {len(self._entries)} 条 | 筛选 {total} 条"; self.st.update()
        self.lc.update()

    def _tg(self, st: bool):
        """全选/取消全选所有记录

        Args:
            st: True=全选, False=取消全选
        """
        for e in self._entries:
            self._checks[e["id"]] = st
        self._show()

    def _go(self, p: int):
        """跳转到指定页码

        Args:
            p: 目标页码（从0开始）
        """
        self._page = p; self._show()

    # ── 标签编辑 ────────────────────────────────────────────

    def _edit_tags(self, entry: dict):
        """打开单个视频的标签编辑弹窗

        弹窗包含三级联动的标签下拉框，初始值回显当前标签。
        保存后自动更新数据库并移动文件到新标签目录。

        Args:
            entry: 视频记录 dict，包含 id, path, tags, tag1~tag4 等字段
        """
        tree = self._tag_tree
        tags = json.loads(entry["tags"]) if entry["tags"] else []

        # 构建三级下拉，初始值回显当前标签
        lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]
        lv1 = ft.Dropdown(options=lv1_opts, label="喜好", width=165, text_size=12,
                          value=tags[0] if len(tags) > 0 else (lv1_opts[0].key if lv1_opts else None),
                          on_select=lambda ev: _cascade())
        lv2 = ft.Dropdown(options=[], label="类型", width=135, text_size=12,
                          value=tags[1] if len(tags) > 1 else None,
                          on_select=lambda ev: _cascade_lv3())
        lv3 = ft.Dropdown(options=[], label="制作", width=195, text_size=12,
                          value=tags[2] if len(tags) > 2 else None)

        def _cascade():
            """一级标签变更时级联更新二级、三级下拉选项"""
            v1 = lv1.value
            types = tree.get(v1, {}) if v1 else {}
            lv2.options = [ft.dropdown.Option(k) for k in types.keys()]
            if lv2.value not in {o.key for o in lv2.options}:
                lv2.value = lv2.options[0].key if lv2.options else None
            _cascade_lv3()
            try: lv2.update(); lv3.update()
            except Exception: pass

        def _cascade_lv3():
            """二级标签变更时级联更新三级下拉选项"""
            v1, v2 = lv1.value, lv2.value
            methods = tree.get(v1, {}).get(v2, {}) if v1 and v2 else {}
            lv3.options = [ft.dropdown.Option(k) for k in methods.keys()]
            if lv3.value not in {o.key for o in lv3.options}:
                lv3.value = lv3.options[0].key if lv3.options else None

        _cascade()

        def apply():
            """保存新标签：更新数据库 + 移动文件到新目录"""
            new_tags = [v for v in [lv1.value, lv2.value, lv3.value] if v]
            # 保留原有的时长标签（tag4）
            if len(tags) > 3: new_tags.append(tags[3])
            conn = _connect()
            conn.execute("UPDATE videos SET tags=?, tag1=?, tag2=?, tag3=? WHERE id=?",
                        (json.dumps(new_tags, ensure_ascii=False),
                         new_tags[0] if len(new_tags) > 0 else "",
                         new_tags[1] if len(new_tags) > 1 else "",
                         new_tags[2] if len(new_tags) > 2 else "",
                         entry["id"]))
            conn.commit(); conn.close()
            close_dialog(self.page)
            # 将文件从原目录移动到新标签目录
            old_path = entry["path"]
            if old_path and os.path.exists(old_path) and new_tags:
                dest_dir = os.path.join(self._root, "视频", *new_tags)
                try:
                    os.makedirs(dest_dir, exist_ok=True)
                    fn = os.path.basename(old_path)
                    dst = os.path.join(dest_dir, fn)
                    if old_path != dst and not os.path.exists(dst):
                        shutil.move(old_path, dst)
                        conn2 = _connect()
                        conn2.execute("UPDATE videos SET path=? WHERE id=?", (dst, entry["id"]))
                        conn2.commit(); conn2.close()
                except OSError: pass
            self._load()
            self.st.value = "标签已更新"; self.st.color = "green"; self.st.update()

        dlg = ft.AlertDialog(
            title=ft.Text(f"改标签 — {os.path.basename(entry['path'])}"),
            content=ft.Column([
                ft.Row([lv1, lv2, lv3], spacing=8),
            ], spacing=12, width=400),
            actions=[ft.TextButton("取消", on_click=lambda ev: close_dialog(self.page)),
                    ft.FilledButton("保存", on_click=lambda ev: apply())],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    def _batch_edit_tags(self, e):
        """打开批量标签编辑弹窗 — 修改所有勾选记录的标签

        弹窗提供三级标签下拉框（非级联，独立选择所有可选值），
        应用时对每条记录:
          1. 重新检测视频时长，根据 duration_config 自动判定时长标签
          2. 更新数据库中的 tags/tag1~tag4 字段
          3. 将文件移动到新标签目录

        注意:
          批量修改时标签下拉不级联（直接展示所有可选项），
          因为不同记录的原有标签可能不同，级联无意义。
        """
        checked = [entry for entry in self._entries if self._checks.get(entry["id"])]
        if not checked:
            self.st.value = "请先勾选视频!"; self.st.color = "red"; self.st.update(); return

        tree = self._tag_tree
        # 构建所有可选标签列表（跨一级标签收集所有类型和制作方式）
        lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]
        all_types = set(); all_methods = set()
        for types in tree.values():
            for t, methods in types.items():
                all_types.add(t)
                for m in methods: all_methods.add(m)

        lv1 = ft.Dropdown(options=lv1_opts, label="喜好", width=180, text_size=12,
                          value=lv1_opts[0].key if lv1_opts else None)
        lv2 = ft.Dropdown(options=[ft.dropdown.Option(k) for k in sorted(all_types)],
                          label="类型", width=180, text_size=12)
        lv3 = ft.Dropdown(options=[ft.dropdown.Option(k) for k in sorted(all_methods)],
                          label="制作", width=210, text_size=12)

        def apply():
            """应用批量标签修改"""
            new_tags = [v for v in [lv1.value, lv2.value, lv3.value] if v]
            conn = _connect()
            dur_config = self._dur_config
            moved = 0
            for entry in checked:
                all_tags = list(new_tags)
                old_tags = json.loads(entry.get("tags") or "[]")
                # 保留原有的时长标签（tag4）
                if len(old_tags) > 3: all_tags.append(old_tags[3])
                # 重新检测视频时长并判定时长标签
                old_path = entry["path"]
                if old_path and os.path.exists(old_path):
                    try:
                        from components.video.scanner import get_video_duration
                        dur_min = get_video_duration(old_path)
                        if dur_min:
                            prod = new_tags[2] if len(new_tags) > 2 else "default"
                            threshold_str = dur_config.get(prod, dur_config.get("default", "3min"))
                            try: threshold = float(str(threshold_str).replace("min", ""))
                            except (ValueError, AttributeError): threshold = 3
                            dur_tag = "短" if dur_min <= threshold else "长"
                            if len(all_tags) > 3: all_tags[3] = dur_tag
                            else: all_tags.append(dur_tag)
                    except Exception: pass
                # 更新数据库
                conn.execute(
                    "UPDATE videos SET tags=?, tag1=?, tag2=?, tag3=?, tag4=? WHERE id=?",
                    (json.dumps(all_tags, ensure_ascii=False),
                     all_tags[0] if len(all_tags) > 0 else "",
                     all_tags[1] if len(all_tags) > 1 else "",
                     all_tags[2] if len(all_tags) > 2 else "",
                     all_tags[3] if len(all_tags) > 3 else "",
                     entry["id"]))
                # 移动文件到新标签目录
                if old_path and os.path.exists(old_path):
                    try:
                        dest_dir = os.path.join(self._root, "视频", *all_tags)
                        os.makedirs(dest_dir, exist_ok=True)
                        fn = os.path.basename(old_path)
                        dst = os.path.join(dest_dir, fn)
                        if old_path != dst and not os.path.exists(dst):
                            shutil.move(old_path, dst)
                            conn.execute("UPDATE videos SET path=? WHERE id=?", (dst, entry["id"]))
                            moved += 1
                    except OSError: pass
            conn.commit(); conn.close()
            close_dialog(self.page)
            self.st.value = f"已更新 {len(checked)} 个视频 (移动{moved})"
            self.st.color = "green"; self.st.update()
            self._load()

        dlg = ft.AlertDialog(
            title=ft.Text(f"批量改标签 ({len(checked)}个)"),
            content=ft.Row([lv1, lv2, lv3], spacing=12),
            actions=[ft.TextButton("取消", on_click=lambda ev: close_dialog(self.page)),
                    ft.FilledButton("应用", on_click=lambda ev: apply())],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()
