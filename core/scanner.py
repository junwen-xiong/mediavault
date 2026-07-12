"""扫描 & 哈希 — 所有文件扫描/截图/哈希的统一入口"""
import os, hashlib, re
from core.config import VIDEO_EXT, IMAGE_EXT

HASH_CHUNK = 2 * 1024 * 1024
QUICK_SIZE = 4096


def file_hash(fp: str) -> str:
    """完整文件 MD5"""
    try:
        h = hashlib.md5()
        with open(fp, "rb") as f:
            while True:
                chunk = f.read(HASH_CHUNK)
                if not chunk: break
                h.update(chunk)
        return h.hexdigest()
    except OSError: return ""


def quick_hash(fp: str) -> str:
    """前 4KB MD5，快速去重"""
    try:
        with open(fp, "rb") as f:
            return hashlib.md5(f.read(QUICK_SIZE)).hexdigest()
    except OSError: return ""


def extract_pattern(fn: str) -> str:
    """数字→#，用于序号剥离"""
    name = os.path.splitext(fn.lower())[0]
    if len(name) > 50: name = name[:50]
    return re.sub(r'\d+', '#', name)


def scan_videos(root: str) -> list[str]:
    """递归扫视频文件"""
    result = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in VIDEO_EXT:
                result.append(os.path.join(dp, fn))
    return result


def scan_images(root: str) -> list[str]:
    """递归扫图片文件"""
    result = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
                result.append(os.path.join(dp, fn))
    return result


def dir_fingerprint(dp: str) -> str:
    """目录指纹：所有文件相对路径+大小排序→MD5。空目录返回 EMPTY。"""
    entries = []
    try:
        for rp, _, fns in os.walk(dp):
            for fn in fns:
                fp = os.path.join(rp, fn)
                try:
                    entries.append(f"{os.path.relpath(fp, dp)}:{os.path.getsize(fp)}")
                except OSError: pass
    except OSError: pass
    entries.sort()
    return hashlib.md5("|".join(entries).encode()).hexdigest() if entries else "EMPTY"
