"""工具栏 — 全选/取消/删除 + 分页导航，所有列表页统一使用"""
import flet as ft
from ui.components.page_nav import page_nav


def list_toolbar(
    on_select_all=None,
    on_deselect_all=None,
    on_delete=None,
    extra_buttons: list = None,
    page: int = None,
    total_pages: int = None,
    on_page_change=None,
) -> ft.Row:
    """列表页统一底栏。左侧：操作按钮，右侧：分页导航。"""
    btns = []
    if on_select_all:
        btns.append(ft.TextButton("全选", on_click=lambda e: on_select_all()))
    if on_deselect_all:
        btns.append(ft.TextButton("取消", on_click=lambda e: on_deselect_all()))
    if on_delete:
        btns.append(ft.FilledButton("删除勾选", on_click=lambda e: on_delete(),
                     style=ft.ButtonStyle(bgcolor="#D32F2F", color="white")))
    if extra_buttons:
        btns.extend(extra_buttons)

    # 右侧分页导航
    nav = None
    if page is not None and total_pages is not None and on_page_change:
        nav = page_nav(page, total_pages, on_page_change)

    if nav:
        return ft.Row([ft.Row(btns, spacing=8), nav],
                      alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
    return ft.Row(btns, spacing=8)


if __name__ == "__main__":
    async def main(page: ft.Page):
        page.padding = 20
        page.add(list_toolbar(
            on_select_all=lambda: print("全选"),
            on_deselect_all=lambda: print("取消"),
            on_delete=lambda: print("删除"),
            page=0, total_pages=5, on_page_change=lambda p: print(f"page={p}"),
        ))
    ft.run(main)

