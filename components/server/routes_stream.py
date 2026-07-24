"""流 + 缩略图路由"""
import os, subprocess, threading
from fastapi import APIRouter, Request
from fastapi.responses import Response, FileResponse, RedirectResponse
from fastapi import HTTPException

from components import library
from components.database.video import get_one

from components.server.config import _slog, IMAGE_MIME
from components.server.auth import _check_auth
from components.server.helpers import _get_media, _serve_file, _guess_mime

router = APIRouter()


@router.get("/stream/{vid}")
async def stream_video(vid: str, request: Request):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        _slog(f"[stream] 404 vid={vid}")
        raise HTTPException(status_code=404)
    src = r["path"]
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
        return _serve_file(playlist, "application/vnd.apple.mpegurl")

    # 无 HLS → 临时生成
    if os.path.exists(src):
        from components.transcode import generate_hls
        pl = generate_hls(vid, src)
        if pl:
            _slog(f"[stream] HLS(on-the-fly) vid={vid}")
            return _serve_file(pl, "application/vnd.apple.mpegurl")

    # 兜底
    from components.transcode import is_browser_compatible, _probe_format
    ok = is_browser_compatible(vc, ac, ext,
                                _probe_format(src) if vc and ac else "")
    if ok:
        return _serve_file(src, _guess_mime(src))
    return RedirectResponse(f"/stream_transcode/{vid}", status_code=302)


@router.get("/hls/{vid}/{file}")
async def hls_segment(vid: str, file: str):
    from components.transcode import hls_dir
    r = _get_media(vid)
    video_path = r["path"] if r else ""
    fp = os.path.join(hls_dir(vid, video_path), file)
    if not os.path.exists(fp):
        raise HTTPException(status_code=404)
    return _serve_file(fp, "video/mp2t" if file.endswith(".ts") else "application/vnd.apple.mpegurl")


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

    src = r["path"]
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
        except Exception as e:
            _slog(f"[transcode] FAIL vid={vid}: {e}")

    threading.Thread(target=_bg_transcode, daemon=True).start()
    return FileResponse(src, media_type=_guess_mime(src))


@router.get("/stream_ios/{vid}")
async def stream_video_ios(vid: str, request: Request):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)

    cached = r.get("cache_path", "") or ""
    if cached and os.path.exists(cached) and os.path.getsize(cached) > 0:
        _slog(f"[ios] cache hit vid={vid}")
        return _serve_file(cached, "video/mp4")

    from components.transcode import cache_path
    cached = cache_path(vid, video_path=r["path"])
    if os.path.exists(cached) and os.path.getsize(cached) > 0:
        _slog(f"[ios] cache hit (calc) vid={vid}")
        return _serve_file(cached, "video/mp4")

    _slog(f"[ios] 无缓存，转码 vid={vid}")
    return RedirectResponse(f"/stream_transcode/{vid}", status_code=302)


@router.get("/raw/{vid}")
async def raw_file(vid: str):
    r = _get_media(vid)
    if not r or not os.path.exists(r["path"]):
        raise HTTPException(status_code=404)
    return _serve_file(r["path"], _guess_mime(r["path"]),
                       filename=os.path.basename(r["path"]))


@router.get("/thumb/{vid}")
async def thumb(vid: str):
    r = _get_media(vid)
    if r and r.get("thumb") and os.path.exists(r["thumb"]):
        return _serve_file(r["thumb"], "image/jpeg")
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
    return _serve_file(r["path"], "application/octet-stream",
                       filename=os.path.basename(r["path"]))
