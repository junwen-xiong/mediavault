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

<库目录>\                            ← HDD
├── 视频/喜欢/3D/AI制作/短/a/*.mp4
└── 图集/喜欢/3D/漫画/短/a/[图集名]/
```

## 架构

```
components/ (纯数据层，零 UI 依赖)     ui_qt/ (PySide6 控件层)
──────────────────────────────────    ──────────────────────────
library.py     库管理/切换/初始化       main_window.py     主窗口
config.py      偏好(按库隔离)/选目录    import_page.py     入库(视频+图集)
tagger.py      标签树/级联/时长         manage_page.py     视频管理
tag_manager.py 标签持久化              album_manage_page.py 图集管理
hashing.py     MD5/fingerprint         db_page.py         数据库(查看/修复/录入)
storage.py     分桶分配                server_page.py     Web服务
backup.py      JSON备份               settings_dialog    设置弹窗
database/                             preprocess/        预处理工具
  video.py     视频CRUD                 organizer.py     文件整理(重命名/拆分/去重)
  image.py     图集CRUD                 archive.py       批量解压
video/                                  password.py      密码管理
  scanner.py   扫描/截图/时长            tag_manage.py    标签管理
  ingest.py    视频入库引擎             widgets/          共享组件
  repair.py    库修复+去重               worker.py        QThread线程池
image/                                  styles.py        色板+QSS
  scanner.py   图集扫描/指纹             title_bar.py     自定义标题栏
  ingest.py    图集入库引擎
  repair.py    图集修复+去重

入口: main_qt.py    Web服务: server.py (FastAPI + Jinja2)
```

## 设计原则
1. `components/` 不 import `ui_qt/`，不 import `PySide6`/`FastAPI`——完全可移植到任何框架
2. `ui_qt/` 只做控件，SQL/文件/hash/标签全部走 `components/`
3. 日志统一用 `logging.getLogger`，禁止 `print()`
4. 所有文件操作走 `components/fileops/`（重命名/移动/删除），禁止 UI 直接调 `os/send2trash/shutil`
5. **线程模型**: 批量任务用 `BatchWorker(QThreadPool)`，长任务用 `LongWorker(QThread)`，禁止主线程阻塞
6. **库隔离**: prefs.json / favorites.db 都按库存储在 `dbN/` 下，切换库后偏好和收藏独立
7. **存储组织分离**: 物理文件(分桶/指纹) ←→ 逻辑组织(标签/系列/收藏) ←→ UI(Web/Qt)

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

### database/video.py — 视频 CRUD
```python
add_one(path, md5_val, **kw) -> str|None
add_batch(items) -> int
delete_one(vid) / delete_batch(vids)
update_one(vid, **kw) / update_tags_batch(vids, tags)
get_one(vid) / get_by_md5(md5)
hashes_exist(md5_values) -> set  # 查重用
repair_record(vid, on_step) -> dict  # 单条修复
repair_all_records(on_progress) -> dict  # 批量修复
stats() -> dict
```

### database/image.py — 图集 CRUD
```python
add_one(path, name, fingerprint, **kw) -> str|None
get_album(aid) / get_by_fingerprint(fp)
find_albums(page, limit, search, tags, sort) -> (list, total)
delete_one(aid) / delete_albums_batch(aids)
repair_record(aid, on_step) / repair_all_records(on_progress)
album_stats() -> dict
```

### tagger.py — 标签
```python
load_tree() -> dict / save_tree(tree)
children(tree, *tags) -> list  # 下级选项
cascade(tree, tags, level, value) -> list  # 补全
duration_tag(minutes, production) -> str  # 短/长判定
load_duration() / save_duration(config)
TAG_EN  # 中→英标签名映射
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

### ui_qt/worker.py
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

## ui_qt/ 文件结构

```
ui_qt/
├── styles.py              # C 色板 + QSS 全局样式表
├── worker.py              # BatchRunner / LongWorker 线程模型
├── title_bar.py           # 自定义标题栏 (Logo/标题/─/□/✕)
├── main_window.py         # MainWindow (侧边栏 + QStackedWidget + 窗口样式)
├── import_page.py         # 入库 (扫描→预览截图→标签→重命名→入库)
├── manage_page.py         # 管理 (搜索/筛选/改标签/批量编辑，异步加载)
├── db_page.py             # 数据库 (查看/删除/修复/手动录入，异步加载)
├── server_page.py         # Web 服务 (启停 FastAPI)
├── settings_dialog.py     # 设置弹窗 (库管理 + 时长阈值 + 服务密码)
├── widgets/
│   ├── page_nav.py        # 分页导航 (◀上一页 第1/10页 下一页▶ 跳转 GO)
│   ├── confirm_dialog.py  # 确认弹窗 (show_confirm)
│   ├── tag_picker.py      # 三级级联标签选择器
│   ├── progress_dialog.py # 进度弹窗
│   └── log_viewer.py      # 日志查看器 (筛选 + 自动刷新)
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
├── favorites.db                     ← 收藏(按hash)
├── db1/
│   ├── config.json                  ← 标签树+时长
│   ├── data.db                      ← SQLite
│   └── thumbs/                      ← 封面(按英文标签+分片)
├── db2/ ...
└── logs/

<用户选择的库目录>\                   ← HDD
└── 视频/喜欢/3D/AI制作/短/a/*.mp4   ← 分片≤1000
```

## 标签系统

```
喜好: 喜欢/无感/不喜欢
  类型: 真人/2D/3D/未知
    制作: AI制作/传统CG/实拍/后期特效/VAM/未知
      时长: 短/长（自动判定）

时长阈值: AI制作≤2min→短  传统CG≤30min→短  实拍≤20min→短  后期特效≤20min→短
```

## 数据库表 videos

| 列 | 类型 | 说明 |
|----|------|------|
| id | TEXT PK | v{YYYYMMDDHHMMSS}{序号} |
| path | TEXT | 文件在库中的完整路径 |
| md5 | TEXT UNIQUE | 完整MD5(去重键) |
| quick_hash | TEXT | 前4KB MD5(快速预筛) |
| file_size | INTEGER | 字节数 |
| duration_min | REAL | 视频时长(分钟) |
| thumb | TEXT | 封面路径 |
| added_at | TEXT | 入库时间 |
| notes | TEXT | 备注 |

**注意**：`_enrich_media` 需要统一字段名 `r["hash"] = r.get("md5", "")`，模板和 JS 用 `media.hash`。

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

## 注意事项
1. **sqlite3 连接不能跨线程**: QThread worker 里自己 `_connect()`，不要共享连接
2. **数据页面异步加载**: ManagePage/DbPage 用后台 QThread 加载，避免主线程阻塞
3. **入库预览截图**: 扫描完成后 BatchWorker 批量截图，入库时 `capture_thumb` 检测文件存在自动跳过
4. **目录选择统一**: 所有选目录操作用 `core.config.pick_dir`/`pick_files`，自动持久化偏好
5. **QSS 主题**: 深色主题集中定义在 `ui_qt/styles.py`，控件不用逐个设 color
6. **打包**: `pyinstaller --windowed main_qt.py` 单文件 exe
