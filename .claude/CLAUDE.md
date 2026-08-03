# MediaVault — 媒体库管理 V3

## 画廊标题追踪方案（2026-07-17）

**核心思路：图片URL自带图集ID，直接从URL提取，不做任何计数或分隔线。**

```
图片URL格式: /album_img/{aid}/{index}
                   ↓
          从URL正则提取 aid
                   ↓
          查 albumInfo[aid] → {name, total}
                   ↓
          更新顶栏标题
```

**实现（`album_gallery.html`）：**
```javascript
// albumInfo = {aid: {name, total}}  ← 加载图集时注册
// 滚动时：找屏幕上第一个可见图片 → 从src提取aid → 查albumInfo → 更新标题
var all = G.querySelectorAll('img');
for (var j = 0; j < all.length; j++) {
    var r = all[j].getBoundingClientRect();
    if (r.bottom > 0 && r.top < window.innerHeight) {
        var m = all[j].src.match(/\/album_img\/([^\/]+)\//);
        if (m) { var a = albumInfo[m[1]]; /* 更新标题 */ }
        break;
    }
}
```

**优点：**
- 零误差：aid直接来自图片路径，不依赖计数/范围表/分隔线
- 极简：不需要维护任何额外的数据结构（范围表、分隔线div、计数器）
- 上下翻都精准：第一个可见图片自然反映当前浏览位置

**过去踩过的坑（均已废弃）：**
- ❌ 分隔线div + getBoundingClientRect → 阈值不准，边界模糊
- ❌ 范围表 from/to + 数上方图片 → 计数偏移动态加载不同步
- ❌ 滑动窗口 + 删旧图 → 太复杂，边界情况多

# MediaVault — 媒体库管理 V3

## 项目定位
本地视频+图集管理工具，桌面入库 + Web 浏览。SQLite + 文件系统，媒体不离开硬盘。
Web 服务局域网内手机/平板/电脑均可浏览器访问。

## 数据存储

```
D:\ProgramData\MediaVault\          ← SSD
├── db1/                            ← 库1
│   ├── video.db
│   ├── image.db
│   ├── config.json
│   ├── prefs.json                  ← 按库隔离的偏好
│   ├── favorites.db                ← 按库隔离的收藏
│   ├── ios_cache/                  ← iOS 转码缓存
│   └── thumbs/
├── db2/                            ← 库2（完全独立）
└── logs/

<库目录>\                            ← HDD (桶目录, 每桶≤1000文件)
├── video/a/*.mp4  video/b/*.mp4  ...
├── image/a/[图集名]/  image/b/[图集名]/  ...
└── recycling_station/              ← 删库不删文件，移入回收站
    ├── video/
    └── image/
```

## 架构

```
components/ (纯数据层，零 UI 依赖)     ui/ (PySide6 控件层)
──────────────────────────────────    ──────────────────────────
models.py       SQLModel 表定义        main_window.py     主窗口(NAV 5项)
library.py     库管理/切换/初始化       import_page.py     入库(视频+图集)
config.py      偏好(按库隔离)/选目录    media_page.py      ★媒体管理(三合一)
tagger.py      标签CRUD+时长判定        db_page.py         数据库(查看/修复/录入/删除)
tag_manager.py 标签持久化              server_page.py     Web服务
hashing.py     MD5/fingerprint         settings_dialog    设置弹窗
storage.py     分桶分配                preprocess/        预处理工具
transcode.py   ffmpeg封装+编码探测     widgets/            共享组件
backup.py      JSON备份               ├── selection_bar   勾选模块(全选/CheckCell)
utils.py       纯逻辑工具(跨层复用)     ├── series_dialog   系列管理弹窗
database/                             ├── page_nav        分页导航
  session.py   双engine+get_session    ├── tag_picker      标签选择器
  video.py     视频+系列CRUD           ├── confirm_dialog  确认弹窗
  image.py     图集+系列CRUD           ├── progress_dialog 进度弹窗
  series.py    系列兼容适配层           ├── controls        StyledComboBox/outline_button
fileops/       文件操作                ├── labels          统一Label工厂
  __init__.py  safe_move/folder       ├── dialog_helpers  对话框辅助(setup/按钮行)
  rename.py    rename_media           ├── utils            SearchDebouncer+重导出
video/scanner.py 扫描/截图/时长/分辨率  ├── batch_rename_dialog  批量重命名弹窗
image/scanner.py 扫描/指纹/WebP缩略图  ├── rename_file_dialog   单文件重命名弹窗
app/                  ← 应用层编排      └── repair_options_dialog 修复选项弹窗
  video_ingest.py    视频入库工作流    worker.py          QThread线程池
  image_ingest.py    图集入库工作流    styles.py          色板+QSS
  video_repair.py    视频修复（断点续扫） title_bar.py       自定义标题栏
  image_repair.py    图集修复（断点续扫，以DB为准）

入口: main_qt.py    Web服务: server.py (FastAPI + Jinja2 + SQLModel)
[旧] manage_page.py — 已被 media_page 替代，仅供 main.py (旧 Flet 入口) 使用
```

