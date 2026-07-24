"""Web 服务配置 — 日志 / 常量 / 主题 / 偏好"""
import os, sys, json, logging
import datetime as _dt

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, ROOT)

from components import library

# ── 日志 ──
_SLOG_DIR = os.path.join(library.DATA_DIR, "logs")
_SLOG_PATH = os.path.join(_SLOG_DIR, "server.log")
os.makedirs(_SLOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(ROOT, "web", "server.log"), encoding="utf-8"),
    ],
)
log = logging.getLogger("MediaVault")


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

_BEHIND_NGINX = False  # nginx alias 在 Windows 上路径解析异常（盘符重复），直接用 FileResponse

# ── 模板 ──
from fastapi.templating import Jinja2Templates
tpl_dir = os.path.join(ROOT, "web", "templates")
os.makedirs(tpl_dir, exist_ok=True)
templates = Jinja2Templates(directory=tpl_dir)

static_dir = os.path.join(ROOT, "web", "static")
os.makedirs(static_dir, exist_ok=True)

_spa_dir = os.path.join(ROOT, "web-vue", "dist")

# ── 偏好 ──
PREFS = os.path.join(ROOT, "data", "prefs.json")
try:
    with open(PREFS, encoding="utf-8") as f:
        _prefs = json.load(f)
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
