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

依赖: ffmpeg (需编译 --enable-cuda --enable-nvenc), NVIDIA 驱动 ≥610.74 (NvEncodeAPI 13.1)
"""

import contextlib
import contextvars
import logging
import os
import shutil

import ffmpeg

from components import library as _library

_log = logging.getLogger("transcode")

# ── ffmpeg 路径 ──
def _resolve_ffmpeg_dir() -> str:
    """按 MV_FFMPEG/VB_FFMPEG/FFMPEG_PATH/PATH 的顺序定位 ffmpeg 所在目录。"""
    for key in ("MV_FFMPEG", "VB_FFMPEG", "FFMPEG_PATH"):
        value = (os.environ.get(key) or "").strip().strip('"')
        if not value:
            continue
        path = os.path.abspath(value)
        if os.path.isfile(path) or os.path.isfile(path + ".exe"):
            return os.path.dirname(path)
        if os.path.isdir(path):
            return path
    exe = shutil.which("ffmpeg")
    return os.path.dirname(exe) if exe else ""


_FFMPEG_DIR = _resolve_ffmpeg_dir()
if _FFMPEG_DIR and _FFMPEG_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")

# ══════════════════════════════════════════════════
# GPU 检测
# ══════════════════════════════════════════════════

_NVENC_AVAILABLE: bool | None = None
_transcode_sem = None  # 延迟初始化，限制并发 ffmpeg 数


def _check_nvenc() -> bool:
    """检测 NVENC 可用性，并校验驱动版本 ≥ 610.74 (NvEncodeAPI ≥ 13.1)。

    两步检测:
      1. ffmpeg 二进制是否编译了 h264_nvenc encoder
      2. 用一次最小 lavfi 编码探测 NvEncodeAPI 版本（-v verbose 日志含
         "Loaded NvEncodeAPI version X.Y"）。版本过低或无法确认 → 回退 CPU。
    """
    import re
    import subprocess
    try:
        r = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
        )
        if "h264_nvenc" not in r.stdout:
            return False
    except Exception:
        return False

    # 驱动版本校验: NVENC 需要 NVIDIA 驱动 ≥ 610.74 (NvEncodeAPI 13.1)。
    # 跑一次最小编码，真实调用 nvenc，从 verbose 日志提取 API 版本号。
    try:
        r = subprocess.run(
            ["ffmpeg", "-hide_banner", "-v", "verbose",
             "-f", "lavfi", "-i", "color=black:s=64x64:d=0.1",
             "-c:v", "h264_nvenc", "-frames:v", "1", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
    except Exception:
        return False

    if r.returncode == 0:
        # 实际编码成功 → NVENC 可用，驱动版本必然满足要求
        return True

    m = re.search(r"Loaded NvEncodeAPI version (\d+)\.(\d+)", r.stderr)
    if m:
        api = (int(m.group(1)), int(m.group(2)))
        if api < (13, 1):
            _log.warning(
                "NVENC: NvEncodeAPI %d.%d 过低，需 NVIDIA 驱动 ≥610.74 (NvEncodeAPI 13.1)",
                *api)
            return False
        # 版本达标但编码会话失败 → 其他硬件/驱动问题，回退 CPU
        _log.warning("NVENC: 编码探测失败 (NvEncodeAPI %d.%d)，回退 CPU", *api)
        return False

    # 日志中没有版本行（驱动过旧连 API 实例都建不起来）→ 保险回退 CPU
    _log.warning("NVENC: 无法确认驱动版本，回退 CPU（需 NVIDIA 驱动 ≥610.74）")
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

# 缓存目录（按库隔离）—— 必须动态取：Web 服务按请求级用户数据根隔离，
# 模块导入时快照 DATA_DIR 会永远落在启动时的全局根上。
def _cache_dir() -> str:
    lib = _library.current_path()
    if lib:
        d = os.path.join(lib, "cache")
    else:
        d = os.path.join(_library.data_dir(), _library.current_id() or "db1", "stream_cache")
    return d


def cache_path(vid: str, suffix: str = "", video_path: str = "") -> str:
    """缓存路径 — {库}/cache/{桶号}/{vid}{suffix}.mp4，桶号跟随视频存储桶。"""
    bucket = os.path.basename(os.path.dirname(video_path)) if video_path else "1"
    d = os.path.join(_cache_dir(), bucket)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{vid}{suffix}.mp4")


def hls_dir(vid: str, video_path: str = "") -> str:
    """HLS 切片目录 — {库}/cache/{桶号}/{vid}_hls/，桶号直接取自视频路径。"""
    bucket = os.path.basename(os.path.dirname(video_path)) if video_path else "1"
    return os.path.join(_cache_dir(), bucket, f"{vid}_hls")


def clear_cache() -> int:
    base = _cache_dir()
    count = 0
    if not os.path.isdir(base):
        return 0
    import shutil
    for bucket in os.listdir(base):
        bd = os.path.join(base, bucket)
        if not os.path.isdir(bd) or not bucket.isdigit():
            continue
        for fn in os.listdir(bd):
            fp = os.path.join(bd, fn)
            try:
                if os.path.isdir(fp):
                    shutil.rmtree(fp)
                else:
                    os.remove(fp)
                count += 1
            except OSError:
                pass
    return count


# 缓存上限：转码/HLS 产物只增不减迟早把 SSD 写满（一部 1GB 的视频转完可能 600MB）。
# 超过上限就按最后访问时间淘汰最旧的条目。
CACHE_MAX_BYTES = 20 * 1024 ** 3
_EVICT_MIN_INTERVAL = 600  # 秒，避免每次转码都全量扫盘
_last_evict = 0.0


def _entry_size(path: str) -> int:
    if os.path.isfile(path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    total = 0
    for root, _dirs, files in os.walk(path):
        for fn in files:
            with contextlib.suppress(OSError):
                total += os.path.getsize(os.path.join(root, fn))
    return total


def cache_size() -> int:
    """当前转码缓存占用字节数。"""
    base = _cache_dir()
    if not os.path.isdir(base):
        return 0
    total = 0
    for bucket in os.listdir(base):
        bd = os.path.join(base, bucket)
        if not os.path.isdir(bd):
            continue
        for fn in os.listdir(bd):
            total += _entry_size(os.path.join(bd, fn))
    return total


def evict_cache(max_bytes: int = CACHE_MAX_BYTES, force: bool = False) -> int:
    """LRU 淘汰转码缓存，返回删除的条目数。"""
    global _last_evict
    import shutil
    import time as _time

    now = _time.time()
    if not force and now - _last_evict < _EVICT_MIN_INTERVAL:
        return 0
    _last_evict = now

    base = _cache_dir()
    if not os.path.isdir(base):
        return 0

    entries = []
    for bucket in os.listdir(base):
        bd = os.path.join(base, bucket)
        if not os.path.isdir(bd):
            continue
        for fn in os.listdir(bd):
            fp = os.path.join(bd, fn)
            try:
                mtime = os.path.getmtime(fp)
            except OSError:
                continue
            entries.append((mtime, fp, _entry_size(fp)))

    total = sum(sz for _m, _p, sz in entries)
    if total <= max_bytes:
        return 0

    removed = 0
    for _mtime, fp, sz in sorted(entries, key=lambda e: e[0]):  # 最旧优先
        if total <= max_bytes:
            break
        try:
            if os.path.isdir(fp):
                shutil.rmtree(fp)
            else:
                os.remove(fp)
            total -= sz
            removed += 1
            _log.info("cache evict: %s (%.1fMB)", fp, sz / 1024 / 1024)
        except OSError:
            pass
    return removed


def cleanup_orphan_cache() -> int:
    """清理孤立缓存 — DB 中不存在的 vid 对应的 HLS/转码文件。"""
    from components.database.video import get_one
    base = _cache_dir()
    count = 0
    if not os.path.isdir(base):
        return 0
    import re
    import shutil
    _vid_re = re.compile(r"^(v\d+)")
    for bucket in os.listdir(base):
        bd = os.path.join(base, bucket)
        if not os.path.isdir(bd) or not bucket.isdigit():
            continue
        for fn in os.listdir(bd):
            m = _vid_re.match(fn)
            if not m:
                continue
            vid = m.group(1)
            if get_one(vid) is None:
                fp = os.path.join(bd, fn)
                try:
                    if os.path.isdir(fp):
                        shutil.rmtree(fp)
                    else:
                        os.remove(fp)
                    count += 1
                    _log.info("清理孤立缓存: %s", fn)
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
                    with contextlib.suppress(ValueError, TypeError):
                        result["rotate"] = int(tags["rotate"])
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
    result["format_name"] = fmt.get("format_name", "")

    return result


# ══════════════════════════════════════════════════
# 兼容判断
# ══════════════════════════════════════════════════

def _probe_format(filepath: str) -> str:
    """快速探测容器格式名，不读流信息。"""
    import subprocess
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error",
             "-show_entries", "format=format_name",
             "-of", "default=noprint_wrappers=1:nokey=1", filepath],
            capture_output=True, text=True, timeout=10,
            encoding="utf-8", errors="replace",
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def is_browser_compatible(vcodec: str, acodec: str, ext: str,
                          format_name: str = "") -> bool:
    """浏览器兼容? 容器=MP4 + 视频=H.264 + 音频=AAC/MP3。"""
    ext = ext.lower()
    if ext != ".mp4":
        return False
    # 容器校验: 文件名 .mp4 但实际是 mpegts → 不兼容
    if format_name and "mp4" not in format_name.lower():
        return False
    vc = (vcodec or "").lower()
    ac = (acodec or "").lower()
    if not vc and not ac:
        return False
    if vc and vc != "h264":
        return False
    return not ac or ac in ("aac", "mp3")


# ══════════════════════════════════════════════════
# 转码 + 画质优化
# ══════════════════════════════════════════════════

def _load_enhance_config() -> dict:
    """读取 GPU 增强设置，未配置时返回默认值。"""
    from components.config import GPU_ENHANCE_DEFAULTS, get_pref
    cfg = get_pref("gpu_enhance")
    if not cfg:
        return dict(GPU_ENHANCE_DEFAULTS)
    return {**GPU_ENHANCE_DEFAULTS, **cfg}


def _build_vf(width: int = 0, height: int = 0) -> str:
    """构建滤镜链 — 读 GPU 增强设置，每种滤镜独立开关。"""
    cfg = _load_enhance_config()
    if not cfg.get("enabled", False):
        return "scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2"

    max_side = max(width, height) if width and height else 0
    parts = []

    # 去噪（老番模式时加强）
    if cfg.get("denoise", False) or cfg.get("old_mode", False):
        strength = "4:3:8:6" if cfg.get("old_mode", False) else "2:1:4:3"
        parts.append(f"hqdn3d={strength}")

    # 去色带
    if cfg.get("deband", True):
        parts.append("deband")

    # 锐化
    if cfg.get("sharpen", True):
        s = "7:7:1.0:7:7:0.0" if cfg.get("old_mode", False) else "5:5:0.8:5:5:0.0"
        parts.append(f"unsharp={s}")

    # 缩放目标
    target = 1280 if max_side <= 576 else 1920
    parts.append(f"scale={target}:{target}:force_original_aspect_ratio=decrease:force_divisible_by=2")

    return ",".join(parts)


def _build_transcode_cmd(src: str, dst: str,
                         width: int = 0, height: int = 0,
                         for_ios: bool = False,
                         acodec: str = "aac") -> list[str]:
    vf = _build_vf(width, height)
    cq = "40" if for_ios else "34"     # iOS 超低码率适配小缓冲
    ab = "64k" if for_ios else "128k"
    # 无音轨（纯视频）→ 禁用音频输出，避免 -c:a aac 因无流报错
    audio = ["-an"] if not acodec else ["-c:a", "aac", "-b:a", ab]
    if has_nvenc():
        return [
            "ffmpeg", "-y",
            "-i", src,
            "-vf", vf,
            "-c:v", "h264_nvenc",
            "-preset", "p4",
            "-cq", cq,
            *audio,
            "-movflags", "+faststart",
            dst,
        ]
    return [
        "ffmpeg", "-y",
        "-i", src,
        "-vf", vf,
        "-c:v", "libx264",
        "-preset", "veryslow", "-crf", "32",
        *audio,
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
            err = [line for line in r.stderr.strip().split("\n") if line.strip()]
            last = err[-8:] if len(err) >= 8 else err
            _log.error("转码失败:\n  %s", "\n  ".join(last))
            with contextlib.suppress(OSError):
                os.remove(dst)
            return None
    except subprocess.TimeoutExpired:
        _log.error("转码超时: %s", os.path.basename(src)[:50])
        with contextlib.suppress(OSError):
            os.remove(dst)
        return None
    except Exception as e:
        _log.error("转码异常: %s", e)
        with contextlib.suppress(OSError):
            os.remove(dst)
        return None

    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        _log.info("transcode done: %s (%dMB)", os.path.basename(dst),
                  os.path.getsize(dst) // 1024 // 1024)
        return dst
    return None


def generate_hls(vid: str, filepath: str) -> str | None:
    """HLS 切片 — -c copy 不重编码，直接切 6 秒 TS 段 + m3u8。

    Returns: playlist.m3u8 路径，失败返回 None
    """
    import subprocess
    d = hls_dir(vid, filepath)
    playlist = os.path.join(d, "playlist.m3u8")
    if os.path.exists(playlist):
        return playlist
    _log.info("HLS切片: %s", os.path.basename(filepath)[:50])
    os.makedirs(d, exist_ok=True)
    try:
        # -sn: HLS 的字幕只能是 WebVTT，而源多为 mov_text/ass 等内嵌字幕，
        # 直接 -c copy 会让 hls muxer 写 header 失败（webvtt muxer supports
        # only codec webvtt）→ 整个切片失败。丢弃字幕流，只切画面+音轨。
        r = subprocess.run([
            "ffmpeg", "-y", "-i", filepath, "-c", "copy", "-sn",
            "-hls_time", "6", "-hls_list_size", "0",
            "-hls_segment_filename", os.path.join(d, "seg_%05d.ts"),
            "-hls_base_url", f"/hls/{vid}/",
            playlist,
        ], capture_output=True, text=True,
           encoding="utf-8", errors="replace", timeout=300)
        if r.returncode == 0 and os.path.exists(playlist):
            _log.info("HLS完成: %s (%d段)",
                      os.path.basename(filepath)[:50],
                      len([f for f in os.listdir(d) if f.endswith(".ts")]))
            try:
                from components.database.video import update_one
                update_one(vid, hls_path=playlist)
            except Exception as e:
                _log.warning("HLS完成后写入DB失败 vid=%s: %s", vid, e)
            try:
                evict_cache()
            except Exception as e:
                _log.warning("HLS 缓存淘汰失败: %s", e)
            return playlist
        _log.warning("HLS失败: %s", os.path.basename(filepath)[:50])
    except Exception as e:
        _log.warning("HLS异常: %s — %s", os.path.basename(filepath)[:50], e)
    return None


def pre_transcode(vid: str, filepath: str, vcodec: str, acodec: str,
                  width: int = 0, height: int = 0, wait: bool = False,
                  cancel_event=None, for_ios: bool = False) -> bool:
    """后台异步转码 + 美化到缓存目录。

    wait=False:     后台线程，立即返回 True（排队成功）
    wait=True:      同步阻塞，返回 True=成功 False=失败
    cancel_event:   threading.Event，set() 后杀 ffmpeg 进程
    for_ios:        True=生成 iOS 低码率版本 ({vid}_ios.mp4, CQ40)
    """
    if not vcodec:
        return False
    # GPU 增强开启时一律处理，不跳过兼容视频
    cfg = _load_enhance_config()
    enhance_on = cfg.get("enabled", False)
    compat = is_browser_compatible(vcodec, acodec, os.path.splitext(filepath)[1],
                                    _probe_format(filepath))
    if not enhance_on and compat:
        # 兼容但分辨率过高 (>1080p) → 仍需缩放到 1080p 保证流畅播放
        max_side = max(width, height) if width and height else 0
        if max_side <= 1920:
            return False
    dst = cache_path(vid, suffix="_ios" if for_ios else "", video_path=filepath)
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return True
    if os.path.exists(dst):
        os.remove(dst)
    _log.info("预转码: %s (%s+%s) → %s",
              os.path.basename(filepath)[:50], vcodec, acodec, dst)
    import subprocess
    import threading

    args = _build_transcode_cmd(filepath, dst, width, height, for_ios=for_ios, acodec=acodec)

    def _run():
        global _transcode_sem
        if _transcode_sem is None:
            _transcode_sem = threading.BoundedSemaphore(2)
        _transcode_sem.acquire()
        ok = False
        proc = None
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, encoding="utf-8", errors="replace")
            try:
                stdout, stderr = proc.communicate(timeout=7200)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait()
                _log.warning("预转码超时: %s", os.path.basename(filepath)[:50])
                return
            # 检查是否被取消
            if cancel_event and cancel_event.is_set():
                proc.kill(); proc.wait()
                _log.info("预转码已取消: %s", os.path.basename(filepath)[:50])
                return
            if proc.returncode != 0:
                err = [line for line in (stderr or "").strip().split("\n") if line.strip()]
                last = err[-8:] if len(err) >= 8 else err
                _log.warning("预转码失败 %s:\n  %s",
                             os.path.basename(filepath)[:50],
                             "\n  ".join(last))
            elif os.path.exists(dst) and os.path.getsize(dst) > 0:
                _log.info("预转码完成: %s → %dMB",
                          os.path.basename(filepath)[:50],
                          os.path.getsize(dst) // 1024 // 1024)
                ok = True
        except Exception as e:
            _log.warning("预转码异常 %s: %s", os.path.basename(filepath)[:50], str(e)[:200])
        finally:
            if ok:
                try:
                    from components.database.video import update_one
                    update_one(vid, cache_path=dst)
                except Exception as e:
                    _log.warning("预转码后写入DB失败 vid=%s: %s", vid, e)
            else:
                try:
                    os.remove(dst)
                except OSError as e:
                    _log.debug("清理失败转码文件失败: %s: %s", dst, e)
            _transcode_sem.release()

    if wait:
        _run()
        return os.path.exists(dst) and os.path.getsize(dst) > 0
    else:
        # 后台线程不会自动继承 contextvars：先复制当前请求上下文（用户数据根），
        # 否则线程里的 _cache_dir/_db_path 会回落到全局根
        ctx = contextvars.copy_context()
        threading.Thread(target=ctx.run, args=(_run,), daemon=True).start()
        return True


# ══════════════════════════════════════════════════
# 容器修复 — remux 修复损坏的时长/时间戳
# ══════════════════════════════════════════════════

def fix_container(filepath: str) -> str | None:
    """Remux 修复损坏的容器元数据（时长/时间戳）。

    纯复制流，不重新编码。修复后对比前后时长——
    无变化说明容器本身没问题，删除输出文件，返回 None。
    """
    import subprocess
    base, ext = os.path.splitext(filepath)
    output = f"{base}_fixed{ext}"

    if os.path.exists(output):
        _log.info("容器修复跳过，输出已存在: %s", os.path.basename(output))
        return output

    # 先 probe 原始文件
    before = probe(filepath)
    before_dur = before.get("duration", 0) if before else 0

    _log.info("容器修复: %s (原始时长 %.1fs)", os.path.basename(filepath), before_dur)
    try:
        r = subprocess.run([
            "ffmpeg", "-y",
            "-fflags", "+genpts",
            "-i", filepath,
            "-c", "copy",
            "-map", "0",
            "-movflags", "+faststart",
            output,
        ], capture_output=True, text=True,
           encoding="utf-8", errors="replace", timeout=300)

        if not (r.returncode == 0 and os.path.exists(output) and os.path.getsize(output) > 0):
            _log.warning("容器修复失败: %s (ffmpeg rc=%d)", os.path.basename(filepath), r.returncode)
            with contextlib.suppress(OSError): os.remove(output)
            return None

        # 验证：对比前后时长，无变化 = 容器本来就没问题
        after = probe(output)
        after_dur = after.get("duration", 0) if after else 0
        dur_diff = abs(after_dur - before_dur)

        if dur_diff < 0.1:
            _log.info("容器无需修复 (%.1fs → %.1fs，无变化): %s",
                      before_dur, after_dur, os.path.basename(filepath))
            with contextlib.suppress(OSError): os.remove(output)
            return None

        _log.info("容器修复有效: %.1fs → %.1fs (+%.1fs), %s",
                  before_dur, after_dur, dur_diff, os.path.basename(filepath))
        return output

    except Exception as e:
        _log.warning("容器修复异常: %s — %s", os.path.basename(filepath), e)
        with contextlib.suppress(OSError): os.remove(output)
        return None
