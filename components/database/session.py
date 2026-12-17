"""
数据库会话管理 — video.db + image.db 独立引擎。

用法:
    from components.database.session import get_session
    with get_session("video") as session:
        video = session.get(Video, vid)
"""

import logging
import os
import threading
from contextlib import contextmanager

from sqlalchemy import event
from sqlmodel import Session, create_engine

_log = logging.getLogger("db_session")


def _on_connect(dbapi_connection, connection_record):
    """每个新连接自动启用 WAL + foreign_keys。"""
    import sqlite3 as _sq
    if isinstance(dbapi_connection, _sq.Connection):
        dbapi_connection.execute("PRAGMA journal_mode=WAL")
        dbapi_connection.execute("PRAGMA foreign_keys=ON")
        dbapi_connection.execute("PRAGMA busy_timeout=5000")


def _make_engine(db_path: str):
    """创建一个 SQLite engine。"""
    engine = create_engine(
        f"sqlite:///{db_path}",
        echo=False,
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
    )
    event.listen(engine, "connect", _on_connect)
    return engine


# 全局 engine 缓存 —— key 是 db 文件绝对路径，天然按「数据根/dbN」分桶；
# 多个用户并发请求时各用各的 engine，不会串库。
_engines: dict[str, object] = {}
_engines_lock = threading.Lock()


def get_engine(db_path: str):
    """获取或创建 engine（按路径缓存，线程安全）。"""
    engine = _engines.get(db_path)
    if engine is not None:
        return engine
    with _engines_lock:
        engine = _engines.get(db_path)
        if engine is None:
            engine = _make_engine(db_path)
            _engines[db_path] = engine
        return engine


def dispose_engines(db_dir: str | None = None) -> int:
    """释放 engine 连接池（切库时调用）。返回释放的数量。

    为什么要显式释放：_engines 按 db_path 缓存且永不清空。每切一次库就留下
    2 个 engine（video.db / image.db）及其连接池，SQLite 在 WAL 模式下连接
    会一直持有 -wal/-shm 句柄——在 Windows 上表现为旧库文件被占用、删不掉、
    长会话句柄单调增长。db_dir 给定时只释放该库目录下的 engine。
    """
    closed = 0
    prefix = os.path.normcase(os.path.abspath(db_dir)) if db_dir else ""
    with _engines_lock:
        for path in list(_engines.keys()):
            if prefix and not os.path.normcase(os.path.abspath(path)).startswith(prefix):
                continue
            engine = _engines.pop(path, None)
            if engine is None:
                continue
            try:
                engine.dispose()
                closed += 1
            except Exception as e:  # 释放失败不该影响切库
                _log.warning("dispose engine 失败 %s: %s", path, e)
    return closed


def dispose_all() -> int:
    return dispose_engines(None)


class NoLibraryError(Exception):
    """未打开库时尝试访问数据库。"""
    pass


@contextmanager
def get_session(db_type: str = "video"):
    """获取当前库的 SQLModel Session。

    Args:
        db_type: "video" 或 "image"
    """
    from components.library import _db_path
    from components.library import current as _cur
    lib = _cur()
    if not lib.get("id"):
        raise NoLibraryError("未打开任何库，请先在桌面端打开或创建库")
    db_fp = _db_path(db_type)
    engine = get_engine(db_fp)
    with Session(engine) as session:
        yield session


def ensure_tables(db_dir: str | None = None):
    """确保所有表已存在（按 metadata 分别建表到对应数据库）。

    db_dir 给定时在该目录建表（用户数据根引导使用），否则用当前上下文的库。
    """
    from components.library import _db_path as _dbp
    from components.library import data_dir as _data_dir
    from components.models import image_metadata, video_metadata

    base = db_dir or _data_dir()
    for db_type, metadata in [("video", video_metadata), ("image", image_metadata)]:
        fp = _dbp(db_type) if not db_dir else os.path.join(base, f"{db_type}.db")
        get_engine(fp)
        metadata.create_all(get_engine(fp))
