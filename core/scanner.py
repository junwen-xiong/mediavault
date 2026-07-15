"""扫描 & 哈希 — 所有文件扫描/哈希/截图/时长的统一入口

本模块提供文件系统层面的操作，包括：
  - 文件哈希计算（完整 MD5 和快速 MD5）
  - 视频/图片文件的递归扫描
  - 目录指纹（用于检测目录变化）
  - 视频封面截取（基于 OpenCV）
  - 视频时长获取

所有函数都是纯数据操作，不涉及 UI。返回的数据由调用方（通常是 ui/ 模块
和 core/database.py）进一步处理和入库。

设计要点：
  - HASH_CHUNK (2MB) 用于流式读取大文件，避免一次性加载到内存
  - QUICK_SIZE (4KB) 快速哈希仅读文件头部，用于快速预筛重
  - cv2.imwrite 不支持中文路径，截取封面时先写临时文件再 shutil.move
  - 扩展名匹配均转小写，不区分大小写
  - 视频帧提取位置在 10% 处，兼顾片头片尾和内容代表性
"""

import os, hashlib, re, tempfile, shutil, logging

_log = logging.getLogger("scanner")

from core.config import VIDEO_EXT, IMAGE_EXT
from core.tagger import to_path as tags_to_en_path


# ── 常量 ──────────────────────────────────────────────────

# 完整文件哈希的读取块大小（2MB），平衡 I/O 次数和内存占用
HASH_CHUNK = 2 * 1024 * 1024

# 快速哈希的读取大小（4KB），仅读取文件开头用于快速预筛重
QUICK_SIZE = 4096


# ── 文件哈希 ──────────────────────────────────────────────────

def file_hash(fp: str) -> str:
    """计算文件的完整 MD5 哈希值。

    以 2MB 块为单位流式读取文件，适用于大文件的完整性校验。
    文件不存在或无法读取时返回空字符串。

    参数:
        fp: 文件完整路径

    返回:
        32 位小写 MD5 哈希字符串；失败时返回空字符串
    """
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
    """计算文件前 4KB 的 MD5 哈希值（快速哈希）。

    仅读取文件开头 4KB，速度远快于完整哈希。用于快速预筛选：
    如果两个文件的快速哈希不同，则它们一定不同；如果相同，再计算完整哈希确认。

    参数:
        fp: 文件完整路径

    返回:
        32 位小写 MD5 哈希字符串；失败时返回空字符串
    """
    try:
        with open(fp, "rb") as f:
            return hashlib.md5(f.read(QUICK_SIZE)).hexdigest()
    except OSError:
        return ""


# ── 文件名模式提取 ────────────────────────────────────────────

def extract_pattern(fn: str) -> str:
    """从文件名中提取模式：将数字替换为 #，用于序号剥离。

    例如 "movie_01.mp4" 和 "movie_02.mp4" 都会变成 "movie_##"，
    从而在文件名分组时识别为同一系列。仅取前 50 字符以防止过长的
    文件名字符串影响比对效率。

    参数:
        fn: 原始文件名（含扩展名）

    返回:
        数字被替换为 # 的小写模式字符串，如 'movie_##'
    """
    name = os.path.splitext(fn.lower())[0]
    if len(name) > 50:
        name = name[:50]
    return re.sub(r'\d+', '#', name)


# ── 文件扫描 ──────────────────────────────────────────────────

def scan_videos(root: str) -> list[str]:
    """递归扫描目录下的所有视频文件。

    遍历指定目录及其所有子目录，匹配 core.config.VIDEO_EXT 中定义的
    视频扩展名。扩展名匹配不区分大小写。

    参数:
        root: 要扫描的根目录路径

    返回:
        匹配的视频文件完整路径列表（按 os.walk 顺序）
    """
    result = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in VIDEO_EXT:
                result.append(os.path.join(dp, fn))
    _log.info("扫描视频: %s → %d 个文件", root, len(result))
    return result


def scan_images(root: str) -> list[str]:
    """递归扫描目录下的所有图片文件。

    遍历指定目录及其所有子目录，匹配 core.config.IMAGE_EXT 中定义的
    图片扩展名。

    参数:
        root: 要扫描的根目录路径

    返回:
        匹配的图片文件完整路径列表
    """
    result = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in IMAGE_EXT:
                result.append(os.path.join(dp, fn))
    _log.info("扫描图片: %s → %d 个文件", root, len(result))
    return result


