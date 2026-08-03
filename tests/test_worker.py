"""ui/worker.py — Qt 线程模型测试（BatchRunner / LongWorker / BatchWorker 别名）。

信号跨线程投递依赖 QApplication 事件循环：声明 conftest 的 qapp fixture，
并用 `qapp is None` 守卫跳过（无 Qt 环境不崩）。

运行方式: pytest tests/test_worker.py -v
"""

import time

import pytest


def _pump_until(app, predicate, timeout: float = 5.0) -> bool:
    """泵事件循环直到 predicate() 为真或超时。返回是否满足。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    app.processEvents()
    return predicate()


# ═══════════════════════════════════════════════════════════════
# BatchRunner — QThreadPool 批量并行
# ═══════════════════════════════════════════════════════════════

def test_batch_runner_all_success(qapp):
    """全部任务成功：finished 统计正确，progress 每个任务发一次。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import BatchRunner

    finished = []
    progress = []
    runner = BatchRunner([lambda: 1, lambda: 2, lambda: 3])
    runner.progress.connect(lambda d, t, r: progress.append((d, t, r)))
    runner.finished.connect(finished.append)
    runner.start()
    assert _pump_until(qapp, lambda: len(finished) == 1)

    assert finished[0] == {"total": 3, "success": 3}
    assert sorted(d for d, t, r in progress) == [1, 2, 3]
    assert all(t == 3 for d, t, r in progress)


def test_batch_runner_exception_task(qapp):
    """单个任务抛异常：不算 success，异常对象作为结果发出。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import BatchRunner

    def boom():
        raise ValueError("batch_fail_xyz")

    finished = []
    progress = []
    runner = BatchRunner([lambda: 1, boom])
    runner.progress.connect(lambda d, t, r: progress.append((d, t, r)))
    runner.finished.connect(finished.append)
    runner.start()
    assert _pump_until(qapp, lambda: len(finished) == 1)

    assert finished[0] == {"total": 2, "success": 1}
    assert len(progress) == 2
    excs = [r for d, t, r in progress if isinstance(r, Exception)]
    assert len(excs) == 1
    assert "batch_fail_xyz" in str(excs[0])


def test_batch_runner_progress_carries_result(qapp):
    """progress 的 result 参数携带任务返回值。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import BatchRunner

    progress = []
    runner = BatchRunner([lambda: 1, lambda: 2, lambda: 3])
    runner.progress.connect(lambda d, t, r: progress.append((d, t, r)))
    runner.start()
    assert _pump_until(qapp, lambda: len(progress) == 3)

    results = {r for d, t, r in progress}
    assert results == {1, 2, 3}


def test_batch_runner_empty_no_finished(qapp):
    """空任务列表：不触发 finished（已知行为，调用方需自行守卫）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import BatchRunner

    finished = []
    runner = BatchRunner([])
    runner.finished.connect(finished.append)
    runner.start()
    assert finished == []


def test_batch_worker_alias_signals(qapp):
    """BatchWorker 别名：signals 指向自身，progress/finished 照常工作。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import BatchWorker

    finished = []
    worker = BatchWorker([lambda: "ok"])
    assert worker.signals is worker
    worker.finished.connect(finished.append)
    worker.start()
    assert _pump_until(qapp, lambda: len(finished) == 1)
    assert finished[0] == {"total": 1, "success": 1}


# ═══════════════════════════════════════════════════════════════
# LongWorker — QThread 长任务
# ═══════════════════════════════════════════════════════════════

def test_long_worker_success(qapp):
    """长任务正常完成：finished 收到返回值，progress 收到首末两次上报。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import LongWorker

    progress = []
    finished = []
    errors = []

    def task(report):
        report(0, 5, "start")
        report(5, 5, "done")
        return "DONE"

    worker = LongWorker(task)
    worker.signals.progress.connect(lambda d, t, m: progress.append((d, t)))
    worker.signals.finished.connect(finished.append)
    worker.signals.error.connect(errors.append)
    worker.start()
    assert worker.wait(3000)
    assert _pump_until(qapp, lambda: len(finished) == 1)

    assert errors == []
    assert finished == ["DONE"]
    assert (0, 5) in progress
    assert (5, 5) in progress


def test_long_worker_throttle_keeps_first_and_final(qapp):
    """节流 50ms：紧挨的中间进度可能被吞，但首个与末次（done>=total）必发。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import LongWorker

    progress = []

    def task(report):
        report(0, 10, "a")
        report(1, 10, "b")
        report(2, 10, "c")
        report(10, 10, "z")
        return "ok"

    worker = LongWorker(task)
    worker.signals.progress.connect(lambda d, t, m: progress.append((d, t)))
    worker.start()
    assert worker.wait(3000)
    assert _pump_until(qapp, lambda: any(d == 10 for d, t in progress))

    assert (0, 10) in progress
    assert (10, 10) in progress


def test_long_worker_error_signal(qapp):
    """任务抛异常：error 信号收到异常消息字符串。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import LongWorker

    errors = []

    def bad_task(report):
        raise ValueError("boom_123")

    worker = LongWorker(bad_task)
    worker.signals.error.connect(errors.append)
    worker.start()
    assert worker.wait(3000)
    assert _pump_until(qapp, lambda: len(errors) == 1)

    assert errors == ["boom_123"]


def test_long_worker_finished_carries_exception(qapp):
    """任务抛异常：finished 同样触发，载荷为异常对象本身。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.worker import LongWorker

    finished = []

    def bad_task(report):
        raise ValueError("boom_123")

    worker = LongWorker(bad_task)
    worker.signals.finished.connect(finished.append)
    worker.start()
    assert worker.wait(3000)
    assert _pump_until(qapp, lambda: len(finished) == 1)

    assert isinstance(finished[0], ValueError)
    assert "boom_123" in str(finished[0])
