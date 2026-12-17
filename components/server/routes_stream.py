"""流 + 缩略图路由"""
import os, threading, contextvars
from fastapi import APIRouter, Request
from fastapi.responses import Response, FileResponse, RedirectResponse
from fastapi import HTTPException

from components import library
from components.database.video import get_one

from components.server.config import _slog, IMAGE_MIME, pub, PUBLIC_PREFIX
from components.server.helpers import _get_media, _serve_file, _guess_mime, safe_media_path

router = APIRouter()


def _spawn_bg(fn, *args):
    """后台线程执行 fn —— 复制当前请求的 contextvars（用户数据根隔离）。

    threading.Thread 不继承 contextvars；直接 start 会让线程回到全局数据根，
    导致 HLS/转码缓存写到错误目录（甚至跨用户）。
    """
    ctx = contextvars.copy_context()
    threading.Thread(target=ctx.run, args=(fn, *args), daemon=True).start()


@router.get("/stream/{vid}")
async def stream_video(vid: str, request: Request):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        _slog(f"[stream] 404 vid={vid}")
        raise HTTPException(status_code=404)
    src = safe_media_path(r["path"])
    if not src:
        _slog(f"[stream] path rejected vid={vid}")
        raise HTTPException(status_code=404)
    fname = os.path.basename(src)
    fsize_mb = (os.path.getsize(src) or 0) / (1024 * 1024)
    ext = os.path.splitext(src)[1].lower()
    vc = r.get("vcodec", "") or ""
    ac = r.get("acodec", "") or ""

    _slog(f"[stream] vid={vid} file={fname[:60]} ext={ext} size={int(fsize_mb)}MB "
          f"vcodec={vc} acodec={ac}")

    # HLS 优先 — DB 记录或计算路径
    from components.transcode import hls_dir
    playlist = r.get("hls_path", "") or ""
    if not playlist or not os.path.exists(playlist):
        playlist = os.path.join(hls_dir(vid, r["path"]), "playlist.m3u8")
    if os.path.exists(playlist):
        _slog(f"[stream] HLS vid={vid}")
        from components.server.config import PUBLIC_PREFIX
        if PUBLIC_PREFIX:
            # 播放列表里的分片是绝对路径 /hls/...，网关前缀下要补成 /mediavault/hls/...
            with open(playlist, "r", encoding="utf-8") as f:
                text = f.read()
            text = "\n".join(
                pub(line) if line.startswith("/hls/") else line
                for line in text.splitlines()
            ) + "\n"
            return Response(content=text, media_type="application/vnd.apple.mpegurl")
        return _serve_file(playlist, "application/vnd.apple.mpegurl")

    # 无 HLS → 后台生成（不阻塞本次请求），首请求走兜底方案
    if os.path.exists(src) and not os.path.exists(playlist):
        from components.transcode import generate_hls
        _slog(f"[stream] HLS(bg) vid={vid}")
        _spawn_bg(generate_hls, vid, src)

    # 兜底 — 浏览器兼容直出，否则转码
    from components.transcode import is_browser_compatible, _probe_format
    ok = is_browser_compatible(vc, ac, ext,
                                _probe_format(src) if vc and ac else "")
    if ok:
        return _serve_file(src, _guess_mime(src))
    return RedirectResponse(pub(f"/stream_transcode/{vid}"), status_code=302)


@router.get("/hls/{vid}/{file}")
async def hls_segment(vid: str, file: str):
    # 路径穿越防护: file 只能是 HLS 目录内的分片/播放列表文件名
    if ".." in file or file.startswith("/") or file.startswith("\\"):
        raise HTTPException(status_code=400, detail="Invalid file path")
    from components.transcode import hls_dir
    r = _get_media(vid)
    video_path = r["path"] if r else ""
    fp = os.path.join(hls_dir(vid, video_path), file)
    if not os.path.exists(fp):
        raise HTTPException(status_code=404)
    safe_fp = safe_media_path(fp)
    if not safe_fp:
        _slog(f"[hls] path rejected vid={vid} file={file}")
        raise HTTPException(status_code=404)
    if file.endswith(".m3u8") and PUBLIC_PREFIX:
        with open(safe_fp, "r", encoding="utf-8") as f:
            text = f.read()
        text = "\n".join(
            pub(line) if line.startswith("/hls/") else line
            for line in text.splitlines()
        ) + "\n"
        return Response(content=text, media_type="application/vnd.apple.mpegurl")
    return _serve_file(safe_fp, "video/mp2t" if file.endswith(".ts") else "application/vnd.apple.mpegurl")


@router.get("/stream_transcode/{vid}")
async def stream_transcode(vid: str, request: Request):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)

    from components.transcode import cache_path
    dst = cache_path(vid, video_path=r["path"])

    if os.path.exists(dst):
        _slog(f"[transcode] cache hit vid={vid}")
        return _serve_file(dst, "video/mp4")

    src = safe_media_path(r["path"])
    if not src:
        _slog(f"[transcode] path rejected vid={vid}")
        raise HTTPException(status_code=404)
    fsize = os.path.getsize(src)
    _slog(f"[transcode] start bg vid={vid} size={fsize//1024//1024}MB")

    def _bg_transcode():
        try:
            import ffmpeg as _ffmpeg
            tmp = dst + ".tmp"
            (
                _ffmpeg.input(src)
                .output(tmp,
                        vcodec="libx264", preset="ultrafast", crf=23,
                        acodec="aac", audio_bitrate="128k",
                        movflags="+faststart",
                        threads=2)
                .overwrite_output()
                .run(quiet=True)
            )
            if os.path.exists(tmp):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.replace(tmp, dst)
                _slog(f"[transcode] done vid={vid} {os.path.getsize(dst)//1024//1024}MB")
                try:
                    from components.transcode import evict_cache
                    evict_cache()
                except Exception as _e:
                    _slog(f"[transcode] evict failed: {_e}")
        except Exception as e:
            _slog(f"[transcode] FAIL vid={vid}: {e}")

    _spawn_bg(_bg_transcode)
    return FileResponse(src, media_type=_guess_mime(src))


@router.get("/stream_ios/{vid}")
async def stream_video_ios(vid: str):
    """Deprecated: HLS 全平台统一后不再需要 UA 分流，直接走 /stream/{vid}"""
    return RedirectResponse(pub(f"/stream/{vid}"), status_code=302)


@router.get("/raw/{vid}")
async def raw_file(vid: str):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)
    fp = safe_media_path(r["path"])
    if not fp:
        _slog(f"[raw] path rejected vid={vid}")
        raise HTTPException(status_code=404)
    return _serve_file(fp, _guess_mime(fp), filename=os.path.basename(fp))


@router.get("/thumb/{vid}")
async def thumb(vid: str):
    r = _get_media(vid)
    if r and r.get("thumb") and os.path.exists(r["thumb"]):
        fp = safe_media_path(r["thumb"])
        if fp:
            return _serve_file(fp, "image/jpeg")
        _slog(f"[thumb] path rejected vid={vid}")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" '
        'viewBox="0 0 320 180"><rect fill="#0d1220" width="320" height="180"/>'
        '<text fill="#667788" x="160" y="95" text-anchor="middle" '
        'font-size="40">\U0001f3ac</text></svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@router.get("/download/{vid}")
async def download_file(vid: str):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)
    fp = safe_media_path(r["path"])
    if not fp:
        _slog(f"[download] path rejected vid={vid}")
        raise HTTPException(status_code=404)
    return _serve_file(fp, "application/octet-stream", filename=os.path.basename(fp))
