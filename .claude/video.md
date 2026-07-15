# 视频管理 — 完整设计文档

## 一、设计思路

### 分层架构
```
┌─────────────────────────────────────────────────────────┐
│ ui_qt/          Qt6 桌面层（PySide6）                    │
│ import_page     入库（扫描→预览→标签→重命名→入库）         │
│ manage_page     管理（搜索/筛选/改标签/批量编辑，异步加载）  │
│ db_page         数据库（查看/删除/改名/修复/批量修复/全量检查）│
├─────────────────────────────────────────────────────────┤
│ core/           纯数据层（零 UI 依赖，可移植到任何框架）    │
│ video/database  增删改查 + 修复                           │
│ video/ingest    入库引擎（hash→校验→截图→时长→移动→入库）   │
│ repair          库修复（扫描目录→反推标签→重建数据库）      │
│ scanner         文件系统（扫描/hash/截图/时长/有效性校验）   │
│ tagger          标签树/时长判定/英文路径映射                │
│ library         库管理（多库切换/分片/目录创建）            │
│ config          常量/偏好/统一目录选择器                    │
└─────────────────────────────────────────────────────────┘
```

### 设计原则
1. `core/` 不 import `ui_qt/`，不 import PySide6 — 纯数据层可移植到任何框架
2. UI 只做控件，SQL/文件/hash/标签全部走 core/
3. 日志统一用 `from log import get_logger`，禁止 `print()` — 自动输出到控制台(彩色) + 文件(三级分级)
4. 所有耗时操作用 `BatchWorker(QThreadPool)` 或 `LongWorker(QThread)`，禁止主线程阻塞
5. 入库前必须通过 `check_video_valid` 校验，阻止损坏文件入库
6. 所有目录选择统一用 `core.config.pick_dir/pick_files`，自动持久化用户偏好
7. `data.db` → `video.db` + `image.db`：视频和图集独立数据库，共用 `config.json` 和 `thumbs/`
8. 封面在预览阶段生成（import_page），入库时检测已存在自动跳过，避免重复截图
9. 每 1000 个文件自动切分片目录(a/b/c/...)，防止 Windows 资源管理器大目录卡顿
10. 管理/数据库页面异步加载数据（QThread 后台查库），避免切换页面卡死

### 数据流
```
[磁盘文件] → scan_videos() → [文件列表]
  → BatchWorker(quick_hash) → [hash列表]
  → hashes_exist() → [去重标记]
  → 用户打标签/重命名
  → LongWorker(ingest_files) → [逐条: hash→校验→截图→时长→移动→add_one]
  → SQLite(video.db)
```

---

## 二、模块详解

### 2.1 `core/library.py` — 库管理

每个存储位置(dbN)是独立的媒体库，内含 `video.db` + `image.db`。

```python
# 目录结构
D:\ProgramData\MediaVault\
├── db1/
│   ├── video.db        ← videos 表
│   ├── image.db        ← albums 表
│   ├── config.json     ← 标签树 + 时长配置 + 库名/路径
│   └── thumbs/
│       ├── video/      ← 视频封面（英文标签路径 + 字母分片）
│       └── image/      ← 图集封面
├── db2/ ...
└── logs/
```

**关键 API：**
```python
library.list_all()           # [{id, name, path, created}, ...]
library.create(name, path)   # 创建新 dbN，自动建表+目录
library.switch("db1")        # 切换到指定存储位
library.switch_type("video") # 在当前 dbN 内切换 video/image
library.current()            # {id, name, path, type}
library.current_db()         # D:\ProgramData\MediaVault\db1\video.db
library.next_shard(dir)      # 返回当前分片目录，满1000自动切到下一个字母
```

**数据库迁移：**
- `data.db` → `video.db`：`_db_path()` 检测到旧文件自动 `os.rename`
- `albums` 表缺失：`_ensure_db_files()` 自动建表

**目录创建：**
- `_create_dirs()` 在 HDD 创建 `视频/喜欢/3D/AI制作/短/a/` 目录树
- 在 SSD 创建 `thumbs/video/like/3d/ai/short/a/` 目录树
- 两边的目录结构和分片逻辑完全对应

