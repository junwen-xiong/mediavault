"""
数据库会话管理 — mediavault 的 video.db + image.db 独立引擎。

engine 工厂、进程内缓存、PRAGMA、Session 上下文由共享组件
web-server/components/sqlite-store 提供；本模块只保留 mediavault 的
库上下文（当前打开的库）和表 metadata 绑定。

用法:
    from components.database.session import get_session
    with get_session("video") as session:
        video = session.get(Video, vid)
"""

import os
from contextlib import contextmanager

from sqlite_store import (
    create_tables,
    dispose_engines,
    get_engine,
    session_scope,
)
from sqlite_store import (
    dispose_all as _dispose_all,
)
from sqlite_store import (
    engine_cache as _engines,  # noqa: F401  # 兼容旧测试对 session._engines 的访问
)

__all__ = [
    "NoLibraryError",
    "dispose_all",
    "dispose_engines",
    "ensure_tables",
    "get_engine",
    "get_session",
]


def dispose_all() -> int:
    """释放所有缓存中的 engine。"""
    return _dispose_all()


class NoLibraryError(Exception):
    """未打开库时尝试访问数据库。"""

    pass


@contextmanager
def get_session(db_type: str = "video"):
    """获取当前库的 Session。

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
    with session_scope(engine) as session:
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
        create_tables(metadata, get_engine(fp))
