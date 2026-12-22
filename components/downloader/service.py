"""下载任务编排：任务存储、yt-dlp 子进程、下载完成后自动入库到当前媒体库。"""

from __future__ import annotations

import contextvars
import copy
import json
import logging
import os
import re
import shlex
import subprocess
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Dict, List, Optional

from components import library, userctx

from . import cli as cli_mod
from . import __version__

_log = logging.getLogger("MediaVault.downloader")

URL_MAX = 200
JOB_MAX = 60
LOG_MAX = 400

_ILLEGAL_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_URL_RE = re.compile(r"https?://[^\s<>\"'\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]+")
_TRAILING_URL_PUNCT = ".,;:!?)]}>\"'，。；：！？）】》」』"
_TEMP_SUFFIXES = {".part", ".ytdl", ".tmp"}

_PCT_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
_SPEED_RE = re.compile(r"\bat\s+(\S+)\s+ETA\s+(\S+)")
_OUTPUT_PATTERNS = (
    re.compile(r"\[download\] Destination: (.+)"),
    re.compile(r'\[Merger\] Merging formats into "(.+)"'),
    re.compile(r'\[FixupM3u8\] Fixing .* of "(.+)"'),
    re.compile(r"\[download\] (.+) has already been downloaded"),
)

# 任务项终态（含下载/入库最终结果）
ITEM_TERMINAL = {"ok", "dup", "invalid", "error", "cancelled", "skipped"}


# ═══════════════════════════════════════ 工具 ═══

def current_owner() -> str:
    """当前请求所属用户（无控制台用户头时为全局上下文，返回空串）。"""
    try:
        ctx = userctx.current()
    except Exception:  # pragma: no cover - 防御
        ctx = None
    return (ctx or {}).get("user", "") or ""


def downloads_root() -> Path:
    """下载暂存目录：默认 ``<当前数据根>/downloads``，可用 MV_DOWNLOADS_DIR 覆盖。"""
    override = os.environ.get("MV_DOWNLOADS_DIR") or os.environ.get("VB_DOWNLOADS_DIR")
    if override:
        root = Path(override)
    else:
        root = Path(library.data_dir()) / "downloads"
    root.mkdir(parents=True, exist_ok=True)
    return root


def extract_urls(text: str = "", urls: Optional[List[str]] = None) -> List[str]:
    """从分享文本 + URL 列表中提取去重后的 http(s) 链接。"""
    candidates = [str(u).strip() for u in (urls or []) if str(u).strip()]
    candidates.extend(line.strip() for line in (text or "").splitlines() if line.strip() and not line.strip().startswith("#"))
    result: List[str] = []
    seen = set()
    for chunk in candidates:
        found = _URL_RE.findall(chunk)
        if not found and chunk.startswith(("http://", "https://")):
            found = [chunk.split()[0]]
        for raw in found:
            url = raw.rstrip(_TRAILING_URL_PUNCT)
            if len(url) <= 8 or not url.startswith(("http://", "https://")):
                continue
            if url in seen:
                continue
            seen.add(url)
            result.append(url)
            if len(result) > URL_MAX:
                raise ValueError(f"一次最多 {URL_MAX} 个链接")
    return result


def split_extra(text: str) -> List[str]:
    """解析额外 yt-dlp 参数（空格分隔，支持引号）。"""
    text = (text or "").strip()
    if not text:
        return []
    try:
        parts = shlex.split(text, posix=False)
    except ValueError as exc:
        raise ValueError(f"额外参数解析失败: {exc}") from exc
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts if p]


def cookie_args(browser: str = "", cookies: str = "") -> List[str]:
    args: List[str] = []
    if (browser or "").strip():
        args += ["--cookies-from-browser", browser.strip()]
    if (cookies or "").strip():
        args += ["--cookies", cookies.strip()]
    return args


def tool_status() -> dict:
    return {
        "ytdlp": {"available": cli_mod.ytdlp_available(), "command": cli_mod.ytdlp_command()},
        "ffmpeg": {"available": cli_mod.ffmpeg_location() is not None, "location": cli_mod.ffmpeg_location()},
    }