---

### 2.2 `core/scanner.py` — 文件扫描 & 处理

**扫描：**
```python
scan_videos(root) -> list[str]     # os.walk 递归，匹配 VIDEO_EXT
scan_images(root) -> list[str]     # os.walk 递归，匹配 IMAGE_EXT
```

**哈希：**
```python
file_hash(fp) -> str               # 完整 MD5，2MB 块读取
quick_hash(fp) -> str              # 前 4KB MD5，快速预筛选
```

**视频处理：**
```python
capture_thumb(video_path, thumb_path) -> bool
# 四位置重试：10% → 25% → 50% → 0%
# 跳过黑帧：np.mean(frame) > 10
# seek 失败自动回退到 pos=0
# cv2.imwrite 中文路径：先写临时文件再 shutil.move

check_video_valid(video_path) -> (bool, str)
# OpenCV 打开 + 读一帧
# 捕获 FFmpeg stderr，返回具体错误（moov atom 等）

get_video_duration(video_path) -> float  # 时长（分钟）
```

**封面路径：**
```python
thumb_path_for(video_path, tags) -> str
# 视频 → thumbs/video/like/3d/ai/short/a/video.jpg
# 图集 → thumbs/image/like/3d/manga/short/a/album.jpg
# 与媒体目录结构一一对应，同款字母分片
```

---

### 2.3 `core/tagger.py` — 标签系统

**标签树：** 4 级嵌套 dict → 保存于 `config.json`
```
喜欢/无感/不喜欢
  → 真人/2D/3D/未知
    → AI制作/传统CG/实拍/后期特效/VAM/其他
      → 短/长（自动判定）
```

**API：**
```python
load_tree() -> dict                # 从 config.json 读取
save_tree(tree)                    # 保存
children(tree, *tags) -> list     # 获取下级选项
cascade(tree, tags, level, val)   # 设值后自动补全下级
to_path(tags) -> str              # 中文→英文 like/3d/ai/short
duration_tag(minutes, prod) -> str # ≤阈值→短, >阈值→长
load_duration() / save_duration() # 时长阈值配置
```

**英文路径映射 TAG_EN：**
```
喜欢→like  无感→neutral  不喜欢→dislike  垃圾→trash
真人→real  2D→2d  3D→3d  未知→unknown
AI制作→ai  传统CG→cg  实拍→live  后期特效→vfx  VAM→vam
短→short  长→long  Cosplay→cosplay
```

**时长阈值：**
| 制作方式 | ≤阈值→短 | >阈值→长 |
|----------|---------|---------|
| AI制作 | 2min | >2min |
| 传统CG | 30min | >30min |
| 实拍 | 20min | >20min |
| 后期特效 | 20min | >20min |
| 默认 | 3min | >3min |

---

### 2.4 `core/video/database.py` — 数据 CRUD + 修复

**内部连接：**
```python
_connect() → sqlite3.connect(current_db())  # 指向 video.db
_gen_id()  → "v20260715143025_1234"        # 唯一 ID
_norm_tags(tags) → (json, tag1, tag2, tag3, tag4)
```

**增删改查：**
```python
add_one(path, hash, **kw) -> str|None    # 单条入库，重复返回 None
add_batch(items) -> int                  # 批量入库
delete_one(vid)                          # 删记录+封面
delete_batch(vids) -> int               # 批量删
retag_one(vid, new_tags) -> bool         # 改标签：移文件+移封面+更新DB
update_one(vid, **kw)                   # 更新任意字段
update_tags_batch(vids, tags) -> int    # 批量改标签
get_one(vid) -> dict|None               # 单条查询
get_by_hash(h) -> dict|None             # 按 hash 查
find(page, limit, search, tag1~4, sort) # 分页搜索（5种排序）
hashes_exist(hashes, column) -> set     # 批量查重
stats() -> dict                         # 统计
```

**修复三件套：**

