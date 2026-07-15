"""工具栏 — 全选/取消/删除 + 分页导航，所有列表页统一使用

提供一个统一的底部工具栏布局，左侧放置操作按钮（全选、取消全选、
删除勾选等），右侧放置分页导航控件。适用于所有需要列表展示的页面，
确保操作入口一致。

使用场景:
    入库页面、管理页面的列表底部工具栏。

API:
    list_toolbar(on_select_all=None, on_deselect_all=None, on_delete=None,
                 extra_buttons=None, page=None, total_pages=None,
                 on_page_change=None) -> ft.Row
        创建列表页底部工具栏行。

参数:
    on_select_all:   callable — "全选"按钮回调（无参）
    on_deselect_all: callable — "取消"按钮回调（无参）
    on_delete:       callable — "删除勾选"按钮回调，签名 on_delete(e)，
                                按钮背景红色 (#D32F2F)
    extra_buttons:   list    — 额外的 Flet 控件，追加到操作按钮组末尾
    page:            int     — 当前页码（0-based），提供时显示分页导航
    total_pages:     int     — 总页数，提供时显示分页导航
    on_page_change:  callable — 翻页回调，签名 on_page_change(page: int)

返回:
    ft.Row — 包含左右两个子 Row 的弹性布局行。
             左侧为操作按钮组，右侧为分页导航。
             不提供分页参数时仅返回左侧按钮组。

示例:
    toolbar = list_toolbar(
        on_select_all=lambda: select_all(),
        on_deselect_all=lambda: deselect_all(),
        on_delete=lambda e: delete_selected(),
        extra_buttons=[ft.TextButton("导出", on_click=on_export)],
        page=0, total_pages=10,
        on_page_change=lambda p: go_to_page(p),
    )
    page.add(toolbar)
"""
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
    """创建列表页统一底部工具栏。

    左侧按钮区域支持全选、取消全选、删除勾选三个标准操作，
    以及通过 extra_buttons 扩展的自定义按钮。
    右侧分页区域通过 page_nav 组件提供上一页/下一页/跳转功能。

    Args:
        on_select_all:   全选按钮回调（无参）。为 None 时不显示该按钮。
        on_deselect_all: 取消全选按钮回调（无参）。为 None 时不显示该按钮。
        on_delete:       删除勾选按钮回调，接收 event 参数。
                         为 None 时不显示该按钮。
                         按钮使用红色背景 (#D32F2F) 表示危险操作。
        extra_buttons:   额外按钮列表，追加到标准按钮之后。
        page:            当前页码（0-based）。为 None 时不显示分页区域。
        total_pages:     总页数。为 None 时不显示分页区域。
        on_page_change:  翻页回调，接收目标页码（0-based）。

    Returns:
        配置好的 ft.Row 控件。带分页时为左右分布 (SPACE_BETWEEN)，
        无分页时仅左侧按钮组左对齐。
    """
    btns = []

    # 全选按钮
    if on_select_all:
        btns.append(
            ft.TextButton("全选", on_click=lambda e: on_select_all())
        )

    # 取消全选按钮
    if on_deselect_all:
        btns.append(
            ft.TextButton("取消", on_click=lambda e: on_deselect_all())
        )

    # 删除勾选按钮（危险操作，红色背景）
    if on_delete:
        btns.append(
            ft.FilledButton(
                "删除勾选",
                on_click=lambda e: on_delete(e),
                style=ft.ButtonStyle(bgcolor="#D32F2F", color="white"),
            )
        )

    # 追加额外按钮
    if extra_buttons:
        btns.extend(extra_buttons)

    # 右侧分页导航
    nav = None
    if page is not None and total_pages is not None and on_page_change:
        nav = page_nav(page, total_pages, on_page_change)

    if nav:
        # 带分页导航：左右分布
        return ft.Row(
            [ft.Row(btns, spacing=8), nav],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        )
    # 无分页导航：仅按钮组
    return ft.Row(btns, spacing=8)


if __name__ == "__main__":
    async def main(page: ft.Page):
        page.padding = 20
        page.add(list_toolbar(
            on_select_all=lambda: print("全选"),
            on_deselect_all=lambda: print("取消"),
            on_delete=lambda: print("删除"),
            page=0,
            total_pages=5,
            on_page_change=lambda p: print(f"page={p}"),
        ))

    ft.run(main)
