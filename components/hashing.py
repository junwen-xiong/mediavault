"""哈希算法 — 文件哈希、图集指纹、目录指纹"""

import os, hashlib

HASH_CHUNK = 2 * 1024 * 1024  # 2MB
QUICK_SIZE = 4096             # 4KB


def file_hash(fp: str) -> str:
    """完整文件 MD5（2MB 块流式读取）。失败返回空字符串。"""
    try:
        h = hashlib.md5()
        with open(fp, "rb") as f:
            while True:
                chunk = f.read(HASH_CHUNK)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def quick_hash(fp: str) -> str:
    """文件前 4KB 的 MD5。失败返回空字符串。"""
    try:
        with open(fp, "rb") as f:
            return hashlib.md5(f.read(QUICK_SIZE)).hexdigest()
    except OSError:
        return ""


def dir_fingerprint(dp: str) -> str:
    """目录内容 MD5 指纹（文件名+大小拼接）。空目录返回 'EMPTY'。"""
    entries = []
    try:
        for rp, _, fns in os.walk(dp):
            for fn in fns:
                fp = os.path.join(rp, fn)
                try:
                    entries.append(f"{os.path.relpath(fp, dp)}:{os.path.getsize(fp)}")
                except OSError:
                    pass
    except OSError:
        pass
    entries.sort()
    if entries:
        return hashlib.md5("|".join(entries).encode()).hexdigest()
    return "EMPTY"


def album_fingerprint(folder: str, image_ext: set[str] = None) -> str:
    """图集内容指纹：文件名+大小+数量 → MD5。空文件夹返回 'EMPTY_ALBUM'。

    不包含外层文件夹名——同一批图改名导入指纹不变。
    """
    if image_ext is None:
        from components.config import IMAGE_EXT as _ext
        image_ext = _ext

    entries = []
    file_count = 0
    try:
        for rp, _, fns in os.walk(folder):
            for fn in fns:
                if os.path.splitext(fn)[1].lower() not in image_ext:
                    continue
                fp = os.path.join(rp, fn)
                try:
                    sz = os.path.getsize(fp)
                    rel = os.path.relpath(fp, folder).replace("\\", "/")
                    entries.append(f"{rel}:{sz}")
                    file_count += 1
                except OSError:
                    pass
    except OSError:
        pass

    if file_count == 0:
        return "EMPTY_ALBUM"

    entries.sort()
    payload = f"{file_count}|{'|'.join(entries)}"
    return hashlib.md5(payload.encode("utf-8")).hexdigest()