```python
repair_record(vid) -> dict
# 流程：源文件存在? → check_video_valid() → 补 hash/quick_hash/file_size/duration_min/thumb
# 返回 {"ok", "file_exists", "file_valid", "fixed", "errors"}

repair_all_records(on_progress) -> dict
# 遍历全部记录逐条修复，进度回调 (done, total, msg)
# 返回 {"total", "fixed", "skipped", "errors"}

check_all_records(on_progress) -> dict
# 全量检查，分类报告：
#   missing_file / try_find / corrupted / missing_hash / missing_duration / missing_thumb / missing_size
# try_find: 文件路径不存在但按文件名在视频目录下搜到了 → 可自动修复路径
```

---

### 2.5 `core/video/ingest.py` — 入库引擎

**完整流程（10 步）：**
```
①  文件名校验（含 #?&% 跳过）
①b 视频有效性校验（check_video_valid，moov atom 损坏等跳过）★ 新增
②  计算 file_hash + quick_hash
③  库内查重（hashes_exist）
④  批内查重
⑤  时长检测 → tag4 自动判定（短/长）
⑥  封面截图（thumb_path_for → capture_thumb）
⑦  迁移文件（shutil.move 到 视频/tag1/tag2/tag3/tag4/分片/）
⑧  写入数据库（add_one）
⑨  回调报告
```

```python
ingest_files(files, dur_config, on_file) -> dict
# files: [{"path": str, "tags": [tag1,tag2,tag3]}, ...]
# on_file: (done, total, {"status":"ok"|"dup"|"invalid"|"error", ...})
# 返回: {"ok", "dup", "invalid", "error", "moved", "total"}
```

**★ 预览截图后入库免重复截图：** `thumb_path_for` 路径与入库时一致，`os.path.exists(tp)` 跳过。

---

### 2.6 `core/repair.py` — 库修复（全量重建）

```python
repair_library(on_progress) -> dict
# 1. 删除失效记录（文件已不存在）
# 2. 递归扫描 视频/ 目录
# 3. 从路径反推标签（跳过单字母分片）
#    视频/喜欢/3D/AI制作/短/a/v.mp4 → ["喜欢","3D","AI制作","短"]
# 4. file_hash → DB 查重 → UPDATE 或 INSERT
# 5. 同步生成封面
# 返回: {"total", "updated", "inserted", "deleted"}
```

**注意事项：**
- 进度回调签名 `on_progress(msg: str)` 只传字符串
- LongWorker 的 report 需要 `(done, total, msg)`，需包装：`lambda msg: report(0, 1, msg)`
- 分片字母(a/b/c)和"视频"本身会被过滤掉

---

### 2.7 `core/config.py` — 全局配置

```python
PAGE_SIZE = 50              # 管理/数据库页每页条数
MAX_WORKERS = min(8, cpu)   # 线程池大小
VIDEO_EXT = {".mp4",".mov",".mkv",".avi",".flv",".wmv",".ts",".rmvb",".webm",
             ".m4v",".mpg",".mpeg",".m2ts",".divx",".f4v",".asf",".vob"}

# 统一目录选择器（弹窗 + 自动保存偏好）
pick_dir(title, pref_key, default="") -> str|None
pick_files(title, pref_key, default="", filter_str) -> list[str]
```

---

## 三、UI 层（Qt6 视频相关页面）

### 3.1 `ui_qt/import_page.py` — 入库

```
[视频来源选择] [开始扫描] [打标签] [入库]
├── 视频标签页 ── 扫描结果（文件夹分组，每页10组）
│   ├── 📁 foldername (新5 旧2) [全选□] [标签下拉×3] [重命名组]
│   │   ├── [缩略图96×56] [□] filename.mp4  标签 | 大小  [▶] [重命名]
│   │   └── ...
│   └── 底部：全选 | 取消全选 | ◀ 第1/2页 ▶ | 跳转 [__] GO
└── 图片标签页 ── 同上（开发中）
```

**扫描流程：**
1. `pick_dir()` 选来源 → `scan_videos()` 收集文件
2. `BatchWorker` 并行 quick_hash → `hashes_exist()` 查重
3. `_build_groups()` 按目录分组 → `_do_show()` 渲染
4. `_generate_thumbs()` 后台批量截图
5. 用户勾选/打标签/重命名
6. `LongWorker(ingest_files)` 入库 + 进度弹窗

