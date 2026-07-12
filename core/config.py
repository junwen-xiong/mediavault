"""全局配置 — 所有页面和组件共用"""
import os

# 分页
PAGE_SIZE = 100

# 线程池
MAX_WORKERS = min(8, (os.cpu_count() or 4))

# 搜索
SEARCH_DEBOUNCE_MS = 200

# 文件
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".flv", ".wmv", ".ts", ".rmvb", ".webm"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff", ".ico"}

# 文件夹
PREFS_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "prefs.json")
