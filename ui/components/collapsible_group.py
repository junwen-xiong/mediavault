"""可折叠分组组件 — 所有列表页统一使用

该组件生成一个可折叠/展开的列表头部，点击标题箭头切换展开状态。
当展开时，子内容跟随头部显示；当折叠时，仅显示头部。

使用场景:
    在所有需要分组展示数据的页面中使用（如入库页面、管理页面等），
    用于按类别或条件折叠/展开一组列表项。

API:
    collapsible_group(expanded, title, children, on_toggle,
                      header_buttons=None, color="#8899aa") -> list
        返回一个包含 [header] 或 [header, *children] 的列表，可直接放入 Column。

参数:
    expanded:       bool  — 初始是否展开
    title:          str   — 分组标题
    children:       list  — 子控件列表（展开时显示，折叠时隐藏）
    on_toggle:      callable — 点击标题箭头时的回调函数（无参）
    header_buttons: list  — 可选的额外按钮，添加到标题右侧
    color:          str   — 标题文字颜色（默认 #8899aa）

返回:
    list — 可直接通过 *list 解包或 extend 到父 Column 中

示例:
    def my_page():
        expanded = [True]
        def toggle():
            expanded[0] = not expanded[0]
            refresh()

        header = collapsible_group(expanded[0], "视频文件 (3个)", [
            ft.Text("  video1.mp4"),
            ft.Text("  video2.mp4"),
        ], toggle)
        column = ft.Column(header)
"""
import flet as ft


def collapsible_group(
    expanded: bool,
    title: str,
    children: list,
    on_toggle,
    header_buttons: list = None,
    color: str = "#8899aa",
) -> list:
    """创建可折叠分组。

    生成一个带展开/折叠箭头（▼/▶）的标题行，搭配一组子控件。
    当折叠时只返回标题行；展开时标题行下方跟随所有子控件。

    Args:
        expanded: 初始展开状态。True 显示子内容，False 仅显示标题。
        title: 分组标题文本。
        children: 子控件列表，仅在展开时显示。
        on_toggle: 无参回调，点击标题箭头时触发（由调用方维护 expanded 状态）。
        header_buttons: 可选的 Flet 控件列表，追加到标题行右侧。
        color: 标题文字颜色，十六进制格式，默认 #8899aa。

    Returns:
        包含标题行的列表 [header]，展开时追加 [header, *children]。
        可直接通过 FT.Column(controls=collapsible_group(...)) 使用。
    """
    # 根据当前展开状态选择箭头符号
    arrow = "▼" if expanded else "▶"

    # 标题行：箭头+标题文字（可点击切换）| 右侧额外按钮
    header = ft.Row(
        [
            # 点击箭头/标题切换展开/折叠状态
            ft.TextButton(
                f"{arrow} {title}",
                on_click=lambda e: on_toggle(),
                style=ft.ButtonStyle(color=color),
            ),
            *(header_buttons or []),
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
    )

    # 展开时返回标题+子内容，折叠时仅返回标题
    return [header] + children if expanded else [header]


if __name__ == "__main__":
    async def main(page: ft.Page):
        expanded = [False]

        def toggle():
            expanded[0] = not expanded[0]
            show()

        def show():
            page.clean()
            page.add(ft.Column(collapsible_group(expanded[0], "测试组 (3个)", [
                ft.Text("  item 1"),
                ft.Text("  item 2"),
                ft.Text("  item 3"),
            ], toggle)))

        show()

    ft.run(main)
