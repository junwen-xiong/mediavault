"""数据库管理页面 — 查看、删除、手动录入、修复媒体库

提供底层数据库管理功能:
  1. 查看所有数据库记录（分页，每页 100 条），显示文件名、标签、时长、文件状态
  2. 按文件名搜索过滤
  3. 删除记录（同时删除对应的封面图片，但不删除原始文件）
  4. 手动录入：通过文件选择器选取媒体文件 → 打标签 →
     后台多线程并行计算哈希+截图 → 批量写入数据库
  5. 修复库：扫描库目录（视频/），根据路径反推标签，
     对比数据库记录执行更新或新增，同时清理失效记录

设计要点:
  - 删除时保留原始文件（仅删除数据库记录和封面图）
  - 手动录入和修复耗时操作通过后台线程执行，
    进度更新通过 asyncio.run_coroutine_threadsafe 回传 UI 线程
  - 修复时从文件路径的目录结构反向推导标签
    （如 library/视频/喜欢/真人/实拍/ 中的文件名 → [喜欢, 真人, 实拍]）
"""

import os, sys, json, time, threading, asyncio, flet as ft, logging

_log = logging.getLogger("db_mgr")
from concurrent.futures import ThreadPoolExecutor, as_completed
from components.database.video import _connect, add_batch, hashes_exist
from components import library
from components.video.scanner import file_hash, quick_hash, capture_thumb, thumb_path_for
from components.video.ingest import ingest_files
from ui.components.page_nav import PageNav, paginate
from ui.components.confirm_dialog import show_confirm

# 偏好设置文件路径（位于 data/prefs.json）
PREFS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "prefs.json")


def _load_prefs() -> dict:
    """从 data/prefs.json 加载用户偏好设置

    Returns:
        dict: 偏好设置字典，文件不存在或解析失败时返回空字典
    """
    try:
        with open(PREFS, encoding='utf-8') as f: return json.load(f)
    except Exception: return {}


