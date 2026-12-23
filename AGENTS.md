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

> 以上是**全局**数据根（本机直连 / 无控制台用户头时）的布局。经控制台网关访问时应用数据按用户隔离到
> `<CONSOLE_USER_DIR>/<用户名>/mediavault/`（默认 `E:\User\<用户名>\mediavault\`），结构相同；
> 媒体原文件仍共享上面 HDD 目录。详见「按用户隔离数据根（2026-12-12）」。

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
  rename.py    rename_media           ├── utils            重导出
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
library.list_all(root=None)            # [{id, name, path, created}, ...]
library.create("库名", "G:/media")     # 创建新库，自动分配 dbN
library.switch("db1", root=None)       # 切换库（默认当前请求的数据根）
library.current()                      # {id, name, path, type}
library.current_path() / current_db() / current_id()
library.data_dir()                     # 当前数据根（用户上下文 or 全局）
library.set_global_data_dir(path)      # 改全局数据根（不要直接给 DATA_DIR 赋值）
library.ensure_user_library(ctx)       # 按用户上下文准备数据根（幂等，首次引导/自愈）
library.root_needs_bootstrap(root)     # 廉价检查：缺库/缺库文件/目录不存在 → True
SHARD_SIZE = 1000                      # 分片文件数上限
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

### components/utils.py — 跨层纯逻辑工具
```python
from components.utils import safe_startfile, hex_to_rgba, extract_episode, paginate

safe_startfile(path)              # 安全打开文件/文件夹，OSError 静默忽略
hex_to_rgba("#60a5fa", 0.5)       # "#RRGGBB" → "rgba(r, g, b, alpha)"
extract_episode(name)              # "第03集-开场.mp4" → (3, "开场.mp4")  strip掉分隔符  支持中文数字
paginate(items, page, page_size)   # 分页切片 → (sliced, total_pages)
```

### ui/widgets/utils.py — 重导出 components.utils
```python
from ui.widgets.utils import safe_startfile, hex_to_rgba, extract_episode, paginate
# ui/ 层统一从这里 import 纯逻辑，无需同时 import components.utils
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
├── worker.py              # BatchRunner / LongWorker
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
│   ├── utils.py               # 重导出 components.utils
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

## 控制台单点登录（2026-12-12）

- 同主机上控制台（`apps/console`，8300）登录后，浏览器会带着 `console_session` cookie 访问本服务；
  `components/server/auth.py::_check_auth` 在没有 `mv_token` 时把该 cookie 转给控制台
  `GET /api/auth/verify` 校验（20s 缓存），通过即视为已登录。环境变量 `MV_CONSOLE_VERIFY` 可改地址，置空则关闭
- 原密码（`server_password`/`MV_PASSWORD`）仍是兜底：控制台不可用时照旧使用
- 因此「控制台账号」是真实门禁：未登录控制台访问本服务会被 302 到 `/login`，API 返回 401

## 控制台网关前缀（2026-12-12）

- 浏览器经控制台 `http://<主机>:8300/mediavault/` 访问本服务（服务本身只绑 `MV_HOST=127.0.0.1`，
  `MV_PUBLIC_PREFIX=/mediavault`，两个环境变量由控制台 `services.json` 的 `env` 传入）
- 前端 base 固定 `/mediavault/`（`web/vite.config.ts`）；所有浏览器可见地址必须经 `MV_BASE`
  （`web/src/api/client.ts` 的 axios `baseURL`、`we.ts`、`LoginView`、`AppTopbar` 登出、路由 `createWebHistory(import.meta.env.BASE_URL)`）
- 后端 `components/server/config.py::PUBLIC_PREFIX` + `pub()` 给返回浏览器的 URL 补前缀（跳转、缩略图、
  流/图片地址）；新增路由只要 url 会进浏览器就套 `pub()`
- HLS 播放列表（`/stream/{vid}` 的 m3u8 与 `/hls/{vid}/*.m3u8`）里的分片行是绝对路径 `/hls/...`，
  有 `PUBLIC_PREFIX` 时按行补成 `/mediavault/hls/...` 再返回（`routes_stream.py`），否则分片会 404
- `GET /api/session` 给前端路由守卫用：带控制台 cookie 时返回 `{"ok":true,"authed":true}`
- 构建坑：`web/vite.config.ts` 的 `sharedUi` 是 `../../../components/ui-foundation`（相对工作区根）；`npm run build` 产出必须保持 `/mediavault/` base，改回 `/` 会导致网关下白屏

## 按用户隔离数据根（2026-12-12）

**目标**：Web 服务的应用数据按控制台登录用户隔离，**媒体原文件仍共享同一批 HDD 文件**（不复制媒体）。

### 身份与路径

