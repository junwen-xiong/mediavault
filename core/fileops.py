"""
文件操作 — 所有文件系统操作统一入口

UI 层不应直接调 os.rename / shutil.move / send2trash，
统一通过此模块，方便后续加日志、回滚、错误处理。

==== API ====
  rename_file(old, new) -> bool          单文件重命名
  batch_rename(files, rules) -> (ok, fail)  批量重命名（5规则）
  safe_move(src, dst) -> str|None        移动文件，目标存在自动加副本后缀
  safe_delete(fp) -> bool                送回收站（不占磁盘）
  open_file(fp)                          系统默认程序打开
  compute_name(fname, ap, dp, as_, ds, ne) -> str  计算新文件名
"""
import os, shutil, logging

_log = logging.getLogger("fileops")

# 尝试导入 send2trash，不可用时降级为 os.remove
try:
    from send2trash import send2trash as _trash
except ImportError:
    _trash = os.remove


def compute_name(fname: str, ap: str, dp: str, as_: str, ds: str, ne: str) -> str:
    """计算新文件名：增删前缀/后缀 + 改扩展名。返回完整新名。"""
    name, ext = os.path.splitext(fname)
    if dp and name.startswith(dp): name = name[len(dp):]
    if ds and name.endswith(ds): name = name[:-len(ds)]
    name = ap + name + as_
    if ne: ext = f".{ne.lstrip('.')}"
    return name + ext


def rename_file(old: str, new: str) -> bool:
    """重命名单个文件。返回是否成功。"""
    if os.path.exists(new):
        _log.warning("重命名失败(目标已存在): %s → %s", old, new)
        return False
    try:
        os.rename(old, new)
        _log.info("重命名: %s → %s", old, new)
        return True
    except OSError as e:
        _log.error("重命名失败: %s → %s: %s", old, new, e)
        return False


def batch_rename(files: list[tuple[str, str]], rules: dict[str, str]) -> tuple[int, int]:
    """批量重命名。

    Args:
        files: [(原路径, 新目录), ...]
        rules: {"添加前缀":"", "删除前缀":"", ...}

    Returns:
        (成功数, 失败数)
    """
    ap, dp, as_, ds, ne = [rules.get(k, "") for k in
                           ["添加前缀","删除前缀","添加后缀","删除后缀","改扩展名"]]
    ok = fail = 0
    for src, dest_dir in files:
        old_name = os.path.basename(src)
        new_name = compute_name(old_name, ap, dp, as_, ds, ne)
        if old_name == new_name:
            ok += 1; continue
        dst = os.path.join(dest_dir, new_name)
        if os.path.exists(dst):
            fail += 1; continue
        if rename_file(src, dst):
            ok += 1
        else:
            fail += 1
    _log.info("批量重命名: %d成功 %d失败", ok, fail)
    return ok, fail


def safe_move(src: str, dest_dir: str) -> str | None:
    """移动文件到目标目录。目标已存在则自动加 _副本 后缀。返回新路径。"""
    if not os.path.exists(src):
        return None
    fn = os.path.basename(src)
    dst = os.path.join(dest_dir, fn)
    os.makedirs(dest_dir, exist_ok=True)
    if os.path.exists(dst):
        n, e = os.path.splitext(fn)
        dst = os.path.join(dest_dir, f"{n}_副本{e}")
    if os.path.normpath(src) == os.path.normpath(dst):
        return dst  # 已在目标位置
    try:
        shutil.move(src, dst)
        return dst
    except OSError as e:
        _log.error("移动失败: %s → %s: %s", src, dst, e)
        return None


def safe_delete(fp: str) -> bool:
    """删除文件到回收站。"""
    try:
        _trash(fp)
        return True
    except OSError as e:
        _log.error("删除失败: %s: %s", fp, e)
        return False


def open_file(fp: str):
    """系统默认程序打开文件。"""
    if os.path.exists(fp):
        os.startfile(fp)