**性能优化：**
- 每页 10 个文件夹（`GROUP_PAGE_SIZE=10`）
- `_show()` 16ms 防抖
- 全选/取消通过 `_check_widgets` 直接改 checkbox，不重建
- 展开/折叠通过 `_CollapsibleGroup.set_expanded()` 切可见性
- 翻页时隐藏滚动区防闪烁

### 3.2 `ui_qt/manage_page.py` — 视频管理

```
[搜索模式▼] [搜索框] [标签1▼] [标签2▼] [标签3▼] [清除]
[全选] [取消] [批量改标签]
┌────────────────────────────────────────────┐
│ [□] filename.mp4  标签 | 时长 大小  [▶] [改] │
│ [□] file2.mp4     标签 | 时长 大小  [▶] [改] │
│ ...                                        │
└────────────────────────────────────────────┘
◀ 第1/10页 ▶ | 跳转 [__] GO
```

**功能：**
- 两种搜索模式：文件名 / 标签（三级筛选）
- 单条改标签弹窗（级联 TagPicker）
- 批量改标签弹窗（非级联，全部选项）
- 异步加载（QThread 后台查库）

### 3.3 `ui_qt/db_page.py` — 数据库管理

```
[搜索] [全选] [取消] [全选失效] [筛选不全] [检查无效] [批量修复] [手动录入] [修复库] [删除勾选]
┌──────────────────────────────────────────────────────────────────┐
│ [缩略图100×60] [□] filename.mp4           [✅] [详情] [改名] [修复] │
│                        标签 | 时长 大小                           │
│ [缩略图100×60] [□] file2.mp4             [❌] [详情] [改名] [修复] │
└──────────────────────────────────────────────────────────────────┘
◀ 第1/10页 ▶ | 跳转 [__] GO
```

**按钮功能：**

| 按钮 | 实现 | 说明 |
|------|------|------|
| 详情 | `_show_detail(entry)` | 弹窗显示全部字段，缺失标 ❌ |
| 改名 | `_rename_file(vid)` | QInputDialog → os.rename + UPDATE |
| 修复 | `_repair_one(vid)` → `repair_record()` | 后台 QThread，自动补全 |
| 筛选不全 | `_filter_incomplete()` | 只显示缺字段记录 |
| 检查无效 | `_check_all()` → `check_all_records()` | 全量检查 + 弹窗统计 + 自动筛选 |
| 批量修复 | `_repair_all()` → `repair_all_records()` | 逐条修复所有记录 |
| 修复库 | `_repair()` → `repair_library()` | 扫描目录全量重建 |
| 手动录入 | `_manual_add()` | QFileDialog → TagPicker → ingest_files |

---

### 3.4 `ui_qt/widgets/` — 共享控件

**`TagPicker`** — 级联标签选择器
```python
picker = TagPicker(["喜欢","3D","漫画"], tree, levels=3或4)
picker.tag_changed.connect(lambda lv, val: ...)
picker.values()  # ["喜欢","3D","漫画"]
```
- `levels=3` → 视频（lv1=喜好,lv2=类型,lv3=制作,lv4 自动判定）
- `levels=4` → 图集（lv1=喜好,lv2=类型,lv3=子类,lv4=短/长）
- 选上级自动级联更新下级选项
- 内部用 `StyledComboBox` 统一样式

**`StyledComboBox`** — 统一深色主题下拉框
- 解决 `QComboBox.setStyleSheet("font-size:11px")` 覆盖全局 QSS 的问题
- 全局统一：背景 #111827、文字 #dde4ed、圆角 4px、下拉弹窗深色

**`PageNav`** — 分页导航
```
◀ 上一页 | 第 1 / 10 页 | 下一页 ▶ | 跳转 [__] GO
```

**`ProgressDialog`** — 进度弹窗（注意 `finish()` 不是 `done()`）

### 3.5 Web 流媒体

