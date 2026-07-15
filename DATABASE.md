# MediaVault V3 — 数据库文档

## 存储位置

| 内容 | 路径 | 硬盘 |
|------|------|------|
| SQLite 数据库 | `D:\ProgramData\MediaVault\video_library.db` | SSD |
| 标签树配置 | `D:\ProgramData\MediaVault\video_library.json` | SSD |
| 封面截图 | `D:\ProgramData\MediaVault\thumbs/<英文标签>/<视频名>.jpg` | SSD |
| 日志文件 | `D:\ProgramData\MediaVault\logs/` | SSD |
| 媒体文件 | `<库目录>/视频/<tag1>/<tag2>/<tag3>/<文件名>` | HDD |

---

## 表结构：videos

```sql
CREATE TABLE videos (
    id           TEXT PRIMARY KEY,          -- v{YYYYMMDDHHMMSS}{0001}
    path         TEXT NOT NULL,             -- 文件在库中的完整路径
    hash         TEXT NOT NULL UNIQUE,      -- 完整 MD5（32位小写），去重唯一键
    quick_hash   TEXT DEFAULT '',           -- 前 4KB 的 MD5，快速预筛
    file_size    INTEGER,                   -- 字节数
    duration_min REAL,                      -- 视频时长（分钟）
    tags         TEXT DEFAULT '[]',         -- JSON 数组 ["喜欢","3D","AI制作","短"]
    tag1         TEXT DEFAULT '',           -- 喜好：喜欢/无感/不喜欢
    tag2         TEXT DEFAULT '',           -- 类型：真人/2D/3D
    tag3         TEXT DEFAULT '',           -- 制作：AI制作/传统CG/实拍/后期特效/VAM
    tag4         TEXT DEFAULT '',           -- 时长：短/长
    thumb        TEXT DEFAULT '',           -- 封面截图完整路径
    added_at     TEXT,                      -- 入库时间 "YYYY-MM-DD HH:MM"
    notes        TEXT DEFAULT ''            -- 备注
);

CREATE INDEX idx_hash  ON videos(hash);
CREATE INDEX idx_qhash ON videos(quick_hash);
CREATE INDEX idx_path  ON videos(path);
CREATE INDEX idx_tag1  ON videos(tag1);
CREATE INDEX idx_tag2  ON videos(tag2);
CREATE INDEX idx_tag3  ON videos(tag3);
```

### 示例记录

| 字段 | 值 |
|------|-----|
| id | `v202607121553400019` |
| path | `F:\媒体管理库\视频\喜欢\3D\AI制作\短\video.mp4` |
| hash | `1a849aecafefa8716f70c44443785d28` |
| file_size | `3431571` |
| duration_min | `2.5` |
| tags | `["喜欢","3D","AI制作","短"]` |
| tag1 | `喜欢` |
| tag2 | `3D` |
| tag3 | `AI制作` |
| tag4 | `短` |
| thumb | `D:\ProgramData\MediaVault\thumbs\like\3d\ai\short\video.jpg` |
| added_at | `2026-07-12 15:53` |

---

## 表结构：albums

```sql
CREATE TABLE albums (
    id           TEXT PRIMARY KEY,          -- a{YYYYMMDDHHMMSS}{0001}
    name         TEXT NOT NULL,             -- 图集名（文件夹名）
    path         TEXT NOT NULL,             -- 库内完整路径
    fingerprint  TEXT NOT NULL,             -- 内容指纹（文件名+大小+数量→MD5），去重用
    image_count  INTEGER DEFAULT 0,         -- 图片数量
    file_size    INTEGER DEFAULT 0,         -- 总字节数
    tags         TEXT DEFAULT '[]',         -- JSON数组 ["喜欢","3D","漫画","短"]
    tag1         TEXT DEFAULT '',           -- 喜欢/无感/垃圾
    tag2         TEXT DEFAULT '',           -- 3D/2D/真人
    tag3         TEXT DEFAULT '',           -- 漫画/写真/...
    tag4         TEXT DEFAULT '',           -- 短/长
    cover        TEXT DEFAULT '',           -- 封面图路径（第一张图）
    added_at     TEXT,                      -- 入库时间 "YYYY-MM-DD HH:MM"
    notes        TEXT DEFAULT ''            -- 备注
);

CREATE INDEX idx_albums_fp   ON albums(fingerprint);
CREATE INDEX idx_albums_tag1 ON albums(tag1);
CREATE INDEX idx_albums_tag2 ON albums(tag2);
CREATE INDEX idx_albums_tag3 ON albums(tag3);
```

### 示例记录

| 字段 | 值 |
|------|-----|
| id | `a202607121553400019` |
| name | `[画集] 某大师作品` |
| path | `F:\媒体管理库\图集\喜欢\3D\漫画\短\a\[画集] 某大师作品` |
| fingerprint | `a1b2c3d4e5f6789012345678901234ab` |
| image_count | `50` |
| file_size | `123456789` |
| tags | `["喜欢","3D","漫画","短"]` |
| tag1 | `喜欢` |
| tag2 | `3D` |
| tag3 | `漫画` |
| tag4 | `短` |
| cover | `F:\媒体管理库\图集\喜欢\3D\漫画\短\a\[画集] 某大师作品\01.jpg` |
| added_at | `2026-07-12 15:53` |

---

