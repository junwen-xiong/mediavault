"""搜索模式下拉选择器 — 所有搜索栏统一使用

提供搜索模式切换的下拉控件，支持"按文件名搜索"和"按标签搜索"
两种模式切换。此组件是搜索栏的组成部分，配合搜索输入框和
筛选条件共同构成完整的搜索功能。

使用场景:
    管理页面搜索栏、入库页面搜索栏等需要切换搜索方式的场景。

API:
    search_mode_dd() -> ft.Dropdown
        创建一个搜索模式切换下拉框。

返回:
    ft.Dropdown — 包含"文件名"和"标签"两个选项的下拉控件，
                  默认选中"文件名"。宽度 100px。

示例:
    mode_dd = search_mode_dd()
    search_input = ft.TextField(hint_text="搜索...", width=200)
    page.add(ft.Row([mode_dd, search_input]))

    # 获取当前搜索模式:
    def on_search(e):
        mode = mode_dd.value  # "文件名" 或 "标签"
        keyword = search_input.value
        # 根据 mode 执行不同的搜索逻辑
"""
import flet as ft


def search_mode_dd() -> ft.Dropdown:
    """创建搜索模式切换下拉框。

    返回一个包含"文件名"和"标签"两个选项的下拉控件，
    用于让用户选择搜索方式。默认选中"文件名"。

    Returns:
        ft.Dropdown 实例，宽度 100px，初始值为"文件名"。
    """
    return ft.Dropdown(
        options=[
            ft.dropdown.Option("文件名"),
            ft.dropdown.Option("标签"),
        ],
        width=100,
        value="文件名",
    )


if __name__ == "__main__":
    async def main(page: ft.Page):
        page.add(ft.Text("search_bar OK"))

    ft.run(main)
