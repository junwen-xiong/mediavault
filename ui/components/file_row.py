"""文件行组件 — 文件列表中单行显示

提供统一的文件行布局，包含勾选框、文件名、文件大小和可选的
操作按钮（播放、复制链接、重命名）。用于所有文件列表的展示。

使用场景:
    入库页面的待入库文件列表、管理页面的文件搜索结果列表等。

API:
    file_row(fn, sz, checked, on_check, **buttons) -> ft.Row
        创建一行文件展示控件。

参数:
    fn:       str  — 文件名
    sz:       str  — 文件大小的人类可读格式（如 "23MB"）
    checked:  bool — 勾选框的初始选中状态
    on_check: callable — 勾选状态变化回调，签名 on_check(checked: bool)
    **buttons: 关键字参数，可选键:
        - play:    callable — 播放按钮回调（显示 ▶ 图标）
        - copy:    callable — 复制链接按钮回调（显示 📋 图标）
        - rename:  callable — 重命名按钮回调（显示"重命名"文字按钮）

返回:
    ft.Row — 包含勾选框、文件名、文件大小、操作按钮的水平行。

示例:
    row = file_row(
        "video.mp4", "23MB", True,
        on_check=lambda v: print(f"选中={v}"),
        play=lambda: play_video("video.mp4"),
        rename=lambda: rename_file("video.mp4"),
    )
    column.controls.append(row)
"""
import flet as ft


def file_row(
    fn: str,
    sz: str,
    checked: bool,
    on_check,
    **buttons,
) -> ft.Row:
    """创建文件行控件。

    生成一个水平布局的行，包含勾选框、文件名、文件大小，
    以及根据关键字参数动态添加的操作按钮。

    Args:
        fn:       文件名（显示文本）。
        sz:       文件大小文本，建议使用人类可读格式如 "23MB"。
        checked:  勾选框初始状态，True 为已勾选。
        on_check: 勾选状态变化回调。接收一个 bool 参数，
                  表示新的勾选状态。
        **buttons: 动态操作按钮。支持的关键字:
                   - play:    ▶ 播放按钮回调（无参）
                   - copy:    📋 复制链接按钮回调（无参）
                   - rename:  "重命名"文字按钮回调（无参）

    Returns:
        配置好的 ft.Row 控件，包含所有子元素。
        文件名使用了 expand=True 以填充剩余空间。
        按钮根据传入的关键字参数按固定顺序排列。
    """
    btns = []

    # 播放按钮 — 仅在传入 play 回调时显示
    if "play" in buttons:
        btns.append(
            ft.IconButton(
                ft.Icons.PLAY_ARROW,
                icon_size=14,
                on_click=lambda e: buttons["play"](),
            )
        )

    # 复制链接按钮 — 仅在传入 copy 回调时显示
    if "copy" in buttons:
        btns.append(
            ft.IconButton(
                ft.Icons.COPY,
                icon_size=14,
                on_click=lambda e: buttons["copy"](),
            )
        )

    # 重命名按钮 — 仅在传入 rename 回调时显示
    if "rename" in buttons:
        btns.append(
            ft.TextButton(
                "重命名",
                on_click=lambda e: buttons["rename"](),
                style=ft.ButtonStyle(
                    padding=ft.Padding.all(4)
                ),
            )
        )

    # 组装行：勾选框 | 文件名(弹性填充) | 文件大小 | 操作按钮
    return ft.Row(
        [
            ft.Checkbox(
                value=checked,
                on_change=lambda e: on_check(e.control.value),
            ),
            ft.Text(fn, size=12, expand=True),
            ft.Text(sz, size=11, color="grey"),
        ] + btns,
        spacing=4,
    )


if __name__ == "__main__":
    async def main(page: ft.Page):
        page.add(
            file_row(
                "test.mp4", "23MB", True,
                on_check=lambda v: print(f"checked={v}"),
                play=lambda: print("play"),
            )
        )

    ft.run(main)
