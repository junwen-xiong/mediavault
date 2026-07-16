"""图集扫描 — 图片扫描/指纹/缩略图"""
import os, logging
from PIL import Image
_log = logging.getLogger("image_scanner")
from components.config import IMAGE_EXT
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


def _open_image_safe(path: str) -> Image.Image | None:
    """安全打开图片，自动处理 DecompressionBombError（超高分辨率）。

    PIL 默认拒绝超过 ~89M 像素的图片。这里先尝试正常打开，失败后
    放宽到 500M 像素重试。超过 500M 像素的图片跳过缩略图生成。
    """
    from PIL.Image import DecompressionBombError

    _MAX_SAFE_PIXELS = 500_000_000  # 500M 像素，约 25000×20000

    try:
        return Image.open(path)
    except DecompressionBombError:
        _log.warning("超高分辨率图片: %s", path)
        try:
            saved = Image.MAX_IMAGE_PIXELS
            Image.MAX_IMAGE_PIXELS = _MAX_SAFE_PIXELS
            img = Image.open(path)
            Image.MAX_IMAGE_PIXELS = saved
            # 双重保险：打开后再检查实际尺寸
            w, h = img.size
            if w * h > _MAX_SAFE_PIXELS:
                _log.warning("图片过大(%dx%d ≈ %.0fM像素)，跳过缩略图: %s",
                           w, h, w * h / 1_000_000, path)
                img.close()
                return None
            return img
        except DecompressionBombError:
            Image.MAX_IMAGE_PIXELS = saved
            _log.warning("超过500M像素限制，跳过: %s", path)
            return None
        except Exception:
            Image.MAX_IMAGE_PIXELS = saved
            _log.warning("放宽限制后仍无法打开: %s", path)
            return None
    except Exception:
        _log.warning("无法打开图片: %s", path)
        return None


def album_thumb_path(album_path: str, fingerprint: str) -> str:
    """缩略图路径：桶目录下以图集名.jpg 命名。

    Returns: D:/ProgramData/MediaVault/db1/thumbs/image/0082/图集名.jpg
    """
    from components.library import DATA_DIR, current_id
    from components.storage import thumb_bucket_dir
    name = os.path.basename(album_path)
    base = thumb_bucket_dir(DATA_DIR, current_id(), "image", fingerprint)
    return os.path.join(base, f"{name}.jpg")


def generate_album_thumb(first_image: str, thumb_dst: str, width: int = 300) -> bool:
    try:
        img = _open_image_safe(first_image)
        if img is None:
            return False
        w, h = img.size
        if w <= 0 or h <= 0:
            _log.warning("封面缩略图生成失败(尺寸异常 w=%d h=%d): %s", w, h, first_image)
            return False
        # thumbnail() 原地等比缩放，比 resize() 省内存
        img.thumbnail((width, 99999), Image.LANCZOS)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        elif img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        os.makedirs(os.path.dirname(thumb_dst), exist_ok=True)
        img.save(thumb_dst, "JPEG", quality=70)
        img.close()
        return True
    except Exception as e:
        _log.warning("封面缩略图生成失败: %s — %s: %s", first_image, type(e).__name__, e)
        return False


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
            img = _open_image_safe(src)
            if img is None:
                continue
            w, h = img.size
            if w <= 0 or h <= 0:
                _log.warning("图集缩略图生成失败(尺寸异常 w=%d h=%d): %s", w, h, src)
                continue
            img.thumbnail((width, 99999), Image.LANCZOS)
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            elif img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.save(dst, "JPEG", quality=70)
            img.close()
            ok += 1
        except Exception as e:
            _log.warning("图集缩略图生成失败: %s — %s: %s", src, type(e).__name__, e)
    return ok, thumb_dir
