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
components/                   ← 全局组件（替代了旧 core/）
├── library.py                ← 库管理 (current(), switch(), switch_type(), next_shard())
├── config.py                 ← 常量 + pick_dir/pick_files
├── tagger.py                 ← 标签树/时长判定/TAG_EN 映射
├── hashing.py                ← file_hash, quick_hash, album_fingerprint
├── fileops/                  ← 文件操作 (safe_move, rename, delete)
├── database/
│   ├── video.py              ← videos CRUD
│   └── image.py              ← albums CRUD
├── video/                    ← 视频组件
│   ├── scanner.py            ← scan_videos, capture_thumb, get_video_duration
│   ├── ingest.py             ← 视频入库引擎
│   └── repair.py             ← 视频库修复
└── image/                    ← 图集组件

ui_qt/                        ← Qt6 控件层
├── import_page.py            ← 入库页 (视频+图片双标签, GROUP_PAGE_SIZE=10)
├── manage_page.py            ← 视频管理页
├── album_manage_page.py      ← 图集管理页
├── db_page.py                ← 数据库页
├── widgets/
│   ├── tag_picker.py         ← 级联标签选择器 (levels=3视频/4图集)
│   ├── controls.py           ← StyledComboBox
│   ├── page_nav.py           ← 分页导航
│   ├── collapsible_group.py  ← 可折叠分组
│   ├── source_picker.py      ← 来源目录选择器
│   └── import_progress_dialog.py ← 入库进度弹窗
├── worker.py                 ← BatchWorker/LongWorker 线程模型
└── styles.py                 ← C 色板 + QSS
```

## 必须遵守的规则

1. **components/ 替代了 core/** — 所有 import 从 `components.xxx`
2. **日志用 `from log import get_logger`** — 禁止 `print()`
3. **耗时操作用后台线程** — `BatchWorker(QThreadPool)` 并行, `LongWorker(QThread)` 长任务
4. **Checkbox 用 `clicked` 信号** — 不要用 `stateChanged`，避免 `setChecked()` 触发循环
5. **`repair_library` 进度回调包装** — `lambda msg: report(0, 1, msg)` 因为它的 `on_progress` 只传 `str`
6. **`components.config.pick_dir/pick_files`** — 所有目录选择统一走这里
7. **文件操作走 components/fileops/** — 不要直接调 os/send2trash/shutil

## 关键 API 速查

```python
# 扫描
from components.video.scanner import scan_videos, capture_thumb, thumb_path_for, get_video_duration
from components.hashing import file_hash, quick_hash

# 数据库
from components.database.video import find, get_one, add_one, hashes_exist, _connect

# 入库
from components.video.ingest import ingest_files   # 返回 {ok, dup, invalid, error, moved}

# 修复
from components.video.repair import repair_library  # 返回 {total, updated, inserted, deleted}

# 标签
from components.tagger import load_tree, save_tree, to_path, duration_tag

# 库
from components import library
library.current()        # {id, name, path, type}
library.current_db()     # D:/.../db1/video.db
library.switch_type("video")  # 切换 video/image

# 偏好
from components.config import pick_dir, pick_files, save_pref, get_pref
```

## 常见修改模式

**修改入库流程** — `components/video/ingest.py`
**修改表结构** — `components/library.py::_VIDEO_SCHEMA` + `components/database/video.py` + `components/video/ingest.py`
**修改标签树** — `components/tagger.py` + `components/library.py::_create_dirs` + `data/video_library.json`
**修改 UI** — `ui_qt/import_page.py`(入库) 或 `ui_qt/manage_page.py`(管理) 或 `ui_qt/db_page.py`(数据库)
