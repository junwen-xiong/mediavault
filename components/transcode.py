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
  GPU 可用时 CUDA 解码 → 缩放 → 锐化 → NVENC H.264，一条 ffmpeg 管线搞定。

依赖: ffmpeg (需编译 --enable-cuda --enable-nvenc)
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

_NVENC_AVAILABLE: bool | None = None  # None=未检测


def _check_nvenc() -> bool:
    """检测 NVENC H.264 编码器是否可用。"""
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
    """NVENC 可用？首次调用自动检测并缓存结果。"""
    global _NVENC_AVAILABLE
    if _NVENC_AVAILABLE is None:
        _NVENC_AVAILABLE = _check_nvenc()
        _log.info("NVENC: %s", "CUDA 加速可用" if _NVENC_AVAILABLE else "不可用，回退 CPU")
    return _NVENC_AVAILABLE


# ══════════════════════════════════════════════════
# 缓存路径
# ══════════════════════════════════════════════════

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
    if not os.path.isdir(d):
        return 0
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
        {vcodec, acodec, width, height, duration, bitrate, size_mb,
         has_audio, has_subtitle, rotate,
         video_stream_count, audio_stream_count, subtitle_stream_count}
        或 None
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
    """判断视频是否浏览器可直接播放。

    标准: MP4 容器 + H.264 视频 + AAC/MP3 音频
    不满足任一条 → 走转码
    """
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
# 转码 + 美化
# ══════════════════════════════════════════════════

def _build_transcode_cmd(src: str, dst: str) -> list[str]:
    """构建转码命令行。GPU→CUDA 管线，CPU→libx264 fallback。

    一次 ffmpeg 调完: 解码 → 缩放(1080p) → 锐化 → 编码 → +faststart
    """
    if has_nvenc():
        # NVENC 高画质 + 优化: 去色带→锐化→1080p
        return [
            "ffmpeg", "-y",
            "-i", src,
            "-vf", ("deband=1thr=4:2thr=6:3thr=8,"
                    "unsharp=3:3:0.6:3:3:0.0,"
                    "scale=1920:1080:force_original_aspect_ratio=decrease"),
            "-c:v", "h264_nvenc",
            "-preset", "p4",
            "-cq", "26",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            dst,
        ]
    # CPU fallback — 同策略: 去色带→锐化→1080p
    return [
        "ffmpeg", "-y",
        "-i", src,
        "-c:v", "libx264",
        "-preset", "veryslow", "-crf", "22",
        "-vf", ("deband=1thr=4:2thr=6:3thr=8,"
                "unsharp=5:5:0.8:5:5:0.0,"
                "scale=1920:1080:force_original_aspect_ratio=decrease"),
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-threads", "auto",
        dst,
    ]


def transcode_to_mp4(src: str, dst: str | None = None) -> str | None:
    """同步转码 + 美化。GPU 可用时 CUDA 加速。

    Returns: 成功返回目标路径，失败返回 None
    """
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
            last = err[-2:] if len(err) >= 2 else (err or ["无输出"])
            _log.error("转码失败: %s", " | ".join(last))
            return None
    except subprocess.TimeoutExpired:
        _log.error("转码超时: %s", os.path.basename(src)[:50])
        return None
    except Exception as e:
        _log.error("转码异常: %s", e)
        return None

    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        _log.info("transcode done: %s (%dMB)", os.path.basename(dst),
                  os.path.getsize(dst) // 1024 // 1024)
        return dst
    return None


def pre_transcode(vid: str, filepath: str, vcodec: str, acodec: str) -> None:
    """后台异步转码 + 美化到缓存目录（不阻塞调用方）。

    兼容性判断在前 — 只有 H.264+AAC+MP4 才跳过。
    输出: {库路径}/cache/{vid}.mp4
    """
    if not vcodec or not acodec:
        return
    if is_browser_compatible(vcodec, acodec, os.path.splitext(filepath)[1]):
        return
    dst = cache_path(vid)
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return
    # 清理上次失败的 0 字节残留
    if os.path.exists(dst):
        os.remove(dst)
    _log.info("预转码: %s (%s+%s) → %s",
              os.path.basename(filepath)[:50], vcodec, acodec, dst)
    import subprocess, threading

    args = _build_transcode_cmd(filepath, dst)

    def _run():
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
                # 清掉失败产物，避免残留 0 字节文件被当作缓存命中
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

    threading.Thread(target=_run, daemon=True).start()
