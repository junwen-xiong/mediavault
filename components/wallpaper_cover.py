"""场景壁纸的高清静态兜底图：从 scene.pkg 提取最大贴图（只依赖标准库 + 本机 Node）。

计算在第三方 WebWallGL 的工具脚本里完成
（D:\\code\\third_party\\webwallgl\\integration\\tools\\extract-cover.mjs，依赖 @webwallgl/core）；
本模块只负责找 pkg、按 mtime/size 缓存结果、找 Node、返回图片路径。

不修改上游文件；Node 路径可用 MV_NODE 指定，工具目录可用 MV_WEBWALLGL_TOOLS 指定，
缓存目录可用 MV_WE_COVER_DIR 指定（默认系统 temp/mv-we-covers）。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

_LOCK = threading.Lock()
_COVER_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def _repo_root() -> Path:
    # components/wallpaper_cover.py -> components -> MediaVault -> Server -> code
    return Path(__file__).resolve().parents[3]


def _tool_script() -> Path:
    override = os.environ.get("MV_WEBWALLGL_TOOLS")
    if override:
        return Path(override) / "extract-cover.mjs"
    return _repo_root() / "third_party" / "webwallgl" / "integration" / "tools" / "extract-cover.mjs"


def _node_bin() -> str | None:
    override = os.environ.get("MV_NODE")
    if override and Path(override).is_file():
        return override
    found = shutil.which("node")
    if found:
        return found
    for cand in (
        Path(r"C:\Program Files\nodejs\node.exe"),
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "node.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


def _scene_pkg(item: dict) -> str | None:
    """场景的打包文件：优先 project.json 声明的 *.pkg，再试标准布局。"""
    folder = item.get("_dir") or ""
    if not folder or not os.path.isdir(folder):
        return None
    declared = str(item.get("_file") or "")
    candidates = []
    if declared.lower().endswith(".pkg"):
        candidates.append(declared)
    candidates.extend(
        os.path.join(folder, name)
        for name in ("scene.pkg", "scenes/scene.pkg", "gifscene.pkg", "scenes/gifscene.pkg")
    )
    seen = set()
    for cand in candidates:
        key = os.path.normcase(os.path.normpath(cand))
        if key in seen:
            continue
        seen.add(key)
        if os.path.isfile(cand):
            return cand
    return None


def _cache_root() -> Path:
    root = os.environ.get("MV_WE_COVER_DIR") or os.path.join(tempfile.gettempdir(), "mv-we-covers")
    return Path(root)


def cover_for_item(item: dict) -> str | None:
    """返回该场景壁纸的高清静态封面路径；失败/无 pkg/无 Node 返回 None（调用方回退 preview）。"""
    if not isinstance(item, dict) or item.get("kind") != "scene":
        return None
    pkg_path = _scene_pkg(item)
    if not pkg_path:
        return None
    try:
        st = os.stat(pkg_path)
    except OSError:
        return None
    key = hashlib.sha1(
        f"{item.get('id', '')}|{os.path.normcase(pkg_path)}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8")
    ).hexdigest()[:20]
    out_dir = _cache_root() / key
    for existing in out_dir.glob("cover.*") if out_dir.is_dir() else ():
        if existing.is_file() and existing.suffix.lower() in _COVER_EXTS:
            return str(existing)

    script = _tool_script()
    if not script.is_file():
        return None
    node = _node_bin()
    if not node:
        return None
    with _LOCK:
        # 双检：并发首次请求只跑一次提取
        for existing in out_dir.glob("cover.*") if out_dir.is_dir() else ():
            if existing.is_file() and existing.suffix.lower() in _COVER_EXTS:
                return str(existing)
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            proc = subprocess.run(
                [node, str(script), pkg_path, str(out_dir)],
                capture_output=True,
                timeout=120,
                check=False,
            )
            if proc.returncode != 0:
                return None
            lines = proc.stdout.decode("utf-8", errors="replace").strip().splitlines()
            if not lines:
                return None
            info = json.loads(lines[-1])
            result = Path(str(info.get("file") or ""))
            root = out_dir.resolve()
            resolved = result.resolve()
            if resolved.is_file() and root in resolved.parents:
                return str(resolved)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    return None
