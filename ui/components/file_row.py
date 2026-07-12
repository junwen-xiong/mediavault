"""文件行"""
import flet as ft

def file_row(fn: str, sz: str, checked: bool, on_check, **buttons) -> ft.Row:
    """用法: file_row("video.mp4", "23MB", True, on_check, play=lambda: ..., rename=lambda: ...)"""
    btns = []
    if "play" in buttons:
        btns.append(ft.IconButton(ft.Icons.PLAY_ARROW, icon_size=14, on_click=lambda e: buttons["play"]()))
    if "copy" in buttons:
        btns.append(ft.IconButton(ft.Icons.COPY, icon_size=14, on_click=lambda e: buttons["copy"]()))
    if "rename" in buttons:
        btns.append(ft.TextButton("重命名", on_click=lambda e: buttons["rename"](), style=ft.ButtonStyle(padding=ft.Padding.all(4))))
    return ft.Row([
        ft.Checkbox(value=checked, on_change=lambda e: on_check(e.control.value)),
        ft.Text(fn, size=12, expand=True), ft.Text(sz, size=11, color="grey"),
    ] + btns, spacing=4)

if __name__ == "__main__":
    async def main(page: ft.Page):
        page.add(file_row("test.mp4", "23MB", True, lambda v: print(f"checked={v}"), play=lambda: print("play")))
    ft.run(main)
