"""视频扫描 — 文件扫描/截图/时长（ffmpeg/ffprobe，不依赖 cv2）"""
import os, re, tempfile, shutil, logging
_log = logging.getLogger("video_scanner")
from components.config import VIDEO_EXT
from components.hashing import file_hash, quick_hash, HASH_CHUNK, QUICK_SIZE
from components.transcode import probe


def extract_pattern(fn: str) -> str:
    """提取文件名模式：小写去扩展名，数字归一化为 #（截断 50 字符）。

    用于重命名/整理时按"模式"分组比对（同一系列不同集数归一为同一模式）。
    """
    name = os.path.splitext(fn.lower())[0]
    if len(name) > 50: name = name[:50]
    return re.sub(r'\d+', '#', name)


def scan_videos(root: str) -> list[str]:
    """递归扫描 root 下所有视频文件（按 VIDEO_EXT 扩展名过滤），返回绝对路径列表。"""
    result = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in VIDEO_EXT:
                result.append(os.path.join(dp, fn))
    _log.info("扫描视频: %s → %d 个文件", root, len(result))
    return result


def thumb_path_for(md5: str, filename: str, video_path: str = "") -> str:
    """计算缩略图路径。优先跟视频文件同桶（a-z），fallback 数字桶。"""
    from components.library import DATA_DIR, current_id
    from components.storage import thumb_bucket_dir
    name_noext = os.path.splitext(filename)[0]
    base = os.path.join(DATA_DIR, current_id(), "thumbs", "video")
    # 从视频源路径提取桶字母，跟视频存储一致
    bucket = os.path.basename(os.path.dirname(video_path)) if video_path else ""
    if len(bucket) == 1 and bucket in "abcdefghijklmnopqrstuvwxyz":
        d = os.path.join(base, str(ord(bucket) - ord('a') + 1))
    else:
        d = thumb_bucket_dir(DATA_DIR, current_id(), "video", md5)
    return os.path.join(d, f"{name_noext}.jpg")


def _get_video_resolution_inner(video_path: str) -> tuple[int, int]:
    """获取视频分辨率 (width, height)。ffprobe 解析失败返回 (0, 0)。"""
    info = probe(video_path)
    if info is None:
        return 0, 0
    return int(info.get("width", 0) or 0), int(info.get("height", 0) or 0)


def get_video_resolution(video_path: str) -> tuple[int, int]:
    """获取视频分辨率 (width, height)，失败返回 (0, 0)。"""
    _log.info("get_video_resolution: %s", os.path.basename(video_path))
    try:
        return _get_video_resolution_inner(video_path)
    except Exception as e:
        _log.error("get_video_resolution 异常: %s: %s", os.path.basename(video_path), e)
        return 0, 0


def _check_video_valid_inner(video_path: str) -> tuple[bool, str]:
    """校验视频有效性 — ffprobe 能解析出流信息即视为有效。"""
    if probe(video_path) is None:
        return False, "ffprobe 解析失败：moov atom 缺失或编码错误"
    return True, ""


def check_video_valid(video_path: str) -> tuple[bool, str]:
    """校验视频文件是否有效，返回 (是否有效, 错误信息)；失败时错误信息非空。"""
    _log.info("check_video_valid: %s", os.path.basename(video_path))
    try:
        return _check_video_valid_inner(video_path)
    except Exception as e:
        _log.error("check_video_valid 异常: %s: %s", os.path.basename(video_path), e)
        return False, str(e)


def capture_thumb(video_path: str, thumb_path: str, width: int = 1080) -> bool:
    """ffmpeg 单帧截图 — CPU 关键帧跳跃（单帧比 GPU 快）, 内联缩放到指定宽度。"""
    import subprocess
    _log.info("capture_thumb: %s", os.path.basename(video_path))
    os.makedirs(os.path.dirname(thumb_path), exist_ok=True)

    # 多位置试探跳过黑帧（1s → 2s → 60s），解码一个关键帧即停
    for seek in ("00:00:01", "00:00:02", "00:01:00"):
        try:
            r = subprocess.run([
                "ffmpeg", "-y",
                "-ss", seek,                  # -i 前面 = 跳过不关键的数据
                "-i", video_path,
                "-vframes", "1",
                "-vf", f"scale={width}:-1",
                "-q:v", "3",
                thumb_path,
            ], capture_output=True, text=True,
               encoding="utf-8", errors="replace", timeout=30)
            if r.returncode == 0 and os.path.exists(thumb_path) and os.path.getsize(thumb_path) > 1024:
                return True
            try:
                os.remove(thumb_path)
            except OSError:
                pass
        except subprocess.TimeoutExpired:
            _log.warning("capture_thumb 超时: %s (seek=%s)", os.path.basename(video_path), seek)
        except Exception as e:
            _log.warning("capture_thumb 失败: %s (seek=%s): %s", os.path.basename(video_path), seek, e)
    return False


def _get_video_duration_inner(video_path: str) -> float:
    """获取视频时长（分钟）。ffprobe 解析失败返回 0.0。"""
    info = probe(video_path)
    if info is None:
        return 0.0
    return float(info.get("duration", 0.0) or 0.0) / 60.0


def get_video_duration(video_path: str) -> float:
    """获取视频时长（分钟），失败返回 0.0。"""
    _log.info("get_video_duration: %s", os.path.basename(video_path))
    try:
        return _get_video_duration_inner(video_path)
    except Exception as e:
        _log.error("get_video_duration 异常: %s: %s", os.path.basename(video_path), e)
        return 0.0
