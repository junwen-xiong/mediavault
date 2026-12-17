"""Web 服务配置 — 日志 / 常量 / 主题 / 偏好"""
import datetime as _dt
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, ROOT)

from components import library  # noqa: E402  # 依赖上方 sys.path 注入工作区根

# ── 日志 ──
_SLOG_DIR = os.path.join(library.DATA_DIR, "logs")
_SLOG_PATH = os.path.join(_SLOG_DIR, "server.log")

# frozen 下 ROOT 是 sys._MEIPASS 临时目录，日志必须写到 DATA_DIR 持久化（与 _slog 一致）；
# 若 DATA_DIR 不可用时 fallback 到项目 web/ 目录（开发环境）。
# 注意：这里任何一种情况都不能把服务拖死——日志目录只读/被占用（沙箱、权限、
# 挂在只读盘上）时退化为只写控制台，启动必须继续。
_SLOG_DIR = os.path.join(library.DATA_DIR, "logs")
_SLOG_PATH = os.path.join(_SLOG_DIR, "server.log")


def _try_file_log(path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return logging.FileHandler(path, encoding="utf-8")


_handlers = []
if sys.stdout:  # console=False 时 stdout 为 None，跳过 StreamHandler
    _handlers.append(logging.StreamHandler(sys.stdout))

_FILE_LOG_PATH = ""
for _cand in (_SLOG_PATH, os.path.join(ROOT, "web", "server.log")):
    try:
        _handlers.append(_try_file_log(_cand))
        _FILE_LOG_PATH = _cand
        break
    except Exception as _log_err:
        print(f"[MediaVault] 文件日志不可用({_cand}): {_log_err}", file=sys.stderr)

if _FILE_LOG_PATH:
    _SLOG_PATH = _FILE_LOG_PATH

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
    handlers=_handlers,
)
log = logging.getLogger("MediaVault")


# ── 网关前缀 ──
# 控制台把本服务反向代理挂在 /mediavault/ 下（服务只绑 127.0.0.1）。本服务生成的所有
# 绝对 URL（缩略图/视频流/图集图片/重定向）都必须带这个前缀，否则浏览器会去控制台
# 根路径找 /thumb/...，撞上控制台自己的接口。MV_PUBLIC_PREFIX 为空时行为不变。
PUBLIC_PREFIX = os.environ.get("MV_PUBLIC_PREFIX", "").rstrip("/")


def pub(path: str) -> str:
    if not path:
        return path
    if not path.startswith("/"):
        path = "/" + path
    return PUBLIC_PREFIX + path


def _slog(msg: str):
    ts = _dt.datetime.now().strftime("%H:%M:%S")
    line = f"{ts} {msg}\n"
    try:
        with open(_SLOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


# ── 常量 ──
PAGE_SIZE = 50
SESSION_TIMEOUT = 3600 * 24

VIDEO_MIME = {
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo", ".flv": "video/x-flv", ".wmv": "video/x-ms-wmv",
    ".ts": "video/mp2t", ".rmvb": "application/vnd.rn-realmedia", ".webm": "video/webm",
}

IMAGE_MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".bmp": "image/bmp", ".gif": "image/gif",
    ".tiff": "image/tiff", ".ico": "image/x-icon",
}

# nginx 已改用每盘符前缀匹配（/protected/C:/ → alias C:/），X-Accel sendfile 生效
# 桌面端启动器设置 MV_NGINX=1（ui/server_page.py），开发直跑 uvicorn 时不设 → FileResponse
_BEHIND_NGINX = os.environ.get("MV_NGINX") == "1"

_spa_dir = os.path.join(ROOT, "web", "dist")

# ── 偏好 ──
try:
    from components.config import load_prefs as _load_prefs
    _prefs = _load_prefs()
    _server_password = _prefs.get("server_password", "admin")
    _web_theme = _prefs.get("web_theme", "dark")
    _web_bg = _prefs.get("web_bg", "none")
    _web_bg_image = _prefs.get("web_bg_image", "")
    _web_bg_fit = _prefs.get("web_bg_fit", "cover")
    _web_bg_opacity = _prefs.get("web_bg_opacity", 0.25)
except Exception:
    _server_password = os.environ.get("MV_PASSWORD", "admin")
    _web_theme, _web_bg, _web_bg_image = "dark", "none", ""
    _web_bg_fit, _web_bg_opacity = "cover", 0.25

if _web_bg_image and _web_bg == "none":
    _web_bg = "image"

if _web_bg == "image" and _web_bg_image:
    _web_bg_style = f"--custom-bg-image: url({_web_bg_image}); --custom-bg-fit: {_web_bg_fit}; --custom-bg-opacity: {_web_bg_opacity};"
else:
    _web_bg_style = ""

_theme_vars = {"web_theme": _web_theme, "web_bg": _web_bg, "web_bg_style": _web_bg_style}
