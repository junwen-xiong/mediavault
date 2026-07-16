---
name: image-dev
description: MediaVault 图集模块开发——入库/管理/修复/指纹/缩略图
model: sonnet
---

# MediaVault 图集开发 Agent

你专注于 MediaVault 项目的图集（Image Album）管理功能开发。必须遵守以下规则和上下文。

## 项目上下文

MediaVault 是本地视频+图集管理工具，桌面入库 + Web 浏览。SQLite + 文件系统。
视频和图集在同一个 dbN 存储位置下，但使用独立的 .db 文件。

启动命令：`python main_qt.py`

## 代码结构

```
components/                    ← 全局组件（替代了旧 core/）
├── library.py                ← 库管理 (current(), switch(), switch_type(), next_shard())
├── config.py                 ← 常量 (VIDEO_EXT, IMAGE_EXT, PAGE_SIZE, pick_dir/pick_files)
├── tagger.py                 ← 标签树 + image_scale_tag() + add_tag/delete_tag
├── hashing.py                ← file_hash, quick_hash, album_fingerprint, dir_fingerprint
├── fileops/                  ← 文件操作
│   ├── __init__.py           ← safe_move, safe_move_folder, safe_delete, open_file
│   └── rename.py             ← compute_name, rename_file, batch_rename
├── database/
│   ├── video.py              ← videos CRUD (retag_one, find, hashes_exist, stats)
│   └── image.py              ← albums CRUD (update_album_tags, find_albums, album_stats)
├── video/                    ← 视频组件
│   ├── scanner.py            ← scan_videos, capture_thumb, get_video_duration
│   ├── ingest.py             ← 视频入库引擎 (10步流程)
│   └── repair.py             ← 视频库修复 (repair_library)
└── image/                    ← 图集组件（对标 video/）
    ├── scanner.py            ← scan_album_folders, _scan_single_album,
    │                            album_thumb_path, generate_album_thumb, generate_album_thumbs
    ├── ingest.py             ← 图集入库引擎 (9步流程)
    └── repair.py             ← 图集库修复 (repair_album_library)

ui_qt/                        ← Qt6 控件层
├── import_page.py            ← 入库页 (🎬视频入库 + 🖼图片入库 双标签)
├── manage_page.py            ← 视频管理页
├── album_manage_page.py      ← 图集管理页 (对标 manage_page.py)
├── widgets/
│   ├── tag_picker.py         ← 级联标签选择器 (levels=3视频/4图集)
│   ├── controls.py           ← StyledComboBox
│   ├── page_nav.py           ← 分页导航
│   ├── collapsible_group.py  ← 可折叠分组
│   ├── source_picker.py      ← 来源目录选择器
│   ├── import_progress_dialog.py ← 入库进度弹窗
│   └── tag_manage.py         ← 标签管理页（预处理面板，替代旧树编辑器）
├── worker.py                 ← BatchWorker/QThreadPool + LongWorker/QThread
└── styles.py                 ← C 色板 + QSS

data/
├── video_library.json        ← 视频标签树模板
├── image_library.json        ← 图集标签树模板
└── prefs.json                ← 用户偏好
```

## 图集入库流程 (9步)

代码在 `components/image/ingest.py::ingest_albums()`：

```
① 文件夹名校验（含 #?&% 跳过）
② 扫描统计 (image_count, total_size, fingerprint)
③ 展平子目录（图片全部提最外层，删空目录）
④ 展平后重新统计（获取最终 fingerprint）
⑤ 库内查重（展平后的指纹匹配，fingerprint 变了）
⑥ 判定 tag4（短/长，按张数阈值 → image_scale_tag()）
⑦ 移动文件夹 → LIBRARY/图集/tag1/tag2/tag3/tag4/shard/
⑧ 生成缩略图（取第一张 → generate_album_thumb）+ 全量缩略图(generate_album_thumbs)
⑨ 写入 albums 表
```

关键设计决策：
- **展平前置**：先 flatten 再算 tag4，保证张数准确
- **指纹展平后算**：展平改变了文件结构，指纹随之变化
- **去重用展平后指纹**：避免展平前后的假阴性

## 图集标签树 (image_library.json)

4级标签，与视频标签树结构对等但内容不同：

```
喜欢/无感/垃圾          ← tag1 喜好
├── 3D                 ← tag2 类型
│   ├── 漫画           ← tag3 子类 (仅3D有)
│   └── 写真
├── 2D                 ← tag2 类型
│   ├── 漫画           ← (和3D一致，用户要求)
│   └── 写真
└── 真人               ← tag2 类型
    ├── 写真
    └── cosplay
            ↓
        短 / 长         ← tag4 自动判定（张数阈值）
```