def library_status() -> dict:
    lib = library.current()
    return {
        "id": lib.get("id", ""),
        "name": lib.get("name", ""),
        "path": lib.get("path", ""),
        "configured": bool(lib.get("path")),
    }


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ═══════════════════════════════════════ 文件访问 ═══

def resolve_file(rel: str) -> Path:
    """把相对下载根目录的文件定位到真实路径，拒绝越界。"""
    rel = (rel or "").strip().replace("\\", "/")
    if not rel or rel.startswith("/") or ":" in rel:
        raise ValueError("文件路径不合法")
    parts = [p for p in rel.split("/") if p]
    if not parts or any(p == ".." for p in parts):
        raise ValueError("文件路径不合法")
    root = downloads_root().resolve()
    path = (root / Path(*parts)).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ValueError("文件路径不合法") from exc
    if not path.is_file():
        raise FileNotFoundError("文件不存在")
    return path


def list_files() -> dict:
    """列出下载暂存目录中仍是独立文件的条目（下载失败/重复等未入库的残留）。"""
    root = downloads_root()
    items = []
    total_size = 0
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.name.startswith("."):
            continue
        if p.suffix.lower() in _TEMP_SUFFIXES:
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        items.append({
            "path": p.relative_to(root).as_posix(),
            "name": p.name,
            "size": st.st_size,
            "mtime": st.st_mtime,
            "ext": p.suffix.lower().lstrip("."),
        })
        total_size += st.st_size
    items.sort(key=lambda r: r["mtime"], reverse=True)
    return {"files": items[:500], "total": len(items), "total_size": total_size, "dir": str(root)}


def delete_file(rel: str) -> None:
    path = resolve_file(rel)
    path.unlink()
    # 清理变空的子目录（不删下载根）
    root = downloads_root().resolve()
    parent = path.parent
    while parent != root:
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


# ═══════════════════════════════════════ 任务存储 ═══

def _snapshot_files(target: Path) -> Dict[Path, tuple]:
    snap: Dict[Path, tuple] = {}
    if not target.exists():
        return snap
    for p in target.rglob("*"):
        if p.is_file():
            try:
                st = p.stat()
            except OSError:
                continue
            snap[p] = (st.st_mtime_ns, st.st_size)
    return snap


def _pick_output(root: Path, target: Path, before: Dict[Path, tuple], candidates: List[str], video_id: str) -> Optional[str]:
    """在 yt-dlp 输出里找出本次下载生成的最终文件（相对 root）。"""
    root_r = root.resolve()
    for cand in reversed(candidates):
        text = (cand or "").strip().strip('"')
        if not text:
            continue
        p = Path(text)
        if not p.is_absolute():
            p = target / p
        try:
            p = p.resolve()
            if p.is_file():
                return p.relative_to(root_r).as_posix()
        except (ValueError, OSError):
            continue
    after = _snapshot_files(target)
    changed = []
    for path, sig in after.items():
        if path.name.startswith(".") or path.suffix.lower() in _TEMP_SUFFIXES:
            continue
        if before.get(path) != sig:
            changed.append((sig[0], path))
    if changed:
        changed.sort(key=lambda x: x[0], reverse=True)
        try:
            return changed[0][1].resolve().relative_to(root_r).as_posix()
        except (ValueError, OSError):
            pass
    if video_id:
        for path in sorted(after, key=lambda x: after[x][0], reverse=True):
            if f"[{video_id}]" in path.name:
                try:
                    return path.resolve().relative_to(root_r).as_posix()
                except (ValueError, OSError):
                    continue
    return None


def _kill_proc(proc) -> None:
    """结束 yt-dlp 子进程（Windows 上连同 ffmpeg 子进程一起杀）。"""
    if proc is None:
        return
    if os.name == "nt":
        try:
            subprocess.call(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_no_window())
            return
        except OSError:
            pass
    try:
        proc.terminate()
    except OSError:
        pass


def _public_record(job: dict) -> dict:
    data = copy.deepcopy(job)
    data.pop("log", None)
    data.pop("owner", None)
    for key in list(data):
        if key.startswith("_"):
            data.pop(key, None)
    return data


def _disk_record(job: dict) -> dict:
    """落盘记录：保留 owner（重启后仍按用户名过滤），去掉日志和内部字段。"""
    data = copy.deepcopy(job)
    data.pop("log", None)
    for key in list(data):
        if key.startswith("_"):
            data.pop(key, None)
    return data


