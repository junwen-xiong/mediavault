"""Wallpaper Engine 本地壁纸库 — 只读扫描 Steam 创意工坊 (appid 431960)。

不做场景渲染，只把壁纸分类成前端能直接消费的几种：

    scene     场景壁纸 → 只能拿 preview.gif/png 当动态封面（A 档方案）
    video     视频壁纸 → 直接播 project.json 里 file 指向的视频
    web       网页壁纸 → iframe 加载项目目录里的 index.html
    picture   图片壁纸 → preview 就是原图
    unsupported 应用类/缺文件 → 前端置灰

对外 API（供 components/server/routes_we.py 调用）：
    scan()                  壁纸清单（TTL 缓存）
    get_item(item_id)       单项元数据（内部 dict，含 _dir/_preview/_file）
    preview_file(item_id)   封面路径
    video_file(item_id)     视频壁纸路径
    web_index(item_id)      网页壁纸入口
    web_asset(item_id, rel) 网页壁纸静态资源（目录越界校验）
    scene_file(item_id, rel) 场景壁纸工程文件（WebWallGL 实时渲染按相对路径取；越界校验）
    clear_cache()           测试/手动刷新用

扫描只依赖标准库，Windows 下额外用 winreg 找 Steam 注册表路径；非 Windows
（或注册表缺失）时退回环境变量和常见安装目录，找不到就返回 available=False。
"""
import json
import logging
import os
import re
import threading
import time

log = logging.getLogger(__name__)

APP_ID = "431960"
STEAM_REG_KEY = r"Software\Valve\Steam"
_REG_VALUE_NAMES = ("SteamPath", "InstallPath")

VIDEO_EXT = {".mp4", ".webm", ".mov"}
PREVIEW_EXT = {".gif", ".jpg", ".jpeg", ".png", ".webp", ".bmp"}
WEB_ENTRIES = ("index.html", "index.htm")

CACHE_TTL = 60.0  # 秒；创意工坊目录变动不频繁，避免每次请求都扫盘

_VDF_PATH_RE = re.compile(r'"path"\s+"([^"]+)"', re.IGNORECASE)
_SELECTED_RE = re.compile(r"431960[\\/](\d+)[\\/]")

_lock = threading.Lock()
_cache = {"ts": 0.0, "public": None, "items": {}}


# ══════════════════════════════════════════════════
# Steam / Wallpaper Engine 定位
# ══════════════════════════════════════════════════

def _registry_roots() -> list[str]:
    """从注册表读 Steam 安装路径（HKCU 与 HKLM 各试一次）。"""
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:  # pragma: no cover - 仅非 Windows
        return []

    roots: list[str] = []
    entries = (
        (winreg.HKEY_CURRENT_USER, STEAM_REG_KEY),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
    )
    for hive, sub in entries:
        try:
            with winreg.OpenKey(hive, sub) as key:
                for value_name in _REG_VALUE_NAMES:
                    try:
                        value, _ = winreg.QueryValueEx(key, value_name)
                    except OSError:
                        continue
                    if isinstance(value, str) and value:
                        roots.append(value)
                        break
        except OSError:
            continue
    return roots


def discover_steam_roots() -> list[str]:
    """汇总可能的 Steam 根目录：注册表 → 环境变量 → 常见安装位置。"""
    candidates = _registry_roots()
    for env in ("SteamPath", "STEAM_PATH", "STEAM_DIR"):
        value = os.environ.get(env)
        if value:
            candidates.append(value)

    common_subs = (
        "Steam", "steam", "SteamLibrary",
        "Program Files (x86)\\Steam", "Program Files\\Steam",
        "Games\\Steam", "software\\stream",  # 后者是本机实际路径
    )
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        drive = f"{letter}:\\"
        if not os.path.isdir(drive):
            continue
        for sub in common_subs:
            candidates.append(os.path.join(drive, sub))

    seen: set[str] = set()
    roots: list[str] = []
    for cand in candidates:
        try:
            norm = os.path.normpath(cand)
        except (TypeError, ValueError):
            continue
        key = os.path.normcase(norm)
        if not os.path.isdir(norm) or key in seen:
            continue
        seen.add(key)
        roots.append(norm)
    return roots


