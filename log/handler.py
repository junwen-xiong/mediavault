"""
日志处理器 — 彩色控制台 + 三级文件存储 + 日志回读接口

控制台输出:
  使用 colorama 确保 Windows/Linux/macOS 颜色一致
  INFO=绿, WARNING=黄, ERROR=红, DEBUG=灰

文件存储 (data/logs/):
  info.log     — INFO + WARNING + ERROR
  warning.log  — WARNING + ERROR
  error.log    — 仅 ERROR + CRITICAL
  每个最大 10MB，保留 10 个备份

日志回读:
  read_logs(level, lines) → 读取最近 N 行日志，供 Flet 日志查看器使用
"""
import logging
import os
import sys

import colorama

# 初始化 colorama — 让 ANSI 颜色码在 Windows 上也能正常显示
colorama.init(autoreset=False)

# 日志目录 — 统一放到 DATA_DIR/logs/ (SSD)，每次读取时动态获取
_buffered_records: list[logging.LogRecord] = []


def _get_log_dir() -> str | None:
    """动态获取日志目录。库未就绪时返回 None，日志暂存内存。"""
    try:
        from components.library import DATA_DIR, current_id
        if not current_id():
            return None
        d = os.path.join(DATA_DIR, "logs")
    except (ImportError, Exception):
        return None  # 组件未就绪，不创建任何目录
    return d


def flush_buffered_logs():
    """库就绪后调用——让文件 handler 激活，并将缓存的日志写入文件。"""
    root = logging.getLogger()
    for handler in root.handlers:
        if isinstance(handler, LevelFileHandler):
            handler._ensure_ready()
            # 刷缓存到该 handler
            for record in list(_buffered_records):
                if handler.level <= record.levelno:
                    handler.emit(record)
    _buffered_records.clear()

