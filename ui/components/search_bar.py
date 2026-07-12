"""搜索栏"""
import flet as ft

def search_mode_dd() -> ft.Dropdown:
    return ft.Dropdown(options=[ft.dropdown.Option("文件名"), ft.dropdown.Option("标签")], width=100, value="文件名")

if __name__ == "__main__":
    async def main(page: ft.Page):
        page.add(ft.Text("search_bar OK"))
    ft.run(main)
