"""Command line interface for MediaVault's video downloader.

Usage: python -m components.downloader [urls ...]
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .selector import FormatScore, best_score, group_key

BASE_FLAGS = ["--no-playlist", "--no-warnings"]


def ytdlp_command() -> List[str]:
    """Run yt-dlp via env override, the Python module, or the PATH binary."""

    override = os.environ.get("MV_YTDLP") or os.environ.get("VB_YTDLP")
    if override:
        return [override]
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    return ["yt-dlp"]


def ytdlp_available() -> bool:
    if os.environ.get("MV_YTDLP") or os.environ.get("VB_YTDLP"):
        return True
    return importlib.util.find_spec("yt_dlp") is not None or shutil.which("yt-dlp") is not None


def base_command() -> List[str]:
    return ytdlp_command() + list(BASE_FLAGS)


def ffmpeg_location() -> Optional[str]:
    """Directory containing ffmpeg (or the binary itself), for yt-dlp merging."""

    for key in ("MV_FFMPEG", "VB_FFMPEG", "FFMPEG_PATH"):
        value = os.environ.get(key)
        if not value:
            continue
        p = Path(value)
        if p.is_dir():
            return str(p)
        if p.is_file():
            return str(p.parent)
    exe = shutil.which("ffmpeg")
    if exe:
        return str(Path(exe).parent)
    return None


def load_urls(path: Path) -> List[str]:
    """Read non-empty, non-comment URLs from a text file."""

    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def ensure_tools() -> None:
    if not ytdlp_available():
        raise SystemExit("找不到 yt-dlp，请先安装: python -m pip install yt-dlp")
    if ffmpeg_location() is None:
        print("警告: 找不到 ffmpeg，m3u8 分片合并可能失败。", file=sys.stderr)


def human_size(value: int) -> str:
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f}{unit}" if unit != "B" else f"{int(size)}B"
        size /= 1024
    return f"{value}B"


def describe(score: FormatScore) -> str:
    height, width, fps, tbr, size = score
    parts = [f"{width}x{height}" if (width or height) else "未知分辨率"]
    if fps:
        parts.append(f"{fps:g}fps")
    if tbr:
        parts.append(f"{tbr:g}kbps")
    if size:
        parts.append(human_size(size))
    return ", ".join(parts)


def probe(
    url: str,
    cookie_args: Sequence[str],
    timeout: int,
    extra: Sequence[str] = (),
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Run ``yt-dlp -J`` on one URL and return (info, error)."""

    cmd = base_command() + ["-J"] + list(extra) + list(cookie_args) + [url]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None, "探测超时"
    except OSError as exc:
        return None, f"无法执行 yt-dlp: {exc}"
    if proc.returncode != 0:
        lines = [line for line in proc.stderr.strip().splitlines() if line.strip()]
        return None, lines[-1] if lines else "probe failed"
    try:
        return json.loads(proc.stdout), None
    except json.JSONDecodeError:
        return None, "yt-dlp 输出不是 JSON"


