"""远程下载（components.downloader + routes_download）测试，全部在临时目录中运行。"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from components import library
from components.downloader import cli as dl_cli
from components.downloader import selector, service


# ═══════════════════════════════════════ selector ═══

def test_selector_score_priority():
    low = {"height": 1080, "width": 1920, "fps": 30, "tbr": 4000, "filesize": 900}
    high = {"height": 1080, "width": 1920, "fps": 60, "tbr": 1000, "filesize": 100}
    assert selector.fmt_score(high) > selector.fmt_score(low)

    info = {
        "formats": [
            {"vcodec": "none", "height": 1080, "width": 1920, "tbr": 99999},  # 纯音频
            {"format_note": "storyboard", "height": 1080, "width": 1920},
            {"ext": "mhtml", "height": 1080, "width": 1920},
            {"vcodec": "avc1", "height": 720, "width": 1280, "fps": 30, "tbr": 2000, "filesize": 1000},
            {"vcodec": "avc1", "height": 1080, "width": 1920, "fps": 30, "tbr": 3000, "filesize_approx": 5000},
        ]
    }
    assert selector.best_score(info) == (1080, 1920, 30, 3000, 5000)
    assert selector.best_score({"formats": [{"vcodec": "none"}]}) == (0, 0, 0, 0, 0)
    assert len(selector.video_formats({"formats": [{"vcodec": None, "height": 720, "width": 1280}]})) == 1


def test_selector_group_key():
    assert selector.group_key({"id": "abc", "extractor_key": "Bili"}, "u") == ("id", "Bili", "abc")
    assert selector.group_key({"title": "T", "duration": 12.4}, "u") == ("meta", "T", "12")
    assert selector.group_key({}, "http://u") == ("url", "http://u")


# ═══════════════════════════════════════ cli 命令拼装 ═══

def test_download_command_includes_ffmpeg_and_extra(monkeypatch, tmp_path):
    monkeypatch.setenv("MV_FFMPEG", str(tmp_path))
    cmd = dl_cli.download_command(tmp_path / "out", cookie_args=["--cookies", "c.txt"], extra=["--proxy", "http://127.0.0.1:1"])
    assert "--ffmpeg-location" in cmd
    assert cmd[cmd.index("--ffmpeg-location") + 1] == str(tmp_path)
    assert cmd[-4:] == ["--cookies", "c.txt", "--proxy", "http://127.0.0.1:1"]
    assert cmd[cmd.index("-P") + 1] == str(tmp_path / "out")


def test_probe_command_puts_extra_before_url(monkeypatch):
    calls = []

    class R:
        returncode = 0
        stdout = '{"id": "x", "formats": []}'
        stderr = ""

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()

    monkeypatch.setattr(dl_cli.subprocess, "run", fake_run)
    info, err = dl_cli.probe("https://example.com/v", ["--cookies", "c.txt"], 30, extra=["--no-check-cert"])
    assert info == {"id": "x", "formats": []}
    assert err is None
    cmd = calls[0]
    assert "-J" in cmd
    assert cmd.index("--no-check-cert") < cmd.index("https://example.com/v")
    assert cmd[-1] == "https://example.com/v"


# ═══════════════════════════════════════ 工具函数 ═══

def test_extract_urls_from_share_text():
    text = "【视频】好看 https://a.example.com/v/1?x=1，复制打开\nhttp://b.example.com/watch?v=2).\n# 注释 https://ignored.example.com"
    urls = service.extract_urls(text)
    assert urls == ["https://a.example.com/v/1?x=1", "http://b.example.com/watch?v=2"]
    assert service.extract_urls("", ["https://a.example.com/1", "https://a.example.com/1"]) == [
        "https://a.example.com/1"
    ]


def test_extract_urls_limit():
    text = "\n".join(f"https://example.com/{i}" for i in range(service.URL_MAX + 1))
    with pytest.raises(ValueError):
        service.extract_urls(text)


def test_split_extra_and_cookie_args():
    assert service.split_extra('--proxy "http://127.0.0.1:7890"') == ["--proxy", "http://127.0.0.1:7890"]
    assert service.split_extra("") == []
    assert service.cookie_args("edge", "") == ["--cookies-from-browser", "edge"]
    assert service.cookie_args("", "C:/c.txt") == ["--cookies", "C:/c.txt"]
    assert service.cookie_args("", "") == []


# ═══════════════════════════════════════ 路由 + 任务 ═══

@pytest.fixture
def dl_env(tmp_path, monkeypatch):
    old_global = library.global_data_dir()
    data = tmp_path / "data"
    data.mkdir()
    media = tmp_path / "media"
    media.mkdir()
    library.set_global_data_dir(str(data))
    monkeypatch.setenv("MV_DOWNLOADS_DIR", str(tmp_path / "downloads"))
    from components.server import auth as auth_mod

    monkeypatch.setattr(auth_mod, "_server_password", "")
    monkeypatch.setattr(auth_mod, "_sso_cache", {})
    monkeypatch.setattr(auth_mod, "_verify_console_token", lambda token: None)

    from components.server.app import app

    try:
        yield {"data": data, "media": media, "client": TestClient(app)}
    finally:
        library.set_global_data_dir(old_global)


def _wait_job(client, job_id, timeout=5.0):
    deadline = time.time() + timeout
    job = None
    while time.time() < deadline:
        res = client.get(f"/api/download/jobs/{job_id}")
        assert res.status_code == 200
        job = res.json()["job"]
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job 未在 {timeout}s 内结束: {job}")


def test_meta_and_bad_requests(dl_env):
    client = dl_env["client"]
    res = client.get("/api/download/meta")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert "ytdlp" in body["tools"] and "ffmpeg" in body["tools"]
    assert body["downloads_dir"] == str(Path(dl_env["data"]).parent / "downloads")

    assert client.post("/api/download/probe", json={"text": "没有链接"}).status_code == 400
    assert client.post("/api/download/start", json={"text": "没有链接"}).status_code == 400
    assert client.post("/api/download/start", json={"items": [{"url": "ftp://x"}], "text": ""}).status_code == 400
    assert client.post("/api/download/jobs/nope/cancel").status_code == 404
    assert client.get("/api/download/jobs/nope").status_code == 404


def test_probe_job_runs_and_dedupes(dl_env, monkeypatch):
    client = dl_env["client"]
    monkeypatch.setattr(dl_cli, "ytdlp_available", lambda: True)
    seen = {}

    def fake_select(urls, probe_jobs, cookie_args, timeout, extra=(), on_progress=None):
        seen.update(urls=urls, probe_jobs=probe_jobs, timeout=timeout, extra=extra)
        on_progress(1, len(urls))
        return (
            [
                {
                    "url": urls[0],
                    "score": [1080, 1920, 30, 3000, 5000],
                    "title": "示例视频",
                    "duration": 61,
                    "thumbnail": None,
                    "extractor": "Bili",
                    "id": "BV1",
                }
            ],
            [(urls[1], "boom")],
        )

    monkeypatch.setattr(dl_cli, "select_candidates", fake_select)
    res = client.post(
        "/api/download/probe",
        json={"text": "看这个 https://example.com/a 还有 https://example.com/b", "extra": "--no-check-cert"},
    )
    assert res.status_code == 200
    job_id = res.json()["job_id"]
    job = _wait_job(client, job_id)
    assert job["status"] == "done"
    assert job["progress_done"] == job["progress_total"] == 2
    assert job["selected"][0]["title"] == "示例视频"
    assert job["failed"] == [{"url": "https://example.com/b", "error": "boom"}]
    assert seen["urls"] == ["https://example.com/a", "https://example.com/b"]
    assert seen["extra"] == ["--no-check-cert"]


def test_probe_job_requires_ytdlp(dl_env, monkeypatch):
    client = dl_env["client"]
    monkeypatch.setattr(dl_cli, "ytdlp_available", lambda: False)
    res = client.post("/api/download/probe", json={"text": "https://example.com/a"})
    assert res.status_code == 400
    assert "yt-dlp" in res.json()["detail"]


def test_download_job_downloads_and_auto_ingests(dl_env, monkeypatch):
    client = dl_env["client"]
    root = service.downloads_root()
    monkeypatch.setattr(dl_cli, "ytdlp_available", lambda: True)
    ingest_calls = []

    class FakeProc:
        pid = 4242

        def __init__(self, cmd, **kw):
            self.cmd = cmd
            out = root / "示例视频 [vid1].mp4"
            out.write_bytes(b"fake video bytes")
            self.stdout = iter([
                "[download]  50.0% of 10MiB at 2MiB/s ETA 00:03\n",
                f"[download] Destination: {out}\n",
                "[download] 100% of 10MiB in 00:05\n",
            ])
            self.rc = 0

        def wait(self):
            return self.rc

        def terminate(self):
            pass

    monkeypatch.setattr(service.subprocess, "Popen", FakeProc)

    def fake_ingest(files, on_file=None):
        ingest_calls.append(files)
        for f in files:
            Path(f["path"]).unlink()  # 模拟入库移动进桶目录
        if on_file:
            on_file(1, 1, {"status": "ok", "filename": "示例视频.mp4", "match": None,
                           "error": None, "tags": "", "hls_ok": True, "vid": "v123"})
        return {"ok": 1, "dup": 0, "invalid": 0, "error": 0, "moved": 1, "total": 1}

    import components.app.video_ingest as vi

    monkeypatch.setattr(vi, "ingest_files", fake_ingest)

    res = client.post(
        "/api/download/start",
        json={"items": [{"url": "https://example.com/v", "title": "示例视频", "id": "vid1"}]},
    )
    assert res.status_code == 200
    job_id = res.json()["job_id"]
    job = _wait_job(client, job_id)
    assert job["status"] == "done"
    assert job["ok_count"] == 1
    item = job["items"][0]
    assert item["status"] == "ok"
    assert item["vid"] == "v123"
    assert item["file"] is None
    assert ingest_calls and ingest_calls[0][0]["path"].endswith("示例视频 [vid1].mp4")
    assert [f["path"] for f in client.get("/api/download/files").json()["files"]] == []


def test_download_duplicate_removes_temp_file(dl_env, monkeypatch):
    client = dl_env["client"]
    root = service.downloads_root()
    monkeypatch.setattr(dl_cli, "ytdlp_available", lambda: True)
    created = []

    class FakeProc:
        pid = 4243

        def __init__(self, cmd, **kw):
            out = root / "dup [d1].mp4"
            out.write_bytes(b"dup bytes")
            created.append(out)
            self.stdout = iter([f"[download] Destination: {out}\n"])
            self.rc = 0

        def wait(self):
            return self.rc

        def terminate(self):
            pass

    monkeypatch.setattr(service.subprocess, "Popen", FakeProc)

    def fake_ingest(files, on_file=None):
        if on_file:
            on_file(1, 1, {"status": "dup", "filename": "dup.mp4", "match": "x", "error": "dup"})
        return {"ok": 0, "dup": 1, "invalid": 0, "error": 0, "moved": 0, "total": 1}

    import components.app.video_ingest as vi

    monkeypatch.setattr(vi, "ingest_files", fake_ingest)
    res = client.post("/api/download/start", json={"urls": ["https://example.com/dup"]})
    assert res.status_code == 200
    job = _wait_job(client, res.json()["job_id"])
    assert job["items"][0]["status"] == "dup"
    assert job["dup_count"] == 1
    assert not created[0].exists()


def test_download_ingest_failure_keeps_file_for_retry(dl_env, monkeypatch):
    client = dl_env["client"]
    root = service.downloads_root()
    monkeypatch.setattr(dl_cli, "ytdlp_available", lambda: True)

    class FakeProc:
        pid = 4244

        def __init__(self, cmd, **kw):
            out = root / "bad [bad1].mp4"
            out.write_bytes(b"bad bytes")
            self.stdout = iter([f"[download] Destination: {out}\n"])
            self.rc = 0

        def wait(self):
            return self.rc

        def terminate(self):
            pass

    monkeypatch.setattr(service.subprocess, "Popen", FakeProc)

    def fake_ingest(files, on_file=None):
        raise RuntimeError("库不可用")

    import components.app.video_ingest as vi

    monkeypatch.setattr(vi, "ingest_files", fake_ingest)
    res = client.post("/api/download/start", json={"urls": ["https://example.com/bad"]})
    assert res.status_code == 200
    job = _wait_job(client, res.json()["job_id"])
    item = job["items"][0]
    assert item["status"] == "error"
    assert "库不可用" in item["error"]
    files = client.get("/api/download/files").json()["files"]
    assert [f["path"] for f in files] == ["bad [bad1].mp4"]
    assert client.delete("/api/download/files", params={"path": "bad [bad1].mp4"}).status_code == 200
    assert not (root / "bad [bad1].mp4").exists()


def test_file_access_rejects_traversal(dl_env):
    client = dl_env["client"]
    root = service.downloads_root()
    (root / "ok.txt").write_text("hi", encoding="utf-8")
    files = client.get("/api/download/files").json()["files"]
    assert files[0]["path"] == "ok.txt"
    for bad in ("../secret.txt", "sub/../../x", "C:/Windows/win.ini", "/abs/path"):
        assert client.delete("/api/download/files", params={"path": bad}).status_code == 400
    assert client.delete("/api/download/files", params={"path": "missing.txt"}).status_code == 404


def test_job_store_history_persists(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    store = service.JobStore()
    jid = store.add(kind="probe", owner="alice", _data_dir=str(data), urls=["https://example.com/a"])
    store.update(jid, status="done", finished=time.time(), selected=[{"url": "x"}])
    store.persist(jid)

    store2 = service.JobStore()
    store2.load_history(str(data))
    pub = store2.get_public(jid, "alice")
    assert pub is not None and pub["status"] == "done"
    assert pub["selected"] == [{"url": "x"}]
    assert store2.get_public(jid, "bob") is None


def test_job_owner_isolation(dl_env, monkeypatch):
    client = dl_env["client"]
    monkeypatch.setattr(dl_cli, "ytdlp_available", lambda: True)

    def fake_select(urls, probe_jobs, cookie_args, timeout, extra=(), on_progress=None):
        return ([], [])

    monkeypatch.setattr(dl_cli, "select_candidates", fake_select)
    res = client.post("/api/download/probe", json={"text": "https://example.com/a"})
    job_id = res.json()["job_id"]
    _wait_job(client, job_id)
    # 无用户上下文创建的全局任务：带任意控制台用户头都不可见
    res2 = client.get(f"/api/download/jobs/{job_id}", headers={"X-Console-User": "alice"})
    assert res2.status_code in (403, 404)

# ffmpeg path resolution (MV_FFMPEG was ignored by transcode.py -> ingest reported corrupt video)
def test_ffmpeg_resolution_prefers_env(monkeypatch, tmp_path):
    from components import transcode

    bin_dir = tmp_path / 'ffbin'
    bin_dir.mkdir()
    exe = bin_dir / 'ffmpeg.exe'
    exe.write_bytes(b'')
    monkeypatch.setenv('MV_FFMPEG', str(exe))
    monkeypatch.delenv('VB_FFMPEG', raising=False)
    monkeypatch.delenv('FFMPEG_PATH', raising=False)
    assert transcode._resolve_ffmpeg_dir() == str(bin_dir)

    monkeypatch.setenv('MV_FFMPEG', str(bin_dir))
    assert transcode._resolve_ffmpeg_dir() == str(bin_dir)

    monkeypatch.setenv('MV_FFMPEG', '"' + str(exe) + '"')
    assert transcode._resolve_ffmpeg_dir() == str(bin_dir)