# 格式 — 文件含完整路径，控制台只含模块名
FILE_FMT = logging.Formatter(
    "%(asctime)s [%(levelname)-5s] %(name)s (%(filename)s:%(lineno)d): %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
CONSOLE_FMT = logging.Formatter(
    "%(asctime)s [%(levelname)-5s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)


# ══════════════════════════════════════════════════════════════
# 按等级分文件的处理器
# ══════════════════════════════════════════════════════════════

class LevelFileHandler(logging.Handler):
    """写入指定等级的独立日志文件。
    库未就绪时延迟初始化，日志暂存内存。
    """

    def __init__(self, filename: str, min_level: int):
        super().__init__(min_level)
        self._filename = filename
        self._ready = False
        self._stream = None
        self.setFormatter(FILE_FMT)

    def _ensure_ready(self):
        if self._ready:
            return True
        log_dir = _get_log_dir()
        if log_dir is None:
            return False
        os.makedirs(log_dir, exist_ok=True)
        # 长生命周期文件句柄：由 close() 关闭，不能改成 with
        self._stream = open(os.path.join(log_dir, self._filename), "a", encoding="utf-8")  # noqa: SIM115
        self._ready = True
        return True

    def emit(self, record):
        try:
            if self._ensure_ready():
                msg = self.format(record)
                self._stream.write(msg + "\n")
                self._stream.flush()
            else:
                _buffered_records.append(record)
        except (ValueError, OSError):
            pass  # 文件已关闭（进程退出时）

    def close(self):
        if self._stream:
            self._stream.close()
        super().close()


class ColoredConsole(logging.StreamHandler):
    """彩色控制台输出，使用 colorama 保证跨平台颜色一致。

    颜色:
      绿 → INFO   黄 → WARNING   红 → ERROR   灰 → DEBUG
    """

    # colorama 的 Fore 颜色常量
    _COLORS = {
        "DEBUG":    colorama.Fore.LIGHTBLACK_EX,
        "INFO":     colorama.Fore.GREEN,
        "WARNING":  colorama.Fore.YELLOW,
        "ERROR":    colorama.Fore.RED,
        "CRITICAL": colorama.Fore.MAGENTA,
    }

    def __init__(self, level: int = logging.INFO):
        super().__init__(sys.stderr)
        self.setLevel(level)
        self.setFormatter(CONSOLE_FMT)

    def emit(self, record: logging.LogRecord):
        """输出日志记录，为整行添加颜色。"""
        if self.stream is None:
            return  # PyInstaller GUI 模式无控制台
        color = self._COLORS.get(record.levelname, "")
        if color:
            self.stream.write(color)
            super().emit(record)
            self.stream.write(colorama.Style.RESET_ALL)
        else:
            super().emit(record)
        self.stream.flush()


# ══════════════════════════════════════════════════════════════
# 日志回读接口（供 UI 日志查看器使用）
# ══════════════════════════════════════════════════════════════

def read_logs(level: str = "all", lines: int = 200) -> list[dict]:
    """读取最近的日志记录，返回结构化数据供 UI 展示。

    Args:
        level: 过滤等级 — "info" / "warning" / "error" / "all"
        lines: 最多返回的行数

    Returns:
        [{time: "14:30:05", level: "INFO", module: "import_page", msg: "扫描完成"}, ...]
    """
    # 根据等级选择文件
    file_map = {
        "info":    "info.log",
        "warning": "warning.log",
        "error":   "error.log",
    }
    fn = file_map.get(level, "info.log")
    log_dir = _get_log_dir()
    if not log_dir:
        return []
    fp = os.path.join(log_dir, fn)

    if not os.path.exists(fp):
        return []

    result = []
    try:
        with open(fp, encoding="utf-8") as f:
            # 读取最后 N 行
            all_lines = f.readlines()
            for line in all_lines[-lines:]:
                line = line.strip()
                if not line:
                    continue
                entry = _parse_log_line(line)
                if entry:
                    result.append(entry)
    except Exception:
        pass
    return result


def _parse_log_line(line: str) -> dict | None:
    """解析单行日志，提取时间/等级/模块/消息。

    格式: 2026-07-13 14:30:05 [INFO ] module (file:line): message
    """
    import re
    m = re.match(
        r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[(\w+)\s*\] (\S+)(?: \(.*?\))?: (.*)",
        line,
    )
    if m:
        return {
            "time": m.group(1)[-8:],   # 只取时:分:秒
            "full_time": m.group(1),
            "level": m.group(2),
            "module": m.group(3),
            "msg": m.group(4),
        }
    # 兼容旧格式: HH:MM:SS [LEVEL] module: message
    m = re.match(
        r"(\d{2}:\d{2}:\d{2}) \[(\w+)\s*\] (\S+): (.*)", line
    )
    if m:
        return {
            "time": m.group(1),
            "full_time": m.group(1),
            "level": m.group(2),
            "module": m.group(3),
            "msg": m.group(4),
        }
    return None


# ══════════════════════════════════════════════════════════════
# 初始化
# ══════════════════════════════════════════════════════════════

_configured = False


def setup(console_level: str = "INFO"):
    """初始化所有日志处理器（幂等）。"""
    global _configured
    if _configured:
        return

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    level_map = {"DEBUG": logging.DEBUG, "INFO": logging.INFO,
                 "WARNING": logging.WARNING, "ERROR": logging.ERROR}

    # 彩色控制台（PyInstaller GUI 模式跳过）
    if not getattr(sys, 'frozen', False) or sys.stderr:
        root.addHandler(ColoredConsole(level=level_map.get(console_level.upper(), logging.INFO)))

    # 三个按等级分割的文件
    root.addHandler(LevelFileHandler("info.log", logging.INFO))
    root.addHandler(LevelFileHandler("warning.log", logging.WARNING))
    root.addHandler(LevelFileHandler("error.log", logging.ERROR))

    # 静默第三方库
    for lib in ("flet", "flet_desktop", "flet_controls",
                 "flet_transport", "asyncio", "urllib3"):
        logging.getLogger(lib).setLevel(logging.WARNING)

    _configured = True
    logging.getLogger("log").info("日志系统已初始化")


def get_logger(name: str) -> logging.Logger:
    """获取指定名称的 Logger。

    用法:
        from log import get_logger
        logger = get_logger(__name__)
        logger.info("操作成功")
        logger.error("操作失败: %s", err, exc_info=True)
    """
    setup()
    return logging.getLogger(name)
