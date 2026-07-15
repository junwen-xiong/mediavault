"""线程池 — 后台任务 + UI 进度回调，所有异步操作的统一入口

本模块提供 MediaVault 中所有后台异步操作的基础设施。核心思路是：
将耗时操作（文件哈希、扫描、缩略图截取、解压等）从 Flet 主线程
剥离到后台线程执行，完成后通过 asyncio 回调回到主线程更新 UI。

两种任务模式：
  1. run() — 批量任务：多个独立任务并行执行，每完成一个回调一次进度
  2. run_long() — 长任务：单个任务内部多次上报进度，适合有明确进度阶段的操作

关键设计原则：
  - 所有后台线程均为 daemon 线程，关闭窗口时自动终止
  - UI 回调使用 asyncio.run_coroutine_threadsafe，确保线程安全
  - 回调函数只做控件属性赋值和 update()，不做 I/O
  - on_done 始终在主线程调用，且无论成功失败都会调用

用法示例（批量任务）：
  tasks = [lambda: file_hash(fp) for fp in files]
  runner.run(tasks,
      on_progress=lambda done, total, result: update_progress(done, total),
      on_done=lambda total, success: show_summary(total, success))

用法示例（长任务）：
  def scan(report):
      report(0, 100, "开始扫描...")
      for i, fp in enumerate(files):
          do_work(fp)
          report(i+1, 100, f"处理 {os.path.basename(fp)}")
      return results

  runner.run_long(scan,
      on_progress=lambda done, total, msg: update_text(done, total, msg),
      on_done=lambda result: handle_result(result))
"""

import sys, time, asyncio, threading, os, logging
from concurrent.futures import ThreadPoolExecutor, as_completed

_log = logging.getLogger("task_runner")
from typing import Callable, Any


