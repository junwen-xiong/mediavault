"""远程视频下载 API — 探测 / 任务队列 / 下载完成后自动入库。

    GET    /api/download/meta                服务与依赖状态
    POST   /api/download/probe               探测链接并归组去重（异步任务）
    POST   /api/download/start               提交下载（异步任务，完成后自动入库）
    GET    /api/download/jobs                任务列表
    GET    /api/download/jobs/{job_id}       任务详情（含日志）
    POST   /api/download/jobs/{job_id}/cancel 取消下载任务
    GET    /api/download/files               下载暂存目录残留文件
    DELETE /api/download/files?path=...      删除残留文件
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from components.downloader import service
from components.server.config import log

router = APIRouter()


class ProbeRequest(BaseModel):
    text: str = ""
    urls: List[str] = Field(default_factory=list)
    browser: str = ""
    cookies: str = ""
    extra: str = ""
    probe_jobs: int = 4
    probe_timeout: int = 180


class DownloadItemInput(BaseModel):
    url: str
    title: str = ""
    id: str = ""


class DownloadRequest(BaseModel):
    text: str = ""
    items: List[DownloadItemInput] = Field(default_factory=list)
    urls: List[str] = Field(default_factory=list)
    browser: str = ""
    cookies: str = ""
    extra: str = ""


@router.get("/api/download/meta")
def download_meta():
    lib = service.library_status()
    return {
        "ok": True,
        "version": service.__version__,
        "user": service.current_owner(),
        "downloads_dir": str(service.downloads_root()),
        "tools": service.tool_status(),
        "library": lib,
    }


@router.post("/api/download/probe")
def download_probe(req: ProbeRequest):
    try:
        urls = service.extract_urls(req.text, req.urls)
        extra = service.split_extra(req.extra)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not urls:
        raise HTTPException(status_code=400, detail="请至少提供一个 http(s) 链接")
    if not service.tool_status()["ytdlp"]["available"]:
        raise HTTPException(status_code=400, detail="服务器未安装 yt-dlp，请执行: python -m pip install yt-dlp")
    cookie = service.cookie_args(req.browser, req.cookies)
    job_id = service.start_probe_job(urls, cookie, extra, req.probe_jobs, req.probe_timeout)
    log.info("探测任务 %s: %d 个链接", job_id, len(urls))
    return {"ok": True, "job_id": job_id, "total": len(urls)}


@router.post("/api/download/start")
def download_start(req: DownloadRequest):
    try:
        extra = service.split_extra(req.extra)
        plain_urls = service.extract_urls(req.text, req.urls)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not service.tool_status()["ytdlp"]["available"]:
        raise HTTPException(status_code=400, detail="服务器未安装 yt-dlp，请执行: python -m pip install yt-dlp")

    items = []
    seen = set()
    for it in req.items:
        url = (it.url or "").strip()
        if not url or not url.startswith(("http://", "https://")):
            continue
        if url in seen:
            continue
        seen.add(url)
        items.append({"url": url, "title": (it.title or "").strip(), "id": (it.id or "").strip()})
    for url in plain_urls:
        if url in seen:
            continue
        seen.add(url)
        items.append({"url": url, "title": "", "id": ""})
    if not items:
        raise HTTPException(status_code=400, detail="没有可下载的链接")
    if len(items) > service.URL_MAX:
        raise HTTPException(status_code=400, detail=f"一次最多 {service.URL_MAX} 个链接")

    cookie = service.cookie_args(req.browser, req.cookies)
    job_id = service.start_download_job(items, cookie, extra)
    log.info("下载任务 %s: %d 个链接（自动入库）", job_id, len(items))
    return {"ok": True, "job_id": job_id, "total": len(items)}


@router.get("/api/download/jobs")
def download_jobs(limit: int = Query(20, ge=1, le=service.JOB_MAX)):
    return {"ok": True, "jobs": service.list_jobs(limit)}


@router.get("/api/download/jobs/{job_id}")
def download_job(job_id: str):
    job = service.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"ok": True, "job": job}


@router.post("/api/download/jobs/{job_id}/cancel")
def download_cancel(job_id: str):
    try:
        job = service.cancel_job(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"ok": True, "job": job}


@router.get("/api/download/files")
def download_files():
    data = service.list_files()
    return {"ok": True, **data}


@router.delete("/api/download/files")
def download_delete_file(path: str = Query(..., min_length=1)):
    try:
        service.delete_file(path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="文件不存在")
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"删除失败: {exc}")
    return {"ok": True}
