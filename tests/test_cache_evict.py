"""转码/HLS 缓存 LRU 淘汰回归测试 — components/transcode.py::evict_cache。

背景: cache 目录只增不减（一次转码产物可达源文件的 60%，一次 HLS 切片等于整套 TS
分段），长期使用会把 SSD 写满。这里按最后修改时间淘汰最旧条目，直到总量回到上限内。
"""

import os
import time

import pytest


@pytest.fixture
def cache_root(tmp_path, monkeypatch):
    from components import transcode

    root = tmp_path / "cache"
    (root / "1").mkdir(parents=True)
    monkeypatch.setattr(transcode, "_cache_dir", lambda: str(root))
    monkeypatch.setattr(transcode, "_last_evict", 0.0)
    return transcode, root


def _write(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def test_cache_size_counts_nested_hls_dirs(cache_root):
    tc, root = cache_root
    _write(root / "1" / "a.mp4", 100)
    _write(root / "1" / "v1_hls" / "seg_00000.ts", 50)
    _write(root / "1" / "v1_hls" / "playlist.m3u8", 10)
    assert tc.cache_size() == 160


def test_evict_removes_oldest_until_under_limit(cache_root):
    tc, root = cache_root
    old = _write(root / "1" / "old.mp4", 400)
    mid = _write(root / "1" / "mid.mp4", 400)
    new = _write(root / "1" / "new.mp4", 400)
    now = time.time()
    os.utime(old, (now - 300, now - 300))
    os.utime(mid, (now - 200, now - 200))
    os.utime(new, (now, now))

    removed = tc.evict_cache(max_bytes=500, force=True)

    assert removed == 2
    assert not old.exists()
    assert not mid.exists()
    assert new.exists()
    assert tc.cache_size() == 400


def test_evict_covers_hls_directories(cache_root):
    tc, root = cache_root
    hls = root / "1" / "v1_hls"
    _write(hls / "seg_00000.ts", 300)
    _write(hls / "seg_00001.ts", 300)
    keep = _write(root / "1" / "keep.mp4", 100)
    old = time.time() - 500
    os.utime(hls, (old, old))
    os.utime(keep, (time.time(), time.time()))

    removed = tc.evict_cache(max_bytes=200, force=True)

    assert removed == 1
    assert not hls.exists()
    assert keep.exists()


def test_evict_noop_when_under_limit(cache_root):
    tc, root = cache_root
    _write(root / "1" / "a.mp4", 100)
    assert tc.evict_cache(max_bytes=10 ** 6, force=True) == 0
    assert (root / "1" / "a.mp4").exists()


def test_evict_skips_within_throttle_window(cache_root):
    tc, root = cache_root
    _write(root / "1" / "a.mp4", 400)
    _write(root / "1" / "b.mp4", 400)
    assert tc.evict_cache(max_bytes=500, force=True) == 1
    # 刚淘汰过，10 分钟内非 force 调用直接返回，避免每次转码都扫盘
    assert tc.evict_cache(max_bytes=0) == 0
    assert tc.cache_size() == 400
