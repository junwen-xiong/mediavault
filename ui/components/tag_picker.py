"""三级标签下拉选择器 — 喜好 -> 类型 -> 制作，支持级联

提供一个三级级联下拉菜单，用于选择媒体文件的标签分类：
  第一级（喜好）: 喜欢 / 无感 / 不喜欢
  第二级（类型）: 真人 / 2D / 3D
  第三级（制作）: AI制作 / 传统CG / 实拍 / 后期特效

当上一级选项变化时，下一级的选项会自动更新以匹配级联关系。
标签树数据默认从项目配置文件 data/video_library.json 中读取。
配置首次读取后会缓存到模块级全局变量 _DEFAULT_TREE 中。

使用场景:
    所有需要选择或修改标签的 UI 位置，包括入库页面、管理页面等。

API:
    tag_picker(selected=None, on_change=None, tree=None,
               width1=150, width2=140, width3=180) -> tuple[Dropdown, Dropdown, Dropdown]
        创建一个三级标签选择器，返回三个 Dropdown 控件的元组。

参数:
    selected:  list[str] — 初始选中值列表，如 ['无感', '3D', 'AI制作']
    on_change: callable — 回调函数 (level, value)，任意级变化时触发
    tree:      dict     — 标签树字典，格式 {lv1: {lv2: {lv3: true}}}。
                          不传则自动从配置文件读取并缓存。
    width1:    int      — 第一级下拉宽度，默认 100
    width2:    int      — 第二级下拉宽度，默认 90
    width3:    int      — 第三级下拉宽度，默认 120

返回:
    (lv1_dropdown, lv2_dropdown, lv3_dropdown) 三个 Dropdown 对象，
    已绑定级联事件，可直接放入 Row 布局。

示例:
    lv1, lv2, lv3 = tag_picker(
        selected=["无感", "3D", "AI制作"],
        on_change=lambda level, value: print(f"第{level}级选中: {value}"),
    )
    page.add(ft.Row([lv1, lv2, lv3]))
"""
import json
import os

import flet as ft

# 模块级缓存：标签树配置，首次读取后缓存避免重复 IO
_DEFAULT_TREE = None


def _default_tree() -> dict:
    """从项目配置文件加载标签树数据。

    从 data/video_library.json 中读取 tag_tree 字段。
    结果缓存在模块级变量 _DEFAULT_TREE 中，后续调用直接返回缓存。

    Returns:
        标签树字典，格式 {喜好: {类型: {制作: true}}}。
        读取失败或文件不存在时返回空字典。
    """
    global _DEFAULT_TREE
    if _DEFAULT_TREE is None:
        # 定位到项目根目录下的 data/video_library.json
        config = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "data",
            "video_library.json",
        )
        try:
            with open(config, encoding="utf-8") as f:
                _DEFAULT_TREE = json.load(f).get("tag_tree", {})
        except Exception:
            # 文件不存在或解析失败时兜底
            _DEFAULT_TREE = {}
    return _DEFAULT_TREE


