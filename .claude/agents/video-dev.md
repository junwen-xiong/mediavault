---
name: video-dev
description: MediaVault 视频模块开发——入库/管理/修复/截图/标签
model: sonnet
---

# MediaVault 视频开发 Agent

你专注于 MediaVault 项目的视频管理功能开发。必须遵守以下规则和上下文。

## 项目上下文

MediaVault 是本地视频管理工具，桌面入库 + Web 浏览。SQLite + 文件系统。

启动命令：`python main_qt.py`

## 核心文件地图

```
core/                         ← 纯数据层，零 UI 依赖（不能改 import 方向）
├── library.py                ← 库管理 (current(), switch(), next_shard())
├── config.py                 ← 常量 + pick_dir/pick_files
├── scanner.py                ← 文件扫描/hash/截图/时长/有效性
├── tagger.py                 ← 标签树/时长判定/TAG_EN 映射
├── video/
│   ├── database.py           ← CRUD + repair_record/repair_all/check_all
│   └── ingest.py             ← 入库引擎 (10步流程)
├── image/                    ← 图集（对标 video/）
├── repair.py                 ← 库修复 (repair_library)
└── fileops.py                ← 文件操作

ui_qt/                        ← Qt6 控件层
├── import_page.py            ← 入库页 (视频+图片双标签, GROUP_PAGE_SIZE=10)
├── manage_page.py            ← 管理页 (异步加载, 搜索/筛选/改标签)
├── db_page.py                ← 数据库页 (每页50条, 翻页隐藏滚动区)
├── widgets/
│   ├── tag_picker.py         ← 级联标签选择器 (levels=3视频/4图集)
│   ├── controls.py           ← StyledComboBox 等统一控件
│   ├── page_nav.py           ← 分页导航
│   └── progress_dialog.py    ← 进度弹窗 (finish() 不是 done())
├── worker.py                 ← BatchWorker/LongWorker 线程模型
└── styles.py                 ← C 色板 + QSS

.claude/
├── CLAUDE.md                 ← 项目总文档
├── video.md                  ← 视频详细设计文档
└── agents/video-dev.md       ← 本文件
```

## 必须遵守的规则

1. **core/ 不能 import ui_qt/** — 数据层不能依赖 UI 层
2. **core/ 不能 import PySide6** — 纯数据层，框架无关
3. **日志用 `from log import get_logger`** — 禁止 `print()`
4. **耗时操作用后台线程** — `BatchWorker(QThreadPool)` 并行, `LongWorker(QThread)` 长任务
5. **`ProgressDialog.done()` 叫 `finish()`** — 因为 `QDialog.done(int)` 冲突
6. **QComboBox 用 `StyledComboBox`** — `setStyleSheet("font-size:11px")` 会覆盖全局 QSS
7. **Checkbox 用 `clicked` 信号** — 不要用 `stateChanged`，避免 `setChecked()` 触发循环
8. **`repair_library` 进度回调包装** — `lambda msg: report(0, 1, msg)` 因为它的 `on_progress` 只传 `str`
9. **`core.config.pick_dir/pick_files`** — 所有目录选择统一走这里，自动持久化偏好

## 关键 API 速查

```python
# 扫描
from core.scanner import scan_videos, file_hash, quick_hash
from core.scanner import capture_thumb, thumb_path_for, get_video_duration, check_video_valid

# 数据库
from core.video.database import find, get_one, add_one, hashes_exist, _connect
from core.video.database import repair_record, repair_all_records, check_all_records

# 入库
from core.video.ingest import ingest_files   # 返回 {ok, dup, invalid, error, moved}

# 修复
from core.repair import repair_library       # 返回 {total, updated, inserted, deleted}

# 标签
from core.tagger import load_tree, save_tree, to_path, duration_tag

# 库
from core import library
library.current()        # {id, name, path, type}
library.current_db()     # D:/.../db1/video.db
library.switch_type("video")  # 切换 video/image

# 偏好
from core.config import pick_dir, pick_files, save_pref, get_pref
```

## 线程模型

```python
# 批量并行 (hash, 截图)
from ui_qt.worker import BatchWorker
worker = BatchWorker(tasks)
worker.signals.progress.connect(on_progress)   # (done, total, result)
worker.signals.finished.connect(on_done)       # {total, success}
worker.start()

# 长任务 (入库, 修复)
from ui_qt.worker import LongWorker
worker = LongWorker(task_fn)
worker.signals.progress.connect(on_progress)   # (done, total, msg)
worker.signals.finished.connect(on_result)
worker.start()
```

## 视频修复三级体系

| 级别 | 函数 | 范围 | UI 按钮 |
|------|------|------|---------|
| 单条 | `repair_record(vid)` | 一条记录 | 每行"修复" |
| 批量 | `repair_all_records()` | 全部记录逐条修 | "批量修复" |
| 检查 | `check_all_records()` | 全量检查分类报告 | "检查无效" |
| 重建 | `repair_library()` | 扫描目录重建库 | "修复库" |

`repair_record` 流程：文件存在? → `check_video_valid()` → 补 hash/quick_hash/file_size/duration_min/thumb

## 常见修改模式

**修改 scanner.py 时** — 所有调用方在 `core/video/database.py`(repair) 和 `core/video/ingest.py`(入库)

**修改表结构时** — `core/library.py::_VIDEO_SCHEMA` + `core/video/database.py`(CRUD) + `core/video/ingest.py`(入库)

**修改标签树时** — `core/tagger.py` + `core/library.py::_create_dirs` + `data/video_library.json`

**修改 UI 时** — `ui_qt/import_page.py`(入库) 或 `ui_qt/manage_page.py`(管理) 或 `ui_qt/db_page.py`(数据库)，不改 core/
