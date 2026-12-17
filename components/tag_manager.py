"""
标签管理组件 — tagger 的兼容适配层（SQLModel 版，零UI依赖）

桌面端 UI（tag_manage.py / tag_picker.py）沿用本模块的 API
（list_all / search / create / update / delete / merge / stats /
export_json / import_json），实现统一委托给 components.tagger，
避免双库标签 CRUD 重复维护。新代码建议直接使用 tagger。

==== API ====
  list_all() → list[dict]
  search(query) → list[dict]
  create(name, slug, color, icon) → dict
  update(tag_id, **kw)
  delete(tag_id)
  merge(old_name, new_name)
  stats() → dict
  export_json(path)
  import_json(path) → int
"""

import json
import logging
import os

from components.tagger import (
    merge_tags,
    tag_create,
    tag_delete,
    tag_list,
    tag_search,
    tag_update,
    tag_usage_stats,
)

_log = logging.getLogger("tag_manager")


def list_all() -> list[dict]:
    """全部标签含使用统计（含 technical 自动标签）。"""
    return tag_list(exclude_technical=False)


def search(query: str) -> list[dict]:
    """模糊搜索（按名称或 slug）。"""
    return tag_search(query)


def create(name: str, slug: str = "", color: str = "", icon: str = "") -> dict:
    """新建标签（同时写入两个库）。"""
    return tag_create(name, slug=slug, color=color, icon=icon)


def update(tag_id: int, **kw):
    """更新标签元数据。"""
    tag_update(tag_id, **kw)


def delete(tag_id: int):
    """删除标签（先清关联再删标签）。"""
    tag_delete(tag_id)


def merge(old_name: str, new_name: str):
    """合并标签：将 old_name 的全部引用替换为 new_name。"""
    merge_tags(old_name, new_name)


def stats() -> dict:
    """标签使用统计。"""
    s = tag_usage_stats()
    return {
        "total": len(s),
        "video_count": sum(1 for v in s.values() if v.get("videos", 0) > 0),
        "image_count": sum(1 for v in s.values() if v.get("albums", 0) > 0),
        "tags": [
            {"name": name, **counts}
            for name, counts in sorted(s.items(), key=lambda x: -x[1].get("total", 0))
        ],
    }


def export_json(path: str):
    """导出标签到 JSON 文件。"""
    all_tags = list_all()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(all_tags, f, ensure_ascii=False, indent=2)
    _log.info("标签已导出: %s (%d 个)", path, len(all_tags))


def import_json(path: str) -> int:
    """从 JSON 导入标签。返回导入数。"""
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        tags_list = json.load(f)
    count = 0
    for t in tags_list:
        create(t.get("name", ""), t.get("slug", ""),
               t.get("color", ""), t.get("icon", ""))
        count += 1
    _log.info("标签已导入: %s (%d 个)", path, count)
    return count
