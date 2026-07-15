"""进度弹窗 — 后台任务进度显示

提供一个 AlertDialog 封装的可复用进度对话框，用于在后台线程执行
耗时任务时向用户展示实时进度（进度条 + 文字消息），并在任务完成后
显示完成状态。

使用场景:
    所有后台批量操作，如文件扫描、哈希计算、截图生成、数据库修复等，
    配合 core.task_runner 的 run_long 或 run 方法使用。

API:
    ProgressDialog(page, title="处理中...")
        创建一个进度弹窗实例。

    .show()
        显示弹窗。弹窗打开后后台线程即可开始执行。

    .update(done, total, msg="")
        更新进度。done 为已完成数，total 为总数，
        msg 为描述文本（为空时显示 "done/total"）。

    .done(msg="完成")
        标记任务完成。将弹窗内容替换为完成信息，
        并显示"关闭"按钮供用户手动关闭。

    ._close()
        内部方法，关闭弹窗。

典型使用模式:
    pd = ProgressDialog(page, "扫描文件中...")
    pd.show()

    def scan_task(report):
        report(0, 100, "开始扫描...")
        for i, fp in enumerate(files):
            # 执行耗时操作...
            report(i + 1, 100, f"处理中 {os.path.basename(fp)}")
        return results

    runner.run_long(
        scan_task,
        on_progress=lambda d, t, m: pd.update(d, t, m),
        on_done=lambda r: pd.done(f"完成! 共处理 {len(r)} 个文件"),
    )
"""
import flet as ft


class ProgressDialog:
    """进度对话框，用于显示后台任务的实时进度。

    封装了 Flet 的 AlertDialog，提供 show/update/done 三个主要方法，
    对应任务的"开始执行/进度更新/完成"三个阶段。

    Attributes:
        page: ft.Page — 当前页面实例。
    """

    def __init__(self, page: ft.Page, title: str = "处理中..."):
        """初始化进度对话框。

        Args:
            page:  当前页面的 ft.Page 实例。
            title: 对话框标题，默认为"处理中..."。
        """
        self.page = page

        # 创建 AlertDialog，内容为消息文本 + 进度条的组合
        self._dlg = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Column(
                [
                    # 进度消息文本（如 "5/10" 或 "正在扫描第3个文件..."）
                    ft.Text("", size=14),
                    # 进度条，宽度 300px，初始值 0
                    ft.ProgressBar(width=300, value=0),
                ],
                spacing=12,
                width=300,
            ),
        )

    def show(self):
        """显示进度对话框。

        将对话框添加到 page.overlay 并打开。
        调用此方法后，后台线程即可开始执行任务并通过 update 更新进度。
        """
        self.page.overlay.append(self._dlg)
        self._dlg.open = True
        self.page.update()

    def update(self, done: int, total: int, msg: str = ""):
        """更新进度显示。

        Args:
            done:  已完成的任务数（从 0 开始）。
            total: 总任务数。
            msg:   进度描述文本。为空时自动显示 "done/total" 格式。
        """
        # 更新消息文本
        self._dlg.content.controls[0].value = msg or f"{done}/{total}"
        # 更新进度条值，避免除零错误
        self._dlg.content.controls[1].value = done / max(1, total)
        # 刷新对话框显示
        self._dlg.update()

    def done(self, msg: str = "完成"):
        """标记任务完成，将对话框转为完成状态。

        替换弹窗的标题和内容，移除进度条，添加"关闭"按钮。
        用户点击关闭按钮后对话框消失。

        Args:
            msg: 完成信息文本，默认为"完成"。
        """
        # 替换标题为"完成"
        self._dlg.title = ft.Text("完成")
        # 替换内容为纯文本（移除进度条）
        self._dlg.content = ft.Text(msg, size=14)
        # 添加关闭按钮
        self._dlg.actions = [
            ft.TextButton("关闭", on_click=lambda e: self._close())
        ]
        self._dlg.update()

    def _close(self):
        """关闭对话框的内部方法。

        将最上层的 AlertDialog 的 open 属性设为 False 并刷新页面。
        """
        if self.page.overlay:
            self.page.overlay[-1].open = False
            self.page.update()


if __name__ == "__main__":
    import threading
    import time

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
