"""三级标签下拉"""
import json, os, flet as ft

def tag_picker(selected: list[str] = None, on_change=None) -> tuple:
    """返回 (lv1, lv2, lv3) 三级下拉"""
    selected = selected or []
    tree = {}
    config = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "tag_tree.json")
    try:
        with open(config, encoding="utf-8") as f: tree = json.load(f).get("tag_tree", {})
    except Exception: pass

    lv1_opts = [ft.dropdown.Option(k) for k in tree.keys()]
    lv1 = ft.Dropdown(options=lv1_opts, label="喜好", width=110, value=selected[0] if len(selected)>0 else (lv1_opts[0].key if lv1_opts else None))
    lv2 = ft.Dropdown(options=[], label="类型", width=110)
    lv3 = ft.Dropdown(options=[], label="制作", width=130)
    return lv1, lv2, lv3

if __name__ == "__main__":
    async def main(page: ft.Page):
        l1, l2, l3 = tag_picker()
        page.add(ft.Row([l1, l2, l3], spacing=8))
    ft.run(main)
