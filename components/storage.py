"""
分桶存储模块 — 顺序编号桶，存储与标签完全解耦

桶号 = 1, 2, 3, ... 顺序递增
每桶最多1000文件，满后自动开新桶
"""

import os

BUCKET_MAX_FILES = 1000

# 当前桶状态缓存
_bucket_state: dict = {}  # {base_dir: (current_num, current_count)}


def assign_bucket(base_dir: str) -> str:
    """分配桶目录，顺序递增，自动处理溢出。

    入库时调用，返回: F:/MediaLibrary/1/, F:/MediaLibrary/2/, ...
    """
    global _bucket_state
    key = base_dir.rstrip("\\/")

    if key not in _bucket_state:
        # 扫描已有目录找最大编号 + 实际文件数
        max_n = 0
        last_count = 0
        if os.path.isdir(base_dir):
            for name in os.listdir(base_dir):
                p = os.path.join(base_dir, name)
                if os.path.isdir(p) and name.isdigit():
                    n = int(name)
                    if n > max_n:
                        max_n = n
                        last_count = sum(1 for f in os.listdir(p) if os.path.isfile(os.path.join(p, f)))
                    elif n == max_n:
                        last_count = sum(1 for f in os.listdir(p) if os.path.isfile(os.path.join(p, f)))
        _bucket_state[key] = [max_n, last_count]

    current_num, current_count = _bucket_state[key]

    if current_count >= BUCKET_MAX_FILES or current_num == 0:
        current_num += 1
        current_count = 0

    bucket_dir = os.path.join(base_dir, str(current_num))
    os.makedirs(bucket_dir, exist_ok=True)
    actual_count = sum(1 for f in os.listdir(bucket_dir)
                       if os.path.isfile(os.path.join(bucket_dir, f)))
    _bucket_state[key] = [current_num, actual_count]
    return bucket_dir


def thumb_bucket_dir(data_dir: str, lid: str, media_type: str,
                     md5_or_fp: str = "") -> str:
    """缩略图桶目录路径。缩略图跟视频同编号桶。

    Returns: D:/ProgramData/MediaVault/db1/thumbs/video/1/
    """
    base = os.path.join(data_dir, lid, "thumbs", media_type)
    return assign_bucket(base)


def file_bucket(base_dir: str) -> str:
    """返回当前活跃桶的编号（字符串）。"""
    return os.path.basename(assign_bucket(base_dir).rstrip("\\/"))


def reset_bucket_state():
    """重置桶缓存（切换库时调用）。"""
    global _bucket_state
    _bucket_state.clear()
