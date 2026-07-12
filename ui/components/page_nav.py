"""分页 — 所有列表页统一使用

═══════════════════════════════════════════════════════════
  API
═══════════════════════════════════════════════════════════

paginate(items, page) → (page_items, total_pages)
    切片数据列表，只返回当前页的数据。同时计算总页数。
    每页条数由 core.config.PAGE_SIZE 控制（默认 100）。

PageNav(on_change)
    创建分页导航控件。
    on_change: 用户点击上一页/下一页/跳转时的回调，传入目标页码(0-based)。

.update(page, total_pages)
    更新导航栏显示。传入当前页码和总页数，自动设置按钮禁用状态。
    扫描获取新数据后调用 nav.update(0, total_pages)。
    翻页后在 on_change 回调里调用 nav.update(new_page, total_pages)。

.reset()
    回到第 1 页。等同于 update(0, total_pages)。

.row
    分页导航的 Flet Row 控件，直接放入布局中。

═══════════════════════════════════════════════════════════
  完整使用示例
═══════════════════════════════════════════════════════════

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
from core.config import PAGE_SIZE


def paginate(items: list, page: int) -> tuple[list, int]:
    """切片 + 计算总页数。
    输入: items=全部数据列表, page=当前页码(0-based)
    返回: (当前页数据, 总页数)
    """
    total_pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * PAGE_SIZE
    return items[start:start + PAGE_SIZE], total_pages


class PageNav:
    """分页导航控件。包含上一页/下一页按钮、页码显示、跳转输入框。"""

    def __init__(self, on_change):
        self._on_change = on_change
        self._page = 0
        self._total = 1
        self._label = ft.Text("第1/1页", size=12, color="grey")
        self._jump = ft.TextField(hint_text="1-1", width=60, text_size=12)
        self._prev = ft.TextButton("上一页", on_click=lambda e: self._go(-1))
        self._next = ft.TextButton("下一页", on_click=lambda e: self._go(1))
        self._go_btn = ft.TextButton("GO", on_click=self._jump_to)
        self.row = ft.Row([
            self._prev, self._label, self._next,
            ft.Text("跳转:", size=12, color="grey"),
            self._jump, self._go_btn,
        ], alignment=ft.MainAxisAlignment.CENTER, spacing=4)

    def _safe_update(self, *controls):
        """批量 update，忽略未挂载错误"""
        for c in controls:
            try: c.update()
            except RuntimeError: pass

    def update(self, page: int, total_pages: int):
        """更新显示：传入当前页码和总页数。搜索/翻页后调用。"""
        self._page = max(0, min(page, total_pages - 1)) if total_pages > 0 else 0
        self._total = max(1, total_pages)
        self._label.value = f"第{self._page+1}/{self._total}页"
        self._jump.hint_text = f"1-{self._total}"
        self._prev.disabled = self._page <= 0
        self._next.disabled = self._page >= self._total - 1
        self._safe_update(self._label, self._prev, self._next, self._jump)

    def reset(self):
        """重置到第一页。新搜索/新数据时调用。"""
        self.update(0, self._total)

    def _go(self, delta: int):
        """上一页/下一页 → on_change 回调父函数"""
        self._on_change(max(0, min(self._total - 1, self._page + delta)))

    def _jump_to(self, e):
        try:
            p = int(self._jump.value) - 1
            self._on_change(max(0, min(self._total - 1, p)))
        except ValueError: pass


# 兼容旧接口
def page_nav(page: int, total_pages: int, on_change) -> ft.Row:
    """旧接口，返回 Row"""
    nav = PageNav(on_change)
    nav.update(page, total_pages)
    return nav.row


if __name__ == "__main__":
    async def main(page: ft.Page):
        page.padding = 20
        p = [0]
        st = ft.Text("第1页", size=16)

        def go(np):
            p[0] = np; st.value = f"第{np+1}页"; st.update()

        nav = PageNav(go)
        nav.update(0, 5)
        page.add(st, nav.row)
    ft.run(main)
