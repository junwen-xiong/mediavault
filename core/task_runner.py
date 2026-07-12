"""线程池 — 后台任务 + UI 回调，所有异步操作统一入口"""
import sys, time, asyncio, threading, os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Any


class TaskRunner:
    """后台任务执行器。每完成一个任务通过 asyncio 回调 UI 线程"""

    def __init__(self, max_workers: int = None):
        self.max_workers = max_workers or min(8, (os.cpu_count() or 4))
        print(f"[TaskRunner] {self.max_workers} workers", file=sys.stderr, flush=True)

    def run(
        self,
        tasks: list[Callable[[], Any]],
        on_progress: Callable[[int, int, Any], None] = None,
        on_done: Callable[[int, int], None] = None,
    ):
        """
        tasks:       任务函数列表，每个返回结果
        on_progress:  (done, total, result)，主线程回调
        on_done:      (total, success)，全部完成后主线程回调
        """
        total = len(tasks)
        loop = asyncio.get_running_loop()
        done = success = 0
        t0 = time.time()
        print(f"[TaskRunner] start {total} tasks, {self.max_workers} workers", file=sys.stderr, flush=True)

        def _run():
            nonlocal done, success
            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                futures = {pool.submit(fn): fn for fn in tasks}
                for fut in as_completed(futures):
                    done += 1
                    try:
                        result = fut.result()
                        success += 1
                    except Exception as e:
                        result = e
                    if on_progress:
                        asyncio.run_coroutine_threadsafe(
                            self._call(on_progress, done, total, result), loop
                        )
            elapsed = time.time() - t0
            print(f"[TaskRunner] done {success}/{total} in {elapsed:.1f}s", file=sys.stderr, flush=True)
            if on_done:
                asyncio.run_coroutine_threadsafe(
                    self._call(on_done, total, success), loop
                )

        threading.Thread(target=_run, daemon=True).start()

    async def _call(self, fn, *args):
        fn(*args)


    def run_long(
        self,
        task: Callable[[Callable[[int, int, str], None]], Any],
        on_progress: Callable[[int, int, str], None] = None,
        on_done: Callable[[Any], None] = None,
    ):
        """
        单任务长时间运行，任务内部可以多次调用 report(done, total, msg) 报进度。

        用法:
            def scan(report):
                report(0, 100, "开始扫描...")
                for i in range(100):
                    do_work()
                    report(i+1, 100, f"处理第{i+1}个")
                return results

            runner.run_long(scan, on_progress=..., on_done=...)
        """
        loop = asyncio.get_running_loop()
        t0 = time.time()
        print(f"[TaskRunner] run_long start", file=sys.stderr, flush=True)

        def _report(done: int, total: int, msg: str):
            if on_progress:
                asyncio.run_coroutine_threadsafe(
                    self._call(on_progress, done, total, msg), loop
                )

        def _run():
            try:
                result = task(_report)
                elapsed = time.time() - t0
                print(f"[TaskRunner] run_long done in {elapsed:.1f}s", file=sys.stderr, flush=True)
                if on_done:
                    asyncio.run_coroutine_threadsafe(self._call(on_done, result), loop)
            except Exception as e:
                print(f"[TaskRunner] run_long error: {e}", file=sys.stderr, flush=True)
                if on_done:
                    asyncio.run_coroutine_threadsafe(self._call(on_done, e), loop)

        threading.Thread(target=_run, daemon=True).start()


# 全局单例
runner = TaskRunner()

