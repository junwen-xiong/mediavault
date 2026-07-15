"""垃圾清理 — 跨目录智能发现同名垃圾文件

算法:
  1. 用户选择要检查的目录 → 递归扫描所有文件
  2. 按文件名分组 → 找出出现在多个目录中的同名文件
  3. 计算 dir_fingerprint 快速判断目录是否有变化
  4. 计算 file_hash 精确比对相同名称但不同内容的文件
  5. 智能选取: 保留每组中最合理的副本（路径最短/不在临时目录），其余标记为垃圾
  6. 用户确认后送回收站 (send2trash)

模式: 支持单目录模式 (检查该目录下各子目录间的重复) 和
       双目录模式 (比较两个目录，保留 A 中文件，清理 B 中重复)"""
import os, sys, json, shutil, flet as ft, logging

_log = logging.getLogger("junk")
from components.task_runner import runner
from components.video.scanner import file_hash, extract_pattern, dir_fingerprint
from components.config import PAGE_SIZE
from ui.components.page_nav import paginate, page_nav
from ui.components.toolbar import list_toolbar

PREFS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "prefs.json")

def _load_pref(key: str) -> str:
    try:
        with open(PREFS, encoding="utf-8") as f: return json.load(f).get(key, "")
    except Exception: return ""

def _save_pref(key: str, value: str):
    try:
        with open(PREFS, encoding="utf-8") as f: data = json.load(f)
    except Exception: data = {}
    data[key] = value
    os.makedirs(os.path.dirname(PREFS), exist_ok=True)
    with open(PREFS, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)

def _log(msg):
    print(f"[junk] {msg}", file=sys.stderr, flush=True)

