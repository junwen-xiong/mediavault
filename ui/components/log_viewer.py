"""
日志查看器 — 在 Flet 界面中实时查看日志

用法:
    from ui.components.log_viewer import LogViewer

    viewer = LogViewer()
    page.add(viewer)          # 嵌入页面
    viewer.refresh()          # 手动刷新
    viewer.start_auto()       # 每秒自动刷新
"""
import flet as ft
from log.handler import read_logs


# 等级 → 颜色映射
LEVEL_COLORS = {
    "INFO":    "#00b894",   # 绿色
    "WARNING": "#e9a040",   # 黄色
    "ERROR":   "#e94560",   # 红色
    "CRITICAL":"#e94560",
    "DEBUG":   "#667788",   # 灰色
}


class LogViewer(ft.Container):
    """嵌入式日志查看器，支持等级筛选和自动刷新。

    显示最近 N 条日志，每条包含时间、等级标签、模块名、消息内容。
    等级标签使用颜色区分：绿=INFO, 黄=WARNING, 红=ERROR。

    Args:
        max_lines: 最多显示的日志行数，默认 200
        height:    查看器高度，默认 400
    """

    def __init__(self, max_lines: int = 200, height: int = 400):
        super().__init__(expand=True, padding=8)
        self._max_lines = max_lines
        self._auto = False
        self._level = "all"

        self._list = ft.ListView(spacing=2, expand=True, auto_scroll=True)
        self._filter_dd = ft.Dropdown(
            options=[
                ft.dropdown.Option("all", "全部"),
                ft.dropdown.Option("info", "INFO"),
                ft.dropdown.Option("warning", "WARNING"),
                ft.dropdown.Option("error", "ERROR"),
            ],
            value="all", width=110, text_size=12,
            on_select=lambda e: self._on_filter(e.control.value),
        )
        self._count_text = ft.Text("", size=11, color="#667788")
        self._auto_btn = ft.IconButton(
            ft.Icons.PLAY_ARROW, icon_size=14, tooltip="自动刷新",
            on_click=lambda e: self.start_auto(),
        )

        self.content = ft.Column([
            ft.Row([
                ft.Text("📋 日志", size=13, weight=ft.FontWeight.BOLD, color="#8899aa"),
                self._filter_dd,
                self._auto_btn,
                ft.IconButton(
                    ft.Icons.REFRESH, icon_size=14, tooltip="手动刷新",
                    on_click=lambda e: self.refresh(),
                ),
                ft.IconButton(
                    ft.Icons.DELETE, icon_size=14, tooltip="清空显示",
                    on_click=lambda e: self._clear(),
                ),
                self._count_text,
            ], spacing=4),
            ft.Container(
                content=self._list,
                expand=True, border_radius=6,
                bgcolor="#0a0f18", padding=6,
                border=ft.Border.all(1, "#1e2a3a"),
            ),
        ], spacing=4, expand=True)
        # 初始刷新延迟到 did_mount（控件挂载到 page 后才能 update）

    def did_mount(self):
        """控件挂载到页面后首次加载日志。"""
        self.refresh()

    # ── 公开 API ──────────────────────────────────────────

    def refresh(self):
        """从日志文件重新加载并渲染。"""
        entries = read_logs(self._level, self._max_lines)
        self._list.controls.clear()

        if not entries:
            self._list.controls.append(
                ft.Text("暂无日志记录", size=12, color="#667788"))
        else:
            for e in entries:
                color = LEVEL_COLORS.get(e["level"], "#667788")
                # 单行布局: [时间] [等级标签] 模块: 消息
                row = ft.Row([
                    ft.Text(e["time"], size=11, color="#3a4a5a",
                            width=68, font_family="Consolas"),
                    ft.Container(
                        content=ft.Text(e["level"], size=10, color="#fff",
                                        weight=ft.FontWeight.BOLD),
                        bgcolor=color, border_radius=4,
                        padding=ft.Padding.only(left=4, right=4, top=1, bottom=1),
                        width=58, alignment=ft.Alignment(0, 0),
                    ),
                    ft.Text(f"{e['module']}:", size=11, color="#5a6a7e",
                            width=100, font_family="Consolas"),
                    ft.Text(e["msg"], size=11, color="#cdd6e0", expand=True),
                ], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER)
                self._list.controls.append(row)

        self._count_text.value = f"共 {len(entries)} 条"
        self._update_if_mounted()

    def start_auto(self, interval: float = 2.0):
        """开始自动刷新（每 interval 秒）。

        再次点击按钮可停止。
        """
        if self._auto:
            self._auto = False
            self._auto_btn.icon = ft.Icons.PLAY_ARROW
            self._auto_btn.update()
            return

        self._auto = True
        self._auto_btn.icon = ft.Icons.PAUSE
        self._auto_btn.update()
        self._tick()

    def _tick(self):
        """定时刷新 tick，通过 page.run_task 调度。"""
        if not self._auto:
            return
        self.refresh()
        import asyncio
        try:
            # 使用 page 的异步调度器
            self.page.run_task(self._sleep_and_tick)
        except Exception:
            pass

    async def _sleep_and_tick(self):
        import asyncio
        await asyncio.sleep(2)
        self._tick()

    def _update_if_mounted(self):
        """安全更新——仅在控件已挂载到页面时调用 update()。"""
        try:
            if hasattr(self, 'page') and self.page:
                self._count_text.update()
                self._list.update()
        except RuntimeError:
            pass  # 控件尚未挂载，跳过

    # ── 内部 ──────────────────────────────────────────────

    def _on_filter(self, level: str):
        self._level = level
        self.refresh()

    def _clear(self):
        self._list.controls.clear()
        self._list.controls.append(
            ft.Text("已清空显示（日志文件未删除）", size=12, color="#667788"))
        self._count_text.value = "共 0 条"
        self._update_if_mounted()
