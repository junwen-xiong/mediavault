"""入库页面 — 将本地媒体文件扫描、查重、打标签后导入媒体库

工作流程:
  1. 用户选择库目录 (library_path) 和视频来源目录 (last_source_path)
  2. 点击「开始扫描」: 递归扫描来源目录下的视频/图片文件，
     对每个文件做 quick_hash 快速查重（与 DB 比对），
     将文件按来源目录分组，呈现在可折叠的分组列表中
  3. 用户可为每个分组或全局勾选文件打标签（喜好→类型→制作三级标签）
  4. 可选：按分组批量重命名（前缀+后缀），或单个文件重命名
  5. 点击「入库」: 多线程并行计算完整 hash + 截图 + 时长检测，
     根据 duration_config 自动判定时长标签（短/长），
     批内去重 + 库内去重，然后将文件移动到
     library/视频/<tag1>/<tag2>/<tag3>/ 目录下，
     最后写入数据库

设计要点:
  - 扫描阶段用 quick_hash（快速低精度哈希）做第一道去重提示
  - 入库阶段用完整 file_hash 做精确去重
  - 所有耗时操作（扫描、哈希、截图）通过 runner.run_long / runner.run
    在后台线程执行，避免阻塞 Flet UI
  - 文件路径统一通过 _norm() (os.path.normpath) 规范化
"""

import os, sys, json, shutil, asyncio, flet as ft, logging
from components.config import get_pref, save_pref

_log = logging.getLogger("import")
from components.task_runner import runner
from components.database.video import hashes_exist, _connect
from components import library
from components.tagger import load_tree, load_duration
from components.video.scanner import quick_hash, scan_videos
from components.video.ingest import ingest_files
from components.fileops import rename_file, batch_rename as fb_rename, compute_name
from ui.components.toolbar import list_toolbar
from ui.components.page_nav import PageNav, paginate
from ui.components.collapsible_group import collapsible_group
from ui.components.confirm_dialog import show_confirm, close_dialog
from ui.components.progress_dialog import ProgressDialog


def _norm(p: str) -> str:
    """规范化路径分隔符（统一使用 os.path.normpath）"""
    return os.path.normpath(p)


def _safe_size(fp: str) -> int:
    try: return os.path.getsize(fp)
    except OSError: return 0


