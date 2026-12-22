"""Pure selection/grouping logic used by the batch downloader.

The downloader probes every candidate URL with ``yt-dlp -J`` first.  This
module answers two questions about the probe results:

* How good is the best video format of one candidate?
* Do two candidates represent the same video (so only the best one is kept)?
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

FormatScore = Tuple[int, int, int, int, int]

SYSTEM_EXTS = {"mhtml", "vtt"}


def fmt_score(fmt: Dict[str, Any]) -> FormatScore:
    """Rank a format: resolution > fps > bitrate > file size.

    File size is deliberately the last tie-breaker.  A larger file can simply
    be a higher audio bitrate, a different container, or an unrelated video.
    """

    return (
        int(fmt.get("height") or 0),
        int(fmt.get("width") or 0),
        int(fmt.get("fps") or 0),
        int(fmt.get("tbr") or 0),
        int(fmt.get("filesize") or fmt.get("filesize_approx") or 0),
    )


def video_formats(info: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return real video formats, excluding audio-only and storyboards."""

    result: List[Dict[str, Any]] = []
    for fmt in info.get("formats") or []:
        # yt-dlp 的 generic 提取器解析 m3u8/master 时不会填 vcodec（为 None），
        # 但 width/height/tbr 齐全；只有明确为 "none" 才是纯音频流。
        if fmt.get("vcodec") == "none":
            continue
        if fmt.get("format_note") == "storyboard":
            continue
        if fmt.get("ext") in SYSTEM_EXTS:
            continue
        if not (fmt.get("height") or fmt.get("width")):
            continue
        result.append(fmt)
    return result


def best_score(info: Dict[str, Any]) -> FormatScore:
    """Score the best video format of a candidate; zeros when unknown."""

    formats = video_formats(info)
    if not formats:
        return (0, 0, 0, 0, 0)
    return max(fmt_score(fmt) for fmt in formats)


def group_key(info: Dict[str, Any], url: str) -> Tuple[str, ...]:
    """Build a dedupe key for one probe result.

    Prefer yt-dlp's extractor + id.  Fall back to title + duration when the
    extractor has no id, and finally to the URL itself.
    """

    video_id = info.get("id")
    if video_id:
        extractor = info.get("extractor_key") or info.get("extractor") or ""
        return ("id", str(extractor), str(video_id))

    title = info.get("title")
    duration = info.get("duration")
    if title and duration:
        return ("meta", str(title), str(round(float(duration))))

    return ("url", url)