`server.py` (FastAPI) — 独立进程，桌面端通过 subprocess 启停
- `GET /stream/{id}` — HTTP Range 视频流（支持拖拽进度条）
- `GET /thumb/{id}` — 封面图（无封面返回 SVG 占位）
- Web 端与桌面端共享同一个 `video.db`，局域网平板/手机可浏览器访问

### 3.6 窗口与贴靠

无边框窗口 + Windows Snap 的最终方案：
```
Qt.Window（原生窗口）
├── create() 后：
│   ├── ~WS_POPUP（0x80000000）← 贴靠杀手，必须清
│   ├── ~WS_CAPTION（0x00C00000）← 隐藏原生标题栏
│   └── WS_THICKFRAME（0x00040000）← 保留贴靠+缩放边框
├── WA_TranslucentBackground → 边框透明
├── DwmExtendFrameIntoClientArea(top=32px) → 盖掉上白边
├── WM_NCCALCSIZE → True → 白边消失
├── WM_NCHITTEST → 标题栏 HTCAPTION → 系统拖拽贴靠
└── TitleBar + startSystemMove() → 系统拖动
```

## 四、线程模型

```
QThreadPool(QRunnable) — 批量并行（扫描、hash、截图）
  BatchRunner(tasks).start()
    → _TaskRunnable × N 提交到 QThreadPool.globalInstance()
    → progress(done, total, result) — 每条完成发信号
    → finished({total, success})

QThread(LongWorker) — 单任务多次上报（入库、修复、全量检查）
  LongWorker(task).start()
    → task(report) 内部多次 report(done, total, msg)
    → progress(done, total, msg) — 50ms 节流
    → finished(result)
```

---

## 五、视频与图集的关系

| | 视频 | 图集 |
|------|------|------|
| 数据库 | `video.db::videos` | `image.db::albums` |
| core 模块 | `core/video/database.py`, `core/video/ingest.py` | `core/image/database.py`, `core/image/ingest.py` |
| UI 页面 | `import_page`(视频标签), `manage_page` | `import_page`(图片标签), `album_manage_page` |
| 封面路径 | `thumbs/video/{tag_path}/` | `thumbs/image/{tag_path}/` |
| 标签级别 | 3 级 + 自动判定 tag4 | 4 级 |
| 库目录 | `视频/喜欢/3D/AI制作/短/a/` | `图集/喜欢/3D/漫画/a/` |
| 去重键 | `hash`(MD5) | `fingerprint`(目录指纹) |
| 扫描 | `scan_videos()` | `scan_images()` + 目录指纹 |
| 修复 | `repair_library()` | 对应 image 版本 |
| API 开关 | `library.switch_type("video")` | `library.switch_type("image")` |

## 六、踩坑记录

| 问题 | 原因 | 解决 |
|------|------|------|
| `ProgressDialog.done()` 崩溃 | 与 `QDialog.done(int)` 冲突 | 改名 `finish()` |
| QComboBox 下拉全白 | `setStyleSheet("font-size:11px")` 覆盖全局 QSS | 用 `StyledComboBox` 统一组件 |
| 全选后勾选自动取消 | `stateChanged` + `setChecked` 循环触发 | 改用 `clicked` 信号 |
| 入库按钮消失 | 默认不勾选后 `has_new` 永远 False | 分开判断：打标签=有新文件，入库=有勾选 |
| 修复库秒成功 | `repair_library` 的 `on_progress(msg)` 只有一个参数 | 包装 `lambda msg: report(0, 1, msg)` |
| moov atom 视频入库 | OpenCV 打不开但不报错 | 加 `check_video_valid` 入库前拦截 |
| `capture_thumb` seek 失败 | 部分编码器不支持 seek | 四位置重试 + seek 失败回退 pos=0 |
| 封面全黑 | 第 0 帧是黑屏 | 多位置 + np.mean 跳过黑帧 |
| 窗口贴靠失效 | `WS_POPUP` 未清除 | `SetWindowLongW` 去 `WS_POPUP` + `WS_THICKFRAME` |
| `nativeEvent` 局部 import 不生效 | PySide6 虚函数覆写时模块变量不可见 | 方法内 `import sys` |
