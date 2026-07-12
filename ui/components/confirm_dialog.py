"""确认弹窗 — 所有删除/不可逆操作统一使用"""
import flet as ft


def show_confirm(page: ft.Page, title: str, msg: str, on_confirm, danger: bool = True):
    """用法: show_confirm(page, "删除", "确认？", on_confirm=lambda: do_del())"""
    def close():
        if page.overlay: page.overlay[-1].open = False; page.update()

    dlg = ft.AlertDialog(
        title=ft.Text(title), content=ft.Text(msg, size=14),
        actions=[
            ft.TextButton("取消", on_click=lambda e: close()),
            ft.FilledButton("确认删除" if danger else "确认",
                            on_click=lambda e: (close(), on_confirm()),
                            style=ft.ButtonStyle(bgcolor="#D32F2F", color="white") if danger else None),
        ],
    )
    page.overlay.append(dlg); dlg.open = True; page.update()


if __name__ == "__main__":
    async def main(page: ft.Page):
        page.padding = 20
        page.add(ft.FilledButton("测试", on_click=lambda e: show_confirm(
            page, "删除测试", "确定吗？", lambda: page.add(ft.Text("已删除!")))))
    ft.run(main)
