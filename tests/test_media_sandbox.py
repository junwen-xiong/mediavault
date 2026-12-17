"""路径沙箱 + engine 释放测试（第四批架构修复的回归护栏）。"""

import asyncio
import os

import pytest


def _outside_file(tmp_path_factory, name="evil.mp4") -> str:
    d = tmp_path_factory.mktemp("mv_out_")
    fp = os.path.join(str(d), name)
    with open(fp, "wb") as f:
        f.write(b"x" * 64)
    return fp


# ══════════════════════════════════════════════════
# 路由层 — DB 里的 path 越界一律 404，不吐文件
# ══════════════════════════════════════════════════

def test_stream_route_rejects_outside_path(setup_library, tmp_path_factory, monkeypatch):
    from fastapi import HTTPException

    from components.server import routes_stream

    evil = _outside_file(tmp_path_factory)
    monkeypatch.setattr(routes_stream, "_get_media",
                        lambda vid: {"path": evil, "vcodec": "", "acodec": ""})
    with pytest.raises(HTTPException) as ei:
        asyncio.run(routes_stream.stream_video("v1", None))
    assert ei.value.status_code == 404


def test_raw_and_download_reject_outside_path(setup_library, tmp_path_factory, monkeypatch):
    from fastapi import HTTPException

    from components.server import routes_stream

    evil = _outside_file(tmp_path_factory)
    monkeypatch.setattr(routes_stream, "_get_media", lambda vid: {"path": evil})
    for fn in (routes_stream.raw_file, routes_stream.download_file):
        with pytest.raises(HTTPException) as ei:
            asyncio.run(fn("v1"))
        assert ei.value.status_code == 404


def test_thumb_does_not_serve_outside_file(setup_library, tmp_path_factory, monkeypatch):
    from components.server import routes_stream

    evil = _outside_file(tmp_path_factory, "evil.jpg")
    monkeypatch.setattr(routes_stream, "_get_media", lambda vid: {"path": "", "thumb": evil})
    resp = asyncio.run(routes_stream.thumb("v1"))
    # 越界不认，退回占位 SVG
    assert b"<svg" in bytes(resp.body)


def test_hls_segment_rejects_outside_dir(setup_library, tmp_path_factory, monkeypatch):
    from fastapi import HTTPException

    import components.transcode as tr
    from components.server import routes_stream

    evil_dir = os.path.join(str(tmp_path_factory.mktemp("mv_hls_")), "x")
    os.makedirs(evil_dir, exist_ok=True)
    with open(os.path.join(evil_dir, "seg.ts"), "wb") as f:
        f.write(b"x")
    monkeypatch.setattr(routes_stream, "_get_media", lambda vid: {"path": ""})
    monkeypatch.setattr(tr, "hls_dir", lambda vid, video_path: evil_dir)
    with pytest.raises(HTTPException) as ei:
        asyncio.run(routes_stream.hls_segment("v1", "seg.ts"))
    assert ei.value.status_code == 404


# ══════════════════════════════════════════════════
# components/paths.py — 媒体路径必须落在库根目录/DATA_DIR 内
# ══════════════════════════════════════════════════

def test_safe_media_path_allows_library_file(setup_library, media_dir):
    from components.paths import safe_media_path

    fp = os.path.join(media_dir, "video", "a", "ok.mp4")
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with open(fp, "wb") as f:
        f.write(b"x")
    assert safe_media_path(fp) == fp


def test_safe_media_path_rejects_outside_file(setup_library, tmp_path_factory):
    """库目录之外的文件（模拟 DB 被改写成 C:\\Windows\\...）必须拒绝。"""
    from components.paths import safe_media_path

    outside_dir = tmp_path_factory.mktemp("mv_outside_")
    fp = os.path.join(str(outside_dir), "secret.txt")
    with open(fp, "w") as f:
        f.write("nope")
    assert safe_media_path(fp) is None


def test_safe_media_path_rejects_missing_and_empty(setup_library):
    from components.paths import safe_media_path

    assert safe_media_path("") is None
    assert safe_media_path(os.path.join("D:", "nope", "x.mp4")) is None


def test_safe_media_path_allows_data_dir_thumbs(setup_library, data_dir):
    """缩略图/缓存放在 DATA_DIR/dbN 下，必须放行（否则全站封面 404）。"""
    from components.paths import safe_media_path

    fp = os.path.join(data_dir, "logs", "probe.bin")
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with open(fp, "wb") as f:
        f.write(b"x")
    assert safe_media_path(fp) == fp


# ══════════════════════════════════════════════════
# session.dispose_engines — 切库释放旧库连接池
# ══════════════════════════════════════════════════

def test_dispose_engines_only_target_library(setup_library, data_dir):
    from components.database import session as sess

    old_dir = os.path.join(os.path.normcase(data_dir), "db_old")
    new_dir = os.path.join(os.path.normcase(data_dir), "db_new")
    os.makedirs(old_dir, exist_ok=True)
    os.makedirs(new_dir, exist_ok=True)
    old_v = os.path.join(old_dir, "video.db")
    new_v = os.path.join(new_dir, "video.db")

    sess.get_engine(old_v)
    sess.get_engine(new_v)
    assert old_v in sess._engines and new_v in sess._engines

    closed = sess.dispose_engines(old_dir)
    assert closed == 1
    assert old_v not in sess._engines
    assert new_v in sess._engines  # 别的库不能误伤

    sess.dispose_engines(new_dir)
    assert new_v not in sess._engines


def test_dispose_engines_tolerates_broken_engine(setup_library):
    from components.database import session as sess

    class _Boom:
        def dispose(self):
            raise RuntimeError("pool already gone")

    sess._engines["X:/fake/video.db"] = _Boom()
    try:
        closed = sess.dispose_engines("X:/fake")  # 只针对这个伪造库；不能抛
        assert closed == 0
        assert "X:/fake/video.db" not in sess._engines
    finally:
        sess._engines.pop("X:/fake/video.db", None)