## 设计原则
1. `components/` 不 import `ui/`，不 import `PySide6`/`FastAPI`——完全可移植到任何框架
2. `ui/` 只做控件，SQL/文件/hash/标签全部走 `components/`
3. **数据库层统一 SQLModel** — 模型定义在 `models.py`，查询用 `select()/.where()`，session 走 `get_session()`
4. **应用层在 `app/`** — 入库/修复等工作流编排不放 `video/` `image/` 目录
5. 日志统一用 `logging.getLogger`，禁止 `print()`
6. 文件操作走 `components/fileops/`
7. **线程模型**: 批量任务用 `BatchWorker(QThreadPool)`，长任务用 `LongWorker(QThread)`
8. **库隔离**: prefs.json / favorites.db 按 `dbN/` 存储
9. **存储分离**: HDD 原始文件 ←→ SSD 数据库+缩略图，浏览不碰 HDD
10. **图集图片逐张追踪**: `image_file` 表记录每张图的 hash/宽高/方向/缩略图状态
11. **UI分页查询**: 列表页必须用 `find(page, limit=100, search=kw)` SQL分页，禁止 `limit=999999` 全量加载
12. **回收站策略**: 删除操作移原文件到 `recycling_station/`，附属文件(缩略图/HLS/缓存)直接删
13. **系列管理**: 视频和图集各自独立的 series 表，FK 约束，删除前手动清子表
14. **Widget 抽离**: 弹窗/工厂函数/工具类超过 2 处重复即抽到 `ui/widgets/`，纯逻辑放 `components/utils.py`
15. **import 规范**: `ui/` 层统一从 `ui.widgets.utils` import 纯逻辑（它重导出 `components.utils`），无需同时 import 两个模块

## 窗口与贴靠（Windows Snap）
- 使用 `Qt.Window`（原生窗口），**不用** `FramelessWindowHint`
- `create()` 后通过 `SetWindowLongW` 去掉 `WS_POPUP`（贴靠杀手）和 `WS_CAPTION`（隐藏原生标题栏），保留 `WS_THICKFRAME`（贴靠+缩放）
- `WA_TranslucentBackground` + `DwmExtendFrameIntoClientArea(top=32px)` 透明化边框
- `WM_NCCALCSIZE` → `True` 去掉顶部白边
- `WM_NCHITTEST` → 标题栏空白返回 `HTCAPTION`，按钮区域不拦截
- 自定义 `TitleBar` + `startSystemMove()` 实现拖动贴靠
- 最小化/最大化/关闭按钮通过 `TitleBar` 的 `QPushButton` + Signal 实现

## components/ 模块 API 快速参考

