---
name: image-dev
description: MediaVault 图集模块开发——入库/管理/修复/指纹/缩略图/ImageFile
model: sonnet
---

# MediaVault 图集开发 Agent

你专注于 MediaVault 图集（Image Album）管理功能开发。SQLModel + image_file 明细。

## 项目上下文

MediaVault 本地图集管理工具。SQLite + 文件系统。桌面入库 + Web 浏览。
数据库层已完全迁移到 SQLModel。

## 代码结构

```
components/
├── models.py              ← Album, ImageFile, ImageTag, AlbumTagLink, ImageSeriesItem
├── database/
│   ├── session.py         ← video_engine / image_engine / get_session()
│   ├── image.py           ← albums CRUD + ImageFile CRUD
├── image/
│   └── scanner.py         ← scan_album_images(), image_thumb_path(), generate_webp_thumb()
├── tagger.py              ← 标签 CRUD（SQLModel）
├── backup.py              ← JSON 导出含 image_file 表
├── library.py             ← _ensure_image_migration() 建 image_file 表
└── app/                   ← 应用层
    ├── image_ingest.py    ← 图集入库工作流
    └── image_repair.py    ← 图集修复工作流（断点续扫）
```

## 数据模型

### albums 表
```
id, name, path, fingerprint, image_count, file_size,
cover (旧路径), cover_image_id→image_file.id, added_at, notes, favorite
```

### image_file 表（新增）
```
id (auto), album_id (FK→albums.id), filename, file_hash (index),
file_size, width, height, orientation (EXIF 1-8), format,
thumb_path (SSD WebP), thumb_status (0待生成/1成功/-1失败),
image_status (0正常/1缺失/2损坏), sort_order
```

### 缩略图
```
SSD: D:\ProgramData\MediaVault\dbN\thumbs\image\{bucket}/{album_id}/{sort_order:03d}.webp
桶: 每桶最多 999 个图集子目录，满切下一个数字桶
格式: WebP, 480px 宽, 80% 质量
```

## 入库流程 ingest_albums()

```
① 文件夹名校验
② scan_album_images() → 逐张 MD5 + PIL宽高 + EXIF方向 + fingerprint
③ _flatten_folder() 展平子目录
④ scan_album_images() 展平后重新扫描
⑤ find_dup_details() 全局查重 → 分离重复图，只跳过重复的
⑥ album_add() + add_images_batch() 先落库
⑦ shutil.move() → HDD 桶目录 → update_one(path)
⑧ 逐张 generate_webp_thumb() → SSD → update_thumb() + cover_image_id
⑨ set_tags_for_album()
```

**关键改动：**
- 一张重复不拒全图集。重复图跳过，其余正常入库
- 重复详情通过 find_dup_details() 返回归属图集信息
- Qt 弹窗展示重复图，支持预览/删除/补录三操作

## 修复流程 repair_library()

```
阶段1（仅首次）:
  ① 删除文件夹不存在的图集（级联删 image_file + SSD 缩略图目录）
  ② 清理重复 fingerprint
  ③ 以 DB albums 表为准收集图集列表

阶段2（逐图集）:
  for album in album_list:
    scan_album_images(folder)
    album_update(image_count, file_size)
    _sync_image_files(): 缺啥补啥 + 补缩略图 + 标记缺失
    _fix_cover()
    _save_checkpoint() 每图集写断点

完成 → _clear_checkpoint()
```

**断点续扫：**
- checkpoint: `.repair_checkpoint.json`
- 中断后再启动弹窗：[继续上次] / [全部重扫] / [取消]
- 每处理一个图集原子写入 checkpoint（os.replace）

## ImageFile CRUD

```python
# 查询
get_album_images(album_id) → list[dict]        # 按 sort_order 排序
find_duplicate_hashes(hashes) → set[str]       # 全局查重
find_dup_details(hashes) → list[dict]          # 查重详情（含归属图集）

# 写入
add_images_batch(album_id, images) → int       # 批量插入

# 删改
delete_image(file_id) → bool                   # 删单张（图片+缩略图+更新计数）
delete_album_images(album_id) → int            # 删图集所有图片
update_thumb(file_id, thumb_path, status)      # 更新缩略图
update_image_status(file_id, status)           # 0正常/1缺失/2损坏
```

## 扫描器

```python
scan_album_images(folder, name) → dict | None
# 返回: {name, path, fingerprint, image_count, total_size,
#         images: [{filename, path, file_hash, file_size,
#                   width, height, orientation, format}, ...]}

image_thumb_path(album_id, sort_order) → str
# SSD WebP 路径

generate_webp_thumb(src, dst, width=480, quality=80) → bool
# 单张 WebP 缩略图生成

album_thumb_dir(album_id) → str
# 图集缩略图目录路径（删图集用）
```

## 必须遵守的规则

1. 图集代码连 image.db — `get_session("image")`
2. 日志用 `logging.getLogger`，禁止 `print()`
3. 耗时操作用 LongWorker/BatchWorker
4. components/ 不 import ui_qt/ 或 PySide6
