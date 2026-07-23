"""
转码 + 美化模块 — 基于 ffmpeg + NVENC/CUDA 加速。

功能:
  - 编码探测: probe(filepath) → {vcodec, acodec, width, height, duration, ...}
  - 兼容判断: is_browser_compatible(vcodec, acodec, ext) → bool
  - 转码美化: transcode_to_mp4(src, dst=None) → str   (同步)
  - 后台预转码: pre_transcode(vid, filepath, vcodec, acodec) → None  (异步线程)
  - 缓存管理: cache_path(vid) / clear_cache()

转码标准:
  只有 MP4 + H.264 + AAC(or MP3) 直出，其余全部走转码。
  GPU 可用时 NVDEC → deband → unsharp → NVENC，24x 实时。

依赖: ffmpeg (需编译 --enable-cuda --enable-nvenc), NVIDIA 驱动 ≥610
"""

import os, logging, shutil

_log = logging.getLogger("transcode")

# ── ffmpeg 路径 ──
_FFMPEG_DIR = os.environ.get("FFMPEG_PATH", "")
if not _FFMPEG_DIR or not os.path.exists(_FFMPEG_DIR):
    _FFMPEG_DIR = shutil.which("ffmpeg") or ""
if _FFMPEG_DIR:
    _FFMPEG_DIR = os.path.dirname(_FFMPEG_DIR) if os.path.isfile(_FFMPEG_DIR) else _FFMPEG_DIR
if not _FFMPEG_DIR:
    _FFMPEG_DIR = r"C:\Users\Administrator\Desktop\ffmpeg-8.1.2-full_build\bin"
if _FFMPEG_DIR and _FFMPEG_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")

import ffmpeg

# 缓存目录（按库隔离）
from components.library import DATA_DIR, current_id as _current_id


# ══════════════════════════════════════════════════
# GPU 检测
# ══════════════════════════════════════════════════

_NVENC_AVAILABLE: bool | None = None
_transcode_sem = None  # 延迟初始化，限制并发 ffmpeg 数


def _check_nvenc() -> bool:
    import subprocess
    try:
        r = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
        )
        return "h264_nvenc" in r.stdout
    except Exception:
        return False


def has_nvenc() -> bool:
    global _NVENC_AVAILABLE
    if _NVENC_AVAILABLE is None:
        _NVENC_AVAILABLE = _check_nvenc()
        _log.info("NVENC: %s", "CUDA 加速可用" if _NVENC_AVAILABLE else "不可用，回退 CPU")
    return _NVENC_AVAILABLE


# ══════════════════════════════════════════════════
# 缓存路径
# ══════════════════════════════════════════════════

def _cache_dir() -> str:
    from components.library import current_path
    lib = current_path()
    if lib:
        d = os.path.join(lib, "cache")
    else:
        d = os.path.join(DATA_DIR, _current_id() or "db1", "stream_cache")
    return d


def cache_path(vid: str, filepath: str = "") -> str:
    """缓存路径 — {库}/cache/{桶}/{vid}.mp4

    桶字母跟视频源文件一致（a-z，每桶≤1000），避免单目录文件过多。
    """
    d = _cache_dir()
    # 从源路径提取桶字母，跟视频存储分桶一致
    bucket = os.path.basename(os.path.dirname(filepath)) if filepath else "default"
    if len(bucket) != 1 or bucket not in "abcdefghijklmnopqrstuvwxyz":
        bucket = "default"
    d = os.path.join(d, bucket)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{vid}.mp4")


def clear_cache() -> int:
    base = _cache_dir()
    count = 0
    if not os.path.isdir(base):
        return 0
    for bucket in os.listdir(base):
        bd = os.path.join(base, bucket)
        if not os.path.isdir(bd):
            continue
        for fn in os.listdir(bd):
            try:
                os.remove(os.path.join(bd, fn))
                count += 1
            except OSError:
                pass
    return count


# ══════════════════════════════════════════════════
# 编码探测
# ══════════════════════════════════════════════════

