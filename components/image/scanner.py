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


def scan_album_images(folder: str, name: str = "",
                      skip_hash: bool = False) -> dict | None:
    """扫描文件夹，返回图集数据 + 逐张图片元数据。

    Args:
        skip_hash: True=跳过 MD5（修复场景已知文件不变，省时间）
        {
            "name": str, "path": str, "fingerprint": str,
            "image_count": int, "total_size": int,
            "images": [{
                "filename": str, "path": str, "file_hash": str,
                "file_size": int, "width": int, "height": int,
                "orientation": int, "format": str,
            }, ...]
        }
        无图片时返回 None。
    """
    from components.hashing import file_hash

    image_count = 0; total_size = 0
    entries = []   # for fingerprint
    images = []    # for ImageFile rows

    try:
        for rp, _, fns in os.walk(folder):
            for fn in fns:
                ext = os.path.splitext(fn)[1].lower()
                if ext not in IMAGE_EXT:
                    continue
                fp = os.path.join(rp, fn)
                try:
                    sz = os.path.getsize(fp)
                    total_size += sz; image_count += 1
                    rel = os.path.relpath(fp, folder).replace("\\", "/")
                    entries.append(f"{rel}:{sz}")

                    # 逐张元数据
                    img_meta = {"filename": fn, "path": fp,
                                "file_hash": "", "file_size": sz,
                                "width": 0, "height": 0,
                                "orientation": 0, "format": ext.lstrip(".")}
                    # 哈希（修复可跳过，入库/查重才需要）
                    if not skip_hash and sz < 500 * 1024 * 1024:
                        img_meta["file_hash"] = file_hash(fp) or ""
                    # 宽高 + 方向
                    pil_img = None
                    try:
                        pil_img = _open_image_safe(fp)
                        if pil_img:
                            w, h = pil_img.size
                            img_meta["width"] = w
                            img_meta["height"] = h
                            img_meta["orientation"] = pil_img.getexif().get(0x0112, 0) or 0
                    except Exception:
                        pass
                    finally:
                        if pil_img:
                            try: pil_img.close()
                            except Exception: pass
                    images.append(img_meta)
                except OSError:
                    pass
    except OSError:
        return None

    if image_count == 0:
        return None

    entries.sort()
    payload = f"{image_count}|{'|'.join(entries)}"
    import hashlib
    fingerprint = hashlib.md5(payload.encode("utf-8")).hexdigest()

    return {
        "name": name or os.path.basename(folder), "path": folder,
        "fingerprint": fingerprint, "image_count": image_count,
        "total_size": total_size, "images": images,
    }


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


def image_thumb_path(album_id: str, sort_order: int) -> str:
    """SSD 缩略图路径：{dbN}/thumbs/image/{bucket}/{album_id}/{sort_order:03d}.webp

    桶规则: 一个桶最多 999 个图集子目录，满了切下一个数字桶。
    """
    from components.library import DATA_DIR, current_id
    lid = current_id()
    base = os.path.join(DATA_DIR, lid, "thumbs", "image")
    os.makedirs(base, exist_ok=True)

    # 找第一个未满 999 的桶
    for bucket in range(1, 10000):
        bucket_dir = os.path.join(base, str(bucket))
        if not os.path.isdir(bucket_dir):
            os.makedirs(bucket_dir, exist_ok=True)
            return os.path.join(bucket_dir, album_id, f"{sort_order:03d}.webp")
        subdirs = [d for d in os.listdir(bucket_dir)
                   if os.path.isdir(os.path.join(bucket_dir, d))]
        if len(subdirs) < 999:
            return os.path.join(bucket_dir, album_id, f"{sort_order:03d}.webp")
    # 极端情况
    fallback = os.path.join(base, "9999", album_id, f"{sort_order:03d}.webp")
    os.makedirs(os.path.dirname(fallback), exist_ok=True)
    return fallback


def album_thumb_dir(album_id: str) -> str:
    """返回图集缩略图所在目录路径（用于删图集时清理）。"""
    from components.library import DATA_DIR, current_id
    lid = current_id()
    base = os.path.join(DATA_DIR, lid, "thumbs", "image")
    for bucket in range(1, 10000):
        bucket_dir = os.path.join(base, str(bucket))
        album_dir = os.path.join(bucket_dir, album_id)
        if os.path.isdir(album_dir):
            return album_dir
    return ""


def generate_webp_thumb(src: str, dst: str, width: int = 480, quality: int = 80) -> bool:
    """生成单张 WebP 缩略图。成功返回 True。"""
    img = None
    try:
        img = _open_image_safe(src)
        if img is None:
            return False
        w, h = img.size
        if w <= 0 or h <= 0:
            return False
        img.thumbnail((width, 99999), Image.LANCZOS)
        if img.mode in ("RGBA", "P", "LA"):
            img = img.convert("RGBA")
        elif img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        else:
            img = img.convert("RGB")
        # 增强: 自动对比度 + 锐化，老漫画扫描件提升明显
        from PIL import ImageEnhance, ImageFilter
        img = ImageEnhance.Contrast(img).enhance(1.08)
        img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=80, threshold=2))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        img.save(dst, "WEBP", quality=quality)
        return True
    except Exception as e:
        _log.warning("WebP缩略图生成失败: %s — %s", src, e)
        return False
    finally:
        if img:
            try: img.close()
            except Exception: pass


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