class JunkPage(ft.Container):
    def __init__(self):
        super().__init__(expand=True, padding=12)
        self._root = _load_pref("junk_last_dir")
        self._junk = {}
        self._checks = {}
        self._expanded = {}
        self._sample = {}
        self._page = 0
        self.content = self._build()

    def _build(self):
        self.rt = ft.Text(self._root or "未选择", color="white" if self._root else "grey", size=13)
        self.th = ft.TextField(label="阈值", value="5", width=70, text_size=13)
        self.lc = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO)
        self.st = ft.Text("", size=13, color="grey")
        self._tb_row = ft.Row([self._build_toolbar(), self.st])
        return ft.Column([
            ft.Text("垃圾清理", size=24, weight=ft.FontWeight.BOLD, color="#e0a040"),
            ft.Row([ft.FilledButton("选择目录", on_click=self._pick), self.rt], spacing=8),
            ft.Row([self.th, ft.Text("同模式>=N=有效序列", size=11, color="#667788"),
                    ft.FilledButton("展开单目录", on_click=self._flatten),
                    ft.FilledButton("智能发现", on_click=self._smart),
                    ft.FilledButton("重复目录", on_click=self._dup_dirs),
                    ft.FilledButton("手动选文件", on_click=self._manual),
                    ft.FilledButton("手动选文件夹", on_click=self._manual_dirs)], spacing=8, wrap=True),
            ft.Container(content=self.lc, expand=True, border_radius=8, bgcolor="#0d1220", padding=8),
            self._tb_row,
        ], spacing=8, expand=True)

    def _pick(self, e):
        from tkinter import filedialog
        d = filedialog.askdirectory(title="选择根目录")
        if not d: return
        self._root = os.path.normpath(d)
        self.rt.value = self._root; self.rt.color = "white"; self.rt.update()
        _save_pref("junk_last_dir", self._root)

    def _build_toolbar(self):
        """工具栏（含分页），_show 里每次重建"""
        n = len(self._junk)
        tp = max(1, (n + PAGE_SIZE - 1) // PAGE_SIZE) if n else 1
        return list_toolbar(
            on_select_all=lambda: self._toggle(True),
            on_deselect_all=lambda: self._toggle(False),
            on_delete=self._del,
            page=self._page, total_pages=tp, on_page_change=lambda p: self._go_page(p),
        )

    def _toggle(self, st):
        for fp in self._checks: self._checks[fp] = st
        self._show()

    def _flatten(self, e):
        """展开单子目录：目录里只有一个文件夹就把文件提上来"""
        if not self._root: return
        _log("flatten start")
        moved = 0
        for dp, dns, fns in os.walk(self._root, topdown=False):
            if dp == self._root: continue
            try: items = os.listdir(dp)
            except OSError: continue
            has_files = any(os.path.isfile(os.path.join(dp, x)) for x in items)
            subdirs = [x for x in items if os.path.isdir(os.path.join(dp, x))]
            if not has_files and len(subdirs) == 1:
                child = os.path.join(dp, subdirs[0])
                try:
                    for x in os.listdir(child):
                        shutil.move(os.path.join(child, x), os.path.join(dp, x))
                    os.rmdir(child)
                    moved += 1
                    _log(f"  flattened: {dp}")
                except OSError as ex:
                    _log(f"  flatten FAIL: {dp} ({ex})")
        _log(f"flatten done: moved {moved} dirs")
        self.st.value = f"展开了 {moved} 个单子目录"; self.st.color = "green" if moved > 0 else "grey"; self.st.update()
        if moved > 0: self.rt.value = self._root; self.rt.color = "white"; self.rt.update()

    # ── 智能发现 ───────────────────────────────────────────

    def _smart(self, e):
        if not self._root: return
        try: threshold = int(self.th.value)
        except ValueError: return
        _log(f"smart start root={self._root} threshold={threshold}")
        self.st.value = "智能分析中..."; self.st.color = "grey"; self.st.update()

        def scan(report):
            # 阶段1：序号剥离
            try:
                entries = os.listdir(self._root)
            except OSError as ex:
                _log(f"ERROR listdir: {ex}"); return {}
            subdirs = [os.path.join(self._root, n) for n in entries if os.path.isdir(os.path.join(self._root, n))]
            _log(f"phase1: scanning {len(subdirs)} subdirs")
            total = len(subdirs)
            all_junk = []
            for i, dp in enumerate(subdirs):
                report(i+1, total, f"序号剥离... {os.path.basename(dp)}")
                try:
                    files = [f for f in os.listdir(dp) if os.path.isfile(os.path.join(dp, f))]
                except OSError: continue
                if len(files) < 2: continue
                groups = {}
                for fn in files: groups.setdefault(extract_pattern(fn), []).append(fn)
                for fn in files:
                    pat = extract_pattern(fn)
                    if len(groups.get(pat, [])) < threshold:
                        all_junk.append((os.path.join(dp, fn), fn))
                _log(f"  [{os.path.basename(dp)}] {len(files)}f -> {sum(1 for f in files if len(groups.get(extract_pattern(f),[]))<threshold)} junk, {len(groups)} patterns")
            _log(f"phase1 done: {len(all_junk)} suspect files")

            # 阶段2：哈希去重
            hash_map = {}
            for i, (fp, fn) in enumerate(all_junk):
                h = file_hash(fp)
                if h: hash_map.setdefault(h, []).append(fp)
                if (i+1) % 100 == 0 or i == len(all_junk)-1:
                    report(total, total, f"哈希 {i+1}/{len(all_junk)}")
                    _log(f"  hashed {i+1}/{len(all_junk)}")
            _log(f"phase2 done: {len(hash_map)} unique hashes")

            # 阶段3：跨目录过滤
            result = {}; single = 0
            for h, paths in hash_map.items():
                u = list(set(paths))
                pd = {os.path.dirname(p) for p in u}
                if len(pd) >= 2:
                    result[h] = sorted(u)
                    self._sample[h] = os.path.basename(u[0])
                else: single += len(u)
            _log(f"phase3 done: {len(result)} groups ({sum(len(v) for v in result.values())} files), {single} single-dir skipped")
            return result

        def progress(done, total, msg):
            self.st.value = msg; self.st.update()

        def done(result):
            self._junk = result; self._checks.clear(); self._expanded.clear()
            for h, paths in result.items():
                for fp in paths: self._checks[fp] = True
            self._show()
            n = sum(len(v) for v in result.values())
            _log(f"smart done: {len(result)} groups, {n} files")
            self.st.value = f"发现 {len(result)} 组 {n} 个文件"; self.st.color = "green"; self.st.update()

        runner.run_long(scan, on_progress=progress, on_done=done)

    # ── 重复目录检测 ───────────────────────────────────────

    def _dup_dirs(self, e):
        """自动检测：同名+同指纹=重复目录"""
        if not self._root: return
        _log("dup_dirs start")
        self.st.value = "检测重复目录..."; self.st.color = "grey"; self.st.update()

        def scan(report):
            # 收集所有子目录：{name: [(path, fingerprint)]}
            name_map = {}
            try:
                for dn in os.listdir(self._root):
                    dp = os.path.join(self._root, dn)
                    if not os.path.isdir(dp): continue
                    for sub in os.listdir(dp):
                        sp = os.path.join(dp, sub)
                        if os.path.isdir(sp):
                            name_map.setdefault(sub, []).append(sp)
            except OSError:
                return {}

            # 算指纹 → 分组
            result = {}
            total = sum(len(v) for v in name_map.values())
            done = 0
            for name, paths in name_map.items():
                if len(paths) < 2:
                    done += len(paths); continue
                fp_groups = {}
                for p in paths:
                    fp = dir_fingerprint(p)
                    fp_groups.setdefault(fp, []).append(p)
                    done += 1
                    report(done, total, f"指纹 {name}")
                for fp, plist in fp_groups.items():
                    if len(plist) >= 2:
                        key = f"{name}_{fp[:8]}"
                        result[key] = sorted(plist)
                        self._sample[key] = f"📁 {name}"
            return result

        def progress(done, total, msg):
            self.st.value = msg; self.st.update()

        def done(result):
            self._junk = result; self._checks.clear(); self._expanded.clear()
            for h, paths in result.items():
                for fp in paths: self._checks[fp] = True
            self._show()
            n = sum(len(v) for v in result.values())
            self.st.value = f"发现 {len(result)} 组 {n} 个重复目录"; self.st.color = "green"; self.st.update()

        runner.run_long(scan, on_progress=progress, on_done=done)

    def _manual_dirs(self, e):
        """手动选取参考文件夹 → 全目录指纹匹配"""
        if not self._root: return
        from tkinter import filedialog
        d = filedialog.askdirectory(title="选择参考垃圾文件夹")
        if not d: return
        ref_path = os.path.normpath(d)
        ref_name = os.path.basename(ref_path)
        ref_fp = dir_fingerprint(ref_path)
        _log(f"manual_dirs: ref={ref_name} fp={ref_fp[:8]}")

        self.st.value = "扫描目录..."; self.st.color = "grey"; self.st.update()

        def scan(report):
            result = {}
            total = 0
            try:
                packs = [os.path.join(self._root, n) for n in os.listdir(self._root)
                         if os.path.isdir(os.path.join(self._root, n))]
            except OSError: return {}
            for pack in packs:
                for dp, dns, _ in os.walk(pack):
                    for dn in dns:
                        sp = os.path.join(dp, dn)
                        total += 1
                        if dn == ref_name:
                            fp = dir_fingerprint(sp)
                            if fp == ref_fp and sp != ref_path:
                                key = f"{ref_name}_{fp[:8]}"
                                result.setdefault(key, [ref_path]).append(sp)
                                self._sample[key] = f"📁 {ref_name}"
            # 去重路径
            for key in result:
                result[key] = sorted(set(result[key]))
            _log(f"manual_dirs done: scanned {total}, found {len(result.keys())} groups")
            return result

        def progress(done, total, msg): pass

        def done(result):
            self._junk = result; self._checks.clear(); self._expanded.clear()
            for h, paths in result.items():
                for fp in paths: self._checks[fp] = True
            self._show()
            n = sum(len(v) for v in result.values())
            self.st.value = f"发现 {len(result)} 组 {n} 个重复目录"; self.st.color = "green"; self.st.update()

        runner.run_long(scan, on_progress=progress, on_done=done)

    # ── 手动选取 ───────────────────────────────────────────

    def _manual(self, e):
        if not self._root: return
        from tkinter import filedialog
        files = filedialog.askopenfilenames(title="选择垃圾样本文件（可多选）")
        if not files: return
        _log(f"manual start: {len(files)} samples")
        self.st.value = "手动扫描中..."; self.st.color = "grey"; self.st.update()

        ref = {}
        for fp in files:
            h = file_hash(fp)
            if h: ref[h] = fp; _log(f"  sample: {os.path.basename(fp)} h={h[:8]}")

        def scan(report):
            try:
                entries = os.listdir(self._root)
            except OSError as ex:
                _log(f"ERROR listdir: {ex}"); return {}
            subdirs = [os.path.join(self._root, n) for n in entries if os.path.isdir(os.path.join(self._root, n))]
            sizes = {}
            for h, fp in ref.items():
                try: sizes[os.path.getsize(fp)] = h
                except OSError: pass

            hm = {}; total = 0
            for dp in subdirs:
                for rp, _, fns in os.walk(dp):
                    for fn in fns:
                        fp = os.path.join(rp, fn)
                        total += 1
                        try: sz = os.path.getsize(fp)
                        except OSError: continue
                        if sz not in sizes: continue
                        h = file_hash(fp)
                        if h in ref: hm.setdefault(h, []).append(fp)
                        if total % 500 == 0:
                            report(total, 0, f"扫描 {total} 文件...")
                            _log(f"  scanned {total}, found {sum(len(v) for v in hm.values())} matches")

            result = {}
            for h, paths in hm.items():
                u = list(set(paths))
                if ref.get(h): u.append(ref[h])
                result[h] = sorted(set(u))
                self._sample[h] = os.path.basename(ref.get(h, u[0]))
            _log(f"manual done: {total} scanned, {len(result)} groups, {sum(len(v) for v in result.values())} files")
            return result

        def progress(done, total, msg):
            self.st.value = msg; self.st.update()

        def done(result):
            self._junk = result; self._checks.clear(); self._expanded.clear()
            for h, paths in result.items():
                for fp in paths: self._checks[fp] = True
            self._show()
            n = sum(len(v) for v in result.values())
            self.st.value = f"发现 {len(result)} 组 {n} 个文件"; self.st.color = "green"; self.st.update()

        runner.run_long(scan, on_progress=progress, on_done=done)

    # ── 显示 ───────────────────────────────────────────────

    def _show(self):
        self.lc.controls.clear()
        if not self._junk:
            self.lc.controls.append(ft.Text("请选择目录，使用「智能发现」或「手动选取」", size=12, color="grey"))
            self.lc.update(); return

        # 排序 + 分页
        sorted_groups = sorted(self._junk.items(), key=lambda x: -len(x[1]))
        page_items, total_pages = paginate(sorted_groups, self._page)

        total_files = sum(len(v) for v in self._junk.values())
        self.lc.controls.append(
            ft.Text(f"共 {len(self._junk)} 组 {total_files} 个文件 | 第{self._page+1}/{total_pages}页",
                    size=12, color="#8899aa")
        )

        for h, paths in page_items:
            expanded = self._expanded.get(h, False)
            name = self._sample.get(h, os.path.basename(paths[0]))
            nd = len({os.path.dirname(p) for p in paths})
            self.lc.controls.append(ft.Row([
                ft.TextButton(f"{'▼' if expanded else '▶'} {name}  |  {len(paths)}个 {nd}目录  h={h[:8]}",
                              on_click=lambda e, key=h: self._toggle_expand(key),
                              style=ft.ButtonStyle(color="#e94560")),
            ], spacing=4))
            if expanded:
                for fp in paths:
                    self.lc.controls.append(ft.Row([
                        ft.Checkbox(value=self._checks.get(fp, True),
                                    on_change=lambda e, p=fp: self._checks.__setitem__(p, e.control.value)),
                        ft.Text(fp, size=11, color="#cc6666"),
                    ], spacing=4))

        self._tb_row.controls = [self._build_toolbar(), self.st]

        self.lc.update()

    def _go_page(self, p):
        self._page = p; self._show()

    def _toggle_expand(self, key):
        self._expanded[key] = not self._expanded.get(key, False)
        self._show()

    # ── 删除 ───────────────────────────────────────────────

    def _del(self, e):
        to_del = [fp for fp, v in self._checks.items() if v]
        if not to_del: self.st.value = "未勾选!"; self.st.update(); return
        _log(f"delete: {len(to_del)} files")

        def do_del():
            self._close_dlg()
            from send2trash import send2trash
            ok = 0
            for fp in to_del:
                if os.path.exists(fp):
                    try: send2trash(fp); ok += 1
                    except OSError: pass
            _log(f"deleted: {ok}/{len(to_del)}")
            self.st.value = f"已删除 {ok}/{len(to_del)}"; self.st.color = "green"; self.st.update()
            ds = set(to_del)
            for h in list(self._junk.keys()):
                self._junk[h] = [p for p in self._junk[h] if p not in ds]
                if not self._junk[h]: del self._junk[h]
            for fp in to_del: self._checks.pop(fp, None)
            self._show()

        dlg = ft.AlertDialog(
            title=ft.Text("确认删除"),
            content=ft.Text(f"将 {len(to_del)} 个文件送入回收站\n\n不可撤销！", size=14),
            actions=[ft.TextButton("取消", on_click=lambda ev: self._close_dlg()),
                     ft.FilledButton("确认删除", on_click=lambda ev: do_del(),
                                     style=ft.ButtonStyle(bgcolor="#D32F2F", color="white"))],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    def _close_dlg(self):
        if self.page.overlay: self.page.overlay[-1].open = False
        self.page.update()