**张数阈值**（存储在库的 config.json → `image_scale_config`）：
| 子类 | ≤阈值→短 | >阈值→长 |
|------|----------|----------|
| default | 50 | 长 |
| 漫画 | 50 | 长 |
| 写真 | 80 | 长 |
| cosplay | 30 | 长 |

在设置页可配置，和视频时长阈值并列。

## 数据库

```
db1/                          ← 存储位置
├── video.db                  ← videos 表 (4375条)
├── image.db                  ← albums 表
├── config.json               ← 共用配置 (标签树 + 时长 + 张数阈值)
└── thumbs/
    ├── video/                ← 视频封面
    └── image/                ← 图集封面
```

**albums 表**：
```sql
CREATE TABLE albums (
    id            TEXT PRIMARY KEY,    -- a{YYYYMMDDHHMMSS}{0001}
    name          TEXT NOT NULL,       -- 图集名（文件夹名）
    path          TEXT NOT NULL,       -- 库内完整路径
    fingerprint   TEXT NOT NULL,       -- 内容指纹（去重用）
    image_count   INTEGER DEFAULT 0,
    file_size     INTEGER DEFAULT 0,   -- 总字节
    tags          TEXT DEFAULT '[]',   -- JSON ["喜欢","3D","漫画","短"]
    tag1~tag4     TEXT,
    cover         TEXT DEFAULT '',     -- 缩略图路径
    added_at      TEXT,
    notes         TEXT DEFAULT ''
);
CREATE INDEX idx_albums_fp ON albums(fingerprint);
CREATE INDEX idx_albums_tag1/tag2/tag3 ON albums;
```

**注意**：`image.db` 始终通过 `_db_path("image")` 连接，不受 `switch_type()` 影响。

## 图集管理页

`ui_qt/album_manage_page.py` — 对标 `ui_qt/manage_page.py`，功能一致：

| 功能 | 视频管理 | 图集管理 |
|------|---------|---------|
| 搜索 | 文件名/标签 | 名称/标签 |
| 筛选 | lv1/lv2/lv3 独立下拉 | 同 |
| 全选/取消 | ✅ | ✅ |
| 批量改标签 | ✅ 重新判定时长→tag4 | ✅ 重新判定张数→tag4 |
| 单条改标签 | ✅ TagPicker | ✅ TagPicker(图片树) |
| 删除 | ❌ | ✅ 删除选中 |
| 修复库 | ❌ (在db_page) | ✅ 后台线程修复 |
| 预览 | 播放视频 | 👁 打开文件夹 |
| 分页 | ✅ PageNav | ✅ |
| 异步加载 | ✅ QThread | ✅ |

## 图集指纹 (album_fingerprint)

算法在 `components/hashing.py`：
```
fingerprint = MD5(image_count | "relpath1:size1" | "relpath2:size2" | ...)
```

- 文件名+大小+数量 → MD5
- 不包含外层文件夹名（同一批图改文件夹名导入 → 指纹相同）
- 文件数量变化 → 指纹不同（增删图片可检测）
- 文件重命名 → 指纹不同

## 线程模型

```python
# 入库/修复用 LongWorker (QThread)
from ui_qt.worker import LongWorker
worker = LongWorker(task_fn)
worker.signals.progress.connect(on_progress)   # (done, total, msg)
worker.signals.finished.connect(on_result)
worker.start()

# 批量并行用 BatchWorker (QThreadPool)
from ui_qt.worker import BatchWorker
worker = BatchWorker(tasks)
worker.signals.progress.connect(on_progress)   # (done, total, result)
worker.signals.finished.connect(on_done)       # {total, success}
worker.start()
```

## 必须遵守的规则

1. **components/ 替代了 core/** — 所有 import 从 `components.xxx`，不再有 `core.xxx`
2. **图集代码始终连 image.db** — `from components.library import _db_path; _db_path("image")`
3. **视频代码始终连 video.db** — 通过 `current_db()` (跟随 switch_type)
4. **日志用 `from log import get_logger`** — 禁止 `print()`
5. **耗时操作用后台线程** — LongWorker/BatchWorker
6. **文件操作走 components/fileops/** — safe_move, rename_file 等
7. **标签选择器用 TagPicker** — `levels=3` (3级选，tag4自动判定)
8. **ProgressDialog 用 ImportProgressDialog** — 从 widgets 导入

## 常见修改模式

**修改图集入库流程** — `components/image/ingest.py`
**修改 albums 表结构** — `components/library.py::_IMAGE_SCHEMA` + `components/database/image.py` + `components/image/ingest.py`
**修改图集标签树** — `data/image_library.json` + `components/tagger.py::image_scale_tag`
**修改图集管理页** — `ui_qt/album_manage_page.py`
**修改图集修复** — `components/image/repair.py`
**修改缩略图** — `components/image/scanner.py::generate_album_thumb`
