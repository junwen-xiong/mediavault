"""密码管理 — 解压密码的增删改查，数据持久化到 data/passwords.json

用于解压工具（archive.py）调用，存储格式:
  [{name: "来源名称", password: "密码", source: "来源说明", notes: "备注",
    created_at: "ISO时间", updated_at: "ISO时间"}, ...]

页面功能: 列表展示 / 添加 / 编辑 / 删除 / 搜索"""
import os, json, flet as ft, logging

_log = logging.getLogger("password")
from datetime import datetime

DATA_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                         "data", "passwords.json")


def _load() -> list[dict]:
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save(data: list[dict]):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class PasswordPage(ft.Container):
    def __init__(self):
        super().__init__(expand=True, padding=12)
        self._data = _load()
        self._current = None
        self.content = self._build()

    def _build(self):
        self.name = ft.TextField(label="名称", text_size=14)
        self.pwd = ft.TextField(label="密码", text_size=14, password=True, can_reveal_password=True)
        self.src = ft.TextField(label="来源", text_size=14)
        self.desc = ft.TextField(label="说明", text_size=14, multiline=True, min_lines=3, max_lines=5)
        self.st = ft.Text("", size=13, color="grey")
        self.list_col = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO)

        return ft.Row([
            ft.Container(
                width=200, bgcolor="#0d1220", border_radius=12, padding=8,
                content=ft.Column([
                    ft.Text("已存密码", size=15, weight=ft.FontWeight.BOLD),
                    ft.Divider(height=1, color="#1a2540"),
                    ft.Container(content=self.list_col, expand=True, height=200),
                    ft.Row([
                        ft.FilledButton("+ 新增", height=32, on_click=self._add),
                        ft.FilledButton("删除", height=32, on_click=self._del,
                                          bgcolor="#8B0000", color="white"),
                    ], spacing=4),
                ]),
            ),
            ft.VerticalDivider(width=1, color="#1a2540"),
            ft.Container(expand=True, content=ft.Column([
                self.name, ft.Row([self.pwd, ft.IconButton(ft.Icons.COPY, tooltip="复制密码",
                                    on_click=self._copy)], spacing=4),
                self.src, self.desc,
                ft.Row([ft.FilledButton("保存", height=36, on_click=self._save_click), self.st], spacing=12),
            ], spacing=8)),
        ], spacing=0)

    def did_mount(self):
        self._refresh_list()
        if self._data:
            self._select(0)

    def _refresh_list(self):
        self.list_col.controls.clear()
        for i, entry in enumerate(self._data):
            self.list_col.controls.append(
                ft.TextButton(content=ft.Text(entry["name"], size=13),
                              on_click=lambda e, idx=i: self._select(idx), height=28))
        self.list_col.update()

    def _select(self, idx):
        self._current = idx
        e = self._data[idx]
        self.name.value = e["name"]
        self.pwd.value = e.get("password", "")
        self.src.value = e.get("source", "")
        self.desc.value = e.get("description", "")
        for f in [self.name, self.pwd, self.src, self.desc]:
            f.update()

    def _add(self, e):
        entry = {"id": datetime.now().strftime("%Y%m%d%H%M%S"), "name": "新密码",
                 "password": "", "source": "", "description": "",
                 "created": datetime.now().strftime("%Y-%m-%d")}
        self._data.append(entry)
        _save(self._data)
        self._refresh_list()
        self._select(len(self._data) - 1)
        self.name.focus()

    def _del(self, e):
        if self._current is None: return
        entry = self._data[self._current]

        def do_del():
            self._close_dlg()
            self._data.pop(self._current)
            _save(self._data)
            self._current = None
            for f in [self.name, self.pwd, self.src, self.desc]:
                f.value = ""; f.update()
            self._refresh_list()

        dlg = ft.AlertDialog(
            title=ft.Text("确认删除"),
            content=ft.Text(f"确定删除密码「{entry.get('name', '未命名')}」？", size=14),
            actions=[ft.TextButton("取消", on_click=lambda ev: self._close_dlg()),
                     ft.FilledButton("确认删除", on_click=lambda ev: do_del(),
                                     style=ft.ButtonStyle(bgcolor="#D32F2F", color="white"))],
        )
        self.page.overlay.append(dlg); dlg.open = True; self.page.update()

    def _save_click(self, e):
        if self._current is None: return
        entry = self._data[self._current]
        entry["name"] = self.name.value or "未命名"
        entry["password"] = self.pwd.value
        entry["source"] = self.src.value
        entry["description"] = self.desc.value
        entry["updated"] = datetime.now().strftime("%Y-%m-%d")
        _save(self._data)
        self._refresh_list()
        self.st.value = "已保存!"; self.st.color = "green"; self.st.update()

    def _copy(self, e):
        if self.pwd.value:
            self.page.clipboard = self.pwd.value
            self.st.value = "已复制!"; self.st.color = "green"; self.st.update()

    def _close_dlg(self):
        if self.page.overlay: self.page.overlay[-1].open = False
        self.page.update()
