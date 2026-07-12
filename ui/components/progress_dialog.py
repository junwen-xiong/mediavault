"""进度弹窗 — 后台任务进度显示"""
import flet as ft


class ProgressDialog:
    """用法: pd = ProgressDialog(page, "处理中..."); pd.show(); pd.update(5,10); pd.done("完成")"""

    def __init__(self, page: ft.Page, title: str = "处理中..."):
        self.page = page
        self._dlg = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Column([ft.Text("", size=14), ft.ProgressBar(width=300, value=0)], spacing=12, width=300),
        )

    def show(self):
        self.page.overlay.append(self._dlg); self._dlg.open = True; self.page.update()

    def update(self, done: int, total: int, msg: str = ""):
        self._dlg.content.controls[0].value = msg or f"{done}/{total}"
        self._dlg.content.controls[1].value = done / max(1, total); self._dlg.update()

    def done(self, msg: str = "完成"):
        self._dlg.title = ft.Text("完成")
        self._dlg.content = ft.Text(msg, size=14)
        self._dlg.actions = [ft.TextButton("关闭", on_click=lambda e: self._close())]; self._dlg.update()

    def _close(self):
        if self.page.overlay: self.page.overlay[-1].open = False; self.page.update()


if __name__ == "__main__":
    import time, threading
    async def main(page: ft.Page):
        page.padding = 20

        def test(e):
            pd = ProgressDialog(page, "模拟处理")
            pd.show()
            def worker():
                for i in range(10):
                    time.sleep(0.2)
                pd.done("完成! 10/10")
            threading.Thread(target=worker, daemon=True).start()

        page.add(ft.FilledButton("测试进度弹窗", on_click=test))
    ft.run(main)
