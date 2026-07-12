"""MediaVault — 桌面入口"""
import os, sys, json, flet as ft
from ui.preprocess.password import PasswordPage
from ui.preprocess.archive import ArchivePage
from ui.preprocess.junk import JunkPage

PREFS = os.path.join(os.path.dirname(__file__), "data", "prefs.json")


def _load_prefs() -> dict:
    try:
        with open(PREFS, encoding="utf-8") as f: return json.load(f)
    except Exception: return {}


def _save_pref(key: str, value: str):
    prefs = _load_prefs()
    prefs[key] = value
    os.makedirs(os.path.dirname(PREFS), exist_ok=True)
    with open(PREFS, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)


def _log(msg):
    print(f"[MV] {msg}", file=sys.stderr, flush=True)


# ── 占位页面 ──────────────────────────────────────────────

class Placeholder(ft.Container):
    def __init__(self, title: str, color: str = "#8899aa"):
        super().__init__(expand=True, padding=24)
        self.content = ft.Column([
            ft.Text(title, size=28, weight=ft.FontWeight.BOLD, color=color),
            ft.Text("功能开发中...", size=14, color="grey"),
        ], spacing=12)


# ── 主界面 ────────────────────────────────────────────────

class MediaVaultApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self._pages = {}
        self._lib_path = _load_prefs().get("library_path", "")
        self._build()
        if self._lib_path and os.path.isdir(self._lib_path):
            _log(f"auto-load library: {self._lib_path}")

    def _build(self):
        self.lib_text = ft.Text(
            self._lib_path or "未选择库目录",
            size=11, color="white" if self._lib_path else "grey",
            overflow=ft.TextOverflow.ELLIPSIS, max_lines=2,
        )

        sidebar = ft.Container(
            width=180, bgcolor="#0d1220", border_radius=12, padding=12,
            content=ft.Column([
                ft.Row([
                    ft.Text("MediaVault", size=20, weight=ft.FontWeight.BOLD, color="#fff"),
                    ft.IconButton(ft.Icons.SETTINGS, icon_size=18, tooltip="设置",
                                  on_click=self._show_settings),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Divider(height=1, color="#1a2540"),
                self.lib_text,
                ft.Divider(height=1, color="#1a2540"),
                *self._nav_buttons(),
            ], spacing=4),
        )

        self.content_area = ft.Container(expand=True)
        self.page.add(ft.Row([
            sidebar,
            ft.VerticalDivider(width=1, color="#1a2540"),
            self.content_area,
        ], expand=True, spacing=0))
        self.page.update()
        self._switch("import")

    def _show_settings(self, e):
        """设置弹窗：选择库目录"""
        from tkinter import filedialog

        def pick():
            d = filedialog.askdirectory(title="选择库目录")
            if not d: return
            self._lib_path = os.path.normpath(d)
            self.lib_text.value = self._lib_path
            self.lib_text.color = "white"
            self.lib_text.update()
            _save_pref("library_path", self._lib_path)
            lib_status.value = self._lib_path
            lib_status.update()
            _log(f"library set: {self._lib_path}")

        lib_status = ft.Text(self._lib_path or "未设置", size=14, color="grey")
        dlg = ft.AlertDialog(
            title=ft.Text("设置"),
            content=ft.Column([
                ft.Text("库目录:", size=12, color="#667788"),
                ft.Row([lib_status, ft.ElevatedButton("选择", on_click=lambda e: pick())], spacing=8),
            ], spacing=12, width=400),
            actions=[ft.TextButton("关闭", on_click=lambda ev: self._close_dlg())],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    def _build_preprocess(self):
        """预处理页面 — 按钮组切换"""
        sub_pages = {
            "password": PasswordPage(),
            "archive":  ArchivePage(),
            "junk":     JunkPage(),
        }
        content = ft.Container(expand=True)
        content.content = sub_pages["password"]

        def switch_sub(key):
            content.content = sub_pages[key]
            content.update()

        return ft.Column([
            ft.Text("文件预处理", size=28, weight=ft.FontWeight.BOLD, color="#e0a040"),
            ft.Row([
                ft.FilledButton("密码管理", on_click=lambda e: switch_sub("password")),
                ft.FilledButton("压缩包解压", on_click=lambda e: switch_sub("archive")),
                ft.FilledButton("垃圾清理", on_click=lambda e: switch_sub("junk")),
            ], spacing=8),
            content,
        ], spacing=12, expand=True)

    def _close_dlg(self):
        if self.page.overlay: self.page.overlay[-1].open = False
        self.page.update()

    def _nav_buttons(self):
        items = [
            ("🔧", "预处理", "preprocess", "#e0a040"),
            ("📥", "入库", "import", "#00b894"),
            ("📋", "管理", "manage", "#e9a040"),
            ("🗄️", "数据库", "database", "#e94560"),
            ("🌐", "服务", "server", "#667788"),
        ]
        btns = []
        for icon, label, key, color in items:
            btns.append(
                ft.TextButton(
                    content=ft.Text(f"{icon}  {label}", size=14, color=color),
                    on_click=lambda e, k=key: self._switch(k),
                    style=ft.ButtonStyle(padding=ft.Padding.only(left=8, top=4, bottom=4)),
                )
            )
        return btns

    def _switch(self, key: str):
        if key not in self._pages:
            if key == "import":
                self._pages[key] = Placeholder("视频入库", "#00b894")
            elif key == "manage":
                self._pages[key] = Placeholder("媒体管理", "#e9a040")
            elif key == "database":
                self._pages[key] = Placeholder("数据库管理", "#e94560")
            elif key == "preprocess":
                self._pages[key] = self._build_preprocess()
            elif key == "server":
                self._pages[key] = Placeholder("Web 服务", "#667788")
        self.content_area.content = self._pages[key]
        self.content_area.update()
        _log(f"switch to {key}")


async def main(page: ft.Page):
    page.title = "MediaVault"
    page.window.width = 1100
    page.window.height = 740
    page.window.min_width = 900
    page.window.min_height = 600
    page.padding = 12
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0a0e17"
    MediaVaultApp(page)


ft.run(main)
