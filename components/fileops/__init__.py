import logging
import os
import shutil

from components.fileops.rename import batch_rename, compute_name, rename_file

__all__ = [
    "batch_rename",
    "compute_name",
    "open_file",
    "rename_file",
    "safe_delete",
    "safe_move",
    "safe_move_folder",
]

_log = logging.getLogger("fileops")
try:
    from send2trash import send2trash as _trash
except ImportError:
    _log.warning("send2trash 未安装，回收站退化为永久删除！pip install send2trash")
    _trash = os.remove


def safe_move(src, dest_dir):
    if not os.path.exists(src): return None
    fn = os.path.basename(src)
    dst = os.path.join(dest_dir, fn)
    os.makedirs(dest_dir, exist_ok=True)
    if os.path.exists(dst):
        n, e = os.path.splitext(fn); dst = os.path.join(dest_dir, f"{n}_副本{e}")
    if os.path.normpath(src) == os.path.normpath(dst): return dst
    try: shutil.move(src, dst); return dst
    except OSError: return None

def safe_move_folder(src, dest_dir):
    if not os.path.isdir(src): return None
    name = os.path.basename(src); dst = os.path.join(dest_dir, name)
    os.makedirs(dest_dir, exist_ok=True)
    if os.path.exists(dst):
        suffix = 1
        while os.path.exists(f"{dst}_{suffix}"): suffix += 1
        dst = f"{dst}_{suffix}"
    try: shutil.move(src, dst); return dst
    except OSError: return None

def safe_delete(fp):
    try: _trash(fp); return True
    except OSError: return False

def open_file(fp):
    if os.path.exists(fp): os.startfile(fp)
