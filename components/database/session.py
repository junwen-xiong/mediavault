"""
数据库会话管理 — video.db + image.db 独立引擎。

用法:
    from components.database.session import get_session
    with get_session("video") as session:
        video = session.get(Video, vid)
"""

import os, logging
from contextlib import contextmanager
from sqlmodel import Session, create_engine
from sqlalchemy import event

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


# 全局 engine 缓存
_engines: dict[str, object] = {}


def get_engine(db_path: str):
    """获取或创建 engine（按路径缓存）。"""
    if db_path not in _engines:
        _engines[db_path] = _make_engine(db_path)
    return _engines[db_path]


class NoLibraryError(Exception):
    """未打开库时尝试访问数据库。"""
    pass


@contextmanager
def get_session(db_type: str = "video"):
    """获取当前库的 SQLModel Session。

    Args:
        db_type: "video" 或 "image"
    """
    from components.library import _db_path, current as _cur
    lib = _cur()
    if not lib.get("id"):
        raise NoLibraryError("未打开任何库，请先在桌面端打开或创建库")
    db_fp = _db_path(db_type)
    engine = get_engine(db_fp)
    with Session(engine) as session:
        yield session


def ensure_tables():
    """确保所有表已存在（按 metadata 分别建表到对应数据库）。"""
    from components.library import _db_path as _dbp
    from components.models import video_metadata, image_metadata

    for db_type, metadata in [("video", video_metadata), ("image", image_metadata)]:
        fp = _dbp(db_type)
        engine = get_engine(fp)
        metadata.create_all(engine)