### library.py — 库管理
```python
library.list_all()                    # [{id, name, path, created}, ...]
library.create("库名", "G:/media")    # 创建新库，自动分配 dbN
library.switch("db1")                 # 切换库
library.current()                     # {id, name, path, type}
library.current_path() / current_db() / current_id()
SHARD_SIZE = 1000                     # 分片文件数上限
```

### database/video.py — 视频 CRUD (SQLModel)
```python
add_one(path, md5_val, **kw) -> str|None
add_batch(items) -> int
delete_one(vid) / delete_batch(vids)
update_one(vid, **kw) / update_tags_batch(vids, tags)
get_one(vid) / get_by_md5(md5)
hashes_exist(md5_values) -> set
repair_record(vid, on_step) -> dict
repair_all_records(on_progress) -> dict
check_all_records(on_progress) -> dict
stats() -> dict
_resolution_tag(w, h) -> str  # "4K"/"1080p"/"720p"/"SD"
```

### database/image.py — 图集 CRUD + ImageFile CRUD (SQLModel)
```python
# albums
add_one(path, name, fingerprint, **kw) -> str|None
get_album(aid) / get_by_fingerprint(fp)
find_albums(page, limit, search, tags, sort) -> (list, total)
delete_one(aid) / delete_albums_batch(aids)
update_one(aid, **kw) / update_album_tags(aid, tags)
album_stats() -> dict

# image_file
add_images_batch(album_id, images) -> int
get_album_images(album_id) -> list[dict]
find_duplicate_hashes(hashes) -> set[str]
find_dup_details(hashes) -> list[dict]  # 重复详情含归属图集
delete_image(file_id) -> bool           # 删单张+缩略图+更新计数
delete_album_images(album_id) -> int    # 删图集全部图片
update_thumb(file_id, path, status)
update_image_status(file_id, status)
```

### database/series.py — 系列 CRUD (SQLModel)
```python
add_video_to_series / add_album_to_series / add_batch_to_series
get_series_items / list_all_series / get_item_series
search_items / update_sort / reorder_series
rename_series / remove_from_series / delete_series
```

### transcode.py — ffmpeg 封装
```python
probe(filepath) -> dict  # vcodec/acodec/width/height/bitrate/has_audio/has_subtitle/rotate/stream_count
transcode_to_mp4(src, dst) -> str|None
is_browser_compatible(vcodec, acodec, ext) -> bool
```

### app/ — 应用层工作流
```python
from components.app import ingest_files, ingest_albums, video_repair, image_repair
# ingest_files(files, dur_config, on_file) -> {ok, dup, invalid, error, moved, total}
# ingest_albums(albums, on_album) -> {ok, dup, invalid, error, total}
# video_repair(on_progress, resume=True) -> dict
# image_repair(on_progress, resume=True) -> dict  # 以DB为准，支持断点续扫
```

### tagger.py — 标签 (SQLModel)
```python
tag_create / tag_find_or_create / tag_get / tag_list / tag_search / tag_update / tag_delete
get_tags_for_video(md5) / set_tags_for_video(md5, names)
get_tags_for_album(fp) / set_tags_for_album(fp, names)
tag_usage_stats() / merge_tags(old_name, new_name)
duration_tag(minutes, production) -> str
load_duration() / save_duration(config)
image_scale_tag(count, category) -> str
```

### video/ingest.py — 视频入库引擎
```python
ingest_files(files, dur_config, on_file) -> dict
# files: [{"path": "D:/v.mp4", "tags": ["喜欢","3D","AI制作"]}, ...]
# on_file(done, total, {"status":"ok"|"dup"|"invalid"|"error", ...})
# 返回 {ok, dup, invalid, error, moved, total}
# 流程: 校验→hash→查重→截图→时长→分桶→移动→入库
```

### video/repair.py & image/repair.py — 库修复
```python
repair_library(on_progress) -> dict
# 流程: 删失效记录→查重去重→扫描文件→hash/fp匹配→更新/入库→补缩略图
# 返回 {total, updated, inserted, deleted, dup_deleted, errors}
```

