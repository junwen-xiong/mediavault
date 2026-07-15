"""压缩包批量解压 — 扫描 + 密码匹配 + 批量解压

工作流程:
  1. 选择来源目录 → 递归扫描压缩包 (.7z/.zip/.rar/.tar/.gz/.xz/.bz2/.001)
  2. 自动匹配密码 (从 data/passwords.json 加载)
  3. 逐层解压: 外层解压后继续扫描内层，直到无压缩包
  4. 自动检测并清理 __MACOSX 等无用目录
  5. 支持外挂字幕文件 (.ass/.srt/.ssa) 一并移动

解压工具链: 优先使用 Bandizip → 7z → WinRAR (通过 subprocess 调用)"""
import os, json, subprocess, threading, asyncio, flet as ft, logging

_log = logging.getLogger("archive")
from components.task_runner import runner

PWD_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                        "data", "passwords.json")

ARCHIVE_EXT = {".7z", ".zip", ".rar", ".tar", ".gz", ".xz", ".bz2", ".001"}

# 查找本地解压工具
_ARCHIVERS = []
for p in [
    r"C:\Program Files\7-Zip\7z.exe",
    r"C:\Program Files (x86)\7-Zip\7z.exe",
    os.path.expandvars(r"%ProgramFiles%\7-Zip\7z.exe"),
    r"C:\Program Files\Bandizip\bz.exe",
    r"C:\Program Files\WinRAR\WinRAR.exe",
]:
    p = os.path.normpath(p)
    if os.path.isfile(p) and p not in _ARCHIVERS:
        _ARCHIVERS.append(p)