class TaskRunner:
    """后台任务执行器，管理线程池和 UI 线程回调。

    两种运行模式：
      - run():      并行执行多个独立任务，适用于批量处理场景（如批量计算哈希）
      - run_long(): 执行单个长时间任务，任务内部通过 report() 回调多次报告进度

    每完成一个任务通过 asyncio.run_coroutine_threadsafe 将进度回调调度到
    Flet 主线程执行，避免直接在后台线程操作 UI 控件。

    属性:
        max_workers: 线程池最大工作线程数，默认 min(8, CPU核心数)
    """

    def __init__(self, max_workers: int = None):
        """初始化 TaskRunner。

        参数:
            max_workers: 线程池最大工作线程数。
                         若未指定，则取 CPU 核心数和 8 中的较小值（至少 1）。
        """
        self.max_workers = max_workers or min(8, (os.cpu_count() or 4))
        _log.info("%d workers", self.max_workers)

    # ── 批量任务模式 ──────────────────────────────────────

    def run(
        self,
        tasks: list[Callable[[], Any]],
        on_progress: Callable[[int, int, Any], None] = None,
        on_done: Callable[[int, int], None] = None,
    ):
        """并行执行一批独立任务，每完成一个回调一次进度。

        适用于批量处理多个相互独立的操作，如批量计算文件哈希、
        批量截取封面等。使用 ThreadPoolExecutor 的 as_completed，
        以任务完成的实际顺序回调，而非提交顺序。

        参数:
            tasks:       任务函数列表，每个函数无参数、返回任意结果。
                         例如 [lambda: file_hash(f1), lambda: file_hash(f2)]
            on_progress: 每完成一个任务的回调，签名 (done, total, result)。
                         - done:   已完成的任务数
                         - total:  总任务数
                         - result: 当前完成任务的返回值（异常时为 Exception 对象）
            on_done:     全部任务完成后的回调，签名 (total, success)。
                         - total:   总任务数
                         - success: 成功完成的任务数

        注意：
            - 如果 on_progress 或 on_done 需要在 Flet UI 中更新控件，
              它们本身不需要额外异步操作 —— runner 内部已通过
              asyncio.run_coroutine_threadsafe 将回调调度到主线程。
            - 回调函数中不应执行耗时操作。
        """
        total = len(tasks)
        loop = asyncio.get_running_loop()
        done = success = 0
        t0 = time.time()
        print(
            f"[TaskRunner] start {total} tasks, {self.max_workers} workers",
            file=sys.stderr,
            flush=True,
        )

        def _run():
            """后台线程入口：创建线程池并执行所有任务。"""
            nonlocal done, success

            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                # 提交所有任务到线程池，futures 保持 [future -> task] 映射
                futures = {pool.submit(fn): fn for fn in tasks}

                # as_completed 在每完成一个 future 时立即返回
                for fut in as_completed(futures):
                    done += 1
                    try:
                        result = fut.result()
                        success += 1
                    except Exception as e:
                        # 单个任务的异常不影响其他任务执行
                        result = e

                    # 通过 asyncio 在主线程中回调进度
                    if on_progress:
                        asyncio.run_coroutine_threadsafe(
                            self._call(on_progress, done, total, result), loop
                        )

            elapsed = time.time() - t0
            print(
                f"[TaskRunner] done {success}/{total} in {elapsed:.1f}s",
                file=sys.stderr,
                flush=True,
            )

            # 所有任务完成后，在主线程中回调完成通知
            if on_done:
                asyncio.run_coroutine_threadsafe(
                    self._call(on_done, total, success), loop
                )

        # 启动 daemon 线程（窗口关闭时自动终止）
        threading.Thread(target=_run, daemon=True).start()

    # ── 长任务模式（单任务，内部多次报进度） ────────────────

    def run_long(
        self,
        task: Callable[[Callable[[int, int, str], None]], Any],
        on_progress: Callable[[int, int, str], None] = None,
        on_done: Callable[[Any], None] = None,
    ):
        """执行一个长时间运行的任务，任务内部多次上报进度。

        适用于有明确进度阶段、需要向用户展示中间状态的操作，
        如文件扫描（"扫描目录中..." -> "正在哈希..." -> "入库中..."）、
        大文件复制、批量解压等。

        参数:
            task: 长时间运行的任务函数，签名 task(report)。
                  report 是传入的进度回调函数，签名 report(done, total, msg)。
                  任务返回值会原样传递给 on_done。

                  典型用法：
                  def my_task(report):
                      report(0, 100, "开始...")
                      for i in range(100):
                          do_work(i)
                          report(i+1, 100, f"进度 {i+1}%")
                      return "完成"

            on_progress: 进度回调，签名 (done, total, msg)。
                         由 task 内部调用 report() 触发。
            on_done:     任务完成后的回调，签名 (result)。
                         result 为 task 的返回值；如果 task 抛出异常，
                         result 为 Exception 对象。

        注意：
            - task 本身在后台线程执行，不应操作 UI 控件
            - report() 可以安全地在 task 内部任意位置多次调用
            - 即使 task 抛出异常，on_done 也会被调用（传入 Exception 对象）
        """
        loop = asyncio.get_running_loop()
        t0 = time.time()
        _log.info("run_long start")

        def _report(done: int, total: int, msg: str):
            """进度上报函数，由 task 内部调用。

            将进度信息通过 asyncio 调度到主线程执行 on_progress。
            此函数可在后台线程中安全调用。
            """
            if on_progress:
                asyncio.run_coroutine_threadsafe(
                    self._call(on_progress, done, total, msg), loop
                )

        def _run():
            """后台线程入口：执行长任务并处理结果或异常。"""
            try:
                result = task(_report)
                elapsed = time.time() - t0
                _log.info("run_long 完成, 耗时 %.1fs", elapsed)
                if on_done:
                    asyncio.run_coroutine_threadsafe(
                        self._call(on_done, result), loop
                    )
            except Exception as e:
                _log.error("run_long 异常: %s", e)
                # 异常时也调用 on_done，传入异常对象作为结果
                if on_done:
                    asyncio.run_coroutine_threadsafe(
                        self._call(on_done, e), loop
                    )

        # 启动 daemon 线程（窗口关闭时自动终止）
        threading.Thread(target=_run, daemon=True).start()

    # ── 内部工具 ───────────────────────────────────────────────

    @staticmethod
    async def _call(fn: Callable, *args):
        """在异步上下文中执行回调函数。

        作为 asyncio.run_coroutine_threadsafe 的目标协程使用，
        确保回调在 Flet 主线程中执行。
        """
        fn(*args)


# ── 全局单例 ──────────────────────────────────────────────────

# 整个应用共享一个 TaskRunner 实例，所有模块通过此实例提交后台任务。
# 导入即用：from core.task_runner import runner
runner = TaskRunner()
