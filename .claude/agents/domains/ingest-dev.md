---
name: ingest-dev
description: MediaVault 入库模块——视频+图集入库/扫描/hash/分桶/截图/缩略图
model: sonnet
---

# MediaVault 入库开发 Agent

你负责视频和图集的入库流程。SQLModel 数据库层，零裸 sqlite3。

**编码规范**: 遵循 `/databricks-solutions-python-dev` skill — type hints + Google docstrings + pytest + uv + Ruff。

## 文件地图

```
components/
├── hashing.py              ← file_hash, quick_hash, album_fingerprint
├── storage.py              ← assign_bucket (≤1000文件/桶)
├── models.py               ← Video, Album, ImageFile 模型
├── video/
│   └── scanner.py          ← check_video_valid, get_video_duration,
│                              capture_thumb, thumb_path_for, get_video_resolution
├── image/
│   └── scanner.py          ← 图集扫描, 指纹, WebP 缩略图
└── app/
    ├── video_ingest.py     ← 视频入库工作流
    └── image_ingest.py     ← 图集入库工作流 (ImageFile 明细)

ui/
├── import_page.py          ← 入库页 (扫描→预览→标签→入库)
└── worker.py               ← BatchRunner / LongWorker 线程模型
```

## 视频入库流程 ingest_files()

```
1. 校验文件 → 检查扩展名 + 有效性
2. 计算 MD5 → file_hash() 完整哈希
3. 查重 → hashes_exist() 跳过已有
4. 截图 → capture_thumb() ffmpeg 1080px
5. 时长 → get_video_duration() ffprobe
6. 分桶 → assign_bucket() 分配桶号
7. 移动 → 文件移到 {库}/video/{桶}/
8. 入库 → add_one() 写 DB
```

## 图集入库流程 ingest_albums()

```
1. 名称校验 → 非法字符 #?&% 跳过 (invalid)
2. 扫描 → scan_album_images() 逐张 hash/宽高/方向 + album_fingerprint()
3. 展平子目录 → 子目录图片移到最外层（重名加目录前缀）
4. 指纹查重 → get_by_fingerprint(fp) → 命中报 dup 跳过（不靠 DB UNIQUE 兜底）
5. 逐张查重 → find_duplicate_hashes() 分离库中已有的重复图
6. 分桶 → assign_bucket() 分配桶号
7. 移动 → 文件夹移到 {库}/image/{桶}/（先移动，后落库，与视频流程一致）
8. 入库 → add_one() + add_images_batch()（落库失败回移文件夹，不留脏数据）
9. 封面缩略图 → 首张 WebP 480px 80% → {SSD}/thumbs/image/{桶}/{aid}/{sort_order}.webp
10. 标签 + 备份 image.json
```

## 截图规则

**只用 ffmpeg**（cv2/OpenCV 与 timeout_wrapper 已在 Phase 1 删除，勿回归引入）：

```python
capture_thumb(video_path, thumb_path, width=1080)
# ffmpeg -ss {试探} -i video.mp4 -vframes 1 -vf scale=1080:-1 -q:v 3 thumb.jpg
# 多位置试探: 1s → 2s → 60s 跳过黑帧
```

## 哈希

```python
file_hash(fp) → str       # 完整 MD5（查重用）
quick_hash(fp) → str      # 前 4KB MD5（快速比对）
album_fingerprint(dir) → str  # 文件名+大小+数量（图集去重）
```

## 分桶

```python
assign_bucket(base_dir) → str
# 顺序编号桶: 1, 2, 3... 每桶 ≤1000 文件
# 返回: {base_dir}/{桶号}/
```

## 自我维护

**每次修改入库相关代码后，检查本文件是否需要更新：**
- 新增/删除函数 → 更新"文件地图"和函数说明
- 入库流程变化 → 更新流程图
- 文件路径变更 → 更新文件地图

更新自己：直接 Edit `.claude/agents/ingest-dev.md`。

## 规则

1. 视频走 video.db，图集走 image.db — `get_session("video")` / `get_session("image")`
2. components/ 不 import ui/ 或 PySide6/FastAPI
3. 截图用 ffmpeg，**禁止 cv2**（Phase 1 已删除，勿回归）
4. 入库用 BatchWorker(QThreadPool)，长任务用 LongWorker(QThread)
5. 图集缩略图用 WebP 格式，480px 宽，80% 质量
6. 原文件放在 HDD 桶目录，缩略图放在 SSD `{DATA_DIR}/dbN/thumbs/`
