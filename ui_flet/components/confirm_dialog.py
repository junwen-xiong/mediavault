"""确认弹窗 / 关闭弹窗 — 所有删除/不可逆操作统一使用

提供统一的确认对话框和弹窗关闭工具函数，确保应用中所有
危险操作（删除、批量修改等）都经过用户确认，行为一致。

使用场景:
    所有需要用户二次确认的操作，如删除文件、批量改标签等。
    close_dialog 用于统一关闭当前最上层弹窗。

API:
    close_dialog(page) -> None
        关闭当前最上层的 AlertDialog。

    show_confirm(page, title, msg, on_confirm, danger=True) -> None
        显示一个确认/取消对话框。

参数:
    page:       ft.Page — 当前页面对象
    title:      str     — 弹窗标题
    msg:        str     — 提示消息正文
    on_confirm: callable — 用户点击确认后的回调（无参）
    danger:     bool    — 是否为危险操作（默认 True），
                          为 True 时确认按钮显示"确认删除"且背景为红色

示例:
    def delete_file(file_id):
        show_confirm(
            page,
            "删除文件",
            f"确定要删除 '{filename}' 吗？此操作将文件移至回收站。",
            on_confirm=lambda: do_delete(file_id),
            danger=True,
        )
"""
import flet as ft


def close_dialog(page: ft.Page):
    """关闭当前最上层弹窗。

    所有页面统一使用此函数关闭弹窗，确保行为一致。
    通过设置 overlay 中最后一个 AlertDialog 的 open=False 来关闭。

    Args:
        page: 当前页面的 ft.Page 实例。
    """
    if page.overlay:
        # 关闭最上层的 AlertDialog
        page.overlay[-1].open = False
        page.update()


def show_confirm(
    page: ft.Page,
    title: str,
    msg: str,
    on_confirm,
    danger: bool = True,
):
    """显示确认/取消对话框。

    弹窗包含"取消"和"确认"两个按钮。点击确认后执行 on_confirm 回调，
    然后自动关闭弹窗。危险操作时确认按钮红色高亮并显示"确认删除"文字。

    Args:
        page:       当前页面的 ft.Page 实例。
        title:      弹窗标题。
        msg:        确认消息正文。
        on_confirm: 用户点击确认时的回调函数（无参）。
        danger:     是否为危险操作。为 True 时:
                    - 确认按钮文字为"确认删除"
                    - 按钮背景色为红色 (#D32F2F)
                    为 False 时使用默认样式,文字为"确认"。
    """
    dlg = ft.AlertDialog(
        title=ft.Text(title),
        content=ft.Text(msg, size=14),
        actions=[
            # 取消按钮：仅关闭弹窗
            ft.TextButton("取消", on_click=lambda e: close_dialog(page)),
            # 确认按钮：关闭弹窗后执行用户回调
            ft.FilledButton(
                "确认删除" if danger else "确认",
                on_click=lambda e: (close_dialog(page), on_confirm()),
                # 危险操作使用红色背景
                style=ft.ButtonStyle(
                    bgcolor="#D32F2F", color="white"
                ) if danger else None,
            ),
        ],
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()


if __name__ == "__main__":
    async def main(page: ft.Page):
        page.padding = 20
        page.add(ft.FilledButton("测试", on_click=lambda e: show_confirm(
            page,
            "删除测试",
            "确定吗？",
            lambda: page.add(ft.Text("已删除!")),
        )))

    ft.run(main)
