"""标签编辑弹窗 — 三级级联标签选择，所有改标签操作统一使用

提供单个文件和批量文件的标签编辑对话框。与 tag_picker 类似但封装在
AlertDialog 内部，并额外保留时长标签信息（管理页面使用）。

使用场景:
    - show_tag_edit_dialog:    单文件标签编辑（入库页面、管理页面）
    - show_batch_tag_dialog:   批量文件标签编辑（管理页面多选）

API:
    show_tag_edit_dialog(page, title, tree, current_tags=None,
                         on_apply=None, show_duration=False, dur_config=None) -> None
        弹出三级标签编辑对话框，支持级联选择。

    show_batch_tag_dialog(page, count, tree, on_apply=None) -> None
        弹出批量标签编辑对话框，显示所有可能的标签选项（不级联）。
"""
import json
import os

import flet as ft
from ui.components.confirm_dialog import close_dialog


def show_tag_edit_dialog(
    page: ft.Page,
    title: str,
    tree: dict,
    current_tags: list[str] = None,
    on_apply=None,
    show_duration: bool = False,
    dur_config: dict = None,
):
    """弹出三级标签编辑对话框。

    创建一个 AlertDialog，内含三级级联下拉菜单（喜好/类型/制作），
    以及取消/应用按钮。用户选择新标签后通过 on_apply 回调返回。

    Args:
        page:          当前页面的 ft.Page 实例。
        title:         弹窗标题文本。
        tree:          标签树字典，格式 {lv1: {lv2: {lv3: true}}}。
        current_tags:  当前标签列表，如 ['无感', '3D', 'AI制作', '短']。
                       前三级用于初始选中值，第四级（时长）在非管理页面默认保留。
        on_apply:      用户点击"应用"后的回调函数，签名 on_apply(new_tags: list)。
                       new_tags 为选中标签的列表，如 ['无感', '3D', 'AI制作']。
        show_duration: 是否显式显示时长标签信息。管理页面改标签时设为 True，
                       此时第四级时长标签不会被保留（时长由系统根据时长配置计算）。
        dur_config:    时长配置字典（当前未直接使用，为扩展预留）。
    """
    current = current_tags or []

    # 构建第一级选项列表
    lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]
    # 从当前标签确定各级初始选中值
    v1 = current[0] if len(current) > 0 else (
        lv1_opts[0].key if lv1_opts else None
    )
    v2 = current[1] if len(current) > 1 else None
    v3 = current[2] if len(current) > 2 else None

    # 创建三级下拉控件，初始仅第一级有完整选项
    lv1 = ft.Dropdown(
        options=lv1_opts, label="喜好", width=160, text_size=12, value=v1,
        on_select=lambda e: _cascade(),
    )
    lv2 = ft.Dropdown(
        options=[], label="类型", width=150, text_size=12, value=v2,
        on_select=lambda e: _cascade_lv3(),
    )
    lv3 = ft.Dropdown(
        options=[], label="制作", width=130, text_size=12, value=v3,
    )

    def _cascade():
        """根据第一级选中值级联刷新第二、三级选项。

        当用户更改喜好时，类型和制作下拉选项完全重建，
        并自动选中新的第一项（如果当前选中值不在新选项中）。
        """
        v = lv1.value
        types = tree.get(v, {}) if v else {}
        lv2.options = [ft.dropdown.Option(k) for k in types.keys()]
        # 如果当前 lv2 值不在新选项中，重置为第一个
        if lv2.value not in {o.key for o in lv2.options}:
            lv2.value = lv2.options[0].key if lv2.options else None
        # 级联刷新第三级
        _cascade_lv3()
        try:
            lv2.update()
            lv3.update()
        except Exception:
            pass

    def _cascade_lv3():
        """根据第一、二级选中值级联刷新第三级选项。

        当用户更改类型时，制作下拉选项完全重建，
        并自动选中新的第一项（如果当前选中值不在新选项中）。
        """
        v1_val, v2_val = lv1.value, lv2.value
        # 从树中获取当前喜好+类型下的所有制作方式
        methods = (
            tree.get(v1_val, {}).get(v2_val, {})
            if v1_val and v2_val else {}
        )
        lv3.options = [ft.dropdown.Option(k) for k in methods.keys()]
        if lv3.value not in {o.key for o in lv3.options}:
            lv3.value = lv3.options[0].key if lv3.options else None

    # 根据初始值执行级联初始化
    _cascade()

    def apply():
        """收集当前选中值，保留时长标签，关闭弹窗并触发回调。

        从三个下拉框收集选中的标签值，过滤掉 None。
        如果当前标签有第四级（时长标签）且不是在管理页面
        （show_duration=False），则保留时长标签。
        """
        new_tags = [v for v in [lv1.value, lv2.value, lv3.value] if v]
        # 保留旧的第四级标签（时长），除非是在管理页面显式展示时长时
        if len(current) > 3 and not show_duration:
            new_tags.append(current[3])
        close_dialog(page)
        if on_apply:
            on_apply(new_tags)

    # 构建对话框
    dlg = ft.AlertDialog(
        title=ft.Text(title),
        content=ft.Column([
            ft.Row([lv1, lv2, lv3], spacing=8),
        ], spacing=12, width=400),
        actions=[
            ft.TextButton("取消", on_click=lambda e: close_dialog(page)),
            ft.FilledButton("应用", on_click=lambda e: apply()),
        ],
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()


def show_batch_tag_dialog(
    page: ft.Page,
    count: int,
    tree: dict,
    on_apply=None,
):
    """批量标签编辑对话框。

    与单个编辑不同，批量编辑时三个级别独立显示所有可能的选项
    （不级联），方便批量设置时自由组合标签。

    Args:
        page:     当前页面的 ft.Page 实例。
        count:    待修改的文件数量，显示在弹窗标题中。
        tree:     标签树字典，格式 {lv1: {lv2: {lv3: true}}}。
        on_apply: 用户点击"应用"后的回调函数，签名 on_apply(new_tags: list)。
                  new_tags 为选中的标签列表，如 ['喜欢', '2D', 'AI制作']。
    """
    # 构建所有级别的选项列表（不分级联，全部展开）
    lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]

    # 从标签树中收集所有不重复的类型和制作方式
    all_types = set()
    all_methods = set()
    for types in tree.values():
        for t, methods in types.items():
            all_types.add(t)
            for m in methods:
                all_methods.add(m)

    # 创建三个下拉控件，均使用完整选项列表，无级联
    lv1 = ft.Dropdown(
        options=lv1_opts, label="喜好", width=120, text_size=12,
    )
    lv2 = ft.Dropdown(
        options=[ft.dropdown.Option(k) for k in sorted(all_types)],
        label="类型", width=120, text_size=12,
    )
    lv3 = ft.Dropdown(
        options=[ft.dropdown.Option(k) for k in sorted(all_methods)],
        label="制作", width=140, text_size=12,
    )

    def apply():
        """收集选中值，关闭弹窗并触发回调。"""
        new_tags = [v for v in [lv1.value, lv2.value, lv3.value] if v]
        close_dialog(page)
        if on_apply:
            on_apply(new_tags)

    # 构建对话框
    dlg = ft.AlertDialog(
        title=ft.Text(f"批量改标签 ({count}个)"),
        content=ft.Row([lv1, lv2, lv3], spacing=12),
        actions=[
            ft.TextButton("取消", on_click=lambda e: close_dialog(page)),
            ft.FilledButton("应用", on_click=lambda e: apply()),
        ],
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()
