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


def thumb_path_for(md5: str, filename: str) -> str:
    """根据MD5计算缩略图路径（桶目录存储）。"""
    from components.library import DATA_DIR, current_id
    from components.storage import thumb_bucket_dir
    name_noext = os.path.splitext(filename)[0]
    bucket_dir = thumb_bucket_dir(DATA_DIR, current_id(), "video", md5)
    return os.path.join(bucket_dir, f"{name_noext}.jpg")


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


def _capture_thumb_inner(video_path: str, thumb_path: str) -> bool:
    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened(): return False
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        try: import numpy as np; _has_np = True
        except ImportError: _has_np = False
        positions = [0.1, 0.25, 0.5, 0]
        ret, frame = False, None
        for ratio in positions:
            pos = int(frames * ratio) if frames > 10 else 0
            cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
            r, f = cap.read()
            if r and f is not None:
                if not _has_np or np.mean(f) > 10: ret, frame = True, f; break
        cap.release()
        if not ret: return False
        tmp = tempfile.mktemp(suffix='.jpg')
        cv2.imwrite(tmp, frame, [cv2.IMWRITE_JPEG_QUALITY, 60])
        os.makedirs(os.path.dirname(thumb_path), exist_ok=True)
        shutil.move(tmp, thumb_path)
        return True
    except Exception: return False


def capture_thumb(video_path: str, thumb_path: str) -> bool:
    _log.info("capture_thumb: %s", os.path.basename(video_path))
    c, t = _get_timeout()
    try:
        return c(_capture_thumb_inner, video_path, thumb_path)
    except t:
        _log.warning("capture_thumb 超时: %s", os.path.basename(video_path))
        return False
    except Exception as e:
        _log.error("capture_thumb 异常: %s: %s", os.path.basename(video_path), e)
        return False


def _get_video_duration_inner(video_path: str) -> float:
    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            cap.release()
            if fps > 0 and frames > 0: return frames / fps / 60
    except Exception: pass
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
