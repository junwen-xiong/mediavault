"""Qt 原生多线程 — QThreadPool + QRunnable + QThread

Flet:  TaskRunner(daemon Thread) → ThreadPoolExecutor → asyncio → page.update()
Qt6:   QThreadPool(QRunnable) → pyqtSignal(QueuedConnection) → slot(UI update)
       QThread(LongWorker)    → pyqtSignal(QueuedConnection) → slot(UI update)

全部使用 Qt 原生 API，不依赖 concurrent.futures。
"""

import time as _time
import os as _os
from PySide6.QtCore import (
    QThread, QThreadPool, QRunnable, Signal, QObject, QMutex, QMutexLocker, Qt
)


# ═══════════════════════════════════════════════════════════════
# QRunnable 批量并行任务 — 纯 Qt 线程池
# ═══════════════════════════════════════════════════════════════

class _TaskSignals(QObject):
    """单个任务完成信号"""
    done = Signal(int, object)  # index, result


class _TaskRunnable(QRunnable):
    """单个任务 — 提交到 QThreadPool 执行"""

    def __init__(self, fn, index: int):
        super().__init__()
        self._fn = fn
        self._index = index
        self.signals = _TaskSignals()
        self.setAutoDelete(True)

    def run(self):
        try:
            result = self._fn()
            try: self.signals.done.emit(self._index, result)
            except RuntimeError: pass
        except Exception as e:
            try: self.signals.done.emit(self._index, e)
            except RuntimeError: pass


class BatchRunner(QObject):
    """批量并行执行器 — 使用 QThreadPool 并行执行多个独立任务

    纯 Qt 原生实现:
      - QThreadPool.globalInstance() — Qt 全局线程池，自动复用线程
      - QRunnable — 轻量任务单元，执行完自动销毁
      - QMutex — 保护完成计数和结果收集
      - Signal + Qt.QueuedConnection — 跨线程安全回调

    用于替代 TaskRunner.run():
      - 批量计算文件哈希 (quick_hash / file_hash)
      - 批量截取封面
      - 批量查重

    用法:
        runner = BatchRunner(tasks)
        runner.progress.connect(on_progress)
        runner.finished.connect(on_done)
        runner.start()  # 提交到全局线程池，立即返回
    """

    progress = Signal(int, int, object)  # done, total, result
    finished = Signal(object)             # {"total": N, "success": N}

    def __init__(self, tasks: list, parent=None):
        super().__init__(parent)
        self._tasks = tasks
        self._total = len(tasks)
        self._results = {}
        self._done_count = 0
        self._success = 0
        self._last_emit = 0.0
        self._mutex = QMutex()
        self._pool = QThreadPool.globalInstance()
        self._pool.setMaxThreadCount(min(8, (_os.cpu_count() or 4)))

    def start(self):
        """提交所有任务到全局线程池，立即返回（非阻塞）"""
        for i, fn in enumerate(self._tasks):
            runnable = _TaskRunnable(fn, i)
            # QueuedConnection: 信号从工作线程发出，槽在主线程执行
            runnable.signals.done.connect(self._on_task_done, Qt.QueuedConnection)
            self._pool.start(runnable)

    def _on_task_done(self, index: int, result):
        """单个任务完成回调（在主线程执行）"""
        with QMutexLocker(self._mutex):
            self._done_count += 1
            self._results[index] = result
            if not isinstance(result, Exception):
                self._success += 1
            done = self._done_count
            total = self._total
            success = self._success

        # 每条任务完成都发信号（import_page 靠它收集结果）
        self.progress.emit(done, total, result)

        if done >= total:
            self.finished.emit({"total": total, "success": success})


# ═══════════════════════════════════════════════════════════════
# QThread 长任务 — 单任务内部多次上报进度
# ═══════════════════════════════════════════════════════════════

class LongSignals(QObject):
    """长任务信号 — 在 LongWorker.run() 内创建，线程亲和性正确"""
    progress = Signal(int, int, object)
    finished = Signal(object)
    error = Signal(str)