## CRUD API

### 初始化

| 函数 | 说明 |
|------|------|
| `setup(data_dir, library_path)` | 配置数据目录（DB/配置/缩略图）和媒体目录（视频文件）。应用启动时调用一次 |
| `init_db()` | 建表 + 索引（幂等）。若旧库在媒体目录下，自动迁移到 DATA_DIR |
| `init_config()` | 复制标签树配置模板到 DATA_DIR（不覆盖已有） |
| `get_config() -> dict` | 读取标签树 + 时长配置 |

### 增（入库引擎 → `core/ingest.py`）

入口函数 `ingest_files(files, dur_config, on_file)`，逐条处理：

| 步骤 | 操作 | 失败处理 |
|------|------|----------|
| ① 校验 | 文件名含 `#?&%` → 跳过，报告 `invalid` | 计数跳过 |
| ② 哈希 | `file_hash()` 完整 MD5 + `quick_hash()` 前 4KB | 失败→报告 `error` |
| ③ 库内查重 | `hashes_exist(fh)` 查 DB | 重复→报告匹配文件名，跳过 |
| ④ 批内查重 | 同批次已见过的 hash | 重复→报告匹配文件名，跳过 |
| ⑤ 截图 | `capture_thumb()` 10% 位置截帧 | 失败不阻断 |
| ⑥ 时长 | `get_video_duration()` fps×frames/60 | 无数据不阻断 |
| ⑦ tag4 | 根据 `duration_config` 判定短/长 | — |
| ⑧ 移动 | `shutil.move()` → `LIBRARY/视频/tag1/tag2/tag3/` | 失败→报告 `error` |
| ⑨ 入库 | `add_one()` INSERT INTO videos | hash 重复→跳过 |

**逐条回调**：`on_file(done, total, info)` — 每条文件处理完即回调：
```python
info = {
    "status": "ok" | "dup" | "invalid" | "error",
    "filename": "video.mp4",
    "match": "重复文件名或None",
    "error": "错误原因或None",
}
```

**底层写入函数**：

| 函数 | 说明 |
|------|------|
| `add_one(path, hash_val, **kw) -> str|None` | 单条入库，返回新 ID。hash 重复返回 None |
| `add_batch(items) -> int` | 批量入库，hash 重复静默跳过，返回成功数 |

### 删

| 函数 | 说明 |
|------|------|
| `delete_one(vid)` | ① 查 thumb 路径 → ② `os.remove(thumb)` 删截图 → ③ `DELETE FROM videos` 删记录。视频文件不删 |
| `delete_batch(vids) -> int` | 同上，批量操作。返回删除数 |

### 改

| 函数 | 说明 |
|------|------|
| `update_one(vid, **kw)` | 更新任意字段。`tags=list` 时自动序列化为 JSON 并同步 tag1~tag4 |
| `update_tags_batch(vids, tags) -> int` | 批量改标签 |

### 查

| 函数 | 说明 |
|------|------|
| `get_one(vid) -> dict|None` | 按 ID 查单条 |
| `get_by_hash(hash_val) -> dict|None` | 按完整 MD5 查单条 |
| `find(page, limit, search, tag1~4, media_type, sort) -> (list, total)` | **统一分页查询**。所有列表页面共用此函数 |
| `hashes_exist(hashes, column) -> set` | 批量查重，返回已存在的 hash 集合 |

**find() 参数**：

| 参数 | 类型 | 说明 |
|------|------|------|
| `page` | int | 页码（1-based） |
| `limit` | int | 每页条数 |
| `search` | str | 文件名关键词模糊搜索 |
| `tag1~tag4` | str | 四级标签精确筛选，空=不限 |
| `media_type` | str | `"video"` / `"image"` / `""` |
| `sort` | str | `"newest"` / `"tag"`(喜好) / `"name"` / `"duration"` / `"size"` |

### 统计

| 函数 | 说明 |
|------|------|
| `stats() -> dict` | `{"total": N, "broken": N, "tags": {"喜好": {"喜欢":1941,...}, ...}}` |

---

## 标签系统

### 标签树（四级）

```
喜好 (tag1):  喜欢 / 无感 / 不喜欢
  └ 类型 (tag2): 真人 / 2D / 3D
      └ 制作 (tag3): AI制作 / 传统CG / 实拍 / 后期特效 / VAM
          └ 时长 (tag4): 短 / 长（自动判定）
```

### 时长判定规则

| 制作方式 | 阈值 | 规则 |
|----------|------|------|
| AI制作 | 3min | duration ≤ 3 → 短, > 3 → 长 |
| 传统CG | 5min | duration ≤ 5 → 短, > 5 → 长 |
| 实拍 | 10min | duration ≤ 10 → 短, > 10 → 长 |
| 后期特效 | 5min | duration ≤ 5 → 短, > 5 → 长 |
| 默认 | 3min | 未知制作方式使用此值 |

### 封面路径映射

中文标签 → 英文路径名：
```
喜欢→like  无感→neutral  不喜欢→dislike
真人→real  2D→2d  3D→3d
AI制作→ai  传统CG→cg  实拍→live  后期特效→vfx  VAM→vam
短→short  长→long
```

示例：`["喜欢","3D","AI制作","短"]` → `D:\ProgramData\MediaVault\thumbs\like\3d\ai\short\video.jpg`
