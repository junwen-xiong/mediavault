"""
日志模块 — 独立日志系统

==== 快速使用 ====

    from log import get_logger

    logger = get_logger(__name__)

    logger.info("扫描完成，共 %d 个文件", count)
    logger.warning("配置文件缺失，使用默认值")
    logger.error("入库失败: %s", err, exc_info=True)

==== 日志输出 ====

  控制台:   彩色输出到 stderr（白/黄/红区分等级）
  文件存储: data/logs/
    info.log     — INFO 级别日志
    warning.log  — WARNING 级别日志（含 ERROR）
    error.log    — ERROR 级别日志（仅 ERROR+CRITICAL）
  轮转:     每个文件最大 10MB，保留 10 个备份

==== 配置 ====

  data/prefs.json:
    "log_level": "INFO"   — 控制台最低输出等级 (DEBUG/INFO/WARNING/ERROR)
"""

from log.handler import get_logger, setup

__all__ = ["get_logger", "setup"]