### hashing.py — 哈希
```python
file_hash(fp) / quick_hash(fp)       # 文件 MD5 / 前4KB MD5
album_fingerprint(folder) -> str     # 图集内容指纹(文件名+大小+数量)
dir_fingerprint(dp) -> str           # 目录指纹
```

### config.py — 偏好(按库隔离) + 目录选择器
```python
PAGE_SIZE = 100 / MAX_WORKERS = min(8, cpu_count)
VIDEO_EXT / IMAGE_EXT

load_prefs() -> dict   # 读当前库 dbN/prefs.json，不存在时读模板
save_pref(key, value)  # 写当前库，未开库不写（保护模板）
get_pref(key, default)
init_library_prefs(lid)  # 新建库时从模板拷贝

pick_dir(title, pref_key, default="") -> str|None
pick_files(title, pref_key, default="", filter_str) -> list[str]
```

## 线程模型

```
Flet 旧版: TaskRunner(daemon Thread) → ThreadPoolExecutor → asyncio → page.update()
Qt6 新版:  QThreadPool(QRunnable) + QThread → pyqtSignal(QueuedConnection) → slot(UI)
```

### ui/worker.py
```python
# 批量并行任务（QThreadPool + QRunnable + QMutex）
runner = BatchRunner(tasks)
runner.progress.connect(on_progress)
runner.finished.connect(on_done)
runner.start()

# 长任务（QThread，内部 report() 多次上报进度）
worker = LongWorker(task_fn)
worker.signals.progress.connect(on_progress)
worker.signals.finished.connect(on_done)
worker.start()
```
- 信号节流 50ms，避免 UI 事件队列溢出
- `BatchWorker` 是 `BatchRunner` 的别名，兼容旧代码
- `LongWorker.signals` 在 `__init__` 创建，`start()` 前可连接

### restart_worker — 安全替换旧 Worker
```python
from ui.worker import restart_worker

restart_worker(holder=self, attr="_worker", task_fn=task,
               on_progress=cb1, on_finished=cb2, on_error=cb3)
# 自动: 断开旧worker信号 → quit+wait → 创建LongWorker → 连接信号 → QTimer延迟启动
```
替代 import_page / db_page 中 6+ 处重复的 worker 重启样板代码。

### components/utils.py — 跨层纯逻辑工具
```python
from components.utils import safe_startfile, hex_to_rgba, extract_episode, paginate

safe_startfile(path)              # 安全打开文件/文件夹，OSError 静默忽略
hex_to_rgba("#60a5fa", 0.5)       # "#RRGGBB" → "rgba(r, g, b, alpha)"
extract_episode(name)              # "第03集-开场.mp4" → (3, "-开场.mp4")  支持中文数字
paginate(items, page, page_size)   # 分页切片 → (sliced, total_pages)
```

### ui/widgets/utils.py — Qt 工具 + 重导出
```python
from ui.widgets.utils import SearchDebouncer

debouncer = SearchDebouncer(callback, delay=200, parent=self)
search_field.textChanged.connect(lambda: self._debouncer.trigger())
# 替代 2 处重复的 QTimer + setSingleShot + setInterval 搜索防抖
```

### ui/widgets/labels.py — 统一 Label 工厂
```python
from ui.widgets.labels import page_title, section_title, status_label, muted_label, section_header

page_title("媒体管理", C["scene_video"])   # 22px bold 场景色标题
section_title("入库选项")                  # 15px bold 分组标题
status_label("就绪")                       # 12px muted 状态文字
muted_label("提示信息")                    # 12px 次要说明
section_header("── 或使用规则 ──")          # 居中分隔文字
```

### ui/widgets/dialog_helpers.py — 对话框辅助
```python
from ui.widgets.dialog_helpers import setup_dialog, dialog_button_row

setup_dialog(dlg, "批量重命名", 640)  # 标题+背景色+去问号按钮
btn_row = dialog_button_row(cancel_text="取消", confirm_text="确定",
                            confirm_danger=True, on_confirm=lambda: dlg.accept())
```

