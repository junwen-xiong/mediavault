"""cv2 超时保护 — 用 multiprocessing.Process 在子进程执行 cv2 调用

cv2.VideoCapture() 是 C 层阻塞调用，遇到损坏视频会无限期挂起。
Python 线程无法中断 C 层调用，只能用独立进程 + terminate() 强制杀。

用法:
    from components.video.timeout_wrapper import call_with_timeout, TimeoutError

    try:
        result = call_with_timeout(check_video_valid, video_path)
    except TimeoutError:
        print("超时")

Edge cases:
  - 子进程崩溃（segfault）→ poll() 返回 False → 超时 → kill
  - Pipe 断裂 → recv() 抛 EOFError → 超时处理
  - terminate() 不够 → 5s 后 kill() 兜底
  - 进程已死 → terminate()/kill() 是空操作
  - Windows spawn → _run_and_send 是模块级函数，可 pickle
"""
import multiprocessing
import logging

_log = logging.getLogger("timeout")

DEFAULT_TIMEOUT = 30  # 秒


class TimeoutError(Exception):
    """cv2 操作超时异常。与内置 TimeoutError 区分，避免和 asyncio/socket 混淆。"""
    pass


def _run_and_send(conn, func, args):
    """模块级 Process target — Windows spawn 下可 pickle。"""
    try:
        result = func(*args)
        conn.send(result)
    except Exception as e:
        conn.send(e)
    finally:
        conn.close()


def call_with_timeout(func, *args, _timeout=DEFAULT_TIMEOUT):
    """在子进程中运行 func(*args)，超时则强制杀进程。

    Args:
        func: 模块级可 pickle 函数
        *args: 位置参数（必须是可 pickle 的基本类型）
        _timeout: 超时秒数，默认 30

    Returns:
        func 的返回值

    Raises:
        TimeoutError: 子进程超时被杀
        Exception: 子进程中 func 抛出的异常（会重新抛出）
    """
    ctx = multiprocessing.get_context('spawn')
    parent_conn, child_conn = ctx.Pipe(duplex=False)

    proc = ctx.Process(
        target=_run_and_send,
        args=(child_conn, func, args),
        daemon=True,
    )
    proc.start()
    child_conn.close()  # 父端不需要子端的连接

    # 轮询等待，每 0.5s 检查一次
    elapsed = 0.0
    interval = 0.5
    result = None
    got_result = False

    while elapsed < _timeout:
        if parent_conn.poll(interval):
            try:
                result = parent_conn.recv()
                got_result = True
            except EOFError:
                # 子进程崩溃，Pipe 断裂
                break
            break
        elapsed += interval

    if got_result:
        proc.join(timeout=5)
        if proc.is_alive():
            proc.kill()
            proc.join()
        parent_conn.close()
        # 子进程中的异常重新抛出
        if isinstance(result, Exception):
            raise result
        return result

    # ── 超时：杀进程 ──
    _log.warning("call_with_timeout: %s 超时(%ds)，强制终止子进程",
                 getattr(func, '__name__', func), _timeout)
    proc.terminate()
    proc.join(timeout=5)
    if proc.is_alive():
        _log.warning("call_with_timeout: terminate 无效，执行 kill")
        proc.kill()
        proc.join(timeout=5)
    parent_conn.close()
    raise TimeoutError(f"{getattr(func, '__name__', func)} 超时({_timeout}s)")
