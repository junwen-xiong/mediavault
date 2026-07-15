import os, logging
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
