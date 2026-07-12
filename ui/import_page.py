"""入库页面 — 扫描、标签、入库"""
import os, sys, json, threading, asyncio, flet as ft
from core.task_runner import runner
from core.scanner import file_hash, quick_hash, scan_videos, scan_images
from core.database import set_library, init, batch_add, hashes_exist
from ui.components.toolbar import list_toolbar
from ui.components.page_nav import PageNav, paginate
from ui.components.collapsible_group import collapsible_group
from ui.components.confirm_dialog import show_confirm

PREFS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "prefs.json")

def _pref(k, v=None):
    try:
        with open(PREFS, encoding="utf-8") as f: d = json.load(f)
    except Exception: d = {}
    if v is not None: d[k] = v; json.dump(d, open(PREFS,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
    return d.get(k, "")


class ImportPage(ft.Container):
    def __init__(self):
        super().__init__(expand=True, padding=12)
        self._root = _pref("library_path")
        self._src = ""
        self._files = []
        self._groups = {}  # dir -> [indices]
        self._checks = {}
        self._expanded = {}
        self._page = 0
        self._tag_tree = {}
        if self._root and os.path.isdir(self._root):
            set_library(self._root); init()
        self.content = self._build()

    def _build(self):
        self.lib_status = ft.Text(self._root or "未设置库目录", size=12, color="white" if self._root else "grey")
        self.src_status = ft.Text("", size=12, color="grey")
        self.lc = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO)
        self.st = ft.Text("", size=13, color="grey")
        self._page_nav = PageNav(on_change=lambda p: self._go(p))
        self._tb = list_toolbar(
            on_select_all=lambda: self._toggle(True),
            on_deselect_all=lambda: self._toggle(False),
        )
        # 标签树
        try:
            with open(os.path.join(self._root, "config", "video_library.json") if self._root else "", encoding="utf-8") as f:
                self._tag_tree = json.load(f).get("tag_tree", {})
        except Exception: pass
        self._tag_dd1, self._tag_dd2, self._tag_dd3 = self._build_tag_dds()

        return ft.Column([
            ft.Text("入库", size=24, weight=ft.FontWeight.BOLD, color="#00b894"),
            ft.Row([self.lib_status], spacing=8),
            ft.Row([
                ft.FilledButton("视频来源", on_click=self._pick_src),
                self.src_status,
                ft.FilledButton("扫描", on_click=self._scan),
                ft.FilledButton("入库", on_click=self._run,
                                style=ft.ButtonStyle(bgcolor="#D32F2F", color="white")),
            ], spacing=8, wrap=True),
            ft.Container(content=self.lc, expand=True, border_radius=8, bgcolor="#0d1220", padding=8),
            ft.Row([self._tb, self._page_nav.row, self.st]),
        ], spacing=8, expand=True)

    def _build_tag_dds(self):
        tree = self._tag_tree
        lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]
        all_t = set(); all_m = set()
        for ts in tree.values():
            for t, ms in ts.items():
                all_t.add(t)
                for m in ms: all_m.add(m)
        d1 = ft.Dropdown(options=lv1_opts, label="喜好", width=100, text_size=12,
                         value=lv1_opts[0].key if lv1_opts else None)
        d2 = ft.Dropdown(options=[ft.dropdown.Option(k) for k in sorted(all_t)], label="类型", width=100, text_size=12)
        d3 = ft.Dropdown(options=[ft.dropdown.Option(k) for k in sorted(all_m)], label="制作", width=120, text_size=12)
        return d1, d2, d3

    def _pick_src(self, e):
        from tkinter import filedialog
        d = filedialog.askdirectory(title="选择视频来源")
        if not d:
            return
        self._src = os.path.normpath(d)
        self.src_status.value = self._src
        self.src_status.color = "white"
        self.src_status.update()
        _pref("last_source_path", self._src)

    def _scan(self, e):
        if not self._src: return
        _log("scan start")
        self.st.value = "扫描中..."; self.st.color = "grey"; self.st.update()

        def worker(report):
            files = scan_videos(self._src) + scan_images(self._src)
            total = len(files)
            result = []
            for i, fp in enumerate(files):
                try: sz = os.path.getsize(fp)
                except OSError: sz = 0
                result.append({"path": fp, "size": sz, "exists": False, "tags": []})
                if (i+1) % 200 == 0:
                    report(i+1, total, f"扫描 {i+1}/{total}")
            # 批量快速查重
            if result:
                qhs = [quick_hash(f["path"]) for f in result]
                exists = hashes_exist([q for q in qhs if q], column="quick_hash")
                for i, f in enumerate(result):
                    if qhs[i] in exists:
                        f["exists"] = True
            _log(f"scan done: {total} files")
            return result

        def progress(done, total, msg):
            self.st.value = msg; self.st.update()

        def done(result):
            self._files = result; self._checks = {}
            for f in result:
                self._checks[f["path"]] = not f["exists"]
            self._build_groups()
            self._page = 0
            self._show()
            new = sum(1 for f in result if not f["exists"])
            self.st.value = f"扫描完成: {len(result)}文件, 新{new}"; self.st.color = "green"; self.st.update()

        runner.run_long(worker, on_progress=progress, on_done=done)

    def _build_groups(self):
        self._groups = {}
        for i, f in enumerate(self._files):
            d = os.path.dirname(f["path"])
            self._groups.setdefault(d, []).append(i)

    def _show(self):
        self.lc.controls.clear()
        if not self._files:
            self.lc.controls.append(ft.Text("请选择视频来源，点击扫描", size=12, color="grey"))
            self.lc.update(); return

        # 分页——按组
        group_keys = sorted(self._groups.keys())
        page_groups, total_pages = paginate(group_keys, self._page)

        total_new = sum(1 for f in self._files if not f["exists"] and self._checks.get(f["path"]))
        self.lc.controls.append(ft.Text(
            f"共 {len(self._files)} 文件 {len(self._groups)} 目录 | 新 {total_new} | 第{self._page+1}/{total_pages}页",
            size=12, color="#8899aa"))

        for dk in page_groups:
            indices = self._groups[dk]
            expanded = self._expanded.get(dk, False)
            new_cnt = sum(1 for i in indices if not self._files[i]["exists"])
            old_cnt = len(indices) - new_cnt
            rel = dk[len(self._src):].lstrip(os.sep) if self._src and dk.startswith(self._src) else dk
            display = rel.replace(os.sep, "-") or "."

            # 取得组内第一个文件的标签作为组标签
            sample_tags = self._files[indices[0]].get("tags", [])
            dd1 = ft.Dropdown(options=self._tag_dd1.options, value=sample_tags[0] if len(sample_tags)>0 else self._tag_dd1.value, width=100, text_size=12,
                              on_select=lambda e, ids=indices: self._apply_tag(ids, 0, e.control.value))
            dd2 = ft.Dropdown(options=self._tag_dd2.options, value=sample_tags[1] if len(sample_tags)>1 else None, width=100, text_size=12,
                              on_select=lambda e, ids=indices: self._apply_tag(ids, 1, e.control.value))
            dd3 = ft.Dropdown(options=self._tag_dd3.options, value=sample_tags[2] if len(sample_tags)>2 else None, width=120, text_size=12,
                              on_select=lambda e, ids=indices: self._apply_tag(ids, 2, e.control.value))

            header_btns = [
                dd1, dd2, dd3,
                ft.TextButton("重命名", on_click=lambda e, idxs=indices: None, style=ft.ButtonStyle(padding=ft.Padding.all(2))),
            ]

            self.lc.controls.extend(collapsible_group(
                expanded, f"📁 {display}  (新{new_cnt} 旧{old_cnt})",
                children=[
                    ft.Row([
                        ft.Checkbox(value=self._checks.get(self._files[i]["path"], True),
                                    on_change=lambda e, p=self._files[i]["path"]: self._checks.__setitem__(p, e.control.value)),
                        ft.Text(os.path.basename(self._files[i]["path"]), size=12,
                                color="#cc6666" if self._files[i]["exists"] else "#00b894", expand=True),
                        ft.Text(f"{self._files[i]['size']/1024/1024:.1f}MB", size=11, color="grey"),
                        ft.IconButton(ft.Icons.PLAY_ARROW, icon_size=14, tooltip="播放",
                                      on_click=lambda e, p=self._files[i]["path"]: os.startfile(p)),
                    ], spacing=4) for i in indices
                ],
                on_toggle=lambda dk=dk: self._toggle_expand(dk),
                header_buttons=header_btns,
            ))

        self._page_nav.update(self._page, total_pages)
        self.lc.update()

    def _apply_tag(self, indices, level, value):
        for i in indices:
            f = self._files[i]
            tags = list(f.get("tags", []))
            while len(tags) <= level: tags.append("")
            tags[level] = value
            f["tags"] = tags[:3]
        self._show()

    def _toggle_expand(self, dk):
        self._expanded[dk] = not self._expanded.get(dk, False)
        self._show()

    def _toggle(self, st):
        for f in self._files:
            if not f["exists"]: self._checks[f["path"]] = st
        self._show()

    def _go(self, p):
        self._page = p; self._show()

    def _run(self, e):
        new_files = [f for f in self._files if not f["exists"] and self._checks.get(f["path"])]
        if not new_files: self.st.value = "没有可入库的新文件!"; self.st.update(); return

        show_confirm(self.page, "确认入库", f"将入库 {len(new_files)} 个文件\n\n确认？", on_confirm=lambda: asyncio.create_task(self._do_import(new_files)))

    async def _do_import(self, new_files):
        from core.task_runner import ProgressDialog
        pd = ProgressDialog(self.page, "正在入库")
        pd.show()

        # 多线程算哈希
        def worker(report):
            total = len(new_files)
            records = []
            for i, f in enumerate(new_files):
                h = file_hash(f["path"])
                qh = quick_hash(f["path"])
                tags = f.get("tags", [])
                records.append({"path": f["path"], "hash": h, "quick_hash": qh, "size": f.get("size", 0), "tags": tags})
                if (i+1) % 10 == 0:
                    report(i+1, total, f"哈希 {i+1}/{total}")
            # 查重
            existing = hashes_exist([r["hash"] for r in records])
            actual = [r for r in records if r["hash"] not in existing]
            skipped = total - len(actual)
            # 入库
            ok = batch_add(actual)
            _log(f"import done: {ok}/{len(actual)} inserted, {skipped} skipped")
            return {"ok": ok, "skipped": skipped, "total": total}

        def progress(done, total, msg):
            pd.update(done, total, msg)

        def done(result):
            pd.done(f"入库: {result['ok']} 跳过: {result['skipped']}")
            self.st.value = f"入库完成: {result['ok']}/{result['total']}"; self.st.color = "green"; self.st.update()
            for f in new_files: f["exists"] = True
            self._show()

        runner.run_long(worker, on_progress=progress, on_done=done)

def _log(msg):
    print(f"[import] {msg}", file=sys.stderr, flush=True)
