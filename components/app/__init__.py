"""
应用层 — 入库/修复等工作流编排。

这些模块不定义数据模型、不做底层文件操作实现，
只编排调用 components/ 下的各组件（database / scanner / tagger / storage / backup）。
"""

from components.app.image_ingest import ingest_albums
from components.app.image_repair import repair_library as image_repair
from components.app.video_ingest import ingest_files
from components.app.video_repair import repair_library as video_repair

__all__ = ["ingest_albums", "image_repair", "ingest_files", "video_repair"]
