"""MediaVault — 桌面应用入口 (Flet GUI)

该文件是整个 MediaVault 桌面程序的启动入口，负责构建 Flet 图形界面。
架构包含三个层次:

1. 设计系统色板 (C 常量字典) — 统一管理所有颜色 token，全局 UI 组件共享
2. ServerPage 类 — Web 服务管理子页面，通过 subprocess 启停 FastAPI 服务器
3. MediaVaultApp 类 — 主应用控制器，构建侧边栏导航 + 内容区懒加载

导航流程:
  main() → ft.app → MediaVaultApp.__init__ → _build() 布局
  → 用户点击侧边栏 → _switch() → 懒加载目标页 → _highlight_nav()

模块外公开类/函数:
  - main(page): Flet 应用入口，供 ft.run() 调用
  - MediaVaultApp: 主应用类（通常在 main 内实例化）
  - ServerPage: Web 服务子页面（由 _switch("server") 加载）
"""
import contextlib
import json
import os
import sys
import traceback

# 共享数据库组件（web-server/components/sqlite-store）：相对位置入 sys.path
sys.path.insert(0, os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "..", "components", "sqlite-store")))

import flet as ft

from log import get_logger
from ui.db_page import DbPage
from ui.import_page import ImportPage
from ui.manage_page import ManagePage
from ui.preprocess.archive import ArchivePage
from ui.preprocess.junk import JunkPage
from ui.preprocess.password import PasswordPage
from ui.preprocess.renamer import RenamerPage

_log = get_logger("main")

PREFS = os.path.join(os.path.dirname(__file__), "data", "prefs.json")

# ═══════════════════════════════════════════════════════════════
# 设计系统色板
# ═══════════════════════════════════════════════════════════════
# 所有 UI 组件的颜色值集中定义在此字典，确保全局统一。
# 修改一处即影响整个应用，避免各模块硬编码色值。
# 语义命名便于理解用途：accent=入库(绿), manage=管理(琥珀), etc.
C = {
    "bg":       "#0a0e17",   # 全局背景——深空蓝黑
    "sidebar":  "#0d1322",   # 侧边栏背景——略亮的深蓝
    "card":     "#111827",   # 卡片/弹窗背景
    "border":   "#1e2a3a",   # 分割线/边框
    "muted":    "#5a6a7e",   # 次要文字/禁用态
    "text":     "#cdd6e0",   # 正文主色
    "white":    "#ffffff",   # 高亮文字/标题
    "accent":   "#00b894",   # 入库页面主色 - 绿色
    "manage":   "#e9a040",   # 管理页面主色 - 琥珀
    "warn":     "#e0a040",   # 预处理页面主色 - 橙色
    "danger":   "#e94560",   # 数据库页面主色 - 红色
    "server":   "#60a5fa",   # 服务页面主色 - 蓝色
}


# ── 偏好工具函数 ──────────────────────────────────────────────

