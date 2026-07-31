"""视频扫描 — 文件扫描/截图/时长"""
import os, re, tempfile, shutil, logging
_log = logging.getLogger("video_scanner")
from components.config import VIDEO_EXT
from components.hashing import file_hash, quick_hash, HASH_CHUNK, QUICK_SIZE

# 延迟导入，避免 multiprocessing 在 Windows 下过早初始化（PySide6 + multiprocessing 冲突）
_call_with_timeout = None
_TimeoutError = None

def _get_timeout():
    global _call_with_timeout, _TimeoutError
    if _call_with_timeout is None:
        from components.video.timeout_wrapper import call_with_timeout as c, TimeoutError as t
        _call_with_timeout = c
        _TimeoutError = t
    return _call_with_timeout, _TimeoutError


def extract_pattern(fn: str) -> str:
    name = os.path.splitext(fn.lower())[0]
    if len(name) > 50: name = name[:50]
    return re.sub(r'\d+', '#', name)


def scan_videos(root: str) -> list[str]:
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
    """获取视频分辨率 (width, height)。失败返回 (0, 0)。"""
    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0, 0
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        return w, h
    except Exception:
        return 0, 0


def get_video_resolution(video_path: str) -> tuple[int, int]:
    _log.info("get_video_resolution: %s", os.path.basename(video_path))
    c, t = _get_timeout()
    try:
        return c(_get_video_resolution_inner, video_path)
    except t:
        _log.warning("get_video_resolution 超时: %s", os.path.basename(video_path))
        return 0, 0
    except Exception as e:
        _log.error("get_video_resolution 异常: %s: %s", os.path.basename(video_path), e)
        return 0, 0


def _check_video_valid_inner(video_path: str) -> tuple[bool, str]:
    import sys, io
    try:
        import cv2
        old_stderr = sys.stderr
        sys.stderr = buf = io.StringIO()
        try:
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                cap.release(); return False, "无法打开视频文件"
            ret, _ = cap.read()
            cap.release()
            if not ret:
                err = buf.getvalue().strip()
                return False, f"moov atom 缺失或编码错误" if not err else err[:120]
            return True, ""
        finally: sys.stderr = old_stderr
    except Exception as e: return False, str(e)


def check_video_valid(video_path: str) -> tuple[bool, str]:
    _log.info("check_video_valid: %s", os.path.basename(video_path))
    c, t = _get_timeout()
    try:
        return c(_check_video_valid_inner, video_path)
    except t:
        _log.warning("check_video_valid 超时: %s", os.path.basename(video_path))
        return False, "视频检测超时(可能损坏)"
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
    cap = None
    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            if fps > 0 and frames > 0:
                return frames / fps / 60
    except Exception as e:
        _log.debug("cv2 时长检测失败: %s: %s", os.path.basename(video_path), e)
    finally:
        if cap is not None:
            cap.release()
    return 0.0


def get_video_duration(video_path: str) -> float:
    _log.info("get_video_duration: %s", os.path.basename(video_path))
    c, t = _get_timeout()
    try:
        return c(_get_video_duration_inner, video_path)
    except t:
        _log.warning("get_video_duration 超时: %s", os.path.basename(video_path))
        return 0.0
    except Exception as e:
        _log.error("get_video_duration 异常: %s: %s", os.path.basename(video_path), e)
        return 0.0