### ui/widgets/controls.py — 新增按钮工厂
```python
from ui.widgets.controls import outline_button, icon_text_button

outline_button("播放", accent_color=C["scene_video"])   # 透明边框紧凑按钮
outline_button("改", small=True)                        # 更紧凑版(3px 8px)
icon_text_button("▶", "预览")                           # emoji+文字 透明按钮
```

## ui/ 文件结构

```
ui/
├── styles.py              # C 色板 + QSS 全局样式表
├── worker.py              # BatchRunner / LongWorker / restart_worker
├── title_bar.py           # 自定义标题栏 (Logo/标题/─/□/✕)
├── main_window.py         # MainWindow (侧边栏 + QStackedWidget + 窗口样式)
├── import_page.py         # 入库 (扫描→预览截图→标签→重命名→入库)
├── manage_page.py         # 管理 (搜索/筛选/改标签/批量编辑，异步加载)
├── db_page.py             # 数据库 (查看/删除/修复/手动录入，异步加载)
├── server_page.py         # Web 服务 (启停 FastAPI)
├── settings_dialog.py     # 设置弹窗 (库管理 + 时长阈值 + 服务密码)
├── widgets/
│   ├── page_nav.py            # 分页导航 (◀上一页 第1/10页 下一页▶ 跳转 GO)
│   ├── confirm_dialog.py      # 确认弹窗 (show_confirm)
│   ├── tag_picker.py          # 三级级联标签选择器
│   ├── progress_dialog.py     # 进度弹窗
│   ├── log_viewer.py          # 日志查看器 (筛选 + 自动刷新)
│   ├── controls.py            # StyledComboBox / outline_button / icon_text_button
│   ├── labels.py              # 统一 Label 工厂 (page_title / status_label 等)
│   ├── dialog_helpers.py      # 对话框辅助 (setup_dialog / dialog_button_row)
│   ├── utils.py               # SearchDebouncer + 重导出 components.utils
│   ├── batch_rename_dialog.py # 批量重命名弹窗 (从 import_page 抽离)
│   ├── rename_file_dialog.py  # 单文件重命名弹窗 (从 import_page 抽离)
│   └── repair_options_dialog.py # 修复选项弹窗 (从 db_page 抽离)
└── preprocess/
    ├── password.py         # 密码管理 (CRUD, 持久化到 passwords.json)
    ├── archive.py          # 批量解压 (7z/Bandizip/WinRAR 子进程调用)
    ├── junk.py             # 垃圾清理 (智能发现/重复目录/手动选取)
    └── renamer.py          # 批量重命名 (5规则 + 实时预览)
```

## 数据目录

```
D:\ProgramData\MediaVault\           ← SSD
├── libraries.json                   ← 注册表 {name: {path, created}}
├── db1/
│   ├── video.db / image.db          ← SQLite (SQLModel)
│   ├── config.json                  ← 时长/张数阈值配置
│   ├── prefs.json / favorites.db    ← 按库隔离
│   └── thumbs/
│       ├── video/                   ← 视频封面
│       └── image/                   ← WebP缩略图 {bucket}/{album_id}/{sort_order}.webp
├── db2/ ...
└── logs/

<用户选择的库目录>\                   ← HDD (桶目录, 每桶≤1000)
├── video/a/  video/b/  ...
└── image/a/  image/b/  ...
```

## 标签系统

v3 扁平多对多标签，无层级。tag 表 + video_tag/album_tag 中间表。

**预设标签**: 喜欢/无感/不喜欢/垃圾, 真人/2D/3D, AI制作/传统CG/实拍/后期特效/VAM, 漫画/写真/cosplay, 横屏/竖屏

**自动标签**（入库时追加）:
- 编码: h264/hevc/aac/mp3...
- 分辨率: 4K/2K/1080p/720p/SD
- 特征: 旋转90度/270度, 多音轨, 内嵌字幕, 无音频

