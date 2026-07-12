"""可折叠分组 — 所有列表页统一使用"""
import flet as ft

def collapsible_group(expanded: bool, title: str, children: list, on_toggle,
                      header_buttons: list = None, color: str = "#8899aa") -> list:
    arrow = "▼" if expanded else "▶"
    header = ft.Row([
        ft.TextButton(f"{arrow} {title}", on_click=lambda e: on_toggle(), style=ft.ButtonStyle(color=color)),
        *(header_buttons or []),
    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
    return [header] + children if expanded else [header]

if __name__ == "__main__":
    async def main(page: ft.Page):
        expanded = [False]
        def toggle(): expanded[0] = not expanded[0]; show()
        def show():
            page.clean()
            page.add(ft.Column(collapsible_group(expanded[0], "测试组 (3个)", [
                ft.Text("  item 1"), ft.Text("  item 2"), ft.Text("  item 3")], toggle)))
        show()
    ft.run(main)