class LongWorker(QThread):
    """长任务 Worker — 单任务内部多次上报进度

    用于替代 TaskRunner.run_long()：
      - 入库 (ingest_files)
      - 文件扫描
      - 修复 (repair_library)
      - 解压 (archive extract)

    用法:
        def my_task(report):
            report(0, 100, "开始...")
            for i in range(100):
                do_work()
                report(i+1, 100, f"进度 {i+1}%")
            return "完成"

        worker = LongWorker(my_task)
        worker.signals.progress.connect(on_progress)
        worker.signals.finished.connect(on_done)
        worker.finished.connect(worker.deleteLater)  # 自动清理
        worker.start()
    """

    def __init__(self, task, parent=None):
        super().__init__(parent)
        self._task = task
        self.signals = LongSignals()

    def run(self):
        last_emit = 0.0

        def report(done: int, total: int, msg):
            nonlocal last_emit
            now = _time.monotonic()
            if now - last_emit > 0.05 or done >= total:
                try: self.signals.progress.emit(done, total, msg)
                except RuntimeError: pass
                last_emit = now

        try:
            result = self._task(report)
            try: self.signals.finished.emit(result)
            except RuntimeError: pass
        except Exception as e:
            try: self.signals.error.emit(str(e))
            except RuntimeError: pass
            try: self.signals.finished.emit(e)
            except RuntimeError: pass


# ═══════════════════════════════════════════════════════════════
# 兼容别名 — 旧代码用 BatchWorker 的地方无缝切换
# ═══════════════════════════════════════════════════════════════

class BatchWorker(BatchRunner):
    """BatchRunner 别名 — 兼容 import_page 等旧调用方

    用法不变:
        worker = BatchWorker(tasks)
        worker.signals.progress.connect(on_progress)  # 注意: 现在是 worker.progress
        worker.signals.finished.connect(on_done)       # 注意: 现在是 worker.finished
        worker.start()

    注: BatchRunner 继承 QObject, signals 直接挂在 self 上,
        不再需要 .signals.progress 中间层。但为兼容旧代码,
        这里让 BatchWorker 把 signals 设为自己。
    """
    def __init__(self, tasks: list, parent=None):
        super().__init__(tasks, parent)
        self.signals = self  # 兼容: worker.signals.progress == worker.progress


# ═══════════════════════════════════════════════════════════════
# restart_worker — 安全替换旧 Worker 并启动新 Worker
# ═══════════════════════════════════════════════════════════════

def restart_worker(holder, attr: str, task_fn,
                   on_progress, on_finished, on_error=None,
                   start_delay: int = 100) -> LongWorker:
    """断开旧 worker 的所有信号 → 创建新 LongWorker → 延迟启动。

    替代 import_page / db_page / organizer 中 6+ 处重复的:
        old = getattr(self, '_worker', None)
        if old is not None and old.isRunning():
            old.signals.progress.disconnect()
            old.signals.finished.disconnect()
            old.quit(); old.wait(1000)
        worker = LongWorker(task)
        worker.signals.progress.connect(on_progress)
        worker.signals.finished.connect(on_finished)
        QTimer.singleShot(100, worker.start)

    Args:
        holder: 持有 worker 的对象（通常是 self）
        attr: worker 属性名（如 '_worker'）
        task_fn: 传入 LongWorker 的任务函数
        on_progress: progress 信号回调
        on_finished: finished 信号回调
        on_error: error 信号回调（可选）
        start_delay: 延迟启动毫秒数

    Returns:
        新创建的 LongWorker（信号已连接，已调度启动）
    """
    from PySide6.QtCore import QTimer

    old = getattr(holder, attr, None)
    if old is not None and old.isRunning():
        try:
            old.signals.progress.disconnect()
            old.signals.finished.disconnect()
            if on_error:
                old.signals.error.disconnect()
        except (TypeError, RuntimeError):
            pass
        old.quit()
        old.wait(1000)

    worker = LongWorker(task_fn)
    worker.signals.progress.connect(on_progress)
    worker.signals.finished.connect(on_finished)
    if on_error:
        worker.signals.error.connect(on_error)
    worker.finished.connect(worker.deleteLater)

    QTimer.singleShot(start_delay, worker.start)
    setattr(holder, attr, worker)
    return worker