def _decorate(data: dict) -> dict:
    if data.get("kind") == "download":
        items = data.get("items") or []
        done = sum(1 for it in items if it.get("status") in ITEM_TERMINAL)
        total = len(items)
        progress = []
        for it in items:
            if it.get("status") in ITEM_TERMINAL:
                progress.append(100.0)
            else:
                try:
                    progress.append(float(it.get("progress") or 0))
                except (TypeError, ValueError):
                    progress.append(0.0)
        data["progress_done"] = done
        data["progress_total"] = total
        data["overall_progress"] = round(sum(progress) / total, 1) if total else 0.0
        data["ok_count"] = sum(1 for it in items if it.get("status") == "ok")
        data["dup_count"] = sum(1 for it in items if it.get("status") == "dup")
        data["fail_count"] = sum(1 for it in items if it.get("status") in ("error", "invalid", "skipped"))
    else:
        urls = data.get("urls") or []
        data.setdefault("progress_done", 0)
        data.setdefault("progress_total", len(urls))
    return data


class JobStore:
    """进程内任务表 + 按数据根落盘的已完成任务历史。"""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.jobs: "OrderedDict[str, dict]" = OrderedDict()
        self.procs: Dict[str, object] = {}
        self.cancel: set = set()
        self.sem = threading.BoundedSemaphore(max(1, int(os.environ.get("MV_MAX_DOWNLOAD_JOBS") or os.environ.get("VB_MAX_DOWNLOAD_JOBS") or 2)))
        self._loaded: set = set()

    # ---- 基本操作 ----
    def add(self, **fields) -> str:
        job_id = uuid.uuid4().hex[:12]
        now = time.time()
        job = {
            "id": job_id,
            "status": "queued",
            "created": now,
            "started": None,
            "finished": None,
            "error": None,
            "log": [],
        }
        job.update(fields)
        with self.lock:
            self.jobs[job_id] = job
            self._trim_locked()
        return job_id

    def _trim_locked(self) -> None:
        while len(self.jobs) > JOB_MAX:
            victim = None
            for jid, job in self.jobs.items():
                if job.get("status") not in ("queued", "running"):
                    victim = jid
                    break
            if victim is None:
                break
            self.jobs.pop(victim, None)

    def update(self, job_id: str, **fields) -> None:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            job.update(fields)

    def update_item(self, job_id: str, index: int, **fields) -> None:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            items = job.get("items") or []
            if 0 <= index < len(items):
                items[index].update(fields)

    def get_item(self, job_id: str, index: int) -> Optional[dict]:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return None
            items = job.get("items") or []
            if 0 <= index < len(items):
                return copy.deepcopy(items[index])
            return None

    def append_log(self, job_id: str, line: str) -> None:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            log = job.setdefault("log", [])
            log.append(line[:500])
            if len(log) > LOG_MAX:
                del log[: len(log) - LOG_MAX]

    def set_proc(self, job_id: str, proc) -> None:
        with self.lock:
            self.procs[job_id] = proc

    def clear_proc(self, job_id: str, proc) -> None:
        with self.lock:
            if self.procs.get(job_id) is proc:
                self.procs.pop(job_id, None)

    def get_proc(self, job_id: str):
        with self.lock:
            return self.procs.get(job_id)

    def is_cancelled(self, job_id: str) -> bool:
        with self.lock:
            return job_id in self.cancel

    # ---- 查询 ----
    def get_public(self, job_id: str, owner: str, include_log: bool = True) -> Optional[dict]:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None or job.get("owner", "") != owner:
                return None
            data = copy.deepcopy(job)
        if not include_log:
            data.pop("log", None)
        data.setdefault("log", [])
        data.pop("owner", None)
        for key in list(data):
            if key.startswith("_"):
                data.pop(key, None)
        return _decorate(data)

    def list_public(self, owner: str, data_dir: str, limit: int = 20) -> List[dict]:
        self.load_history(data_dir)
        with self.lock:
            jobs = [copy.deepcopy(j) for j in self.jobs.values() if j.get("owner", "") == owner]
        jobs.sort(key=lambda j: j.get("created") or 0, reverse=True)
        result = []
        for j in jobs[: max(1, limit)]:
            data = j
            data.pop("log", None)
            data.pop("owner", None)
            for key in list(data):
                if key.startswith("_"):
                    data.pop(key, None)
            result.append(_decorate(data))
        return result

    # ---- 历史持久化 ----
    def persist(self, job_id: str) -> None:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return
            data_dir = job.get("_data_dir")
            if not data_dir:
                return
            records = [_disk_record(j) for j in self.jobs.values() if j.get("_data_dir") == data_dir and j.get("status") not in ("queued", "running")]
        records.sort(key=lambda r: r.get("created") or 0)
        records = records[-JOB_MAX:]
        path = Path(data_dir) / "download_jobs.json"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name("download_jobs.json.tmp")
            tmp.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            _log.debug("写入下载历史失败: %s", exc)

    def load_history(self, data_dir: str) -> None:
        key = os.path.normcase(os.path.abspath(data_dir))
        with self.lock:
            if key in self._loaded:
                return
            self._loaded.add(key)
        path = Path(data_dir) / "download_jobs.json"
        if not path.is_file():
            return
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(records, list):
                return
        except (OSError, ValueError) as exc:
            _log.warning("读取下载历史失败: %s", exc)
            return
        now = time.time()
        with self.lock:
            for rec in records:
                if not isinstance(rec, dict) or not rec.get("id"):
                    continue
                if rec["id"] in self.jobs:
                    continue
                rec["_data_dir"] = data_dir
                if rec.get("status") in ("queued", "running"):
                    rec["status"] = "failed"
                    rec["error"] = rec.get("error") or "服务重启，任务已中断"
                    rec["finished"] = now
                    for it in rec.get("items") or []:
                        if it.get("status") not in ITEM_TERMINAL:
                            it["status"] = "error"
                            it["error"] = it.get("error") or "服务重启，任务已中断"
                self.jobs[rec["id"]] = rec
            self._trim_locked()


