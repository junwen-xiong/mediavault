"""文件批量重命名 — 前缀/后缀/扩展名"""
import os, logging
import flet as ft
from ui.components.confirm_dialog import show_confirm

_log = logging.getLogger("renamer")


def _compute(fname, ap, dp, as_, ds, ne):
    name, ext = os.path.splitext(fname)
    if dp and name.startswith(dp): name = name[len(dp):]
    if ds and name.endswith(ds): name = name[:-len(ds)]
    name = ap + name + as_
    if ne: ext = f".{ne.lstrip('.')}"
    return name + ext


class RenamerPage(ft.Container):
    def __init__(self):
        super().__init__(expand=True, padding=12)
        self._files: list[str] = []
        self.content = self._build()

    def _build(self):
        self.dt = ft.Text("未选择", color="grey", size=13)
        self.rules = [
            ft.TextField(label=l, width=130, text_size=13, on_change=self._prev)
            for l in ["添加前缀", "删除前缀", "添加后缀", "删除后缀", "改扩展名"]
        ]
        self.lc = ft.Column(spacing=1, scroll=ft.ScrollMode.AUTO)
        self.ct = ft.Text("", size=12, color="grey")
        self.st = ft.Text("", size=13, color="grey")

        return ft.Column([
            ft.Text("文件批量重命名", size=24, weight=ft.FontWeight.BOLD, color="#e0a040"),
            ft.Row([ft.Button("选择文件(可多选)", on_click=self._pick),
                    ft.Button("清除", on_click=self._clear), self.dt], spacing=8),
            ft.Row(self.rules, spacing=4, wrap=True),
            ft.Container(content=self.lc, expand=True, border_radius=8,
                         bgcolor="#0d1220", padding=8),
            ft.Row([self.ct,
                    ft.FilledButton("开始重命名", on_click=self._run,
                                    style=ft.ButtonStyle(bgcolor="#D32F2F", color="white")),
                    self.st], spacing=12),
        ], spacing=8, expand=True)

    def _pick(self, e):
        from tkinter import Tk, filedialog
        root = Tk(); root.withdraw(); root.attributes('-topmost', True)
        fs = filedialog.askopenfilenames(title="选择文件（可多选）", parent=root)
        root.destroy()
        if not fs: return
        for f in fs:
            fp = os.path.normpath(f)
            if fp not in self._files:
                self._files.append(fp)
        self.dt.value = f"已选 {len(self._files)} 个"
        self.dt.color = "white"; self.dt.update()
        self._prev(None)

    def _clear(self, e):
        self._files.clear(); self.lc.controls.clear()
        self.dt.value = "未选择"; self.dt.color = "grey"; self.dt.update()
        self.ct.value = self.st.value = ""
        self.lc.update(); self.ct.update(); self.st.update()

    def _prev(self, e):
        ap, dp, as_, ds, ne = [r.value for r in self.rules]
        self.lc.controls.clear()
        changed = 0
        for fp in self._files[:200]:
            old = os.path.basename(fp)
            new = _compute(old, ap, dp, as_, ds, ne)
            c = "#00b894" if old != new else "grey"
            self.lc.controls.append(ft.Row([
                ft.Text(f"{old} → {new}" if old != new else old, size=11, color=c, expand=True),
                ft.Text(os.path.dirname(fp), size=9, color="#555", width=140,
                        no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
                ft.IconButton(ft.Icons.CLOSE, icon_size=12, icon_color="red",
                              tooltip="移除", on_click=lambda _, f=fp: self._remove(f)),
            ], spacing=4))
            if old != new: changed += 1
        self.ct.value = f"{len(self._files)}文件, {changed}将改名"
        self.lc.update(); self.ct.update()

    def _remove(self, fp):
        self._files.remove(fp)
        self.dt.value = f"已选 {len(self._files)} 个"
        self.dt.update(); self._prev(None)

    def _run(self, e):
        if not self._files: return
        ap, dp, as_, ds, ne = [r.value for r in self.rules]
        changes = []
        for fp in self._files:
            old = os.path.basename(fp)
            new_name = _compute(old, ap, dp, as_, ds, ne)
            if old != new_name:
                dst = os.path.join(os.path.dirname(fp), new_name)
                if not os.path.exists(dst):
                    changes.append((fp, dst))
        if not changes:
            self.st.value = "无需重命名"; self.st.update(); return

        def do_rename():
            ok = fail = 0
            for src, dst in changes:
                try:
                    os.rename(src, dst)
                    idx = self._files.index(src)
                    self._files[idx] = dst
                    ok += 1
                except OSError: fail += 1
            self._prev(None)
            self.st.value = f"完成: {ok}成功, {fail}失败"
            self.st.color = "green" if fail == 0 else "orange"
            self.st.update()

        show_confirm(self.page, "确认重命名",
                     f"将重命名 {len(changes)} 个文件\n不可撤销！",
                     on_confirm=do_rename)
