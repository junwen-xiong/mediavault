"""HLS 切片回归测试 — generate_hls / ensure_hls。

运行方式: pytest tests/test_transcode_hls.py -v

背景（2026-08 修复的 bug）:
  1. 入库流程 components/app/video_ingest.py 从未调用切片，导致库里几乎所有
     视频都没有 playlist.m3u8，播放时只能靠 /stream/{vid} 临时切片。
  2. 即使补上调用，generate_hls 用 `-c copy` 会把内嵌字幕流一起拷进 HLS，
     而 HLS 的字幕只能是 WebVTT：
         [webvtt @ ...] webvtt muxer supports only codec webvtt for type subtitle
         Could not write header (incorrect codec parameters ?): Invalid argument
     于是 mov_text 字幕的 mp4 切片必然失败。修复是加 `-sn` 丢弃字幕流。

本测试用 ffmpeg 合成素材，不依赖真实媒体库。
"""

import os
import shutil
import subprocess
import tempfile

import pytest


def _ffmpeg_available() -> bool:
    """ffmpeg 是否可用（import transcode 会把 ffmpeg 目录前置到 PATH）。"""
    try:
        from components import transcode  # noqa: F401
    except Exception:
        return False
    return shutil.which("ffmpeg") is not None


pytestmark = pytest.mark.skipif(not _ffmpeg_available(), reason="需要 ffmpeg")


@pytest.fixture
def sub_video(request) -> str:
    """合成一个带 mov_text 字幕流的 h264/aac mp4。

    这正是会触发 hls muxer 失败的素材：内嵌字幕是 mov_text（mp4 默认字幕编码），
    而不是 HLS 允许的 WebVTT。

    每个测试一份新素材 —— 入库流程会 shutil.move 源文件，共享会被消费掉。
    并写入唯一 title：否则每次合成的内容逐字节相同，md5 一样，会被库内查重拦下。
    """
    from components import transcode  # noqa: F401  确保 PATH 里有 ffmpeg

    tmp = tempfile.mkdtemp(prefix="mv_hls_fixture_")
    srt = os.path.join(tmp, "subs.srt")
    with open(srt, "w", encoding="utf-8") as f:
        f.write("1\n00:00:00,000 --> 00:00:02,000\nhello\n\n")
    out = os.path.join(tmp, "with_sub.mp4")

    r = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x240:rate=25:duration=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            "-i",
            srt,
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "2:s",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-c:s",
            "mov_text",
            "-metadata",
            f"title={request.node.name}",
            "-shortest",
            out,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    assert r.returncode == 0, f"合成测试素材失败: {r.stderr[-500:]}"
    assert os.path.exists(out)
    yield out
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def cache_dir(monkeypatch, tmp_path):
    """把 HLS 缓存目录重定向到临时目录，避免污染真实库缓存。"""
    from components import transcode

    d = str(tmp_path / "cache")
    os.makedirs(d, exist_ok=True)
    monkeypatch.setattr(transcode, "_cache_dir", lambda: d)
    return d


def test_fixture_has_embedded_subtitle(sub_video):
    """前置确认：合成素材确实带内嵌字幕流（否则本测试失去意义）。"""
    from components.transcode import probe

    info = probe(sub_video)
    assert info is not None
    assert info["subtitle_stream_count"] >= 1
    assert info["has_subtitle"] == 1


def test_generate_hls_with_embedded_subtitle(cache_dir, sub_video):
    """带 mov_text 内嵌字幕的视频能切片成功（回归：缺 -sn 时 muxer 写 header 失败）。"""
    from components.transcode import generate_hls, hls_dir

    vid = "v_hls_subtitle"
    playlist = generate_hls(vid, sub_video)

    assert playlist, "generate_hls 返回 None —— 内嵌字幕流可能又被打包进 HLS 了"
    assert os.path.exists(playlist)

    d = hls_dir(vid, sub_video)
    segs = [f for f in os.listdir(d) if f.endswith(".ts")]
    assert segs, "没有生成任何 .ts 分片"

    content = open(playlist, encoding="utf-8").read()  # noqa: SIM115
    assert content.startswith("#EXTM3U")
    assert "#EXT-X-ENDLIST" in content, "应当是完整的点播列表"
    assert ".ts" in content, "播放列表里应当引用分片"

    # 字幕流被丢弃 → 不应产生 vtt 字幕轨
    assert not [f for f in os.listdir(d) if f.endswith(".vtt")]


