"""
全局配置 — 所有页面和组件共用的常量与偏好存取。

==== 设计原则 ====
1. 所有硬编码常量集中在此，避免散落各处
2. 偏好文件 prefs.json 的读写统一走 load_prefs / save_pref / get_pref
3. 偏好文件不存在或损坏时静默降级为默认值，不抛异常

==== 使用示例 ====
    from components.config import PAGE_SIZE, VIDEO_EXT, get_pref, save_pref

    lib = get_pref("library_path")       # 读取上次保存的库路径
    save_pref("library_path", new_path)  # 保存新路径
"""
import os, json

# ══════════════════════════════════════════════════════════════
# 常量
# ══════════════════════════════════════════════════════════════

# 分页：列表页每页显示的条目数，管理/数据库页面共用
PAGE_SIZE = 50

# 线程池：并行处理的最大工作线程数，不超过 8 个，避免磁盘 I/O 瓶颈
MAX_WORKERS = min(8, (os.cpu_count() or 4))

# 搜索防抖：输入停止 N 毫秒后才触发搜索，避免每次按键都查库
SEARCH_DEBOUNCE_MS = 200

# 支持的文件扩展名 — 扫描时仅匹配这些格式
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".flv", ".wmv", ".ts", ".rmvb", ".webm",
             ".m4v", ".mpg", ".mpeg", ".m2ts", ".divx", ".f4v", ".asf", ".vob"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff", ".ico"}

# 偏好文件路径 — 存储在 data/ 下，存库路径、来源路径、服务密码等
PREFS_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "prefs.json")


# ══════════════════════════════════════════════════════════════
# 偏好存取
# ══════════════════════════════════════════════════════════════

def load_prefs() -> dict:
    """读取整个偏好文件，文件不存在或 JSON 损坏时返回空 dict。"""
    try:
        with open(PREFS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_pref(key: str, value):
    """保存单个偏好项。读取→修改→写回，保留已有其他项。

    Args:
        key:   偏好键名，如 "library_path"
        value: 要保存的值，可以是字符串、数字、字典等 JSON 可序列化类型
    """
    prefs = load_prefs()
    prefs[key] = value
    os.makedirs(os.path.dirname(PREFS_FILE), exist_ok=True)
    with open(PREFS_FILE, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)


def get_pref(key: str, default=""):
    """读取单个偏好项，键不存在时返回 default。"""
    return load_prefs().get(key, default)


# ══════════════════════════════════════════════════════════════
# 目录选择器（统一封装：弹窗 + 保存偏好 + 返回）
# ══════════════════════════════════════════════════════════════

def pick_dir(title: str = "选择目录", pref_key: str = "",
             default: str = "") -> str | None:
    """弹出目录选择对话框，自动从偏好加载初始路径并保存用户选择。

    Args:
        title: 对话框标题
        pref_key: 偏好键名（如 "last_source_path"），为空则不保存
        default: 默认路径（为空时从 pref_key 读取上次路径）

    Returns:
        用户选择的路径（已规范化为绝对路径），取消时返回 None
    """
    from PySide6.QtWidgets import QFileDialog
    start = default or (get_pref(pref_key) if pref_key else "")
    d = QFileDialog.getExistingDirectory(None, title, start)
    if not d:
        return None
    path = os.path.normpath(d)
    if pref_key:
        save_pref(pref_key, path)
    return path


def pick_files(title: str = "选择文件", pref_key: str = "",
               default: str = "", filter_str: str = "所有文件 (*)") -> list[str]:
    """弹出多文件选择对话框，自动从偏好加载初始路径并保存目录。

    Args:
        title: 对话框标题
        pref_key: 偏好键名（保存的是文件所在目录，非文件列表）
        default: 默认路径
        filter_str: 文件类型过滤器

    Returns:
        选择的文件路径列表，取消时返回空列表
    """
    from PySide6.QtWidgets import QFileDialog
    start = default or (get_pref(pref_key) if pref_key else "")
    files, _ = QFileDialog.getOpenFileNames(None, title, start, filter_str)
    if files and pref_key:
        # 保存第一个文件所在目录
        save_pref(pref_key, os.path.dirname(files[0]))
    return [os.path.normpath(f) for f in files]