def select_candidates(
    urls: Sequence[str],
    probe_jobs: int,
    cookie_args: Sequence[str],
    timeout: int,
    extra: Sequence[str] = (),
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> Tuple[List[Dict[str, Any]], List[Tuple[str, str]]]:
    """Probe all candidates, group duplicates, keep the best per group."""

    groups: Dict[Tuple[str, ...], Dict[str, Any]] = {}
    failed: List[Tuple[str, str]] = []
    order = {url: index for index, url in enumerate(urls)}
    total = len(urls)
    completed = 0

    with cf.ThreadPoolExecutor(max_workers=max(1, probe_jobs)) as pool:
        futures = {
            pool.submit(probe, url, cookie_args, timeout, extra): url for url in urls
        }
        for future in cf.as_completed(futures):
            url = futures[future]
            try:
                info, error = future.result()
            except Exception as exc:  # a failed worker must not take the batch down
                info, error = None, str(exc)
            completed += 1
            if on_progress is not None:
                try:
                    on_progress(completed, total)
                except Exception:  # noqa: BLE001 — progress reporting is best effort
                    pass
            if info is None:
                failed.append((url, error or "unknown"))
                continue

            key = group_key(info, url)
            score = best_score(info)
            current = groups.get(key)
            if current is None or score > current["score"]:
                groups[key] = {
                    "url": url,
                    "score": score,
                    "title": info.get("title") or url,
                    "duration": info.get("duration"),
                    "thumbnail": info.get("thumbnail"),
                    "extractor": info.get("extractor_key") or info.get("extractor") or "",
                    "id": info.get("id") or "",
                    "_order": order.get(url, 0),
                }

    selected = sorted(groups.values(), key=lambda item: item["_order"])
    for item in selected:
        item.pop("_order", None)
    failed.sort(key=lambda pair: order.get(pair[0], 0))
    return selected, failed


def download_command(
    out: Path,
    cookie_args: Sequence[str] = (),
    extra: Sequence[str] = (),
    flags: Sequence[str] = (),
) -> List[str]:
    """Build the yt-dlp download command (without the URL)."""

    cmd = base_command() + [
        "-f", "bv*+ba/b",
        "-S", "res,fps,br,size",
        "--merge-output-format", "mp4",
        "-N", "4",
        "--retries", "5",
        "--fragment-retries", "5",
        "--continue",
        "--no-overwrites",
    ]
    location = ffmpeg_location()
    if location:
        cmd += ["--ffmpeg-location", location]
    cmd += [
        "-P", str(out),
        "-o", "%(title).80s [%(id)s].%(ext)s",
    ] + list(cookie_args) + list(extra) + list(flags)
    return cmd


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mediavault-download",
        description=(
            "批量下载视频：先探测所有候选链接，按视频归组去重，"
            "再按 分辨率>fps>码率>体积 选出最高清后下载。"
        ),
    )
    parser.add_argument(
        "urls",
        nargs="?",
        default=Path("urls.txt"),
        type=Path,
        help="候选 URL 列表文件，一行一个，# 开头为注释 (默认: urls.txt)",
    )
    parser.add_argument(
        "-o", "--out", default=Path("downloads"), type=Path, help="输出目录 (默认: downloads)"
    )
    parser.add_argument("-j", "--jobs", type=int, default=2, help="同时下载数 (默认: 2)")
    parser.add_argument(
        "--probe-jobs", type=int, default=4, help="同时探测数 (默认: 4)"
    )
    parser.add_argument("--browser", help="从浏览器读取 cookie: chrome / edge / firefox 等")
    parser.add_argument("--cookies", type=Path, help="Netscape 格式 cookies.txt 路径")
    parser.add_argument(
        "--list", action="store_true", help="只探测并显示选择结果，不下载"
    )
    parser.add_argument(
        "--probe-timeout", type=int, default=180, help="单个 URL 探测超时秒数 (默认: 180)"
    )
    parser.add_argument(
        "extra", nargs="*", help="额外传给 yt-dlp 的参数，放在 -- 之后"
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    ensure_tools()

    if not args.urls.exists():
        raise SystemExit(f"URL 列表不存在: {args.urls}")
    urls = load_urls(args.urls)
    if not urls:
        raise SystemExit(f"{args.urls} 里没有 URL")

    cookie_args: List[str] = []
    if args.browser:
        cookie_args += ["--cookies-from-browser", args.browser]
    if args.cookies:
        cookie_args += ["--cookies", str(args.cookies)]

    print(f"探测 {len(urls)} 个候选链接...", flush=True)
    selected, failed = select_candidates(
        urls,
        args.probe_jobs,
        cookie_args,
        args.probe_timeout,
        extra=args.extra,
    )

    print(f"\n选中 {len(selected)} 个（同一视频只保留最高清）:")
    for index, item in enumerate(selected, 1):
        print(f"  {index}. {item['title']}  [{describe(item['score'])}]")

    if failed:
        print(f"\n探测失败 {len(failed)} 个:")
        for url, error in failed:
            print(f"  - {url} | {error}")

    if args.list:
        return 0 if selected else 1
    if not selected:
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    download_base = download_command(args.out, cookie_args, args.extra)

    def download(item: Dict[str, Any]) -> int:
        print(f"\n>>> {item['title']}", flush=True)
        return subprocess.call(download_base + [item["url"]])

    with cf.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        codes = list(pool.map(download, selected))

    ok = sum(code == 0 for code in codes)
    print(f"\n完成: 成功 {ok}, 失败 {len(codes) - ok}")
    return 0 if ok == len(codes) else 1
