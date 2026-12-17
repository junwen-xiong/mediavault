import logging
import os

_log = logging.getLogger("fileops")

def compute_name(fname: str, ap: str, dp: str, as_: str, ds: str, ne: str) -> str:
    name, ext = os.path.splitext(fname)
    if dp and name.startswith(dp): name = name[len(dp):]
    if ds and name.endswith(ds): name = name[:-len(ds)]
    name = ap + name + as_
    if ne: ext = f".{ne.lstrip('.')}"
    return name + ext

def rename_file(old: str, new: str) -> bool:
    if os.path.exists(new): return False
    try: os.rename(old, new); return True
    except OSError: return False

def batch_rename(files: list[tuple[str, str]], rules: dict[str, str]) -> tuple[int, int]:
    ap, dp, as_, ds, ne = [rules.get(k, "") for k in
                           ["添加前缀","删除前缀","添加后缀","删除后缀","改扩展名"]]
    ok = fail = 0
    for src, dest_dir in files:
        old_name = os.path.basename(src)
        new_name = compute_name(old_name, ap, dp, as_, ds, ne)
        if old_name == new_name: ok += 1; continue
        dst = os.path.join(dest_dir, new_name)
        if os.path.exists(dst): fail += 1; continue
        if rename_file(src, dst): ok += 1
        else: fail += 1
    return ok, fail


def rename_media(item_id: str, item_type: str, new_name: str) -> tuple[bool, str]:
    """重命名媒体文件/文件夹，并同步更新数据库。

    Args:
        item_id: 视频 v{...} 或图集 a{...}
        item_type: 'video' | 'image'
        new_name: 新文件名（不含路径），图集传新文件夹名

    Returns:
        (ok, msg) — ok=True 成功, msg 为新完整路径或错误信息
    """
    if item_type == "video":
        from components.database.video import get_one, update_one
        entry = get_one(item_id)
        if not entry:
            return False, "记录不存在"
        old_path = entry["path"]
        if not os.path.isfile(old_path):
            return False, "文件不存在"
        old_dir = os.path.dirname(old_path)
        new_path = os.path.join(old_dir, new_name)
        if os.path.exists(new_path):
            return False, "目标已存在"
        try:
            os.rename(old_path, new_path)
        except OSError as e:
            return False, str(e)
        update_one(item_id, path=new_path)
        _log.info("视频已重命名: %s → %s", os.path.basename(old_path), new_name)
        return True, new_path
    else:
        from components.database.image import get_album, update_one
        entry = get_album(item_id)
        if not entry:
            return False, "记录不存在"
        old_path = entry["path"]
        if not os.path.isdir(old_path):
            return False, "文件夹不存在"
        old_parent = os.path.dirname(old_path)
        new_path = os.path.join(old_parent, new_name)
        if os.path.exists(new_path):
            return False, "目标已存在"
        try:
            os.rename(old_path, new_path)
        except OSError as e:
            return False, str(e)
        update_one(item_id, path=new_path, name=new_name)
        _log.info("图集已重命名: %s → %s", os.path.basename(old_path), new_name)
        return True, new_path