**时长阈值**: AI制作≤2min→短  传统CG≤30min→短  实拍≤20min→短  后期特效≤20min→短
**张数阈值**: 漫画≤50张→短  写真≤80张→短  cosplay≤30张→短

## 数据库表

**video.db** — videos / tag / video_tag / series / series_item
**image.db** — albums / tag / album_tag / image_file / series / series_item

### videos 表

| 列 | 类型 | 说明 |
|----|------|------|
| id | TEXT PK | v{YYYYMMDDHHMMSS}{序号} |
| md5 | TEXT UNIQUE | 完整MD5(去重键) |
| path, file_size, duration_min | | 基本信息 |
| **vcodec, acodec** | TEXT | 视频/音频编码(h264/aac...) |
| **width, height** | INT | 分辨率 |
| **bitrate** | INT | 码率(bps) |
| **has_audio, has_subtitle** | INT | 0/1 |
| **rotate** | INT | 旋转角度(0/90/180/270) |
| **video/audio/subtitle_stream_count** | INT | 流数量 |
| thumb, added_at, notes, favorite | | 其他 |

### albums 表

| 列 | 类型 | 说明 |
|----|------|------|
| id | TEXT PK | a{YYYYMMDDHHMMSS}{序号} |
| name, path, fingerprint(unique) | | 基本信息 |
| image_count, file_size | | 缓存值 |
| **cover_image_id** | INT | → image_file.id（封面图） |
| cover | TEXT | 旧封面路径（fallback） |

### image_file 表（新增）

| 列 | 类型 | 说明 |
|----|------|------|
| id | INT PK auto | |
| album_id | TEXT FK→albums.id | 归属图集 |
| filename, file_hash(index) | | 文件名 + MD5 全局查重 |
| file_size, width, height, orientation | | 元数据 |
| format | TEXT | jpg/png/webp... |
| thumb_path | TEXT | SSD WebP 缩略图路径 |
| thumb_status | INT | 0待生成/1成功/-1失败 |
| image_status | INT | 0正常/1缺失/2损坏 |
| sort_order | INT | 图集内排序 |

**注意**：`_enrich_media` 需要统一字段名 `r["hash"] = r.get("md5", "")`，模板和 JS 用 `media.hash`。

### 缩略图存储

```
SSD: D:\ProgramData\MediaVault\dbN\thumbs\image\{bucket}/{album_id}/{sort_order:03d}.webp
桶: 每桶最多 999 个图集子目录
格式: WebP, 480px 宽, 80% 质量
```

## iOS 视频兼容

iPad/iPhone Safari 视频限制：
- 编码必须 H.264+AAC（H.265/10-bit/MP3/AC3 不认）
- moov atom 在末尾的视频无法流播
- 媒体缓冲区 ~20MB（系统硬限制，无法修改）

**解决方案**：`/stream_ios/{vid}` — ffmpeg 实时转码 + 缓存：
```python
ffmpeg -i src -c:v libx264 -preset ultrafast -crf 23 -c:a aac -b:a 128k -movflags +faststart output
```
前端 JS 检测 iPad 自动走转码流，其他设备走 `/stream/{vid}`。

## Web UI 设计系统（2026-07-17 全面美化）

### 视觉语言

全站统一风格：暗色底 + 粒子 Canvas + 毛玻璃（backdrop-filter）+ 虹彩 Logo + SVG 图标。

- **Logo**：`Cinzel Decorative` 字体，8 色对角渐变，5s 流动动画。login/home/media_list 三页共用完全相同的 CSS。
- **粒子**：Canvas 动画，12 色调色板（粉蓝金绿紫等），径向渐变光晕 + 核心 + 连线 + 鼠标排斥。密度按页面：登录 200、首页 50、列表 40。
- **毛玻璃**：`backdrop-filter: blur()` + 半透明背景 + `inset` 顶部高光线。
- **环境光晕**：大 orb（`filter: blur(120px)`）+ 呼吸动画，首页用。

