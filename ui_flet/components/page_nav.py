"""分页导航 — 所有列表页统一使用

提供数据分页切片工具和分页导航控件。支持上一页/下一页按钮、
页码显示和页码跳转输入框。

使用场景:
    所有需要分页显示数据列表的页面（管理页面搜索结果、入库页面文件列表等）。

API 概览:
    paginate(items, page) -> tuple[list, int]
        将数据列表切片，只返回当前页的数据，同时计算总页数。
        每页条数由 core.config.PAGE_SIZE 控制（默认 100）。

    PageNav(on_change)
        分页导航控件类。包含上一页/下一页按钮、页码标签、跳转输入框。
        - .update(page, total_pages): 更新显示状态
        - .reset(): 重置到第一页
        - .row: Flet Row 控件，可直接放入布局

    page_nav(page, total_pages, on_change) -> ft.Row
        旧接口兼容函数，返回可直接使用的 Row 控件。

使用示例:
    class MyPage:
        def __init__(self):
            self._page = 0
            self._nav = PageNav(on_change=lambda p: self._go_page(p))
            self.layout = ft.Column([..., self._nav.row])

        def _go_page(self, p):
            self._page = p
            self._nav.update(p, self._total_pages)
            self._show_list()  # 重建列表

        def _on_search(self):
            data = search()
            self._items = data
            page_items, total = paginate(data, 0)
            self._total_pages = total
            self._nav.reset()
            self._show_list()
"""
import flet as ft
from components.config import PAGE_SIZE


def paginate(items: list, page: int) -> tuple[list, int]:
    """对数据列表进行分页切片，并计算总页数。

    根据 PAGE_SIZE（默认 100）将完整数据列表分为多页，
    返回指定页的数据子集和总页数。

    Args:
        items: 完整的数据列表。
        page:  当前页码（0-based）。

    Returns:
        (page_items, total_pages) 元组：
        - page_items: 当前页的数据子列表。
        - total_pages: 总页数（至少为 1）。
    """
    # 计算总页数，向上取整，至少 1 页
    total_pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    # 将页码限制在有效范围内
    page = max(0, min(page, total_pages - 1))
    # 切片取当前页数据
    start = page * PAGE_SIZE
    return items[start:start + PAGE_SIZE], total_pages


class PageNav:
    """分页导航控件。

    包含"上一页""下一页"按钮、当前页码/总页数标签、以及页码跳转输入框。
    通过 on_change 回调通知外部页码变化。

    Attributes:
        row: ft.Row — 可直接放入布局的分页导航行。
    """

    def __init__(self, on_change):
        """初始化分页导航控件。

        Args:
            on_change: 页码变化回调函数，签名 on_change(page: int)，
                       接收 0-based 目标页码。
        """
        self._on_change = on_change
        self._page = 0
        self._total = 1

        # 页码显示标签："第1/1页"
        self._label = ft.Text("第1/1页", size=12, color="grey")

        # 跳转输入框，hint_text 显示 "1-总页数"
        self._jump = ft.TextField(hint_text="1-1", width=60, text_size=12)

        # 上一页/下一页按钮
        self._prev = ft.TextButton(
            "上一页", on_click=lambda e: self._go(-1)
        )
        self._next = ft.TextButton(
            "下一页", on_click=lambda e: self._go(1)
        )

        # 跳转确认按钮
        self._go_btn = ft.TextButton("GO", on_click=self._jump_to)

        # 组装导航行：上一页 | 页码标签 | 下一页 | 跳转输入 | GO
        self.row = ft.Row(
            [
                self._prev,
                self._label,
                self._next,
                ft.Text("跳转:", size=12, color="grey"),
                self._jump,
                self._go_btn,
            ],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=4,
        )

    def _safe_update(self, *controls):
        """批量更新控件，忽略未挂载（RuntimeError）错误。

        当控件尚未添加到页面时调用 update() 会抛出 RuntimeError，
        此方法静默忽略此类错误，避免在初始化阶段抛异常。

        Args:
            *controls: 要调用 update() 的 Flet 控件列表。
        """
        for c in controls:
            try:
                c.update()
            except RuntimeError:
                pass

    def update(self, page: int, total_pages: int):
        """更新导航栏显示。

        在搜索/翻页/数据变更后调用此方法刷新导航状态。
        自动更新页码标签、跳转输入框的 hint 文本、
        以及上一页/下一页按钮的禁用状态。

        Args:
            page:       当前页码（0-based）。
            total_pages:总页数。
        """
        # 限制页码在有效范围内；当总页数为 0 时置为 0
        self._page = (
            max(0, min(page, total_pages - 1))
            if total_pages > 0 else 0
        )
        self._total = max(1, total_pages)

        # 更新页码显示
        self._label.value = f"第{self._page + 1}/{self._total}页"
        # 更新跳转输入框提示
        self._jump.hint_text = f"1-{self._total}"

        # 第一页时禁用"上一页"，最后一页时禁用"下一页"
        self._prev.disabled = self._page <= 0
        self._next.disabled = self._page >= self._total - 1

        self._safe_update(self._label, self._prev, self._next, self._jump)

    def reset(self):
        """重置到第一页。

        新搜索或数据刷新后调用，保持总页数不变但将当前页置为第 0 页。
        等价于 update(0, self._total)。
        """
        self.update(0, self._total)

    def _go(self, delta: int):
        """相对翻页：上一页/下一页。

        计算目标页码（当前页 + delta），限制在 [0, total_pages-1] 范围内，
        然后通过 on_change 回调通知外部。

        Args:
            delta: 翻页偏移量，-1 为上一页，+1 为下一页。
        """
        target = max(0, min(self._total - 1, self._page + delta))
        self._on_change(target)

    def _jump_to(self, e):
        """跳转到指定页码。

        从跳转输入框读取用户输入的数字（1-based），
        转换为 0-based 页码后通过 on_change 回调通知外部。
        输入无效时静默忽略。

        Args:
            e: 按钮点击事件（未使用，仅满足 Flet 回调签名）。
        """
        try:
            p = int(self._jump.value) - 1  # 用户输入 1-based → 内部 0-based
            target = max(0, min(self._total - 1, p))
            self._on_change(target)
        except ValueError:
            # 输入非数字时不做任何操作
            pass


# ── 旧接口兼容 ──────────────────────────────────────────────────


def page_nav(page: int, total_pages: int, on_change) -> ft.Row:
    """旧接口兼容函数 — 快速创建分页导航 Row。

    内部创建 PageNav 实例，调用 update 初始化状态后返回 .row。
    适用于简单场景和一键集成。

    Args:
        page:        当前页码（0-based）。
        total_pages: 总页数。
        on_change:   翻页回调，签名 on_change(new_page: int)。

    Returns:
        可直接放入布局的 ft.Row 控件。
    """
    nav = PageNav(on_change)
    nav.update(page, total_pages)
    return nav.row


if __name__ == "__main__":
    async def main(page: ft.Page):
        page.padding = 20
        p = [0]
        st = ft.Text("第1页", size=16)

        def go(np):
            p[0] = np
            st.value = f"第{np + 1}页"
            st.update()

        nav = PageNav(go)
        nav.update(0, 5)
        page.add(st, nav.row)

    ft.run(main)