def probe(filepath: str) -> dict | None:
    try:
        info = ffmpeg.probe(filepath)
    except ffmpeg.Error as e:
        _log.warning("ffprobe failed: %s — %s", os.path.basename(filepath)[:60], e)
        return None

    result = {
        "vcodec": "", "acodec": "", "width": 0, "height": 0,
        "duration": 0.0, "bitrate": 0, "size_mb": 0,
        "has_audio": 0, "has_subtitle": 0, "rotate": 0,
        "video_stream_count": 0, "audio_stream_count": 0,
        "subtitle_stream_count": 0,
    }
    for s in info.get("streams", []):
        if s.get("codec_type") == "video":
            result["video_stream_count"] += 1
            if not result["vcodec"]:
                result["vcodec"] = s.get("codec_name", "")
                result["width"] = s.get("width", 0) or 0
                result["height"] = s.get("height", 0) or 0
                tags = s.get("tags", {}) or {}
                side_list = s.get("side_data_list", [])
                for sd in side_list:
                    if sd.get("side_data_type") == "Display Matrix":
                        rot = sd.get("rotation", 0) or 0
                        if rot in (-90, 270):
                            result["rotate"] = 270
                        elif rot in (90, -270):
                            result["rotate"] = 90
                        elif rot == 180:
                            result["rotate"] = 180
                        break
                if not result["rotate"] and tags.get("rotate"):
                    try:
                        result["rotate"] = int(tags["rotate"])
                    except (ValueError, TypeError):
                        pass
        elif s.get("codec_type") == "audio":
            result["audio_stream_count"] += 1
            result["has_audio"] = 1
            if not result["acodec"]:
                result["acodec"] = s.get("codec_name", "")
        elif s.get("codec_type") == "subtitle":
            result["subtitle_stream_count"] += 1
            result["has_subtitle"] = 1

    fmt = info.get("format", {})
    result["duration"] = float(fmt.get("duration", 0) or 0)
    result["bitrate"] = int(fmt.get("bit_rate", 0) or 0)
    result["size_mb"] = round(os.path.getsize(filepath) / (1024 * 1024), 1)

    return result


# ══════════════════════════════════════════════════
# 兼容判断
# ══════════════════════════════════════════════════

def is_browser_compatible(vcodec: str, acodec: str, ext: str) -> bool:
    ext = ext.lower()
    if ext != ".mp4":
        return False
    vc = (vcodec or "").lower()
    ac = (acodec or "").lower()
    if not vc and not ac:
        return False
    if vc and vc != "h264":
        return False
    if ac and ac not in ("aac", "mp3"):
        return False
    return True


# ══════════════════════════════════════════════════
# 转码 + 画质优化
# ══════════════════════════════════════════════════

def _is_old_anime(width: int, height: int, vcodec: str, bitrate: int) -> bool:
    """综合判断是否是老番/老视频（需要强增强）。"""
    max_side = max(width, height) if width and height else 0
    if max_side <= 0:
        return False

    vc = (vcodec or "").lower()
    ar = width / height if height else 0

    # 老编码 → 几乎一定是老片
    if vc in ("mpeg4", "wmv2", "flv", "msmpeg4", "wmv1", "h263",
              "msmpeg4v2", "msmpeg4v3", "vc1", "vp6", "vp7", "realvideo"):
        return True

    # 4:3 画面比 + 低分辨率
    if 1.30 <= ar <= 1.40 and max_side <= 576:
        return True

    # 极低分辨率 ≤360p
    if max_side <= 360:
        return True

    # 极低码率 (<300kbps)
    if bitrate > 0 and bitrate < 300_000:
        return True

    return False


def _load_enhance_config() -> dict:
    """读取 GPU 增强设置，未配置时返回默认值。"""
    from components.config import GPU_ENHANCE_DEFAULTS, get_pref
    cfg = get_pref("gpu_enhance")
    if not cfg:
        return dict(GPU_ENHANCE_DEFAULTS)
    return {**GPU_ENHANCE_DEFAULTS, **cfg}


def _build_vf(width: int, height: int,
              vcodec: str = "", bitrate: int = 0) -> str:
    """构建滤镜链 — 读 GPU 增强设置，未开启时只缩放不增强。"""
    cfg = _load_enhance_config()
    max_side = max(width, height) if width and height else 0
    filters = [f"scale=1920:1080:force_original_aspect_ratio=decrease"]

    if not cfg.get("enabled", False):
        return filters[0]  # 只缩放，不增强

    # 增强已开启，按设置 + 源属性选滤镜
    old = _is_old_anime(width, height, vcodec, bitrate)

    if old:
        target = 1280 if max_side <= 576 else 1920
        filters.insert(0, "pp=default" if cfg.get("sharpen", True) else "")
        if cfg.get("denoise", False):
            filters.insert(1, "hqdn3d=4:3:8:6")
        if cfg.get("sharpen", True):
            filters.insert(2, "unsharp=7:7:1.0:7:7:0.0")
        filters[-1] = f"scale={target}:{target}:force_original_aspect_ratio=decrease"
    elif max_side <= 720:
        if cfg.get("denoise", False):
            filters.insert(0, "hqdn3d=2:1:4:3")
        if cfg.get("sharpen", True):
            filters.insert(1, "unsharp=5:5:0.8:5:5:0.0")
    elif max_side <= 1080:
        if cfg.get("deband", True):
            filters.insert(0, "deband")
        if cfg.get("sharpen", True):
            filters.insert(1, "unsharp=3:3:0.6:3:3:0.0")

    return ",".join(f for f in filters if f)