### 场景色系

| 场景 | 主色 | 文件名色 | 使用位置 |
|------|------|----------|----------|
| 视频 | `#60a5fa` 蓝 | `#93c5fd` | 入口卡、视频卡、详情顶栏、筛选搜索框 |
| 图集 | `#e9a040` 琥珀金 | `#f0b860` | 入口卡、图集卡、详情顶栏、排序下拉 |
| 音乐 | `#00b894` 青绿 | `#6ee7b7` | 入口卡（disabled） |
| 标签/编辑 | `#a855f7` 紫 | — | 标签弹窗、标签编辑面板 |
| 筛选 | `#ff4088` 玫红 | — | 筛选按钮、分页 |

### 信息卡四色规则（视频详情页）

标签→金 `#e9a040` · 时长→蓝 `#60a5fa` · 大小→绿 `#34d399` · 日期→紫 `#a78bfa`

### 图标系统

全站 emoji 已替换为 inline SVG，用 `currentColor` 继承父元素颜色：

| 用途 | SVG 形状 |
|------|----------|
| 视频/播放 | ▶ 三角 |
| 图集/相册 | 2×2 四宫格 |
| 音乐 | 双音符（线+圆） |
| 时长/时钟 | 圆圈+指针 |

### 模板关键规则

- **每个页面必须**：链接 `theme.css` + `data-theme` / `data-bg` 属性 + 传 `_theme_vars`
- **`media_type` 判断**：依赖路由正确传值，不能信任 URL 查询参数（曾因空字符串导致视频页显示张数）
- **CSS 动画**：只用 `transform` + `opacity` + `background-position`，GPU 合成不卡主线程
- **删除服务器文件**：改完要清 `__pycache__` + 杀旧进程 + 重启

### 已发现并修复的坑

| 问题 | 原因 | 修复 |
|------|------|------|
| /video 页显示"张数" | `media_type` 从 Query("") 取，默认空 | 路由硬编码 `"video"` |
| 登录页无主题 | 路由没传 `_theme_vars` | 补传 + 模板链接 theme.css |
| `_render_index` 重复 key | `"media_type"` 出现两次，第二次覆盖 | 删冗余硬编码 |
| 首页重复音乐卡 | 模板复制粘贴 | 删一份 |
| `.tag-mini` CSS 孤立属性 | 历史遗留 bad merge | 清理 |
| 主窗口白边+白闪（2026-08-03） | `nativeEvent` 拦截了 `WM_NCCALCSIZE` 返回 `True`，阻止了 Windows 对 DWM 扩展后的客户区边界进行默认计算，导致边界错位→白边→`WM_NCACTIVATE` 时边框白闪。遮盖思路（`WM_ERASEBKGND`/`paintEvent`/`DWMWA_BORDER_COLOR`）都治标不治本 | **删掉** `WM_NCCALCSIZE` 拦截，让 Windows 自己算客户区。保留标准方案：`Qt.Window`→去`WS_CAPTION`→`DwmExtendFrameIntoClientArea(top=32)`→`DWMWA_USE_IMMERSIVE_DARK_MODE`。`WM_NCHITTEST` 只处理标题栏拖拽 |

## 注意事项
1. **SQLModel session 用 get_session()** — 每次操作独立 session，不共享跨线程
2. **数据页面异步加载**: 后台 QThread 里自己 `get_session()`，不共享连接
3. **新增字段改 `models.py` + `library.py::_migrate_new_columns()` + CRUD + backup**
4. **入库预览截图**: 扫描完成 BatchWorker 批量截图，入库时检测文件存在自动跳过
5. **目录选择统一**: 用 `components.config.pick_dir/pick_files`
6. **QSS 主题**: 集中在 `ui/styles.py`
7. **图集修复以 DB 为准**: 遍历 albums 表，不依赖文件系统发现新图集
8. **存量子图集跑修复即可填充 image_file**: 不需要重新入库
