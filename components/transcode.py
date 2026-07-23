"""
转码模块 — 基于 ffmpeg-python 封装。

功能:
  - 编码探测: probe(filepath) → {vcodec, acodec, width, height, duration, ...}
  - 浏览器兼容判断: is_browser_compatible(vcodec, acodec, ext) → bool
  - 转码: transcode_to_mp4(src, dst=None) → str (缓存路径)
  - 缓存管理: cache_path(vid) / clear_cache()

依赖: pip install ffmpeg-python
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


def _cache_dir() -> str:
    """缓存目录 — 优先库目录（HDD），未开库时 fallback SSD。"""
    from components.library import current_path
    lib = current_path()
    if lib:
        d = os.path.join(lib, "cache")
    else:
        d = os.path.join(DATA_DIR, _current_id() or "db1", "stream_cache")
    return d


def cache_path(vid: str) -> str:
    """转码缓存路径 — 放机械盘库目录，不进 SSD。

    F:/MediaLibrary/cache/v20260722001.mp4
    """
    d = _cache_dir()
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{vid}.mp4")


def clear_cache() -> int:
    """清空转码缓存，返回删除文件数。"""
    d = _cache_dir()
    count = 0
    for fn in os.listdir(d):
        try:
            os.remove(os.path.join(d, fn))
            count += 1
        except OSError:
            pass
    return count


# ══════════════════════════════════════════════════
# 编码探测
# ══════════════════════════════════════════════════

def probe(filepath: str) -> dict | None:
    """ffprobe 探测视频元数据。

    Returns:
        {vcodec, acodec, width, height, duration, bitrate, size_mb} 或 None
    """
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
                # 读取旋转元数据 (手机拍摄常见)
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
# 转码
# ══════════════════════════════════════════════════

def transcode_to_mp4(src: str, dst: str | None = None) -> str | None:
    """转码为 H.264 + AAC + MP4 容器。

    Args:
        src: 源文件路径
        dst: 目标路径，为 None 时使用默认缓存路径(需要 vid 命名)

    Returns: 成功返回目标路径，失败返回 None
    """
    if dst is None:
        dst = os.path.join(_cache_dir(), f"{os.path.basename(src)}.mp4")

    if os.path.exists(dst):
        _log.info("cache hit: %s", os.path.basename(dst))
        return dst

    _log.info("transcode start: %s → %s", os.path.basename(src)[:50], os.path.basename(dst)[:50])
    try:
        (
            ffmpeg.input(src)
            .output(dst,
                    vcodec="libx264", preset="ultrafast", crf=23,
                    acodec="aac", audio_bitrate="128k",
                    movflags="+faststart",
                    threads=2)
            .overwrite_output()
            .run(quiet=True)
        )
    except ffmpeg.Error as e:
        _log.error("transcode failed: %s", e)
        return None

    if os.path.exists(dst):
        _log.info("transcode done: %s (%dMB)", os.path.basename(dst),
                  os.path.getsize(dst) // 1024 // 1024)
        return dst
    return None


# ══════════════════════════════════════════════════
# 兼容判断
# ══════════════════════════════════════════════════

def is_browser_compatible(vcodec: str, acodec: str, ext: str) -> bool:
    """判断视频是否浏览器可直接播放。

    浏览器原生支持: MP4 容器 + H.264 视频 + AAC 音频
    """
    ext = ext.lower()
    if ext != ".mp4":
        return False
    vc = (vcodec or "").lower()
    ac = (acodec or "").lower()
    # 无编码数据时保守处理：视为不兼容（走转码）
    if not vc and not ac:
        return False
    if vc and vc != "h264":
        return False
    if ac and ac not in ("aac", "mp3"):
        return False
    return True


def pre_transcode(vid: str, filepath: str, vcodec: str, acodec: str) -> None:
    """不兼容浏览器播放？后台异步转码到缓存目录（不阻塞）。"""
    if not vcodec or not acodec:
        return
    if is_browser_compatible(vcodec, acodec, os.path.splitext(filepath)[1]):
        return
    dst = cache_path(vid)
    if os.path.exists(dst):
        return
    _log.info("预转码: %s (%s+%s)", os.path.basename(filepath)[:50], vcodec, acodec)
    import subprocess, threading

    def _run():
        tmp = dst + ".tmp"
        try:
            r = subprocess.run([
                "ffmpeg", "-y",
                "-i", filepath,
                "-c:v", "libx264", "-preset", "faster", "-crf", "28",
                "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease",
                "-c:a", "aac", "-b:a", "128k",
                "-movflags", "+faststart",
                "-threads", "2",
                tmp,
            ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=7200)
            if r.returncode != 0:
                err = [l for l in r.stderr.strip().split("\n") if l.strip()]
                last = err[-2:] if len(err) >= 2 else (err or ["无输出"])
                _log.warning("预转码失败 %s: %s",
                             os.path.basename(filepath)[:50],
                             " | ".join(last))
                return
            if os.path.exists(tmp) and os.path.getsize(tmp) > 0:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.replace(tmp, dst)
                _log.info("预转码完成: %s → %dMB",
                          os.path.basename(filepath)[:50],
                          os.path.getsize(dst) // 1024 // 1024)
        except subprocess.TimeoutExpired:
            _log.warning("预转码超时: %s", os.path.basename(filepath)[:50])
        except Exception as e:
            _log.warning("预转码异常 %s: %s", os.path.basename(filepath)[:50], str(e)[:200])

    threading.Thread(target=_run, daemon=True).start()