_store = JobStore()


def jobs_store() -> JobStore:
    return _store


def list_jobs(limit: int = 20) -> List[dict]:
    return _store.list_public(current_owner(), library.data_dir(), limit=max(1, min(int(limit or 20), JOB_MAX)))


def get_job(job_id: str) -> Optional[dict]:
    owner = current_owner()
    data = _store.get_public(job_id, owner)
    if data is None:
        _store.load_history(library.data_dir())
        data = _store.get_public(job_id, owner)
    return data


# ═══════════════════════════════════════ 任务执行 ═══

def _on_file_ingest(job_id: str, index: int, abs_path: Path) -> None:
    st = _store
    st.update_item(job_id, index, ingest_status="running", status="ingesting")
    infos: List[dict] = []

    def on_file(done, total, info):
        infos.append(dict(info or {}))

    try:
        from components.app.video_ingest import ingest_files

        result = ingest_files([{"path": str(abs_path), "tags": []}], on_file=on_file)
        info = infos[-1] if infos else {}
        status = info.get("status") or ("ok" if (result or {}).get("ok") else "error")
    except Exception as exc:
        _log.exception("下载文件入库异常: %s", abs_path)
        st.append_log(job_id, f"入库异常: {exc}")
        st.update_item(job_id, index, status="error", ingest_status="error", error=f"入库失败: {exc}")
        return

    if status == "ok":
        st.append_log(job_id, f"已入库: {info.get('filename') or abs_path.name}")
        st.update_item(job_id, index, status="ok", ingest_status="ok", vid=info.get("vid") or None, file=None, error=None)
    elif status == "dup":
        try:
            abs_path.unlink(missing_ok=True)
        except OSError:
            pass
        st.append_log(job_id, f"库中已存在（重复跳过）: {abs_path.name}")
        st.update_item(job_id, index, status="dup", ingest_status="dup", file=None, error=None)
    elif status == "invalid":
        msg = info.get("error") or "文件无效"
        st.append_log(job_id, f"入库失败（文件无效）: {msg}")
        st.update_item(job_id, index, status="invalid", ingest_status="invalid", error=msg)
    else:
        msg = info.get("error") or (result or {}).get("error") or "入库失败"
        st.append_log(job_id, f"入库失败: {msg}")
        st.update_item(job_id, index, status="error", ingest_status="error", error=f"入库失败: {msg}")