class DbPage(ft.Container):
    """数据库管理页面 — 查看/删除/手动录入/修复媒体库记录

    状态变量:
        _root (str): 媒体库根目录路径，从 prefs 加载
        _entries (list[dict]): 数据库所有记录，每项包含:
            id, path, hash, tags (JSON), tag1~tag4, duration_min, file_size, thumb
        _checks (dict[str, bool]): 记录 id → 勾选状态
        _page (int): 当前分页页码

    UI 生命周期:
        __init__ → 构建 UI 控件
        did_mount → 初始化数据库连接 → _load（加载数据）
        用户交互 → 筛选/删除/手动录入/修复 → 更新数据库 → _load（刷新）
    """

    PAGE_SIZE = 100  # 每页显示的记录数

    def __init__(self):
        """初始化数据库管理页面：加载偏好设置、构建 UI 控件"""
        super().__init__(expand=True, padding=12)
        self._root = library.current()["path"]
        self._entries: list[dict] = []
        self._checks: dict[str, bool] = {}
        self._page = 0
        self.content = self._build()

    def did_mount(self):
        """页面挂载回调：初始化数据库连接并加载数据

        在 Flet 页面首次显示时自动调用，确保数据库已就绪。
        """
        if self._root and os.path.isdir(self._root):
            pass  # 库已由 library 模块自动初始化
            self._load()

    # ── UI 构建 ─────────────────────────────────────────────

    def _build(self) -> ft.Column:
        """构建页面主布局

        包含: 标题、操作按钮行（搜索/全选/手动录入/修复/删除）、
             记录列表容器、分页导航行
        """
        self.st = ft.Text("", size=13, color="grey")
        self.lc = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO)
        self.search_field = ft.TextField(hint_text="搜索文件名...", width=250, text_size=14,
                                          on_change=self._on_search)
        self._page_nav = PageNav(on_change=lambda p: self._go(p))

        return ft.Column([
            ft.Text("数据库管理", size=24, weight=ft.FontWeight.BOLD, color="#e94560"),
            ft.Row([
                self.search_field,
                ft.TextButton("全选", on_click=lambda e: self._tg(True)),
                ft.TextButton("取消", on_click=lambda e: self._tg(False)),
                ft.TextButton("全选失效", on_click=lambda e: self._sel_broken()),
                ft.Button("手动录入", on_click=self._manual_add),
                ft.Button("修复库", on_click=self._repair,
                                  style=ft.ButtonStyle(bgcolor="#e08040", color="white")),
                ft.Button("删除勾选", on_click=self._del_checked,
                                  style=ft.ButtonStyle(bgcolor="#D32F2F", color="white")),
            ], spacing=4, wrap=True),
            ft.Container(content=self.lc, expand=True, border_radius=8,
                         bgcolor="#0d1220", padding=8),
            ft.Row([self._page_nav.row, self.st]),
        ], spacing=6, expand=True)

    # ── 数据加载 ────────────────────────────────────────────

    def _load(self):
        """从数据库加载所有记录，统计文件状态，刷新界面

        连接 SQLite 查询所有字段，同时统计失效记录数
        （文件已从磁盘删除但数据库记录仍在），在状态栏显示。
        """
        conn = _connect()
        rows = conn.execute(
            "SELECT id, path, hash, tags, tag1, tag2, tag3, tag4, duration_min, file_size, thumb FROM videos ORDER BY id"
        ).fetchall()
        conn.close()
        self._entries = [dict(r) for r in rows]
        # 初始化新记录的勾选状态为 False
        for e in self._entries:
            if e["id"] not in self._checks:
                self._checks[e["id"]] = False

        total = len(self._entries)
        broken = sum(1 for e in self._entries if not os.path.exists(e["path"]))
        self.st.value = f"共 {total} 条, 失效 {broken} 条"; self.st.update()
        self._show()

    # ── 筛选 ────────────────────────────────────────────────

    def _filtered(self) -> list[dict]:
        """按文件名关键词过滤记录

        Returns:
            list[dict]: 过滤后的记录列表（不区分大小写模糊匹配文件名）
        """
        kw = (self.search_field.value or "").strip().lower()
        if not kw: return self._entries
        return [e for e in self._entries if kw in os.path.basename(e["path"]).lower()]

    def _on_search(self, e=None):
        """搜索输入变更回调：重置到第一页并重新渲染"""
        self._page = 0; self._show()

    def _tg(self, st: bool):
        """全选/取消全选所有记录

        Args:
            st: True=全选, False=取消全选
        """
        for e in self._entries:
            self._checks[e["id"]] = st
        self._show()

    def _sel_broken(self):
        """选中所有失效记录（文件已不存在的条目）"""
        for e in self._entries:
            self._checks[e["id"]] = not os.path.exists(e["path"])
        self._show()

    # ── 渲染 ────────────────────────────────────────────────

    def _show(self):
        """渲染记录列表（分页）

        每行显示: 勾选框、文件名（失效标红）、标签、时长、状态图标（✅/❌）
        """
        self.lc.controls.clear()
        if not self._entries:
            self.lc.controls.append(ft.Text("库为空", size=12, color="grey"))
            self.lc.update(); return

        entries = self._filtered()
        total = len(entries)
        total_pages = max(1, (total + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        if self._page >= total_pages: self._page = total_pages - 1
        page_entries, _ = paginate(entries, self._page)

        kw = (self.search_field.value or "").strip()
        title = f"共 {len(self._entries)} 条"
        if kw: title += f" | 搜索: {total} 条"
        title += f" | 第{self._page+1}/{total_pages}页"
        self.lc.controls.append(ft.Text(title, size=12, color="#8899aa"))

        for e in page_entries:
            fn = os.path.basename(e["path"])
            exists = os.path.exists(e["path"])
            tags = json.loads(e["tags"]) if e["tags"] else []
            tags_str = "/".join(tags) if tags else ""
            dur = f"{e['duration_min']:.1f}min" if e.get("duration_min") else "?"
            status = "✅" if exists else "❌ 失效"
            color = None if exists else "#e94560"

            self.lc.controls.append(ft.Row([
                ft.Checkbox(value=self._checks.get(e["id"], False),
                            on_change=lambda ev, eid=e["id"]: self._checks.__setitem__(eid, ev.control.value)),
                ft.Text(fn, size=12, color=color, expand=True),
                ft.Text(tags_str, size=11, color="#e9a040", width=120),
                ft.Text(dur, size=11, color="grey", width=60),
                ft.Text(status, size=11, color=color, width=60),
            ], spacing=4))

        self._page_nav.update(self._page, total_pages)
        self.lc.update()

    def _go(self, p: int):
        """跳转到指定页码

        Args:
            p: 目标页码（从0开始）
        """
        self._page = p; self._show()

    # ── 删除 ────────────────────────────────────────────────

    def _del_checked(self, e):
        """删除勾选的记录（确认后执行）

        仅删除数据库记录和对应的封面图片文件，不删除原始媒体文件。
        """
        to_del = [entry for entry in self._entries if self._checks.get(entry["id"])]
        if not to_del:
            self.st.value = "请勾选要删除的记录!"; self.st.color = "red"; self.st.update(); return

        show_confirm(self.page, "删除记录",
                     f"将删除 {len(to_del)} 条数据库记录\n文件不会被删除\n\n确认？",
                     on_confirm=lambda: self._do_del(to_del))

    def _do_del(self, to_del: list[dict]):
        """执行删除：移除封面图 + 删除数据库记录

        Args:
            to_del: 要删除的记录列表，每项包含 id, thumb 等字段
        """
        conn = _connect()
        for e in to_del:
            # 先删除封面图片（如果存在）
            thumb = e.get("thumb", "")
            if thumb and os.path.isfile(thumb):
                try: os.remove(thumb)
                except OSError: pass
            conn.execute("DELETE FROM videos WHERE id=?", (e["id"],))
        _log.info("删除记录: %s", e["id"])
        conn.commit(); conn.close()
        _log.warning("已删除 %d 条记录", len(to_del))
        self.st.value = f"已删除 {len(to_del)} 条记录"; self.st.color = "green"; self.st.update()
        self._load()

    # ── 修复 ────────────────────────────────────────────────

    def _repair(self, e):
        """修复库入口：扫描库目录，根据路径反推标签，更新数据库

        确认弹窗 → 后台线程执行 _do_repair。
        """
        import sys
        video_dir = os.path.join(self._root, "视频")
        if not os.path.isdir(video_dir):
            self.st.value = "视频目录不存在!"; self.st.color = "red"; self.st.update(); return

        dlg = ft.AlertDialog(
            title=ft.Text("确认修复"),
            content=ft.Text("将扫描库目录，根据路径反推标签并更新数据库。", size=14),
            actions=[
                ft.TextButton("取消", on_click=lambda ev: self._close_dlg()),
                ft.FilledButton("开始修复", on_click=lambda ev: asyncio.create_task(self._do_repair())),
            ],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    async def _do_repair(self):
        """执行修复（后台线程）

        修复流程:
          1. 删除数据库中所有文件已不存在的失效记录
          2. 递归扫描 视频/ 目录下所有视频文件
          3. 从文件路径反向推导标签
             （如 视频/喜欢/真人/实拍/video.mp4 → [喜欢, 真人, 实拍]）
          4. 计算文件完整哈希，截图封面
          5. 如果 hash 已存在则更新记录（path/tags/thumb），否则新增记录

        进度通过 asyncio.run_coroutine_threadsafe 回传到 UI 线程。
        """
        self._close_dlg()
        video_dir = os.path.join(self._root, "视频")

        # 显示修复进度弹窗
        progress_dlg = ft.AlertDialog(
            title=ft.Text("修复中..."),
            content=ft.Column([
                ft.Text("扫描中...", size=14),
                ft.ProgressBar(width=300, value=0),
            ], spacing=12, width=300),
        )
        self.page.overlay.append(progress_dlg); progress_dlg.open = True; self.page.update()

        loop = asyncio.get_running_loop()

        def worker():
            """后台线程：调用 core/repair.py 执行修复"""
            from components.video.repair import repair_library

            def progress(msg):
                asyncio.run_coroutine_threadsafe(
                    self._repair_progress(progress_dlg, msg), loop)

            result = repair_library(on_progress=progress)
            asyncio.run_coroutine_threadsafe(
                self._repair_done(progress_dlg, result), loop)

        threading.Thread(target=worker, daemon=True).start()

    async def _repair_progress(self, dlg: ft.AlertDialog, msg: str):
        """更新修复进度弹窗

        Args:
            dlg: 进度弹窗控件
            total: 已处理的文件数
            updated: 已更新的记录数
            inserted: 已新增的记录数
        """
        dlg.content = ft.Column([
            ft.Text(msg, size=13),
            ft.ProgressBar(width=300, value=min(1, total/500)),
        ], spacing=12, width=300)
        dlg.update()

    async def _repair_done(self, dlg: ft.AlertDialog, result: dict):
        """修复完成回调：更新弹窗为完成状态，重新加载数据

        Args:
            dlg: 进度弹窗控件
            total: 总处理的文件数
            updated: 更新的记录数
            inserted: 新增的记录数
            deleted: 删除的失效记录数
        """
        dlg.title = ft.Text("修复完成")
        dlg.content = ft.Text(
            f"扫描 {total} 文件\n更新 {updated} 条\n新增 {inserted} 条\n删除失效 {deleted} 条", size=14)
        dlg.actions = [ft.TextButton("关闭", on_click=lambda ev: self._close_dlg())]
        dlg.update()
        self._load()

    # ── 手动录入 ────────────────────────────────────────────

    def _manual_add(self, e):
        """手动录入入口：打开文件选择器，选择要录入的视频文件

        支持多选，选择后进入标签选择弹窗。
        """
        from tkinter import filedialog
        files = filedialog.askopenfilenames(title="选择要录入的视频文件（可多选）")
        if not files: return
        files = [os.path.normpath(f) for f in files]
        self._show_manual_tag_picker(files)

    def _show_manual_tag_picker(self, files: list[str]):
        """显示手动录入的标签选择弹窗

        选择标签后，后台线程并行计算哈希+截图，然后批量写入数据库。

        Args:
            files: 选择的文件路径列表
        """
        config_path = os.path.join(self._root, "config", "video_library.json")
        tree = {}
        try:
            with open(config_path, encoding='utf-8') as f:
                tree = json.load(f).get("tag_tree", {})
        except Exception: pass

        # 构建所有可选标签列表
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

        def start_import():
            """启动后台录入任务

            使用 ThreadPoolExecutor 并行计算文件哈希和截图，
            完成后批量写入数据库。
            """
            tags = [v for v in [lv1.value, lv2.value, lv3.value] if v]
            self._close_dlg()
            total = len(files)
            self.st.value = f"录入中... 0/{total}"; self.st.color = "grey"; self.st.update()

            loop = asyncio.get_running_loop()

            def worker():
                """后台线程：逐条调用统一入库引擎"""
                file_infos = [{"path": fp, "tags": list(tags)} for fp in files]

                def on_file(done, total_t, info):
                    fn = info["filename"]
                    if info["status"] == "ok":
                        msg = f"✅ {fn}"
                    elif info["status"] == "dup":
                        msg = f"⚠ 重复: {fn} ←→ {info.get('match','?')}"
                    else:
                        msg = f"❌ {fn}: {info.get('error','?')}"
                    asyncio.run_coroutine_threadsafe(
                        self._async_progress(f"[{done}/{total_t}] {msg}"), loop)

                result = ingest_files(file_infos, on_file=on_file)
                asyncio.run_coroutine_threadsafe(
                    self._async_done(
                        f"录入: {result['ok']}成功 {result['dup']}重复 "
                        f"{result['error']}失败 {result['moved']}移动"),
                    loop)

            threading.Thread(target=worker, daemon=True).start()

        dlg = ft.AlertDialog(
            title=ft.Text(f"录入标签 ({len(files)}个文件)"),
            content=ft.Row([lv1, lv2, lv3], spacing=12),
            actions=[
                ft.TextButton("跳过", on_click=lambda ev: start_import()),
                ft.FilledButton("录入", on_click=lambda ev: start_import()),
            ],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    async def _async_progress(self, msg: str):
        """异步更新进度文本（从后台线程通过 asyncio.run_coroutine_threadsafe 调用）

        Args:
            msg: 进度消息
        """
        self.st.value = msg; self.st.color = "grey"; self.st.update()

    async def _async_done(self, msg: str):
        """异步更新完成文本（从后台线程通过 asyncio.run_coroutine_threadsafe 调用）

        Args:
            msg: 完成消息
        """
        self.st.value = msg; self.st.color = "green"; self.st.update()
        self._load()

    # ── 工具 ────────────────────────────────────────────────

    def _close_dlg(self):
        """关闭最上层的 AlertDialog"""
        if self.page.overlay: self.page.overlay[-1].open = False
        self.page.update()
