"""图集扫描 — 图片扫描/指纹/缩略图"""
import os, logging
from PIL import Image
_log = logging.getLogger("image_scanner")
from components.config import IMAGE_EXT
from components.tagger import to_path as tags_to_en_path
from components.hashing import album_fingerprint


def scan_images(root: str) -> list[str]:
    result = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
                result.append(os.path.join(dp, fn))
    _log.info("扫描图片: %s → %d 个文件", root, len(result))
    return result


def scan_album_folders(root: str) -> list[dict]:
    result = []
    if not os.path.isdir(root): return result
    for fn in sorted(os.listdir(root)):
        fp = os.path.join(root, fn)
        if not os.path.isdir(fp): continue
        info = _scan_single_album(fp, fn)
        if info and info["image_count"] > 0: result.append(info)
    _log.info("扫描图集: %s → %d 个图集", root, len(result))
    return result


def _scan_single_album(folder: str, name: str) -> dict | None:
    image_count = 0; total_size = 0; entries = []
    try:
        for rp, _, fns in os.walk(folder):
            for fn in fns:
                if os.path.splitext(fn)[1].lower() not in IMAGE_EXT: continue
                fp = os.path.join(rp, fn)
                try:
                    sz = os.path.getsize(fp)
                    total_size += sz; image_count += 1
                    rel = os.path.relpath(fp, folder).replace("\\", "/")
                    entries.append(f"{rel}:{sz}")
                except OSError: pass
    except OSError: return None
    if image_count == 0: return None
    entries.sort()
    payload = f"{image_count}|{'|'.join(entries)}"
    import hashlib
    fingerprint = hashlib.md5(payload.encode("utf-8")).hexdigest()
    return {"name": name, "path": folder, "fingerprint": fingerprint,
            "image_count": image_count, "total_size": total_size}


def album_thumb_path(album_path: str, tags: list[str]) -> str:
    from components.library import DATA_DIR, current_id, next_shard
    name = os.path.basename(album_path)
    padded = list(tags)
    defaults = ["未知", "未知", "未知", "未知"]
    for i in range(4):
        if len(padded) <= i: padded.append(defaults[i])
    en_path = tags_to_en_path(padded[:4])
    base = os.path.join(DATA_DIR, current_id(), "thumbs", "image", en_path)
    shard = next_shard(base)
    return os.path.join(shard, f"{name}.jpg")


def generate_album_thumb(first_image: str, thumb_dst: str, width: int = 300) -> bool:
    try:
        img = Image.open(first_image)
        w, h = img.size
        ratio = width / w
        img = img.resize((width, int(h * ratio)), Image.LANCZOS)
        os.makedirs(os.path.dirname(thumb_dst), exist_ok=True)
        img.save(thumb_dst, "JPEG", quality=70)
        return True
    except Exception: return False


def generate_album_thumbs(album_path: str, width: int = 480) -> tuple[int, str]:
    thumb_dir = os.path.join(album_path, ".thumbs")
    os.makedirs(thumb_dir, exist_ok=True)
    ok = 0
    for fn in sorted(os.listdir(album_path)):
        if os.path.splitext(fn)[1].lower() not in IMAGE_EXT: continue
        src = os.path.join(album_path, fn)
        dst = os.path.join(thumb_dir, os.path.splitext(fn)[0] + ".jpg")
        if os.path.exists(dst): ok += 1; continue
        try:
            img = Image.open(src)
            w, h = img.size
            ratio = width / w
            img = img.resize((width, int(h * ratio)), Image.LANCZOS)
            if img.mode in ("RGBA", "P"): img = img.convert("RGB")
            img.save(dst, "JPEG", quality=70)
            img.close(); ok += 1
        except Exception: pass
    return ok, thumb_dir