def _library_roots(steam_root: str) -> list[str]:
    """Steam 根 + libraryfolders.vdf 里登记的所有库根。"""
    roots = [steam_root]
    vdf = os.path.join(steam_root, "steamapps", "libraryfolders.vdf")
    try:
        with open(vdf, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        text = ""
    for match in _VDF_PATH_RE.finditer(text):
        path = match.group(1).replace("\\\\", "\\")
        if path:
            roots.append(path)
    return roots


def _workshop_dirs(library_roots: list[str]) -> list[str]:
    """存在创意工坊 431960 目录的库根 → 具体 workshop 内容目录。"""
    dirs: list[str] = []
    seen: set[str] = set()
    for root in library_roots:
        wd = os.path.join(root, "steamapps", "workshop", "content", APP_ID)
        key = os.path.normcase(os.path.normpath(wd))
        if key in seen or not os.path.isdir(wd):
            continue
        seen.add(key)
        dirs.append(wd)
    return dirs


def _we_roots(library_roots: list[str]) -> list[str]:
    """Wallpaper Engine 安装目录（用于读 config.json 里的当前选中壁纸）。"""
    dirs: list[str] = []
    seen: set[str] = set()
    for root in library_roots:
        for cand in (os.path.join(root, "steamapps", "common", "wallpaper_engine"), root):
            key = os.path.normcase(os.path.normpath(cand))
            if key in seen or not os.path.isdir(cand):
                continue
            if os.path.isfile(os.path.join(cand, "config.json")) and os.path.isdir(os.path.join(cand, "bin")):
                seen.add(key)
                dirs.append(cand)
    return dirs


def _general_nodes(cfg: dict):
    """WE 的 config.json 有扁平版，也有 {用户名: {general: ...}} 的多用户版。"""
    if isinstance(cfg.get("general"), dict):
        yield cfg["general"]
    for value in cfg.values():
        if isinstance(value, dict) and isinstance(value.get("general"), dict):
            yield value["general"]


def _selected_ids(we_roots: list[str]) -> set[str]:
    """config.json → general.wallpaperconfig.selectedwallpapers 里正在使用的工坊 id。"""
    ids: set[str] = set()
    for root in we_roots:
        cfg = _load_json(os.path.join(root, "config.json"))
        if not isinstance(cfg, dict):
            continue
        for general in _general_nodes(cfg):
            selected = (general.get("wallpaperconfig") or {}).get("selectedwallpapers")
            if not isinstance(selected, dict):
                continue
            for value in selected.values():
                if not isinstance(value, dict):
                    continue
                path = str(value.get("file") or "").replace("\\\\", "\\")
                match = _SELECTED_RE.search(path)
                if match:
                    ids.add(match.group(1))
    return ids


# ══════════════════════════════════════════════════
# 单项解析
# ══════════════════════════════════════════════════

def _load_json(path: str):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _clean_rel(name) -> str:
    """把 project.json 里的相对路径规整成 a/b/c；拒绝绝对路径和 .. 越界。"""
    text = str(name or "").strip().replace("\\", "/").strip("/")
    if not text:
        return ""
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." or ":" in p for p in parts):
        return ""
    return "/".join(parts)


def _is_within(path: str, base: str) -> bool:
    path = os.path.normcase(os.path.realpath(path))
    base = os.path.normcase(os.path.realpath(base))
    return path == base or path.startswith(base + os.sep)


def _safe_join(base: str, rel: str) -> str | None:
    rel = _clean_rel(rel)
    if not rel:
        return None
    target = os.path.realpath(os.path.join(base, *rel.split("/")))
    return target if _is_within(target, base) else None


def _resolve_preview(item_dir: str, raw_name) -> str | None:
    name = _clean_rel(raw_name)
    if name:
        candidate = _safe_join(item_dir, name)
        if candidate and os.path.splitext(candidate)[1].lower() in PREVIEW_EXT \
                and os.path.isfile(candidate):
            return candidate
    for ext in (".gif", ".jpg", ".jpeg", ".png", ".webp"):
        candidate = os.path.join(item_dir, "preview" + ext)
        if os.path.isfile(candidate):
            return candidate
    return None


def _resolve_file(item_dir: str, raw_name) -> str | None:
    name = _clean_rel(raw_name)
    if not name:
        return None
    candidate = _safe_join(item_dir, name)
    return candidate if candidate and os.path.isfile(candidate) else None


def _build_item(item_dir: str, active_ids: set[str]) -> dict | None:
    project = _load_json(os.path.join(item_dir, "project.json"))
    if not isinstance(project, dict):
        return None

    folder = os.path.basename(item_dir)
    title = str(project.get("title") or "").strip() or folder
    wtype = str(project.get("type") or "scene").strip().lower()
    preview = _resolve_preview(item_dir, project.get("preview"))
    file_path = _resolve_file(item_dir, project.get("file"))

    kind = "unsupported"
    if wtype == "video":
        if file_path and os.path.splitext(file_path)[1].lower() in VIDEO_EXT:
            kind = "video"
        elif preview:
            kind = "scene"  # 文件缺失但还有封面，退回动图
    elif wtype == "web":
        if file_path and os.path.basename(file_path).lower() in WEB_ENTRIES:
            kind = "web"
        elif preview:
            kind = "scene"
    elif wtype == "scene" and preview:
        kind = "scene"
    elif wtype in ("preset", "picture") and preview:
        kind = "picture"
    # application 及未知类型保持 unsupported

    if kind == "unsupported" and preview:
        kind = "picture"  # 兜底：至少能拿封面当静态壁纸

    if kind == "unsupported":
        return None

    return {
        "id": folder,
        "title": title,
        "type": wtype,
        "kind": kind,
        "preview": bool(preview),
        "preview_ext": os.path.splitext(preview)[1].lower() if preview else "",
        "active": folder in active_ids,
        "_dir": item_dir,
        "_preview": preview,
        "_file": file_path,
    }


def _public_item(item: dict) -> dict:
    return {k: v for k, v in item.items() if not k.startswith("_")}


# ══════════════════════════════════════════════════
# 对外 API
# ══════════════════════════════════════════════════

def _scan_uncached(steam_roots: list[str] | None) -> tuple[dict, dict[str, dict]]:
    roots = steam_roots if steam_roots is not None else discover_steam_roots()

    library_roots: list[str] = []
    for root in roots:
        library_roots.extend(_library_roots(root))

    workshop_dirs = _workshop_dirs(library_roots)
    we_roots = _we_roots(library_roots)
    active_ids = _selected_ids(we_roots)

    items: dict[str, dict] = {}
    for workshop_dir in workshop_dirs:
        try:
            entries = os.listdir(workshop_dir)
        except OSError:
            continue
        for name in entries:
            if not name.isdigit():
                continue
            item_dir = os.path.join(workshop_dir, name)
            if not os.path.isdir(item_dir):
                continue
            item = _build_item(item_dir, active_ids)
            if item is not None:
                items.setdefault(item["id"], item)

    ordered = sorted(items.values(), key=lambda it: (not it["active"], it["title"].casefold()))
    public = {
        "ok": True,
        "available": bool(workshop_dirs),
        "steam": roots[0] if roots else "",
        "workshop": workshop_dirs[0] if workshop_dirs else "",
        "we_root": we_roots[0] if we_roots else "",
        "count": len(ordered),
        "items": [_public_item(it) for it in ordered],
    }
    return public, {it["id"]: it for it in ordered}


def scan(steam_roots: list[str] | None = None, use_cache: bool = True) -> dict:
    """壁纸清单。steam_roots 仅供测试注入，正常调用不用传。"""
    now = time.monotonic()
    with _lock:
        if use_cache and _cache["public"] is not None and now - _cache["ts"] < CACHE_TTL:
            return _cache["public"]
        public, items = _scan_uncached(steam_roots)
        _cache["ts"] = now
        _cache["public"] = public
        _cache["items"] = items
        if public["available"]:
            log.info("[we] 扫描到 %d 张壁纸（%s）", public["count"], public["workshop"])
        return public


def clear_cache() -> None:
    with _lock:
        _cache["ts"] = 0.0
        _cache["public"] = None
        _cache["items"] = {}


def get_item(item_id: str) -> dict | None:
    if not item_id or not item_id.isdigit():
        return None
    scan()
    return _cache["items"].get(item_id)


def _asset(item_id: str, key: str) -> str | None:
    item = get_item(item_id)
    if not item:
        return None
    path = item.get(key)
    return path if path and os.path.isfile(path) else None


def preview_file(item_id: str) -> str | None:
    return _asset(item_id, "_preview")


def video_file(item_id: str) -> str | None:
    item = get_item(item_id)
    if not item or item["kind"] != "video":
        return None
    return _asset(item_id, "_file")


def web_index(item_id: str) -> str | None:
    item = get_item(item_id)
    if not item or item["kind"] != "web":
        return None
    return _asset(item_id, "_file")


def web_asset(item_id: str, rel: str) -> str | None:
    """网页壁纸目录内的静态资源；越界或不存在返回 None。"""
    item = get_item(item_id)
    if not item or item["kind"] != "web":
        return None
    base = item["_dir"]
    name = (rel or "").replace("\\", "/").strip("/") or "index.html"
    target = _safe_join(base, name)
    if target and os.path.isfile(target):
        return target
    if not os.path.splitext(name)[1]:
        for entry in WEB_ENTRIES:  # /api/we/web/{id}/assets → 尝试 index.html 兜底
            target = _safe_join(base, name + "/" + entry)
            if target and os.path.isfile(target):
                return target
    return None


def scene_file(item_id: str, rel: str) -> str | None:
    """场景壁纸工程目录内的文件（WebWallGL 实时渲染按相对路径拉取）。

    只允许场景类壁纸；路径交给 _safe_join 做目录越界校验。
    """
    item = get_item(item_id)
    if not item or item["kind"] != "scene":
        return None
    target = _safe_join(item["_dir"], rel)
    return target if target and os.path.isfile(target) else None