def _load_prefs() -> dict:
    """从 data/prefs.json 读取用户偏好，文件不存在或损坏时返回空字典。"""
    try:
        with open(PREFS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_pref(key: str, value: str):
    """保存单条偏好到 data/prefs.json，自动创建目录和文件。"""
    prefs = _load_prefs()
    prefs[key] = value
    os.makedirs(os.path.dirname(PREFS), exist_ok=True)
    with open(PREFS, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)


# ═══════════════════════════════════════════════════════════════
# Web 服务子页面
# ═══════════════════════════════════════════════════════════════
# 该页面通过 subprocess 启停同一项目中的 server.py（FastAPI 应用）。
# 使用状态指示灯（圆点）和服务地址文字实时反馈运行状态。

class ServerPage(ft.Container):
    """Web 服务管理面板（嵌入在侧边栏导航中的子页面）。

    提供一个启动/停止按钮组、一个状态指示灯（圆点）和局域网访问地址。
    _server 属性持有 subprocess.Popen 对象，用于后续 terminate()。
    """

    def __init__(self):
        """初始化空容器，_build() 填充内容。"""
        super().__init__(expand=True, padding=24)
        self._server = None          # subprocess.Popen 对象，None 或已退出
        self.content = self._build()

    def _build(self):
        """构建服务面板 UI：状态卡片 + 按钮组。

        状态指示灯 (status_dot) 为 8px 圆角方块，动画过渡 200ms；
        运行中 → accent 绿，停止 → muted 灰。
        """
        self.status_dot = ft.Container(
            width=8, height=8, border_radius=4,
            bgcolor=C["muted"], animate=200,
        )
        self.status_text = ft.Text("服务未启动", size=13, color=C["muted"])
        self.url_text = ft.Text("", size=12, color=C["muted"])

        # ── 启动回调 ──
        def start_server(e):
            """启动 server.py 子进程，更新状态灯和 URL 文字。

            如果已有进程在运行 (poll() is None) 则跳过，避免重复启动。
            子进程的 stdout/stderr 指向 DEVNULL，避免控制台污染。
            """
            if self._server and self._server.poll() is None:
                return
            import subprocess
            server_py = os.path.join(os.path.dirname(__file__), "server.py")
            self._server = subprocess.Popen(
                [sys.executable, server_py],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            self.status_dot.bgcolor = C["accent"]
            self.status_text.value = "运行中"
            self.status_text.color = C["accent"]
            self.url_text.value = "http://localhost:8000"
            self.url_text.color = C["text"]
            self.status_dot.update()
            self.status_text.update()
            self.url_text.update()

        # ── 停止回调 ──
        def stop_server(e):
            """终止子进程，重置状态灯和 URL 文字。

            若进程已自然退出则不做任何操作。
            """
            if self._server and self._server.poll() is None:
                self._server.terminate()
            self.status_dot.bgcolor = C["muted"]
            self.status_text.value = "服务未启动"
            self.status_text.color = C["muted"]
            self.url_text.value = ""
            self.status_dot.update()
            self.status_text.update()
            self.url_text.update()

        return ft.Column([
            ft.Text("Web 服务", size=24, weight=ft.FontWeight.BOLD, color=C["server"]),
            ft.Text("启动后局域网内任意设备浏览器访问媒体库", size=13, color=C["muted"]),
            ft.Divider(height=20, color="transparent"),

            # 状态卡片——集中显示指示灯、地址和说明
            ft.Container(
                content=ft.Column([
                    ft.Row([self.status_dot, self.status_text], spacing=8),
                    ft.Divider(height=8, color="transparent"),
                    self.url_text,
                    ft.Text("局域网: http://你的电脑IP:8000", size=11, color=C["muted"]),
                ], spacing=2),
                bgcolor=C["card"], border_radius=10, padding=20,
                border=ft.Border.all(1, C["border"]),
            ),

            ft.Divider(height=20, color="transparent"),

            # 操作按钮行
            ft.Row([
                ft.FilledButton("启动服务", icon=ft.Icons.PLAY_ARROW, on_click=start_server,
                                style=ft.ButtonStyle(bgcolor=C["accent"], color="white")),
                ft.FilledButton("停止服务", icon=ft.Icons.STOP, on_click=stop_server,
                                style=ft.ButtonStyle(bgcolor=C["danger"], color="white")),
                ft.TextButton("打开浏览器", icon=ft.Icons.OPEN_IN_BROWSER,
                              on_click=lambda e: os.startfile("http://localhost:8000")),
            ], spacing=8),
        ], spacing=4, expand=True)


# ═══════════════════════════════════════════════════════════════
# 主应用类
# ═══════════════════════════════════════════════════════════════

class MediaVaultApp:
    """MediaVault 桌面主应用控制器。

    职责:
      1. 构建侧边栏导航（含 5 个页面入口 + 库目录选择 + 设置）
      2. 通过 _switch() 懒加载页面实例并切换到目标页
      3. 管理库目录偏好 (library_path) 的读写
      4. 提供库目录设置弹窗 (tkinter.filedialog)

    页面列表:
      - import:   入库 （ui.import_page.ImportPage）
      - manage:   管理 （ui.manage_page.ManagePage）
      - database: 数据库管理（ui.db_page.DbPage）
      - preprocess: 预处理（内嵌密码/解压/去垃圾三个子页）
      - server:   Web 服务（ServerPage）

    导航交互:
      每个侧边栏导航项左侧有 3px 彩色边框作选中指示器，
      选中项的背景有 12% 透明度的主题色填充，实现"发光"视觉效果。
    """

    def __init__(self, page: ft.Page):
        """初始化应用，构建布局，默认切换到入库页。

        Args:
            page: Flet 页面实例，由 ft.run(main) 传入。
        """
        self.page = page
        self._pages = {}                              # 已加载页面缓存 {key: ft.Container}
        self._lib_path = _load_prefs().get("library_path", "")
        self._selected = "import"                     # 当前选中的导航项 key
        self._build()
        if self._lib_path and os.path.isdir(self._lib_path):
            _log.info(f"auto-load library: {self._lib_path}")

    def _build(self):
        """构建主界面布局：侧边栏 + 垂直分割线 + 内容区。

        侧边栏结构 (从上到下):
          1. Logo (🎬 + MediaVault)
          2. 库目录选择行（可点击打开设置弹窗）
          3. 导航项列表（_build_nav_items 生成）
          4. 底部"设置"按钮
        """
        # ── 侧边栏 ──
        self._nav_refs: dict[str, ft.Container] = {}

        # Logo 区域
        logo = ft.Container(
            content=ft.Row([
                ft.Container(
                    width=32, height=32, border_radius=8, bgcolor=C["accent"],
                    content=ft.Row(
                        [ft.Text("\U0001f3ac", size=16)],
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                ),
                ft.Text("MediaVault", size=18, weight=ft.FontWeight.BOLD, color=C["white"]),
            ], spacing=10),
            padding=ft.Padding.only(top=8, bottom=12, left=4, right=4),
        )

        # 库选择器
        from components import library
        libs = library.list_all()
        cur = library.current()
        lib_opts = [ft.dropdown.Option(lib["id"], f"{lib['id']} - {lib['name']}") for lib in libs]
        self.lib_dd = ft.Dropdown(
            options=lib_opts, value=cur["id"], width=180, text_size=11,
            on_select=lambda e: self._on_lib_change(e.control.value),
        )

        # 生成导航项列表
        nav_items = self._build_nav_items()

        # 侧边栏容器——Column 撑满高度
        sidebar = ft.Container(
            width=200, bgcolor=C["sidebar"], border_radius=12, padding=14,
            content=ft.Column([
                logo,
                self.lib_dd,
                ft.Divider(height=1, color=C["border"]),
                *nav_items,
                ft.Divider(height=1, color="transparent"),
                # 底部设置 + 日志按钮
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.SETTINGS, size=14, color=C["muted"]),
                        ft.Text("设置", size=12, color=C["muted"]),
                    ], spacing=6),
                    padding=8, border_radius=8, ink=True,
                    on_click=self._show_settings,
                ),
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.ARTICLE, size=14, color=C["muted"]),
                        ft.Text("日志", size=12, color=C["muted"]),
                    ], spacing=6),
                    padding=8, border_radius=8, ink=True,
                    on_click=self._show_log_viewer,
                ),
            ], spacing=0, expand=True),
        )

        # 内容区——初始为空，由 _switch() 填充
        self.content_area = ft.Container(expand=True)
        self.page.add(ft.Row([
            sidebar,
            ft.VerticalDivider(width=1, color=C["border"]),
            self.content_area,
        ], expand=True, spacing=0))
        self.page.update()
        self._switch("import")

    def _build_nav_items(self):
        """构建侧边栏导航项列表。

        每个导航项包含:
          - Material Design 图标（每个页面有独立颜色）
          - 标签文字
          - 简短描述（灰色小字）
          - 左侧 3px 彩色边框（选中态）
          - 半透明同色背景（选中态）

        使用 def 工厂函数 (lambda e, k=key) 避免闭包捕获循环变量问题，
        确保每个 on_click 绑定正确的 key。

        Returns:
            list[ft.Container]: 导航项容器列表。
        """
        items = [
            # (key,      标签,    图标,               色值,    描述)
            ("import",    "入库",    ft.Icons.DOWNLOAD,       C["accent"], "扫描文件并导入媒体库"),
            ("manage",    "管理",    ft.Icons.FOLDER_OPEN,    C["manage"], "浏览、搜索、编辑标签"),
            ("database",  "数据库",  ft.Icons.STORAGE,        C["danger"], "查看记录、修复库"),
            ("preprocess","预处理",  ft.Icons.TUNE,           C["warn"],   "密码管理、解压、去垃圾"),
            ("server",    "服务",    ft.Icons.LANGUAGE,       C["server"], "启动 Web 浏览服务"),
        ]

        containers = []
        for key, label, icon, color, desc in items:
            is_sel = (key == self._selected)

            c = ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(icon, size=18,
                                color=color if is_sel else C["muted"]),
                        ft.Text(label, size=13,
                                color=color if is_sel else C["text"],
                                weight=ft.FontWeight.W_600 if is_sel else ft.FontWeight.NORMAL),
                    ], spacing=10),
                    ft.Text(desc, size=10, color=color if is_sel else C["muted"]),
                ], spacing=2),
                padding=ft.Padding.only(left=12, top=8, bottom=8, right=8),
                border_radius=8,
                # 选中态：同色半透明背景；未选中：透明
                bgcolor=ft.Colors.with_opacity(0.12, color) if is_sel else None,
                # 选中态：3px 左侧彩色边框；未选中：透明边框
                border=ft.Border.only(
                    left=ft.BorderSide(3, color if is_sel else "transparent")),
                ink=True,
                on_click=lambda e, k=key: self._switch(k),
                animate=200,
            )
            self._nav_refs[key] = c
            containers.append(c)

        return containers

    def _highlight_nav(self, key: str):
        """更新侧边栏导航项的高亮状态。

        重置所有导航项为未选中态，然后仅将目标 key 对应的项设为选中。
        选中态效果: 半透明背景 + 3px 彩色左边框。

        Args:
            key: 目标导航项 key ('import'|'manage'|'database'|'preprocess'|'server')
        """
        items = [
            ("import",    ft.Icons.DOWNLOAD,       C["accent"]),
            ("manage",    ft.Icons.FOLDER_OPEN,    C["manage"]),
            ("database",  ft.Icons.STORAGE,        C["danger"]),
            ("preprocess", ft.Icons.TUNE,          C["warn"]),
            ("server",    ft.Icons.LANGUAGE,       C["server"]),
        ]
        self._selected = key
        for k, _icon, color in items:
            c = self._nav_refs.get(k)
            if not c:
                continue
            is_sel = (k == key)
            c.bgcolor = ft.Colors.with_opacity(0.12, color) if is_sel else None
            c.border = ft.Border.only(
                left=ft.BorderSide(3, color if is_sel else "transparent"))
            c.update()

    def _show_settings(self, e=None):
        """统一设置弹窗——库管理 + 时长阈值 + 服务密码。"""
        from tkinter import filedialog

        from components import library
        from components.tagger import load_duration, save_duration

        # ── 库管理 ──
        libs = library.list_all()
        cur = library.current()

        lib_status = ft.Text(
            f"当前: {cur.get('name','')} ({cur['path']})" if cur.get('name','') else "未打开任何库",
            size=12, color=C["accent"] if cur.get('name','') else C["muted"])

        lib_list = ft.Column(spacing=2)
        for lib in libs:
            is_cur = lib["id"] == cur["id"]
            lib_list.controls.append(
                ft.Row([
                    ft.Icon(ft.Icons.CHECK if is_cur else ft.Icons.FOLDER,
                            size=14, color=C["accent"] if is_cur else C["muted"]),
                    ft.Text(f"{lib['id']}", size=11, color=C["accent"] if is_cur else C["muted"], font_family="Consolas"),
                    ft.Text(f"{lib['name']}", size=12,
                            color=C["text"] if is_cur else C["muted"],
                            weight=ft.FontWeight.BOLD if is_cur else ft.FontWeight.NORMAL),
                    ft.Text(lib["path"], size=10, color=C["muted"]),
                ], spacing=6)
            )

        name_field = ft.TextField(label="库名(英文)", value="", width=130, text_size=12)

        def create_lib(e):
            d = filedialog.askdirectory(title="选择媒体存放目录")
            if not d: return
            name = name_field.value.strip() or os.path.basename(d.rstrip("/\\"))
            try:
                library.create(name, d)
                _save_pref("library_path", d)
                _log.info(f"library created: {name}")
                self._close_dlg()
                self._show_settings()  # 重新打开显示新库
            except ValueError as ex:
                lib_status.value = str(ex); lib_status.color = C["danger"]
                lib_status.update()

        def switch_lib(name):
            library.switch(lib["id"])
            p = library.current()
            _save_pref("library_path", p["path"])
            self._close_dlg()

        lib_section = ft.Column([
            ft.Text("库管理", size=14, weight=ft.FontWeight.BOLD, color=C["text"]),
            lib_status,
            ft.Divider(height=4, color="transparent"),
            ft.Container(content=lib_list, bgcolor=C["card"], border_radius=6,
                         padding=8, border=ft.Border.all(1, C["border"]),
                         height=100 if libs else 40),
            ft.Row([name_field, ft.Button("新建库", icon=ft.Icons.ADD,
                     on_click=create_lib)], spacing=8),
        ] if libs else ft.Column([
            ft.Text("库管理", size=14, weight=ft.FontWeight.BOLD, color=C["text"]),
            ft.Text("还没有库，请创建一个", size=12, color=C["muted"]),
            ft.Row([name_field, ft.Button("新建库", icon=ft.Icons.ADD,
                     on_click=create_lib)], spacing=8),
        ], spacing=6), spacing=6)

        # ── 时长阈值 ──
        dur_config = load_duration()
        dur_fields = {}
        for pt, threshold in dur_config.items():
            val = str(threshold).replace("min", "")
            dur_fields[pt] = ft.TextField(label=pt, value=val, width=100, text_size=12,
                                          keyboard_type=ft.KeyboardType.NUMBER)

        def save_dur(e=None):
            for pt, f in dur_fields.items():
                with contextlib.suppress(ValueError): dur_config[pt] = f"{int(f.value)}min"
            save_duration(dur_config)
            dur_msg.value = "已保存"; dur_msg.color = C["accent"]; dur_msg.update()

        dur_msg = ft.Text("", size=11)
        dur_section = ft.Column([
            ft.Text("时长阈值（≤阈值=短, >阈值=长）", size=14,
                    weight=ft.FontWeight.BOLD, color=C["text"]),
            ft.Row(list(dur_fields.values()), spacing=8, wrap=True),
            ft.Row([ft.Button("保存", on_click=save_dur), dur_msg], spacing=8),
        ], spacing=6)

        # ── 服务密码 ──
        pwd_field = ft.TextField(
            label="Web 服务密码", value=_load_prefs().get("server_password", "admin"),
            password=True, can_reveal_password=True, width=200, text_size=13)

        def save_pwd(e=None):
            _save_pref("server_password", pwd_field.value)
            pwd_msg.value = "已保存"; pwd_msg.color = C["accent"]; pwd_msg.update()

        pwd_msg = ft.Text("", size=11)
        pwd_section = ft.Column([
            ft.Text("服务密码", size=14, weight=ft.FontWeight.BOLD, color=C["text"]),
            ft.Text("Web 浏览器访问时的登录密码", size=12, color=C["muted"]),
            ft.Row([pwd_field, ft.Button("保存", on_click=save_pwd), pwd_msg], spacing=8),
        ], spacing=6)

        # 组装内容后创建弹窗
        content = ft.Column([
            lib_section,
            ft.Divider(height=1, color=C["border"]),
            dur_section,
            ft.Divider(height=1, color=C["border"]),
            pwd_section,
        ], spacing=10, width=500, scroll=ft.ScrollMode.AUTO)

        dlg = ft.AlertDialog(
            title=ft.Text("设置"),
            content=content,
            actions=[ft.TextButton("关闭", on_click=lambda ev: self._close_dlg())],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    def _build_preprocess(self):
        """构建"预处理"页面——内含三个子页面的标签切换。

        子页面:
          - password: 密码管理 (PasswordPage)
          - archive:  解压工具  (ArchivePage)
          - junk:     去垃圾工具 (JunkPage)

        使用一排按钮做标签切换，点击时替换 content 容器的子控件。

        Returns:
            ft.Column: 预处理页面根组件。
        """
        sub_pages = {
            "password": PasswordPage(),
            "archive":  ArchivePage(),
            "junk":     JunkPage(),
            "renamer":  RenamerPage(),
        }
        content = ft.Container(expand=True)
        content.content = sub_pages["password"]  # 默认显示密码管理

        tabs = [
            ("password", "密码管理", ft.Icons.KEY, "管理解压密码"),
            ("archive",  "解压",     ft.Icons.ARCHIVE, "批量解压压缩包"),
            ("junk",     "去垃圾",   ft.Icons.DELETE_SWEEP, "清除同名垃圾文件"),
            ("renamer",  "重命名",   ft.Icons.DRIVE_FILE_RENAME_OUTLINE, "批量重命名文件"),
        ]

        def switch_sub(key):
            """切换子页面: 将 content 的 content 替换为目标子页。"""
            content.content = sub_pages[key]
            content.update()

        tab_btns = []
        for key, label, icon, _ in tabs:
            # 使用工厂函数确保 lambda 正确捕获 key
            tab_btns.append(
                ft.FilledButton(label, icon=icon,
                                on_click=lambda e, k=key: switch_sub(k)),
            )

        return ft.Column([
            ft.Text("文件预处理", size=24, weight=ft.FontWeight.BOLD, color=C["warn"]),
            ft.Text("入库前的文件准备工具", size=13, color=C["muted"]),
            ft.Divider(height=16, color="transparent"),
            ft.Row(tab_btns, spacing=8),
            ft.Divider(height=12, color="transparent"),
            content,
        ], spacing=0, expand=True)

    def _on_lib_change(self, lid: str):
        """侧边栏库下拉切换时：切换库，重置页面缓存，刷新 UI。"""
        from components import library as lib_mgr
        if not lid or lid == lib_mgr.current()["id"]:
            return
        lib_mgr.switch(lid)
        _save_pref("last_library_id", lid)
        self._pages.clear()  # 清空所有已加载页面，下次打开重新初始化
        self._switch(self._selected)  # 回到当前导航页
        _log.info("library switched to %s", lid)

    def _show_log_viewer(self, e=None):
        """弹出日志查看器弹窗。"""
        from ui.components.log_viewer import LogViewer

        viewer = LogViewer(max_lines=300)
        dlg = ft.AlertDialog(
            title=ft.Text("日志查看器"),
            content=ft.Container(content=viewer, width=780, height=520),
            actions=[ft.TextButton("关闭", on_click=lambda ev: self._close_dlg())],
        )
        self.page.overlay.append(dlg)
        dlg.open = True
        self.page.update()

    def _close_dlg(self):
        """关闭页面最上层的 AlertDialog（弹窗）。"""
        if self.page.overlay:
            self.page.overlay[-1].open = False
        self.page.update()

    def _switch(self, key: str):
        """切换到指定页面：懒加载 + 错误处理。

        如果目标页面未加载，则首次创建实例并缓存。
        切换失败时在内容区展示红色错误信息 + 完整堆栈跟踪。

        Args:
            key: 目标页面 key ('import'|'manage'|'database'|'preprocess'|'server')
        """
        try:
            if key not in self._pages:
                # 首次访问——创建页面实例
                if key == "import":
                    self._pages[key] = ImportPage()
                elif key == "manage":
                    self._pages[key] = ManagePage()
                elif key == "database":
                    self._pages[key] = DbPage()
                elif key == "preprocess":
                    self._pages[key] = self._build_preprocess()
                elif key == "server":
                    self._pages[key] = ServerPage()
            self.content_area.content = self._pages[key]
            self.content_area.update()
            self._highlight_nav(key)
            _log.info(f"switch to {key}")
        except Exception:
            # 错误时展示内联错误信息，不弹窗
            _log.error(f"switch to {key} failed:\n{traceback.format_exc()}")
            self.content_area.content = ft.Container(
                content=ft.Column([
                    ft.Icon(ft.Icons.ERROR, size=32, color=C["danger"]),
                    ft.Text("页面加载失败", size=16, color=C["danger"]),
                    ft.Text(traceback.format_exc(), size=11, color=C["muted"],
                            font_family="Consolas"),
                ], spacing=8),
                padding=24, expand=True,
            )
            self.content_area.update()


# ═══════════════════════════════════════════════════════════════
# Flet 应用入口
# ═══════════════════════════════════════════════════════════════

async def main(page: ft.Page):
    """Flet 应用主入口函数。

    配置:
      - 窗口 1100x740，最小 900x600
      - 深色主题 (ThemeMode.DARK)，背景色 #0a0e17
      - 全局异常钩子：将 threading.excepthook 替换为日志记录版本，
        确保后台线程的未捕获异常不会静默丢失。

    Args:
        page: Flet 页面实例，由 ft.run() 传入。
    """
    import threading

    # ── 全局线程异常钩子 ──
    # 将 threading.excepthook 替换为日志版本，捕获所有后台线程的未处理异常。
    _orig_hook = threading.excepthook

    def _log_hook(args):
        """自定义 threading.excepthook：记录异常到日志，再调用原始钩子。"""
        _log.error(
            f"Unhandled in thread {args.thread.name}:\n"
            f"{traceback.format_exc() if args.exc_traceback else str(args.exc_value)}"
        )
        _orig_hook(args)

    threading.excepthook = _log_hook

    # ── 窗口配置 ──
    page.title = "MediaVault"
    page.window.width = 1100
    page.window.height = 740
    page.window.min_width = 900
    page.window.min_height = 600
    page.padding = 12
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = C["bg"]

    def on_close(e):
        """窗口关闭时强制退出，清理子进程。"""
        import os as _os
        _os._exit(0)

    page.on_close = on_close

    # 启动主应用
    MediaVaultApp(page)


# Flet 应用启动点
ft.run(main)