# ── 目录指纹 ──────────────────────────────────────────────────

def dir_fingerprint(dp: str) -> str:
    """计算目录内容的 MD5 指纹。

    用于快速检测目录是否有变化（增删改文件）。算法：
    遍历目录下所有文件，收集其相对于目录根的路径和文件大小，
    排序后拼接为大字符串，再计算 MD5。这样做的好处是：
    - 不依赖文件内容本身，只依赖元数据，速度快
    - 排序确保结果不受 os.walk 遍历顺序影响
    - 空目录返回特殊字符串 'EMPTY'

    参数:
        dp: 要计算指纹的目录路径

    返回:
        32 位 MD5 指纹字符串；空目录返回 'EMPTY'
    """
    entries = []
    try:
        for rp, _, fns in os.walk(dp):
            for fn in fns:
                fp = os.path.join(rp, fn)
                try:
                    entries.append(f"{os.path.relpath(fp, dp)}:{os.path.getsize(fp)}")
                except OSError:
                    pass  # 跳过无法访问的文件
    except OSError:
        pass  # 跳过无法访问的目录
    entries.sort()
    if entries:
        return hashlib.md5("|".join(entries).encode()).hexdigest()
    return "EMPTY"


# ── 封面截取 ──────────────────────────────────────────────────

def thumb_path_for(video_path: str, tags: list[str], library_root: str = "") -> str:
    """生成封面图存储路径（含分片, 和媒体目录结构一一对应）。

    媒体: 视频/喜欢/3D/AI制作/短/a/video.mp4
    封面: DATA_DIR/db1/thumbs/video/like/3d/ai/short/a/video.jpg

    若 tags 不足 4 级则补默认值，确保目录结构不越级。
    """
    from core.library import DATA_DIR, current_id, next_shard
    fn = os.path.basename(video_path)
    name_noext = os.path.splitext(fn)[0]
    # 确保至少 4 级标签，缺的用默认值补齐，避免分片目录跑错层级
    padded = list(tags)
    defaults = ["未知", "未知", "未知", "未知"]
    for i in range(4):
        if len(padded) <= i:
            padded.append(defaults[i])
    en_path = tags_to_en_path(padded[:4])
    base = os.path.join(DATA_DIR, current_id(), "thumbs", "video", en_path)
    shard = next_shard(base)             # 和媒体目录同款分片 a/b/c/...
    return os.path.join(shard, f"{name_noext}.jpg")


def check_video_valid(video_path: str) -> tuple[bool, str]:
    """快速检查视频文件是否可读（moov atom 缺失等损坏文件返回 False）。

    Returns: (is_valid, error_message)
    """
    import sys, io
    try:
        import cv2
        # 捕获 OpenCV/FFmpeg 的 stderr 输出（含 moov atom 等错误）
        old_stderr = sys.stderr
        sys.stderr = buf = io.StringIO()
        try:
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                cap.release()
                return False, "无法打开视频文件（损坏或格式不支持）"
            ret, _ = cap.read()
            cap.release()
            if not ret:
                err = buf.getvalue().strip()
                fn = __import__('os').path.basename(video_path)
                return False, f"无法读取视频帧: {fn} — {err[:120] if err else 'moov atom 缺失或编码错误'}"
            return True, ""
        finally:
            sys.stderr = old_stderr
    except Exception as e:
        return False, str(e)


