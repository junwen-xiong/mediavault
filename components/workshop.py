"""Steam 创意工坊：浏览/搜索（只读 HTML 解析）与下载挂钩。

- 浏览：抓取 Steam 创意工坊 SSR 页面（不需要 API key），解析条目 id / 标题 / 预览图。
- 下载：本模块不实现 Steam 登录/DepotDownloader 协议；通过环境变量
  WORKSHOP_DOWNLOAD_CMD 配置一个本机下载器命令（例如已安装的 DepotDownloader 包装脚本），
  用 `{id}` 占位或追加到命令末尾传工坊 id。未配置时返回明确提示，不静默失败。
- 网络不可达时向上抛异常，由调用方返回 502，不影响本机壁纸库功能。
"""
from __future__ import annotations

import html
import os
import re
import shlex
import subprocess
import time
import urllib.parse
import urllib.request

APP_ID = "431960"
BROWSE_URL = "https://steamcommunity.com/workshop/browse/"
DETAILS_URL = "https://steamcommunity.com/sharedfiles/filedetails/?id={id}"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MediaVault-Wallpaper/1.0)",
    "Accept-Language": "en-US,en;q=0.9",
}
_ID_IMG_RE = re.compile(r'sharedfiles/filedetails/\?id=(\d+)"[^>]*>\s*<img src="([^"]+)"')
_TITLE_RE = re.compile(r'sharedfiles/filedetails/\?id=(\d+)">([^<]+)</a>')
_TOTAL_RE = re.compile(r'total_count\\*"\s*:\s*(\d+)')
_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_TTL = 300.0


def build_browse_url(query: str = "", page: int = 1, sort: str = "trend", days: int | None = None) -> str:
    page = max(1, int(page or 1))
    params = {
        "appid": APP_ID,
        "section": "readytouseitems",
        "browsesort": sort or "trend",
        "p": str(page),
    }
    if query:
        params["searchtext"] = query
    if days and (sort or "trend") == "trend":
        params["days"] = str(int(days))
    return BROWSE_URL + "?" + urllib.parse.urlencode(params)


def parse_browse_html(text: str) -> dict:
    src = str(text or "")
    imgs: dict[str, str] = {}
    titles: dict[str, str] = {}
    for m in _ID_IMG_RE.finditer(src):
        imgs.setdefault(m.group(1), html.unescape(m.group(2)))
    for m in _TITLE_RE.finditer(src):
        titles.setdefault(m.group(1), html.unescape(m.group(2)))
    items = []
    seen = set()
    for m in _ID_IMG_RE.finditer(src):
        item_id = m.group(1)
        if item_id in seen:
            continue
        seen.add(item_id)
        items.append(
            {
                "id": item_id,
                "title": titles.get(item_id) or "未命名",
                "preview_url": imgs.get(item_id) or "",
                "url": DETAILS_URL.format(id=item_id),
            }
        )
    total_match = _TOTAL_RE.search(src)
    total = int(total_match.group(1)) if total_match else 0
    return {"items": items, "total": total, "has_more": len(items) >= 30}


def search(query: str = "", page: int = 1, sort: str = "trend", days: int | None = None, timeout: float = 15.0) -> dict:
    url = build_browse_url(query, page, sort, days)
    now = time.monotonic()
    hit = _CACHE.get(url)
    if hit and now - hit[0] < _CACHE_TTL:
        return hit[1]
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    parsed = parse_browse_html(body)
    result = {
        "items": parsed["items"],
        "total": parsed["total"],
        "page": max(1, int(page or 1)),
        "has_more": parsed["has_more"],
        "source": "steamcommunity",
    }
    _CACHE[url] = (now, result)
    if len(_CACHE) > 100:
        for key in list(_CACHE):
            if now - _CACHE[key][0] > _CACHE_TTL:
                _CACHE.pop(key, None)
    return result


def download(item_id: str, timeout: float = 900.0) -> dict:
    """调用用户配置的本机下载器；未配置时给出可操作的提示。"""
    item_id = str(item_id or "").strip()
    if not item_id.isdigit():
        return {"ok": False, "error": "工坊 id 必须是数字", "code": "bad_id"}
    template = os.environ.get("WORKSHOP_DOWNLOAD_CMD", "").strip()
    steam_url = DETAILS_URL.format(id=item_id)
    if not template:
        return {
            "ok": False,
            "code": "no_downloader",
            "error": (
                "未配置下载器。请先在 Steam 订阅该壁纸（或安装 DepotDownloader 等工具），"
                "然后把命令配置到环境变量 WORKSHOP_DOWNLOAD_CMD（用 {id} 占位，例如 "
                "'D:\\\\tools\\\\depotdownloader\\\\Downloader.bat {id}'）"
            ),
            "steam_url": steam_url,
        }
    args = shlex.split(template, posix=False)
    if any("{id}" in a for a in args):
        args = [a.replace("{id}", item_id) for a in args]
    else:
        args.append(item_id)
    try:
        proc = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "code": "spawn_failed", "error": str(exc), "steam_url": steam_url}
    output = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
    return {
        "ok": proc.returncode == 0,
        "code": "ok" if proc.returncode == 0 else "downloader_failed",
        "exit_code": proc.returncode,
        "output": output[-4000:],
        "steam_url": steam_url,
    }