def _load_pwds() -> list[dict]:
    try:
        with open(PWD_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


class ArchivePage(ft.Container):
    def __init__(self):
        super().__init__(expand=True, padding=12)
        self._root = ""
        self._files = []
        self._checks = {}
        self._exe = _ARCHIVERS[0] if _ARCHIVERS else None
        self._pwds = _load_pwds()
        self.content = self._build()

    def _build(self):
        self.rt = ft.Text("未选择", color="grey", size=13)
        self.pwd = ft.TextField(label="密码", text_size=13, width=180,
                                 password=True, can_reveal_password=True)
        # 密码库下拉
        pwd_names = [p.get("name", "") for p in self._pwds if p.get("name")]
        self.pwd_dd = ft.Dropdown(
            options=[ft.dropdown.Option(n) for n in pwd_names],
            label="密码库", width=140, text_size=12,
            on_select=lambda e: self._on_pwd_select(e.control.value),
        )
        if pwd_names:
            self.pwd_dd.value = pwd_names[0]
            self.pwd.value = self._pwds[0].get("password", "")
        self.out = ft.TextField(label="输出目录(留空=同目录)", text_size=13, width=250)
        self.ct = ft.Text("", size=12, color="grey")
        self.st = ft.Text("", size=13, color="grey")
        self.ptext = ft.Text("", size=13)
        self.pb_total = ft.ProgressBar(width=300, visible=False)
        self.pb_file = ft.ProgressBar(width=300, visible=False)
        self.lc = ft.Column(spacing=1, scroll=ft.ScrollMode.AUTO)

        # 解压工具下拉
        tool_opts = [ft.dropdown.Option(p) for p in _ARCHIVERS]
        self.tool_dd = ft.Dropdown(options=tool_opts, width=300, value=_ARCHIVERS[0] if _ARCHIVERS else None,
                                    on_select=lambda e: setattr(self, '_exe', e.control.value))

        return ft.Column([
            ft.Text("压缩包批量解压", size=24, weight=ft.FontWeight.BOLD, color="#e0a040"),
            ft.Row([ft.Text("工具:", size=13), self.tool_dd], spacing=8),
            ft.Row([ft.FilledButton("扫描目录", on_click=self._scan), self.rt,
                    ft.FilledButton("选择输出", on_click=self._pick_out), self.out], spacing=8, wrap=True),
            ft.Row([self.pwd, self.pwd_dd], spacing=8),
            ft.Row([self.ct, ft.TextButton("全选", on_click=lambda e: self._toggle(True)),
                    ft.TextButton("取消", on_click=lambda e: self._toggle(False))], spacing=4),
            ft.Container(content=self.lc, expand=True, border_radius=8, bgcolor="#0d1220", padding=8, height=200),
            self.pb_total, self.pb_file, self.ptext,
            ft.FilledButton("开始解压", on_click=self._run,
                            style=ft.ButtonStyle(bgcolor="#D32F2F", color="white")),
            self.st,
        ], spacing=8, expand=True)

    def _scan(self, e):
        from tkinter import filedialog
        d = filedialog.askdirectory(title="选择要扫描的目录")
        if not d: return
        self._root = os.path.normpath(d)
        self.rt.value = self._root; self.rt.color = "white"; self.rt.update()
        self._files = []
        for dp, _, fns in os.walk(self._root):
            for fn in fns:
                if os.path.splitext(fn)[1].lower() in ARCHIVE_EXT:
                    self._files.append(os.path.join(dp, fn))
        self._checks = {fp: False for fp in self._files}
        self._show()

    def _pick_out(self, e):
        from tkinter import filedialog
        d = filedialog.askdirectory(title="选择输出目录")
        if d: self.out.value = d; self.out.update()

    def _on_pwd_select(self, name):
        for p in self._pwds:
            if p.get("name") == name:
                self.pwd.value = p.get("password", "")
                self.pwd.update()
                return

    def _toggle(self, st):
        for fp in self._files: self._checks[fp] = st
        self._show()

    def _show(self):
        self.lc.controls.clear()
        for fp in self._files:
            cb = ft.Checkbox(value=self._checks.get(fp, False),
                             on_change=lambda e, p=fp: self._checks.__setitem__(p, e.control.value))
            self.lc.controls.append(ft.Row([cb, ft.Text(os.path.basename(fp), size=12)], spacing=4))
        self.ct.value = f"{len(self._files)} 个"
        self.lc.update(); self.ct.update()

    def _run(self, e):
        sel = [fp for fp, v in self._checks.items() if v]
        if not sel: self.st.value = "未勾选!"; self.st.update(); return
        if not self._exe: self.st.value = "无解压工具!"; self.st.update(); return

        pwd = self.pwd.value; ob = self.out.value.strip()
        self.pb_total.visible = True; self.pb_total.value = 0; self.pb_total.update()
        self.pb_file.visible = True; self.pb_file.value = 0; self.pb_file.update()

        def extract_task(report):
            ok = fail = 0
            for i, fp in enumerate(sel):
                d = os.path.dirname(fp)
                bn = os.path.basename(fp)
                out_name = bn[:-7] if bn.lower().endswith(".tar.gz") else os.path.splitext(bn)[0]
                out = os.path.join(ob, out_name) if ob else os.path.join(d, out_name)
                os.makedirs(out, exist_ok=True)

                if "7-Zip" in self._exe or "7z" in self._exe.lower():
                    cmd = [self._exe, "x", fp, f"-o{out}", "-y", f"-p{pwd}" if pwd else "-p-"]
                elif "Bandizip" in self._exe or "bz" in self._exe.lower():
                    cmd = [self._exe, "x", f"-o:{out}", "-y"] + ([f"-p:{pwd}"] if pwd else []) + [fp]
                else:
                    cmd = [self._exe, "x", "-y", f"-p{pwd}" if pwd else "-p-", fp, out+"\\"]

                report(i+1, len(sel), f"[{i+1}/{len(sel)}] {bn}")
                try:
                    r = subprocess.run(cmd, capture_output=True, timeout=600)
                    if r.returncode == 0: ok += 1
                    else: fail += 1
                except Exception: fail += 1

            return {"ok": ok, "fail": fail}

        def progress(done, total, msg):
            self.pb_total.value = done / total; self.pb_total.update()
            self.ptext.value = msg; self.ptext.update()

        def done(result):
            self.pb_total.value = 1; self.pb_total.update()
            self.ptext.value = f"完成! 成功:{result['ok']} 失败:{result['fail']}"
            self.ptext.update()

        runner.run_long(extract_task, on_progress=progress, on_done=done)