def capture_thumb(video_path: str, thumb_path: str) -> bool:
    """截取视频的封面图。

    使用 OpenCV 打开视频，跳转到 10% 位置截取一帧，以 JPEG 格式
    （质量 60）保存到指定路径。由于 cv2.imwrite 不支持中文路径，
    采用先写入临时文件再移动的方式绕过。

    参数:
        video_path:  视频文件完整路径
        thumb_path:  封面图输出路径（以 .jpg 结尾）

    返回:
        是否成功截取并保存了封面图
    """
    try:
        import cv2

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            _log.warning(f"capture_thumb: cannot open {os.path.basename(video_path)}")
            return False

        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)

        # 多位置尝试：10% → 25% → 50% → 0，跳过黑帧
        try:
            import numpy as np
            _has_np = True
        except ImportError:
            _has_np = False

        positions = [0.1, 0.25, 0.5, 0]
        ret, frame = False, None
        for ratio in positions:
            pos = int(frames * ratio) if frames > 10 else 0
            cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
            r, f = cap.read()
            if r and f is not None:
                if not _has_np or np.mean(f) > 10:
                    ret, frame = True, f
                    break
                _log.info(f"capture_thumb: pos={pos} black, retry")
        cap.release()

        if not ret:
            _log.warning(f"capture_thumb: all positions failed for {os.path.basename(video_path)}")
            return False

        tmp = tempfile.mktemp(suffix='.jpg')
        ok = cv2.imwrite(tmp, frame, [cv2.IMWRITE_JPEG_QUALITY, 60])
        if not ok:
            _log.warning(f"capture_thumb: imwrite failed for {os.path.basename(video_path)}")
            return False
        os.makedirs(os.path.dirname(thumb_path), exist_ok=True)
        shutil.move(tmp, thumb_path)
        return True
    except Exception as e:
        _log.warning(f"capture_thumb: exception {e} for {os.path.basename(video_path)}")
        return False


# ── 视频时长 ──────────────────────────────────────────────────

