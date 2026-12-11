"""路径边界工具 — 判断某个文件路径是否还落在媒体库/数据目录之内。

为什么单独一层：DB 里的 videos.path、albums.path、image_file.thumb_path 都是
外部可写数据（手工改库、跨库还原备份、修复流程写错字段），HTTP 层直接
FileResponse 它们就等于任意文件读取。校验要么在 components 层做一次、要么
在每个路由里重复，这里统一收口，且不依赖 FastAPI/日志初始化，方便单测。
"""

import os


def allowed_roots() -> list[str]:
    """允许被直接读发的根目录：当前媒体库根目录 + DATA_DIR（缩略图/缓存）。"""
    roots: list[str] = []
    try:
        from components import library as _lib
        if getattr(_lib, "DATA_DIR", ""):
            roots.append(_lib.DATA_DIR)
        cur = _lib.current_path()
        if cur:
            roots.append(cur)
    except Exception:
        pass

    out = []
    for r in roots:
        try:
            out.append(os.path.normcase(os.path.realpath(r)))
        except OSError:
            continue
    return out


def within_roots(path: str, roots: list[str]) -> bool:
    try:
        rp = os.path.normcase(os.path.realpath(path))
    except OSError:
        return False
    for root in roots:
        try:
            if os.path.commonpath([rp, root]) == root:
                return True
        except ValueError:  # 不同盘符
            continue
    return False


def safe_media_path(path: str) -> str | None:
    """路径在允许范围内且是真实文件时返回原路径，否则返回 None（调用方按 404 处理）。"""
    if not path or not os.path.isfile(path):
        return None
    roots = allowed_roots()
    if not roots:
        return None
    return path if within_roots(path, roots) else None
