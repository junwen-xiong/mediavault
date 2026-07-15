"""视频扫描 — 文件扫描/截图/时长"""
import os, re, tempfile, shutil, logging
_log = logging.getLogger("video_scanner")
from components.config import VIDEO_EXT
from components.tagger import to_path as tags_to_en_path
from components.hashing import file_hash, quick_hash, HASH_CHUNK, QUICK_SIZE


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


def thumb_path_for(video_path: str, tags: list[str], library_root: str = "") -> str:
    from components.library import DATA_DIR, current_id, next_shard
    fn = os.path.basename(video_path)
    name_noext = os.path.splitext(fn)[0]
    padded = list(tags)
    defaults = ["未知", "未知", "未知", "未知"]
    for i in range(4):
        if len(padded) <= i: padded.append(defaults[i])
    en_path = tags_to_en_path(padded[:4])
    base = os.path.join(DATA_DIR, current_id(), "thumbs", "video", en_path)
    shard = next_shard(base)
    return os.path.join(shard, f"{name_noext}.jpg")


def check_video_valid(video_path: str) -> tuple[bool, str]:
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


def capture_thumb(video_path: str, thumb_path: str) -> bool:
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


def get_video_duration(video_path: str) -> float:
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