def get_video_duration(video_path: str) -> float:
    """获取视频时长（分钟）。

    使用 OpenCV 读取视频的 FPS 和总帧数，计算得到时长。
    对于无法打开或帧信息不完整的视频返回 0。

    参数:
        video_path: 视频文件完整路径

    返回:
        视频时长（分钟），浮点数；失败时返回 0.0
    """
    try:
        import cv2

        cap = cv2.VideoCapture(video_path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            cap.release()
            if fps > 0 and frames > 0:
                # 秒 = 帧数 / FPS，再除以 60 得分钟
                return frames / fps / 60
    except Exception:
        pass
    return 0.0


# ── 图集指纹 ──────────────────────────────────────────────────

def album_fingerprint(folder: str) -> str:
    """计算图集文件夹的内容指纹。

    将文件夹内每个文件的（相对路径、文件大小）排序拼接，再加上文件总数，
    取 MD5 作为唯一标识。用于入库时判断两个图集是否内容一致。

    指纹 = MD5(文件总数 | relpath1:size1 | relpath2:size2 | ...)

    不包含外层文件夹名——同一批图片改个文件夹名导入，指纹仍然相同。

    参数:
        folder: 图集文件夹路径

    返回:
        32 位小写 MD5 指纹字符串；空文件夹（无图片）返回 'EMPTY_ALBUM'

    示例:
        >>> fingerprint = album_fingerprint("D:/downloads/[Artist] Artbook")
        >>> # 如果另一个文件夹内部文件列表完全一致，fingerprint 相同
    """
    entries = []
    file_count = 0

    try:
        for rp, _, fns in os.walk(folder):
            for fn in fns:
                # 只统计图片文件，跳过非图片
                if os.path.splitext(fn)[1].lower() not in IMAGE_EXT:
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
    # 文件数量参与指纹 — 同样文件列表但数量不同（增删了一张）→ 指纹不同
    payload = f"{file_count}|{'|'.join(entries)}"
    return hashlib.md5(payload.encode("utf-8")).hexdigest()


def scan_album_folders(root: str) -> list[dict]:
    """扫描目录下的顶层子文件夹，识别为图集。

    遍历 root 下的每个一级子文件夹，统计其中的图片文件，
    返回每个图集的摘要信息，含指纹。

    只识别一级子文件夹——root 下的每个文件夹就是一个图集，
    不会递归更深去拆分子文件夹。

    参数:
        root: 要扫描的根目录路径

    返回:
        [{"name": "图集名", "path": "完整路径", "fingerprint": "abc...",
          "image_count": 50, "total_size": 123456789}, ...]
    """
    result = []
    if not os.path.isdir(root):
        return result

    for fn in sorted(os.listdir(root)):
        fp = os.path.join(root, fn)
        if not os.path.isdir(fp):
            continue

        info = _scan_single_album(fp, fn)
        if info and info["image_count"] > 0:
            result.append(info)

    _log.info("扫描图集: %s → %d 个图集", root, len(result))
    return result


def _scan_single_album(folder: str, name: str) -> dict | None:
    """扫描单个图集文件夹，统计图片数量、总大小、计算指纹。

    参数:
        folder: 文件夹完整路径
        name:   图集名称（文件夹名）

    返回:
        {"name", "path", "fingerprint", "image_count", "total_size"} 或 None
    """
    image_count = 0
    total_size = 0
    entries = []

    try:
        for rp, _, fns in os.walk(folder):
            for fn in fns:
                if os.path.splitext(fn)[1].lower() not in IMAGE_EXT:
                    continue
                fp = os.path.join(rp, fn)
                try:
                    sz = os.path.getsize(fp)
                    total_size += sz
                    image_count += 1
                    rel = os.path.relpath(fp, folder).replace("\\", "/")
                    entries.append(f"{rel}:{sz}")
                except OSError:
                    pass
    except OSError:
        return None

    if image_count == 0:
        return None

    entries.sort()
    payload = f"{image_count}|{'|'.join(entries)}"
    fingerprint = hashlib.md5(payload.encode("utf-8")).hexdigest()

    return {
        "name": name,
        "path": folder,
        "fingerprint": fingerprint,
        "image_count": image_count,
        "total_size": total_size,
    }


# ── 图集缩略图 ──────────────────────────────────────────────

def album_thumb_path(album_path: str, tags: list[str]) -> str:
    """生成图集缩略图存储路径，与媒体目录一一对应。

    媒体: 图集/喜欢/3D/漫画/短/a/[画集名]/
    封面: DATA_DIR/dbN/thumbs/image/like/3d/manga/short/a/画集名.jpg
    """
    from core.library import DATA_DIR, current_id, next_shard
    name = os.path.basename(album_path)
    padded = list(tags)
    defaults = ["未知", "未知", "未知", "未知"]
    for i in range(4):
        if len(padded) <= i:
            padded.append(defaults[i])
    en_path = tags_to_en_path(padded[:4])
    base = os.path.join(DATA_DIR, current_id(), "thumbs", "image", en_path)
    shard = next_shard(base)
    return os.path.join(shard, f"{name}.jpg")


def generate_album_thumb(first_image: str, thumb_dst: str, width: int = 300) -> bool:
    """生成图集缩略图——取第一张图，缩放到指定宽度，存为 JPEG。

    Args:
        first_image: 第一张图片的完整路径
        thumb_dst:   缩略图输出路径
        width:       目标宽度（像素），高度按比例

    Returns:
        是否成功
    """
    try:
        from PIL import Image
        img = Image.open(first_image)
        w, h = img.size
        ratio = width / w
        new_h = int(h * ratio)
        img = img.resize((width, new_h), Image.LANCZOS)
        os.makedirs(os.path.dirname(thumb_dst), exist_ok=True)
        img.save(thumb_dst, "JPEG", quality=70)
        return True
    except Exception:
        return False


def generate_album_thumbs(album_path: str, width: int = 480) -> tuple[int, str]:
    """批量生成图集内所有图片的缩略图，存到 .thumbs/ 子目录。

    每张原图 xxx.jpg → .thumbs/xxx.jpg（等比缩放，JPEG 70% 质量）
    典型的 4K 原图 (8MB) → 480px 缩略图 (~25KB)，压缩比 ~300:1

    Args:
        album_path: 图集目录路径
        width: 缩略图目标宽度（像素），高度等比

    Returns:
        (成功数, .thumbs 目录路径)
    """
    from core.config import IMAGE_EXT
    thumb_dir = os.path.join(album_path, ".thumbs")
    os.makedirs(thumb_dir, exist_ok=True)

    ok = 0
    try:
        from PIL import Image
    except ImportError:
        return 0, thumb_dir

    for fn in sorted(os.listdir(album_path)):
        if os.path.splitext(fn)[1].lower() not in IMAGE_EXT:
            continue
        src = os.path.join(album_path, fn)
        dst = os.path.join(thumb_dir, os.path.splitext(fn)[0] + ".jpg")
        if os.path.exists(dst):
            ok += 1
            continue  # 已有，跳过
        try:
            img = Image.open(src)
            w, h = img.size
            ratio = width / w
            img = img.resize((width, int(h * ratio)), Image.LANCZOS)
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            img.save(dst, "JPEG", quality=70)
            img.close()
            ok += 1
        except Exception:
            pass
    return ok, thumb_dir