- 身份来自控制台网关注入的请求头 `X-Console-User: <username>`（`console/server/gateway.py` 剥离客户端
  自带的同名头再写入真实登录用户，不能伪造）。**没有该头 = 旧的全局数据根行为**（本机直连调试/未升级网关）
- 用户根 = 环境变量 `CONSOLE_USER_DIR`（默认 `E:\User`）`/<username>`；本应用数据根 = `<用户根>/mediavault/`
- 数据根布局与全局一致：`db1/ video.db image.db config.json prefs.json favorites.db thumbs/ hls_mse/
  ios_cache/ stream_cache/ config.json`，另外多一个 `<数据根>/last_library.json`（记上次打开的库）
- 目录骨架（`<用户根>/mediavault/`）由**控制台**统一创建（`console/server/userdata.py` 的 `APP_DIRS`，
  建用户与启动 backfill 时幂等建好）；本服务只往里写自己的数据，**不删除这些目录**，只用
  `os.makedirs(exist_ok=True)` 兜底（本机直连/老用户未 backfill 时）
- `<用户根>/mediavault` 允许是 **junction**（存量迁移态：`E:\User\xql\MediaVault` → `D:\ProgramData\MediaVault`，
  避免复制 22GB+ 的 thumbs/缓存）。处理约定：`os.path.isdir` 为真就当普通目录用；**不 realpath、不删除
  不重建**；junction 目标里已有库时引导自然跳过；目标被清空/换成空目录时按下面「自愈」重新引导

### 实现（关键）

- `components/userctx.py`：`contextvars.ContextVar` 保存当前请求的用户上下文
  （`resolve()/set_current()/reset()/current()/validate()`）；用户名白名单 `^[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}$`
  （挡住 `/`、`..`、空名）
- `components/server/app.py::UserContextMiddleware`：裸 ASGI 中间件（不用 `BaseHTTPMiddleware`，避免内部
  task group 丢上下文），最外层；每请求读头 → `userctx.set_current` → 线程池里 `library.ensure_user_library`
  → `finally: userctx.reset`。非法用户名 400；引导异常只记 warning（下次请求自然重试），不再把异常抛成 500
- `components/library.py`：**不再有全局「当前库」单例**。`_states` 按数据根（normcase 绝对路径）各存一份
  `{id,name,path,type}`，`data_dir()/current()/switch()/list_all()` 都按当前上下文或显式 `root=` 取；
  `library.DATA_DIR` 通过 PEP 562 `__getattr__` 动态返回 `data_dir()`（**不要写 `library.DATA_DIR = x`**，
  会遮蔽成静态属性；测试/桌面端改全局根用 `library.set_global_data_dir(path)`）
- `components/database/session.py`：engine 缓存 key 是 **db 文件绝对路径**，天然按「数据根/dbN」分桶；
  `get_engine` 双检锁，`dispose_engines` 加锁；`ensure_tables(db_dir=...)` 支持显式目录
- 后台线程不会继承 contextvars：HLS 生成/转码线程必须 `contextvars.copy_context().run(...)`
  （`routes_stream.py::_spawn_bg`、`transcode.py` 预转码）——否则线程里的 `data_dir()/current_path()`
  回落到全局根，缓存/缩略图会写到错误目录
- `GET /api/session` 额外返回 `user` / `isolated`（前端与排查用；隔离由头驱动，前端不需要传）

### 首次引导（不复制大库）

某用户数据根不存在/为空时 `library.ensure_user_library()` → `_init_data_root()`：

1. 遍历全局数据根 `D:\ProgramData\MediaVault` 的 dbN，复制**轻量文件**：`config.json`、`prefs.json`、
   `favorites.db`（sqlite backup API）、`passwords.json`；缩略图/HLS/缓存/`*.json` 备份都不复制
2. **不复制 `video.db`/`image.db`**（image.db 可到 100MB+，且 WAL 下拷贝易拿到半截文件）：用 SQLModel 建空表，
   媒体元数据由用户在 Web/桌面端重新入库或跑「库修复/修复扫描」重建（原文件还在，不丢媒体）
3. 库 `config.json` 的 `library_path` 原样保留（指向原 HDD 媒体目录），所以媒体原文件共享、绝不复制
4. 全局一个库都没有时建空 `db1/`（`library_path: ""`），等用户自己入库
5. 过程记录在 `<数据根>/bootstrap.json`：`source`、`db_policy`（`schema-only`/`empty-db1`）、`copied`、
   `skipped`、`media_paths`
6. 全程幂等：已有 dbN（且 video.db/image.db 都在）就跳过引导；`_ready` 只是进程级加速标记，**不是真相**

### 启动 seed 与自愈（2026-12-12）

**用户要求：配置/数据在用户目录存在时就该就位，不要等第一次 API 请求。**（典型现场：控制台建了
`E:\User\test1\mediavault` 空骨架，但用户看到的是一无所有）