def test_generate_hls_is_idempotent(cache_dir, sub_video):
    """已有 playlist 时不重复切片，直接返回。"""
    from components.transcode import generate_hls

    vid = "v_hls_idem"
    first = generate_hls(vid, sub_video)
    assert first and os.path.exists(first)

    mtime = os.path.getmtime(first)
    second = generate_hls(vid, sub_video)
    assert second == first
    assert os.path.getmtime(second) == mtime, "第二次调用不应重新切片"


def test_ensure_hls_ok_for_compatible_video(cache_dir, sub_video):
    """ensure_hls 对 h264/aac 走「直接切片」分支并成功。"""
    from components.database.video import ensure_hls
    from components.transcode import hls_dir, probe

    vid = "v_ensure_ok"
    info = probe(sub_video)
    res = ensure_hls(vid, sub_video, info)

    assert res["ok"] is True, f"errors={res['errors']}"
    assert res["errors"] == []
    assert "HLS切片" in res["fixed"]
    assert os.path.exists(os.path.join(hls_dir(vid, sub_video), "playlist.m3u8"))


def test_ensure_hls_ok_without_probe_info(cache_dir, sub_video):
    """未传 probe_info 时 ensure_hls 自己探测，同样能切成。"""
    from components.database.video import ensure_hls
    from components.transcode import hls_dir

    vid = "v_ensure_noprobe"
    res = ensure_hls(vid, sub_video, None)

    assert res["ok"] is True, f"errors={res['errors']}"
    assert os.path.exists(os.path.join(hls_dir(vid, sub_video), "playlist.m3u8"))


# ═══════════════════════════════════════════════════════════════
# 入库流程 — 入库即切片
# ═══════════════════════════════════════════════════════════════


def test_ingest_produces_hls(setup_library, media_dir, cache_dir, sub_video, monkeypatch):
    """入库一整条流程后，视频必须已经有 HLS 切片。

    这是「入库跳过了切片」这个 bug 的守卫：
    components/app/video_ingest.py 里若删掉 ensure_hls 调用，本测试立刻失败。
    """
    from components.app import ingest_files

    monkeypatch.setattr("components.library.current_path", lambda: media_dir)

    events = []
    result = ingest_files(
        [{"path": sub_video, "tags": ["喜欢"]}],
        on_file=lambda done, total, info: events.append(info),
    )

    assert result["ok"] == 1, f"入库失败: {result}"
    assert len(events) == 1
    assert events[0]["hls_ok"] is True, f"回调报告切片失败: {events[0]}"
    assert "HLS未切片" not in events[0]["tags"]

    # 入库会把文件移进库的桶目录 → 定位实际落地路径
    moved = []
    for root, _dirs, files in os.walk(media_dir):
        for f in files:
            if f == os.path.basename(sub_video):
                moved.append(os.path.join(root, f))
    assert len(moved) == 1, f"入库后媒体目录里应恰好有一个该文件: {moved}"

    # 切片按桶号存放在同桶下：cache/{桶号}/{vid}_hls/playlist.m3u8
    bucket = os.path.basename(os.path.dirname(moved[0]))
    hls_root = os.path.join(cache_dir, bucket)
    found = [os.path.join(hls_root, d, "playlist.m3u8") for d in os.listdir(hls_root) if d.endswith("_hls")]
    assert found, f"入库后没有切片，cache/{bucket}/ 下: {os.listdir(hls_root)}"
    assert all(os.path.exists(p) for p in found)
    assert os.path.getsize(found[0]) > 0


def test_ingest_reports_hls_failure_without_losing_record(setup_library, media_dir, cache_dir, sub_video, monkeypatch):
    """切片失败时：记录照常入库，但回调明确标出未切片（不能让用户不知情）。"""
    from components.app import video_ingest

    monkeypatch.setattr("components.library.current_path", lambda: media_dir)
    # 让切片失败，模拟 ffmpeg 异常 / 磁盘问题
    monkeypatch.setattr(
        "components.database.video.ensure_hls",
        lambda vid, fp, info=None, on_step=None: {"ok": False, "fixed": [], "errors": ["模拟失败"]},
    )

    events = []
    result = video_ingest.ingest_files(
        [{"path": sub_video, "tags": []}],
        on_file=lambda done, total, info: events.append(info),
    )

    assert result["ok"] == 1, "切片失败不应导致整条入库失败"
    assert events[0]["hls_ok"] is False
    assert "HLS未切片" in events[0]["tags"]
    assert "模拟失败" in events[0]["tags"]