def _download_one(job_id: str, index: int, base_cmd: List[str], target: Path, root: Path) -> None:
    st = _store
    item = st.get_item(job_id, index)
    if item is None:
        return
    url = item["url"]
    video_id = item.get("id") or ""
    st.update_item(job_id, index, status="downloading", progress=0, error=None, speed=None, eta=None)
    before = _snapshot_files(target)
    candidates: List[str] = []
    errors: List[str] = []
    last_line = ""
    try:
        proc = subprocess.Popen(
            base_cmd + [url],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_no_window(),
        )
    except OSError as exc:
        st.append_log(job_id, f"启动下载失败: {exc}")
        st.update_item(job_id, index, status="error", error=f"无法启动 yt-dlp: {exc}")
        return
    st.set_proc(job_id, proc)
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.rstrip()
            if not line:
                continue
            last_line = line
            st.append_log(job_id, line)
            m = _PCT_RE.search(line)
            if m:
                try:
                    pct = float(m.group(1))
                except ValueError:
                    pct = 0.0
                st.update_item(job_id, index, progress=pct)
            m = _SPEED_RE.search(line)
            if m:
                st.update_item(job_id, index, speed=m.group(1), eta=m.group(2))
            for pat in _OUTPUT_PATTERNS:
                mm = pat.search(line)
                if mm:
                    candidates.append(mm.group(1))
            if line.startswith("ERROR:"):
                errors.append(line[len("ERROR:"):].strip() or "下载出错")
        rc = proc.wait()
    finally:
        st.clear_proc(job_id, proc)
    if st.is_cancelled(job_id):
        st.update_item(job_id, index, status="cancelled", error=None, speed=None, eta=None)
        return
    if rc != 0:
        st.update_item(
            job_id,
            index,
            status="error",
            error=errors[-1] if errors else (last_line or f"yt-dlp 退出码 {rc}"),
            speed=None,
            eta=None,
        )
        return
    rel = _pick_output(root, target, before, candidates, video_id)
    if rel is None:
        st.append_log(job_id, "下载结束但未能定位输出文件")
        st.update_item(job_id, index, status="error", error="下载完成但未找到输出文件", speed=None, eta=None)
        return
    st.update_item(job_id, index, status="ingesting", progress=100, file=rel, speed=None, eta=None, ingest_status="pending")
    _on_file_ingest(job_id, index, (root / rel))


def _finish_download(job_id: str) -> None:
    st = _store
    with st.lock:
        job = st.jobs.get(job_id)
        if job is None:
            return
        cancelled = job_id in st.cancel
        for it in job.get("items") or []:
            if it.get("status") not in ITEM_TERMINAL:
                it["status"] = "cancelled" if cancelled else "error"
                if it["status"] == "error" and not it.get("error"):
                    it["error"] = job.get("error") or "任务未完成"
        job["status"] = "cancelled" if cancelled else ("failed" if job.get("error") else "done")
        job["finished"] = time.time()
        st.cancel.discard(job_id)


def _run_download_job(job_id: str, root: Path, cookie: List[str], extra: List[str]) -> None:
    st = _store
    st.update(job_id, status="running", started=time.time())
    try:
        if not cli_mod.ytdlp_available():
            raise RuntimeError("服务器未安装 yt-dlp，请执行: python -m pip install yt-dlp")
        root.mkdir(parents=True, exist_ok=True)
        base_cmd = cli_mod.download_command(root, cookie_args=cookie, extra=extra, flags=["--newline", "--progress"])
        with st.sem:
            with st.lock:
                job = st.jobs.get(job_id) or {}
                count = len(job.get("items") or [])
            for index in range(count):
                if st.is_cancelled(job_id):
                    st.update_item(job_id, index, status="cancelled", error=None)
                    continue
                try:
                    _download_one(job_id, index, base_cmd, root, root)
                except Exception as exc:  # 单项异常不影响其它项
                    _log.exception("下载任务项异常: %s #%s", job_id, index)
                    st.append_log(job_id, f"下载异常: {exc}")
                    st.update_item(job_id, index, status="error", error=str(exc), speed=None, eta=None)
    except Exception as exc:
        _log.warning("下载任务失败 %s: %s", job_id, exc)
        st.update(job_id, error=str(exc))
        st.append_log(job_id, f"任务失败: {exc}")
    finally:
        _finish_download(job_id)
        st.persist(job_id)