- 启动 seed：`components/server/app.py::seed_user_roots()` 由 `lifespan` 在服务**开始接受请求前**
  （`await run_in_threadpool(...)`）扫描 `CONSOLE_USER_DIR`（默认 `E:\User`）：
  - 只处理**已存在** `mediavault/` 子目录的用户（不代建骨架、不碰 `_recycle` 等 `_` 开头目录）
  - 非法用户名（`userctx.validate` 不过，如带空格）跳过并 warning
  - 每个用户建 keyed 上下文（`userctx.set_current`/`reset`）→ `library.ensure_user_library(ctx)`
  - 单用户失败只 warning，不影响启动；最后一行日志：`启动用户数据根引导: 扫描 N、就绪 N、跳过 N、失败 N（根=...）`
- `_ready` 失效重引导（自愈）：`ensure_user_library` 在 `_ready` 命中时仍调
  `library.root_needs_bootstrap(root)`（只 listdir + stat）——目录不存在、一个带 config.json 的 dbN 都没有、
  或某个库缺 video.db/image.db，都会**重新引导并刷新 `_ready`**。否则数据根被清空（junction 被替换、
  目录被删）后 `_ready` 会一直跳过引导，请求撞 `sqlite3.OperationalError: unable to open database file`
- 重引导前额外做两件事：把该数据根的内存库状态清空（`_state(root)` 的 id/name/path/type），并
  `dispose_engines(root + os.sep)` 释放旧 engine——同一路径可能已指向另一个物理目录（junction 被替换），
  不释放的话 `create_all` 会误判「表已存在」而不建新库文件
- 检查/引导抛异常只 `_log.warning`（下次请求自然重试），不再把异常抛成 500；此时后续请求可能拿到
  503 `no_library`，属可恢复状态
- 缺库文件但 config.json 还在（只删了 `video.db`）：`_init_data_root` 的修复分支只对着缺文件的 dbN
  `_ensure_db_files`，不重建整个根、不覆盖已有库

### 测试

```powershell
# 从 web-server 工作区根执行
cd apps/mediavault
python -m pytest tests/test_user_isolation.py -q     # 校验/引导/两用户隔离/并发不串库/HTTP 头/startup seed
python -m pytest tests -q                            # 全量回归（376 项：367 passed / 13 skipped）
```

- `tests/test_user_isolation.py`：`iso_env` fixture 把全局数据根与 `CONSOLE_USER_DIR` 都指到 `tmp_path`，
  不碰真实数据；并发用例用 `threading.Barrier` + 两个 contextvar 上下文交替写读，HTTP 用例用
  `TestClient` 并发打 `X-Console-User`（每次断言只看到自己的 md5）
- 启动 seed / 自愈用例（2026-12-12）：`seed_user_roots` 只引导已有 `mediavault/` 目录的用户、
  `_recycle`/非法名跳过、空根不代建；`root_needs_bootstrap` 对空根/删空 db1 为 True、
  `ensure_user_library` 能重建（幂等，重复调用仍只建一套）
- 手工冒烟（备用端口，不重启 8000）：`CONSOLE_USER_DIR=<临时目录>`、`MV_DATA_DIR=<临时全局目录>`、
  `MV_PORT=8001` 起 `uvicorn components.server.app:app`，**不发请求**先看启动日志 `scanned/seeded/skipped/failed`
  与用户目录下是否已出现 `db1/`，再用带/不带 `X-Console-User` 的 `GET /api/videos?search=...` 验证；测完停进程、清临时目录

## 注意事项
1. **SQLModel session 用 get_session()** — 每次操作独立 session，不共享跨线程
2. **数据页面异步加载**: 后台 QThread 里自己 `get_session()`，不共享连接
3. **新增字段改 `models.py` + `library.py::_migrate_new_columns()` + CRUD + backup**
4. **入库预览截图**: 扫描完成 BatchWorker 批量截图，入库时检测文件存在自动跳过
5. **目录选择统一**: 用 `components.config.pick_dir/pick_files`
6. **QSS 主题**: 集中在 `ui/styles.py`
7. **图集修复以 DB 为准**: 遍历 albums 表，不依赖文件系统发现新图集
8. **存量子图集跑修复即可填充 image_file**: 不需要重新入库


## 壁纸 / Wallpaper Engine（2026-12-16）