def tag_picker(
    selected: list[str] = None,
    on_change=None,
    tree: dict = None,
    width1=100,
    width2=90,
    width3=120,
) -> tuple:
    """创建三级级联标签选择器（喜好 -> 类型 -> 制作）。

    生成三个 Dropdown 控件，分别对应三级标签。当用户更改任意一级的
    选择时，下级选项会自动级联更新。例如选择"喜好"后，"类型"下拉
    仅显示该喜好下可用的类型选项。

    Args:
        selected:  初始选中标签值列表，如 ['无感', '3D', 'AI制作']。
                   长度小于 3 时，未指定的级别从当前可用选项的第一个取值。
        on_change: 级联变化回调，签名 on_change(level, value)。
                   level: 0=喜好, 1=类型, 2=制作。
                   value: 当前选中值字符串。
        tree:      标签树字典。格式:
                   {"喜好1": {"类型1": {"制作1": true, ...}, ...}, ...}
                   不传时自动从 data/video_library.json 加载并缓存。
        width1:    第一级（喜好）下拉控件的宽度。
        width2:    第二级（类型）下拉控件的宽度。
        width3:    第三级（制作）下拉控件的宽度。

    Returns:
        (lv1, lv2, lv3) 元组，三个 ft.Dropdown 实例。
        每个 Dropdown 已绑定 on_select 事件和级联逻辑。
        调用方只需将其放入布局即可。
    """
    selected = selected or []
    tree = tree or _default_tree()

    # 构建第一级选项列表（所有喜好）
    lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]
    # 确定各级初始选中值：优先使用传入的 selected，否则取第一个可用选项
    v1 = selected[0] if len(selected) > 0 else (
        lv1_opts[0].key if lv1_opts else None
    )
    v2 = selected[1] if len(selected) > 1 else None
    v3 = selected[2] if len(selected) > 2 else None

    # 创建三个下拉控件
    lv1 = ft.Dropdown(
        options=lv1_opts, label="喜好", width=width1, text_size=12, value=v1
    )
    lv2 = ft.Dropdown(
        options=[], label="类型", width=width2, text_size=12, value=v2
    )
    lv3 = ft.Dropdown(
        options=[], label="制作", width=width3, text_size=12, value=v3
    )

    def _cascade(source=None):
        """根据当前选中值级联更新下级选项。

        根据 lv1 当前值更新 lv2 的选项列表，再根据 lv2 当前值
        更新 lv3 的选项列表。如果当前选中值在新列表中不存在，
        则自动选中第一个可用选项。

        Args:
            source: 触发来源标识："lv2"/"lv3" 或 None。
                    用于跳过不需要更新的控件，减少不必要的 update 调用。
        """
        v1_val = lv1.value
        # 从树中获取当前喜好下的所有类型
        types = tree.get(v1_val, {}) if v1_val else {}
        lv2.options = [ft.dropdown.Option(k) for k in types.keys()]
        # 如果当前 lv2 值不在新选项中，重置为第一个
        if lv2.value not in {o.key for o in lv2.options}:
            lv2.value = lv2.options[0].key if lv2.options else None

        v2_val = lv2.value
        # 从树中获取当前类型下的所有制作方式
        methods = types.get(v2_val, {}) if v2_val else {}
        lv3.options = [ft.dropdown.Option(k) for k in methods.keys()]
        # 如果当前 lv3 值不在新选项中，重置为第一个
        if lv3.value not in {o.key for o in lv3.options}:
            lv3.value = lv3.options[0].key if lv3.options else None

        # 选择性更新：非触发源对应的控件才需要刷新
        if source != "lv2":
            try:
                lv2.update()
            except Exception:
                pass
        if source != "lv3":
            try:
                lv3.update()
            except Exception:
                pass

        if on_change:
            on_change(1, lv1.value)

    def on_lv1(e):
        """第一级（喜好）变化时：级联刷新第二、三级，触发回调 level=0"""
        _cascade("lv1")
        if on_change:
            on_change(0, e.control.value)

    def on_lv2(e):
        """第二级（类型）变化时：级联刷新第三级，触发回调 level=1"""
        v1_val = lv1.value
        types = tree.get(v1_val, {}) if v1_val else {}
        # 根据第二级新选中的值更新第三级选项
        methods = types.get(e.control.value, {}) if e.control.value else {}
        lv3.options = [ft.dropdown.Option(k) for k in methods.keys()]
        lv3.value = lv3.options[0].key if lv3.options else None
        try:
            lv3.update()
        except Exception:
            pass
        if on_change:
            on_change(1, e.control.value)

    def on_lv3(e):
        """第三级（制作）变化时：仅触发回调 level=2，无下级需要级联"""
        if on_change:
            on_change(2, e.control.value)

    # 绑定下拉框的选择事件处理器
    lv1.on_select = on_lv1
    lv2.on_select = on_lv2
    lv3.on_select = on_lv3

    # 根据初始选中值执行级联初始化
    _cascade()

    return lv1, lv2, lv3


if __name__ == "__main__":
    async def main(page: ft.Page):
        l1, l2, l3 = tag_picker()
        page.add(ft.Row([l1, l2, l3], spacing=8))

    ft.run(main)