def start_download_job(items: List[dict], cookie: Optional[List[str]] = None, extra: Optional[List[str]] = None) -> str:
    root = downloads_root()
    data_dir = library.data_dir()
    owner = current_owner()
    prepared = []
    for item in items:
        prepared.append({
            "url": item["url"],
            "title": item.get("title") or "",
            "id": item.get("id") or "",
            "status": "queued",
            "progress": 0.0,
            "speed": None,
            "eta": None,
            "error": None,
            "file": None,
            "ingest_status": None,
            "vid": None,
        })
    job_id = _store.add(
        kind="download",
        owner=owner,
        _data_dir=data_dir,
        downloads_dir=str(root),
        items=prepared,
        log=[],
    )
    ctx = contextvars.copy_context()
    cookie = list(cookie or [])
    extra = list(extra or [])

    def entry() -> None:
        ctx.run(_run_download_job, job_id, root, cookie, extra)

    threading.Thread(target=entry, name=f"mv-download-{job_id}", daemon=True).start()
    return job_id


def _run_probe_job(job_id: str, urls: List[str], cookie: List[str], extra: List[str], probe_jobs: int, timeout: int) -> None:
    st = _store
    st.update(job_id, status="running", started=time.time())
    try:
        if not cli_mod.ytdlp_available():
            raise RuntimeError("服务器未安装 yt-dlp，请执行: python -m pip install yt-dlp")

        def on_progress(done: int, total: int) -> None:
            st.update(job_id, progress_done=done, progress_total=total)

        selected, failed = cli_mod.select_candidates(
            urls,
            max(1, min(int(probe_jobs or 4), 16)),
            cookie,
            max(5, min(int(timeout or 180), 600)),
            extra=extra,
            on_progress=on_progress,
        )
        st.update(
            job_id,
            selected=selected,
            failed=[{"url": u, "error": e} for u, e in failed],
            status="done",
            finished=time.time(),
            progress_done=len(urls),
            progress_total=len(urls),
        )
    except Exception as exc:
        _log.warning("探测任务失败 %s: %s", job_id, exc)
        st.update(job_id, status="failed", error=str(exc), finished=time.time())
        st.append_log(job_id, f"探测失败: {exc}")
    finally:
        st.persist(job_id)


def start_probe_job(urls: List[str], cookie: Optional[List[str]] = None, extra: Optional[List[str]] = None, probe_jobs: int = 4, timeout: int = 180) -> str:
    data_dir = library.data_dir()
    owner = current_owner()
    job_id = _store.add(
        kind="probe",
        owner=owner,
        _data_dir=data_dir,
        urls=list(urls),
        selected=[],
        failed=[],
        progress_done=0,
        progress_total=len(urls),
    )
    ctx = contextvars.copy_context()
    cookie = list(cookie or [])
    extra = list(extra or [])

    def entry() -> None:
        ctx.run(_run_probe_job, job_id, list(urls), cookie, extra, probe_jobs, timeout)

    threading.Thread(target=entry, name=f"mv-probe-{job_id}", daemon=True).start()
    return job_id


def cancel_job(job_id: str) -> Optional[dict]:
    """取消下载任务；返回更新后的公开任务（找不到返回 None）。"""
    owner = current_owner()
    with _store.lock:
        job = _store.jobs.get(job_id)
        if job is None or job.get("owner", "") != owner:
            return None
        if job.get("kind") != "download":
            raise ValueError("只能取消下载任务")
        if job.get("status") not in ("queued", "running"):
            return _store.get_public(job_id, owner)
        _store.cancel.add(job_id)
        proc = _store.procs.get(job_id)
    _kill_proc(proc)
    return _store.get_public(job_id, owner)


__all__ = [
    "URL_MAX",
    "JOB_MAX",
    "current_owner",
    "downloads_root",
    "extract_urls",
    "split_extra",
    "cookie_args",
    "tool_status",
    "library_status",
    "resolve_file",
    "list_files",
    "delete_file",
    "jobs_store",
    "list_jobs",
    "get_job",
    "start_download_job",
    "start_probe_job",
    "cancel_job",
]