def _build_transcode_cmd(src: str, dst: str,
                         width: int = 0, height: int = 0,
                         vcodec: str = "", bitrate: int = 0) -> list[str]:
    vf = _build_vf(width, height, vcodec, bitrate)
    if has_nvenc():
        return [
            "ffmpeg", "-y",
            "-i", src,
            "-vf", vf,
            "-c:v", "h264_nvenc",
            "-preset", "p4",
            "-cq", "26",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            dst,
        ]
    return [
        "ffmpeg", "-y",
        "-i", src,
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", "veryslow", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-threads", "auto",
        dst,
    ]


def transcode_to_mp4(src: str, dst: str | None = None) -> str | None:
    if dst is None:
        dst = os.path.join(_cache_dir(), f"{os.path.basename(src)}.mp4")

    if os.path.exists(dst):
        _log.info("cache hit: %s", os.path.basename(dst))
        return dst

    _log.info("transcode: %s → %s", os.path.basename(src)[:50], os.path.basename(dst)[:50])
    import subprocess

    args = _build_transcode_cmd(src, dst)
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=7200)
        if r.returncode != 0:
            err = [l for l in r.stderr.strip().split("\n") if l.strip()]
            last = err[-8:] if len(err) >= 8 else err
            _log.error("转码失败:\n  %s", "\n  ".join(last))
            try:
                os.remove(dst)
            except OSError:
                pass
            return None
    except subprocess.TimeoutExpired:
        _log.error("转码超时: %s", os.path.basename(src)[:50])
        try:
            os.remove(dst)
        except OSError:
            pass
        return None
    except Exception as e:
        _log.error("转码异常: %s", e)
        try:
            os.remove(dst)
        except OSError:
            pass
        return None

    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        _log.info("transcode done: %s (%dMB)", os.path.basename(dst),
                  os.path.getsize(dst) // 1024 // 1024)
        return dst
    return None


def pre_transcode(vid: str, filepath: str, vcodec: str, acodec: str,
                  width: int = 0, height: int = 0, bitrate: int = 0) -> None:
    if not vcodec or not acodec:
        return
    if is_browser_compatible(vcodec, acodec, os.path.splitext(filepath)[1]):
        return
    dst = cache_path(vid, filepath)
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return
    if os.path.exists(dst):
        os.remove(dst)
    _log.info("预转码: %s (%s+%s) → %s",
              os.path.basename(filepath)[:50], vcodec, acodec, dst)
    import subprocess, threading

    args = _build_transcode_cmd(filepath, dst, width, height, vcodec, bitrate)

    def _run():
        global _transcode_sem
        if _transcode_sem is None:
            import threading
            _transcode_sem = threading.BoundedSemaphore(2)
        _transcode_sem.acquire()
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                r = subprocess.run(args, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=7200)
                if r.returncode != 0:
                    err = [l for l in r.stderr.strip().split("\n") if l.strip()]
                    last = err[-8:] if len(err) >= 8 else err
                    _log.warning("预转码失败 %s:\n  %s",
                                 os.path.basename(filepath)[:50],
                                 "\n  ".join(last))
                    try:
                        os.remove(dst)
                    except OSError:
                        pass
                    return
                if os.path.exists(dst) and os.path.getsize(dst) > 0:
                    _log.info("预转码完成: %s → %dMB",
                              os.path.basename(filepath)[:50],
                              os.path.getsize(dst) // 1024 // 1024)
            except subprocess.TimeoutExpired:
                _log.warning("预转码超时: %s", os.path.basename(filepath)[:50])
                try:
                    os.remove(dst)
                except OSError:
                    pass
            except Exception as e:
                _log.warning("预转码异常 %s: %s", os.path.basename(filepath)[:50], str(e)[:200])
                try:
                    os.remove(dst)
                except OSError:
                    pass
        finally:
            _transcode_sem.release()

    threading.Thread(target=_run, daemon=True).start()