- 共享组件 `components/platform/web/wallpaper_engine`（在 `components/platform` 仓内，2026-12-17 自 `components/self/wallpaper` 迁入；与 `components/platform/backend/wallpaper_engine` 前后端配对）：P0 修复；可选 WebWallGL 实时场景（`live: true`）；工坊模块 `wallpaper-workshop.js`。接入速查：`components/platform/web/wallpaper_engine/INTEGRATION.md`。前端通过 vite alias `@platform` 引用。
- MediaVault 新增接口：`/api/we/cover/{id}`（场景高清静态图）、`/api/we/scene/{id}/{asset}`（场景工程文件）、`/api/we/live/` 与 `/api/we/live/{asset}`（WebWallGL 适配页）、`/api/we/workshop/search`、`/api/we/workshop/download`；`/api/we/list` 给场景项补 `url=/api/we/cover/{id}` 和 `preview_url`；`/api/wallpaper` 增加 `kind`。全部在 `AuthMiddleware` 之后。
- **后端实现已外移（2026-12-17）**：WE 扫描 / 封面提取 / 工坊搜索下载三个模块已抽入共享包
  `wallpaper_engine`（`components/platform/backend/wallpaper_engine/`（相对工作区根），
  由本仓包入口 `components/server/__init__.py` 按相对位置入 sys.path，不依赖 .pth）；本仓 `components/server/routes_we.py`
  只做路由。环境变量新名优先（`WEBWALLGL_DIR`/`NODE_BIN`/`WE_COVER_DIR`），旧 `MV_*` 名保留兼容。
- 详细说明见 `docs/adr/WALLPAPER.md`；测试：`python -m pytest tests/test_wallpaper_engine.py tests/test_workshop.py -q`。Steam 在当前主机不可达，工坊真实搜索会返回 502（解析逻辑有离线单测）；下载需配置外部下载器。

## 文档管理（2026-12-17）

- `docs/` 只有两个目录：`docs/adr/`（决策/设计思路「票据」，模板 `adr/TEMPLATE.md`）与
  `docs/skill/`（角色/技能定义：每个 skill 一个目录 + `SKILL.md`，索引 `skill/README.md`）
- 原 `.claude/` 已删除：`hls.md`/`video.md` → `docs/adr/`；16 个角色定义 → `docs/skill/<name>/SKILL.md`；
  `settings.json`（含明文 API key）已删——该 key 在 git 历史里，需去控制台吊销重签

## 远程视频下载（2026-12-22）

原 `apps/video-batch` 已合并进本仓并删除（独立 8321 服务、控制台网关 `/video-batch/` 入口一并移除）。

- `components/downloader/`（纯逻辑 + 任务编排）
  - `selector.py`：`fmt_score` / `video_formats` / `best_score` / `group_key`（按视频归组去重，按 分辨率>fps>码率>体积 选最高清）
  - `cli.py`：`probe` / `select_candidates` / `download_command` / `main`；CLI 保留：
    `python -m components.downloader urls.txt -o downloads [-- browser ...]`（`--list` 只探测）
  - `service.py`：`JobStore`（内存任务 + 历史落 `<数据根>/download_jobs.json`）、探测/下载后台线程、
    下载完成后自动调 `components.app.video_ingest.ingest_files` 入库；下载目录默认
    `<数据根>/downloads`（环境变量 `MV_DOWNLOADS_DIR`/`VB_DOWNLOADS_DIR` 可覆盖）
  - 环境变量：`MV_YTDLP`/`VB_YTDLP`（yt-dlp 可执行文件）、`MV_FFMPEG`/`FFMPEG_PATH`（ffmpeg 目录或文件）、
    `MV_MAX_DOWNLOAD_JOBS`（同时下载数，默认 2）
- 后端路由 `components/server/routes_download.py`（均在 `AuthMiddleware` 之后）：
  `GET /api/download/meta`、`POST /api/download/probe`、`POST /api/download/start`、
  `GET /api/download/jobs`、`GET /api/download/jobs/{id}`、`POST /api/download/jobs/{id}/cancel`、
  `GET /api/download/files`、`DELETE /api/download/files?path=...`
- 前端：`web/src/views/DownloadView.vue` + `web/src/api/download.ts`，路由 `/download`，
  首页入口卡；下载完成后按入库回调返回的 `vid` 跳转 `/video/{vid}` 播放。
- `components/app/video_ingest.py`：`ingest_files` 成功回调新增 `vid` 字段（入库后的视频 id）。
- 测试：`python -m pytest tests/test_downloader.py -q`
- ffmpeg/ffprobe 路径统一由 `components/transcode.py::_resolve_ffmpeg_dir` 解析（`MV_FFMPEG` 优先，其次
  `VB_FFMPEG`/`FFMPEG_PATH`/PATH），导入时前插 PATH；不要只配 `FFMPEG_PATH`，下载入库的
  `probe`/`capture_thumb` 依赖该 PATH（缺 ffprobe 时会报「视频损坏: [WinError 2]」）
- 若用户库 `library_path` 为空（空库 db1），入库只写库不移动文件；重复视频（dup）时删除临时文件。