class ImportPage(ft.Container):
    """入库页面 — 扫描来源目录 → 分组展示 → 打标签 → 重命名 → 入库

    状态变量:
        _root (str): 媒体库根目录路径，从 prefs 加载
        _src (str): 当前选中的来源目录路径
        _files (list[dict]): 扫描到的文件列表，每项包含:
            path (str): 文件完整路径
            size (int): 文件大小（字节）
            exists (bool): 是否已在库中
            maybe_dup (bool): quick_hash 是否与库中重复（仅标记，不阻止入库）
            match (str): 库中匹配文件的路径（用于显示）
            tags (list[str]): 三级标签 [喜好, 类型, 制作]
            hash (str): 完整哈希（入库阶段填充）
            quick_hash (str): 快速哈希（入库阶段填充）
            thumb (str): 缩略图路径（入库阶段填充）
            duration_min (float): 视频时长（分钟，入库阶段填充）
        _checks (dict[str, bool]): 文件路径 → 勾选状态
        _groups (dict[str, list[int]]): 目录路径 → 该目录下的文件索引列表
        _expanded (set[str]): 当前展开的目录路径集合
        _page (int): 当前分页页码
        _tag_tree (dict): 三级标签树结构，从配置加载
        _dur_config (dict): 时长阈值配置，如 {"AI制作": "3min", ...}
        _db_ready (bool): 库目录是否已设置并可访问

    UI 生命周期:
        __init__ → 初始化状态 + 构建 UI 控件
        _scan → 扫描线程 → _build_groups → _show → 用户交互 →
        _run → 入库线程 → 完成
    """

    def __init__(self):
        """初始化入库页面：加载偏好设置、连接数据库、构建 UI"""
        super().__init__(expand=True, padding=12)
        try:
            cur = library.current()
            self._root = cur.get("path", "")
            self._db_ready = bool(cur.get("id"))
            if not self._db_ready:
                _log.warning("入库页: 未加载任何库")
        except Exception as e:
            _log.error("入库页初始化失败: %s", e)
            self._root = ""
            self._db_ready = False

        self._src = _norm(get_pref("last_source_path") or "")
        self._files: list[dict] = []
        self._checks: dict[str, bool] = {}
        self._groups: dict[str, list[int]] = {}
        self._expanded: set[str] = set()
        self._page = 0
        try:
            self._tag_tree = load_tree()
            self._dur_config = load_duration()
        except Exception:
            self._tag_tree = {}
            self._dur_config = {}
        self.content = self._build()

    # ── UI 构建 ─────────────────────────────────────────────

    def _build(self) -> ft.Column:
        """构建页面主布局

        包含: 标题行、状态行、操作按钮行、文件列表容器、工具栏和分页导航行
        """
        # 状态文本控件
        cur = library.current()
        has_lib = bool(cur.get("id"))
        self.lib_status = ft.Text(
            f"库: {cur.get('name','')} ({cur.get('path','')})" if has_lib else "未打开任何库",
            size=12, color="white" if has_lib else "grey")
        self.src_status = ft.Text(self._src or "未选择", size=12,
                                   color="white" if self._src else "grey")
        self.st = ft.Text("", size=12, color="grey")
        self.lc = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO)
        self._page_nav = PageNav(on_change=lambda p: self._go(p))

        # 操作按钮
        self.scan_btn = ft.FilledButton("开始扫描", on_click=self._scan)
        self.tag_btn = ft.FilledButton("打标签", on_click=self._show_tag_dialog, visible=False)
        self.import_btn = ft.FilledButton("入库", on_click=self._run,
                            style=ft.ButtonStyle(bgcolor="#D32F2F", color="white"), visible=False)

        # 全选/取消工具栏
        self._tb = list_toolbar(
            on_select_all=lambda: self._toggle(True),
            on_deselect_all=lambda: self._toggle(False),
        )

        return ft.Column([
            ft.Text("入库", size=24, weight=ft.FontWeight.BOLD, color="#00b894"),
            ft.Row([self.lib_status], spacing=8),
            ft.Row([
                ft.FilledButton("视频来源", on_click=self._pick_src),
                self.src_status,
                self.scan_btn, self.tag_btn, self.import_btn,
            ], spacing=8, wrap=True),
            ft.Container(content=self.lc, expand=True, border_radius=8,
                         bgcolor="#0d1220", padding=8),
            ft.Row([self._tb, self._page_nav.row, self.st]),
        ], spacing=6, expand=True)

    # ── 选择来源 ────────────────────────────────────────────

    def _pick_src(self, e):
        """打开系统文件夹选择对话框"""
        from tkinter import Tk, filedialog
        root = Tk()
        root.withdraw()
        root.attributes('-topmost', True)  # 确保弹窗在最前
        d = filedialog.askdirectory(title="选择视频来源", parent=root)
        root.destroy()
        if not d: return
        self._src = _norm(d)
        self.src_status.value = self._src; self.src_status.color = "white"
        self.src_status.update()
        save_pref("last_source_path", self._src)

    # ── 扫描 ────────────────────────────────────────────────

    def _scan(self, e):
        """线程池并行扫描：① 收集文件列表 → ② 并行 quick_hash → ③ DB 批量查重"""
        if not self._src:
            _log.warning("扫描: 未选择视频来源")
            self.st.value = "请先选择视频来源!"; self.st.color = "red"; self.st.update(); return
        if not library.current().get("id"):
            _log.warning("扫描: 库未加载 (current=%s)", library.current())
            self.st.value = "请先在设置中创建或选择一个库!"; self.st.color = "red"; self.st.update(); return

        self._files = []; self._checks.clear(); self._expanded.clear()
        self.tag_btn.visible = False; self.import_btn.visible = False
        self.tag_btn.update(); self.import_btn.update()
        self.st.value = "扫描中..."; self.st.color = "grey"; self.st.update()

        # ① 收集文件列表（主线程，os.walk 很快）
        fps = scan_videos(self._src)
        total = len(fps)
        if total == 0:
            self.st.value = "未找到任何媒体文件"; self.st.color = "grey"; self.st.update(); return
        _log.info("scan: %d files found, starting thread pool", total)

        # ② 线程池并行 quick_hash（runner.run 用 ThreadPoolExecutor）
        def _hash_one(fp):
            return {"path": fp, "qh": quick_hash(fp),
                    "size": _safe_size(fp), "exists": False,
                    "maybe_dup": False, "match": "",
                    "tags": ["无感", "3D", "AI制作"]}

        tasks = []
        for fp in fps:
            def _task(p=fp): return _hash_one(p)
            tasks.append(_task)

        results = []
        def on_progress(done_t, total_t, r):
            results.append(r)
            if done_t % 100 == 0 or done_t == total_t:
                self.st.value = f"查重 {done_t}/{total_t}"; self.st.update()

        def on_done(total_t, success):
            """③ DB 批量查重 → ④ 渲染"""
            qh_map = {}
            for f in results:
                if f["qh"]: qh_map.setdefault(f["qh"], []).append(f)

            dup_count = 0
            if qh_map:
                existing = hashes_exist(list(qh_map.keys()), column="quick_hash")
                if existing:
                    from components.database.video import _connect
                    conn = _connect()
                    ph = ','.join('?' * len(existing))
                    rows = conn.execute(
                        f"SELECT quick_hash, path FROM videos WHERE quick_hash IN ({ph})",
                        list(existing)).fetchall()
                    conn.close()
                    for qh, files_in_group in qh_map.items():
                        match = next((r[1] for r in rows if r[0] == qh), None)
                        if match:
                            for f in files_in_group:
                                f["maybe_dup"] = True; f["match"] = match
                                dup_count += 1

            self._files = results
            self._checks = {f["path"]: not f["exists"] for f in results}
            self._build_groups()
            self._page = 0; self._show()
            new_cnt = total - dup_count
            self.st.value = f"扫描: {total}文件, 新{new_cnt}, 重复{dup_count}"
            self.st.color = "green" if new_cnt > 0 else "grey"; self.st.update()
            has_new = any(not f["exists"] and self._checks.get(f["path"]) for f in results)
            self.tag_btn.visible = has_new; self.import_btn.visible = has_new
            self.tag_btn.update(); self.import_btn.update()
            _log.info("scan done: %d files, %d dup", total, dup_count)

        runner.run(tasks, on_progress=on_progress, on_done=on_done)

    # ── 分组 ────────────────────────────────────────────────

    def _build_groups(self):
        """按文件所在目录对 _files 进行分组

        将 _files 中的每个文件按 os.path.dirname 提取目录路径，
        建立 {目录路径: [文件索引列表]} 的映射，存入 _groups。
        """
        self._groups.clear()
        for i, f in enumerate(self._files):
            d = os.path.dirname(f["path"])
            self._groups.setdefault(d, []).append(i)

    # ── 渲染 ────────────────────────────────────────────────

    def _show(self):
        """渲染文件列表：分页显示可折叠的目录组

        每个目录组包含:
          - 组头部：目录名（相对来源路径）、新/旧文件计数、组级别标签下拉框、批量重命名按钮
          - 组内文件行：勾选框、文件名（颜色标识状态）、大小、操作按钮

        文件颜色标识:
          - 已入库: #667788（灰色）
          - 疑似重复: #e9a040（橙色）
          - 新文件: #00b894（绿色）

        每次渲染时重新从配置读取 tag_tree 和 dur_config（可能已通过设置更新）
        """
        self.lc.controls.clear()
        if not self._files:
            self.lc.controls.append(ft.Text("请选择库目录和视频来源，然后点击「开始扫描」",
                                            size=12, color="grey"))
            self.lc.update(); return

        # 刷新标签树（设置可能已更新）
        self._tag_tree = load_tree()
        self._dur_config = load_duration()

        tree = self._tag_tree
        group_keys = sorted(self._groups.keys())
        page_groups, total_pages = paginate(group_keys, self._page)

        total_new = sum(1 for f in self._files if not f["exists"] and self._checks.get(f["path"]))
        self.lc.controls.append(ft.Text(
            f"共 {len(self._files)} 个文件 | {len(self._groups)} 个目录 | 新 {total_new}",
            size=12, color="#8899aa"))

        for dk in page_groups:
            indices = self._groups[dk]
            expanded = dk in self._expanded
            new_cnt = sum(1 for i in indices if not self._files[i]["exists"])
            old_cnt = len(indices) - new_cnt
            # 计算相对来源目录的路径显示
            rel = dk[len(self._src):].lstrip(os.sep) if self._src and dk.startswith(self._src) else dk
            display = rel.replace(os.sep, "-") or "."

            # 提取该组第一个文件的标签作为组标签下拉的初始值
            sample_tags = self._files[indices[0]].get("tags", []) if indices else []
            v1 = sample_tags[0] if len(sample_tags) > 0 else (list(tree.keys())[0] if tree else None)
            v2 = sample_tags[1] if len(sample_tags) > 1 else None
            v3 = sample_tags[2] if len(sample_tags) > 2 else None

            # 构建三级标签下拉框，on_select 会将该标签应用到组内所有文件
            lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]
            lv2_opts = [ft.dropdown.Option(k) for k in tree.get(v1, {}).keys()] if v1 else []
            lv3_opts = [ft.dropdown.Option(k) for k in tree.get(v1, {}).get(v2, {}).keys()] if v1 and v2 else []

            dd1 = ft.Dropdown(options=lv1_opts, value=v1, width=150, text_size=12,
                              on_select=lambda e, ids=indices: self._on_group_tag(ids, 0, e.control.value))
            dd2 = ft.Dropdown(options=lv2_opts, value=v2, width=140, text_size=12,
                              on_select=lambda e, ids=indices: self._on_group_tag(ids, 1, e.control.value))
            dd3 = ft.Dropdown(options=lv3_opts, value=v3, width=180, text_size=12,
                              on_select=lambda e, ids=indices: self._on_group_tag(ids, 2, e.control.value))

            header_btns = [
                # 紧凑排列三个标签下拉 + 操作按钮
                ft.IconButton(ft.Icons.COPY, icon_size=14, tooltip="复制路径",
                              on_click=lambda e, p=dk: self._copy_path(p)),
                dd1, dd2, dd3,
                ft.TextButton("重命名组", on_click=lambda e, d=dk: self._rename_group(d),
                              style=ft.ButtonStyle(padding=ft.Padding.all(2))),
            ]

            self.lc.controls.extend(collapsible_group(
                expanded, f"📁 {display}  (新{new_cnt} 旧{old_cnt})",
                children=self._build_file_rows(indices),
                on_toggle=lambda dk=dk: self._toggle_expand(dk),
                header_buttons=header_btns,
            ))

        self._page_nav.update(self._page, total_pages)
        self.lc.update()

    def _build_file_rows(self, indices: list[int]) -> list[ft.Row]:
        """构建文件行列表

        每个文件行根据状态（已入库/疑似重复/新文件）显示不同颜色和控件：

        Args:
            indices: 文件在 _files 中的索引列表

        Returns:
            list[ft.Row]: 文件行控件列表
        """
        rows = []
        for i in indices:
            f = self._files[i]; fp = f["path"]; fn = os.path.basename(fp)
            sz = f"{f['size']/1024/1024:.1f}MB"
            if f["exists"]:
                # 已入库文件：灰色，禁用勾选框，显示「已入库」标记
                rows.append(ft.Row([
                    ft.Checkbox(disabled=True),
                    ft.Text(fn, size=12, color="#667788", expand=True),
                    ft.Text("已入库", size=10, color="#667788"),
                    ft.Text(sz, size=10, color="grey"),
                    ft.IconButton(ft.Icons.PLAY_ARROW, icon_size=14, tooltip="播放",
                                  on_click=lambda e, p=fp: os.startfile(p)),
                ], spacing=4))
            elif f.get("maybe_dup"):
                # 疑似重复文件：橙色，可选勾，显示匹配的库内文件名
                match = f.get("match", "")
                rows.append(ft.Row([
                    ft.Checkbox(value=self._checks.get(fp, True),
                                on_change=lambda e, p=fp: self._checks.__setitem__(p, e.control.value)),
                    ft.Text(fn, size=12, color="#e9a040", expand=True),
                    ft.Text(f"⚠ {os.path.basename(match)}" if match else "疑似重复", size=10, color="#e9a040"),
                    ft.Text(sz, size=10, color="grey"),
                    ft.IconButton(ft.Icons.PLAY_ARROW, icon_size=14, tooltip="播放",
                                  on_click=lambda e, p=fp: os.startfile(p)),
                ], spacing=4))
            else:
                # 新文件：绿色，可选勾，显示当前标签，可重命名
                tags_str = "/".join(f.get("tags", [])) if f.get("tags") else ""
                rows.append(ft.Row([
                    ft.Checkbox(value=self._checks.get(fp, True),
                                on_change=lambda e, p=fp: self._checks.__setitem__(p, e.control.value)),
                    ft.Text(fn, size=12, color="#00b894", expand=True),
                    ft.Text(tags_str, size=11, color="#e9a040") if tags_str else ft.Text(""),
                    ft.Text(sz, size=10, color="grey"),
                    ft.IconButton(ft.Icons.PLAY_ARROW, icon_size=14, tooltip="播放",
                                  on_click=lambda e, p=fp: os.startfile(p)),
                    ft.IconButton(ft.Icons.COPY, icon_size=14, tooltip="复制路径",
                                  on_click=lambda e, p=fp: self._copy_path(p)),
                    ft.TextButton("重命名", on_click=lambda e, idx=i: self._rename_file(idx),
                                  style=ft.ButtonStyle(padding=ft.Padding.all(2))),
                ], spacing=4))
        return rows

    # ── 标签操作 ────────────────────────────────────────────

    def _on_group_tag(self, indices: list[int], level: int, value: str):
        """组标签变化时的回调 — 将标签应用到组内所有新文件，自动补全下级标签

        例如选择了喜好为"喜欢"，类型会自动切换到该喜好下的第一个类型选项。

        Args:
            indices: 组内文件在 _files 中的索引列表
            level: 标签层级（0=喜好，1=类型，2=制作）
            value: 选中的标签值
        """
        tree = self._tag_tree
        for i in indices:
            f = self._files[i]
            if f["exists"]: continue  # 已入库文件不修改标签
            tags = list(f.get("tags", []))
            # 确保标签列表够长
            while len(tags) <= level: tags.append("")
            tags[level] = value
            tags = tags[:level + 1]
            # 自动补全下级标签：选择上级后，下级取第一个可用选项
            for lv in range(level + 1, 3):
                parent = tree
                for t in tags[:lv]:
                    if t in parent: parent = parent[t]
                    else: parent = {}
                opts = list(parent.keys())
                if opts:
                    if len(tags) <= lv: tags.append(opts[0])
                    else: tags[lv] = opts[0]
                else: break
            f["tags"] = tags
        self._show()

    def _show_tag_dialog(self, e):
        """打开全局打标签弹窗 — 将选择的标签应用到所有勾选的新文件

        弹窗包含三级联动的标签下拉框，选择后点击「应用」生效。
        """
        tree = self._tag_tree
        if not tree: return

        lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]
        lv1 = ft.Dropdown(options=lv1_opts, label="喜好", width=160, text_size=12,
                          value=lv1_opts[0].key if lv1_opts else None,
                          on_select=lambda ev: _cascade())
        lv2 = ft.Dropdown(options=[], label="类型", width=150, text_size=12,
                          on_select=lambda ev: _cascade_lv3())
        lv3 = ft.Dropdown(options=[], label="制作", width=130, text_size=12)

        def _cascade():
            """一级标签变更时级联更新二级和三级下拉选项"""
            v1 = lv1.value
            types = tree.get(v1, {}) if v1 else {}
            lv2.options = [ft.dropdown.Option(k) for k in types.keys()]
            lv2.value = lv2.options[0].key if lv2.options else None
            _cascade_lv3()
            try: lv2.update(); lv3.update()
            except Exception: pass

        def _cascade_lv3():
            """二级标签变更时级联更新三级下拉选项"""
            v1, v2 = lv1.value, lv2.value
            methods = tree.get(v1, {}).get(v2, {}) if v1 and v2 else {}
            lv3.options = [ft.dropdown.Option(k) for k in methods.keys()]
            lv3.value = lv3.options[0].key if lv3.options else None

        _cascade()

        def apply():
            """应用标签到所有勾选的新文件"""
            tags = [v for v in [lv1.value, lv2.value, lv3.value] if v]
            if not tags: return
            for f in self._files:
                if not f["exists"] and self._checks.get(f["path"]):
                    f["tags"] = list(tags)
            close_dialog(self.page)
            self.st.value = f"已为勾选文件打标签: {'/'.join(tags)}"
            self.st.color = "green"; self.st.update()
            self._show()

        dlg = ft.AlertDialog(
            title=ft.Text("打标签"),
            content=ft.Column([
                ft.Text("选择标签后点应用，将应用到所有勾选的新文件", size=12, color="#667788"),
                ft.Row([lv1, lv2, lv3], spacing=8),
            ], spacing=12, width=400),
            actions=[
                ft.TextButton("取消", on_click=lambda ev: close_dialog(self.page)),
                ft.FilledButton("应用", on_click=lambda ev: apply()),
            ],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    # ── 重命名 ──────────────────────────────────────────────

    def _rename_file(self, i: int):
        """单个文件重命名弹窗

        Args:
            i: 文件在 _files 中的索引
        """
        old = self._files[i]["path"]
        d = os.path.dirname(old)
        name_noext, ext = os.path.splitext(os.path.basename(old))
        tf = ft.TextField(value=name_noext, label="新文件名（扩展名保留）", autofocus=True)
        dlg = ft.AlertDialog(
            title=ft.Text("重命名"),
            content=ft.Column([
                ft.Text(f"当前: {name_noext + ext}", size=12, color="grey"), tf
            ], spacing=8, width=360),
            actions=[
                ft.TextButton("取消", on_click=lambda ev: close_dialog(self.page)),
                ft.FilledButton("确定", on_click=lambda ev: self._do_rename_file(tf, i, old, d, ext)),
            ],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    def _do_rename_file(self, tf: ft.TextField, i: int, old: str, d: str, ext: str):
        """执行单个文件重命名

        Args:
            tf: 文件名输入框（取输入值）
            i: 文件在 _files 中的索引
            old: 原完整路径
            d: 原目录路径
            ext: 原文件扩展名（含点，如 .mp4）
        """
        close_dialog(self.page)
        new_name = (tf.value or "").strip()
        if not new_name: return
        new = os.path.join(d, new_name + ext)
        if os.path.exists(new):
            self.st.value = "目标文件已存在!"; self.st.color = "red"; self.st.update(); return
        try:
            os.rename(old, new)
            self._files[i]["path"] = new
            self._show()
            self.st.value = "重命名完成"; self.st.color = "green"; self.st.update()
        except Exception as ex:
            self.st.value = f"失败: {ex}"; self.st.color = "red"; self.st.update()

    def _rename_group(self, dir_path: str):
        """组批量重命名 — 5条规则：增删前缀/后缀 + 改扩展名，实时预览"""
        indices = self._groups.get(dir_path, [])
        fps = [(i, self._files[i]["path"]) for i in indices
               if self._checks.get(self._files[i]["path"], True)]
        if not fps: self.st.value = "请先勾选该组文件!"; self.st.color = "red"; self.st.update(); return

        rules = {}
        for label in ["添加前缀","删除前缀","添加后缀","删除后缀","改扩展名"]:
            rules[label] = ft.TextField(label=label, width=120, text_size=12,
                                        on_change=lambda ev: _update())

        preview = ft.Column(spacing=1, scroll=ft.ScrollMode.AUTO, height=180)

        def _update():
            ap, dp, as_, ds, ne = [rules[k].value for k in rules]
            preview.controls.clear()
            for i, fp in fps[:100]:
                old = os.path.basename(fp)
                new = compute_name(old, ap, dp, as_, ds, ne)
                c = "#00b894" if old != new else "grey"
                preview.controls.append(ft.Text(
                    f"{old} → {new}" if old != new else old, size=11, color=c))
            preview.update()

        dlg = ft.AlertDialog(
            title=ft.Text(f"批量重命名（{len(fps)} 个文件）"),
            content=ft.Column([
                ft.Row(list(rules.values()), spacing=4, wrap=True),
                ft.Text("预览:", size=12),
                ft.Container(content=preview, border_radius=6, bgcolor="#0d1220",
                             padding=8, height=200),
            ], spacing=8, width=600),
            actions=[
                ft.TextButton("取消", on_click=lambda ev: close_dialog(self.page)),
                ft.FilledButton("应用", on_click=lambda ev:
                    self._do_batch_rename(fps, {k: rules[k].value for k in rules})),
            ],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    def _do_batch_rename(self, sel: list, rules: dict):
        """执行批量重命名"""
        close_dialog(self.page)
        # 转换为 fileops 格式: [(路径, 目录), ...]
        fps = [(fp, os.path.dirname(fp)) for _, fp in sel]
        ok, fail = fb_rename(fps, rules)
        # 更新内存中的文件路径
        for i, fp in sel:
            old_name = os.path.basename(fp)
            ap, dp, as_, ds, ne = [rules.get(k, "") for k in rules]
            new_name = compute_name(old_name, ap, dp, as_, ds, ne)
            if old_name != new_name:
                new_path = os.path.join(os.path.dirname(fp), new_name)
                if os.path.exists(new_path):
                    self._files[i]["path"] = new_path
        self._show()
        self.st.value = f"重命名: {ok}成功 {fail}失败"
        self.st.color = "green" if fail == 0 else "orange"; self.st.update()

    # ── 展开/折叠 ───────────────────────────────────────────

    def _toggle_expand(self, dk: str):
        """切换目录组的展开/折叠状态

        Args:
            dk: 目录路径，用作 _expanded 集合的 key
        """
        if dk in self._expanded: self._expanded.discard(dk)
        else: self._expanded.add(dk)
        self._show()

    def _toggle(self, st: bool):
        """全选/取消全选所有新文件

        Args:
            st: True=全选, False=取消全选
        """
        for f in self._files:
            if not f["exists"]: self._checks[f["path"]] = st
        self._show()

    def _go(self, p: int):
        """跳转到指定页码

        Args:
            p: 目标页码（从0开始）
        """
        self._page = p; self._show()

    def _copy_path(self, text: str):
        """复制文本到剪贴板（通过 clip 命令）

        Args:
            text: 要复制的文本
        """
        import subprocess
        try:
            subprocess.run(['clip'], input=text.encode('gbk', errors='replace'),
                          creationflags=subprocess.CREATE_NO_WINDOW)
        except Exception:
            pass

    # ── 入库 ────────────────────────────────────────────────

    def _run(self, e):
        """入库入口：收集勾选的新文件，确认后启动异步入库流程

        筛选出 exists=False 且勾选的文件，显示确认弹窗，
        确认后调用 _do_import 进行实际入库操作。
        """
        new_files = [f for f in self._files
                     if not f["exists"] and self._checks.get(f["path"])]
        if not new_files:
            self.st.value = "没有可入库的新文件!"; self.st.color = "red"; self.st.update(); return

        show_confirm(self.page, "确认入库",
                     f"将入库 {len(new_files)} 个文件\n\n确认？",
                     on_confirm=lambda: asyncio.create_task(self._do_import(new_files)),
                     danger=False)

    async def _do_import(self, new_files: list[dict]):
        """弹窗显示逐条入库进度。UI 更新通过 runner 的 report→asyncio 回到主线程。"""
        total = len(new_files)

        # 构建弹窗
        log_list = ft.ListView(spacing=1, expand=True, auto_scroll=True)
        count_text = ft.Text("0/" + str(total), size=13, color="#8899aa")
        dlg = ft.AlertDialog(
            title=ft.Row([
                ft.Text("入库中...", size=16, weight=ft.FontWeight.BOLD, color="#00b894"),
                count_text,
            ], spacing=12),
            content=ft.Container(
                content=log_list, width=700, height=420,
                bgcolor="#0a0f18", border_radius=8, padding=8,
                border=ft.Border.all(1, "#1e2a3a")),
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

        # 主线程进度回调（由 runner 的 asyncio 调度，线程安全）
        def on_progress(done_t, total_t, info):
            if isinstance(info, dict):
                fn = info.get("filename", "?")
                status = info.get("status", "?")
                tags = info.get("tags", "")
                if status == "ok":
                    line, color = f"[{done_t}/{total_t}] ✅ {fn} → {tags}", "#00b894"
                elif status == "dup":
                    line, color = f"[{done_t}/{total_t}] ⚠ {fn} ←→ {info.get('match','?')}", "#e9a040"
                else:
                    line, color = f"[{done_t}/{total_t}] ❌ {fn} — {info.get('error','?')}", "#e94560"
                log_list.controls.append(
                    ft.Text(line, size=11, color=color, font_family="Consolas"))
                count_text.value = f"{done_t}/{total_t}"
                count_text.update()
            # 批量更新整页，比逐个控件 update 快
            self.page.update()

        def on_done(result):
            dlg.title = ft.Text(
                f"完成: {result['ok']}成功 {result['dup']}重复 {result['error']}失败",
                size=16, color="#00b894" if result['ok'] > 0 else "#e9a040")
            dlg.actions = [ft.TextButton("关闭", on_click=lambda e: close_dialog(self.page))]
            self.page.update()
            self.st.value = f"入库完成: {result['ok']}/{total}"
            self.st.color = "green"; self.st.update()
            for f in new_files: f["exists"] = True
            self._show()

        # runner.run_long: worker 在后台线程，report 通过 asyncio 回主线程调 on_progress
        runner.run_long(
            lambda report: ingest_files(new_files, self._dur_config, on_file=report),
            on_progress=on_progress, on_done=on_done)

