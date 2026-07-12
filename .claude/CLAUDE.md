# MediaVault — 媒体库管理

## 项目定位
本地媒体（视频/图片/音乐）管理工具，包含桌面入库客户端和 Web 浏览服务。
所有数据存储在本地 SQLite + 文件系统，媒体文件不离开硬盘。
Web 服务可被局域网内任意设备（平板/手机/电脑）浏览器访问。

## 平台架构
```
桌面端            服务端              客户端
Flet GUI    ←→   FastAPI + SQLite   ←→   浏览器
(管理)            (API + 文件流)          (浏览播放)
Windows           Windows                 Any device
```

## 目录结构
```
MediaVault/
├── main.py                  # Flet 桌面入口
├── server.py                # Web 服务入口 (FastAPI + Jinja2)
├── core/                    # 数据层：纯逻辑，不碰 UI
│   ├── database.py          # SQLite 读写层（唯一数据库入口）
│   ├── scanner.py           # 文件扫描 + 哈希 + 截图
│   ├── tagger.py            # 标签树 + 时长配置
│   └── task_runner.py       # 线程池：后台任务 + UI 进度回调
├── ui/
│   ├── components/          # 🔧 共享 UI 组件（此处改一处，全局生效）
│   │   ├── collapsible_group.py   # 可折叠分组（▶/▼ + 标题 + 子内容）
│   │   ├── tag_picker.py          # 三级标签下拉（喜好→类型→制作）
│   │   ├── progress_dialog.py     # 进度弹窗（后台线程 + 主线程刷新）
│   │   ├── confirm_dialog.py      # 确认/取消弹窗
│   │   ├── search_bar.py          # 搜索栏（模式切换 + 输入 + 筛选）
│   │   ├── file_row.py            # 文件行（勾选+文件名+大小+操作按钮）
│   │   └── page_nav.py            # 分页导航（上一页/下一页/跳转）
│   ├── import_page.py       # 入库页面
│   ├── manage_page.py       # 管理页面（浏览/搜索/改标签）
│   └── db_page.py           # 数据库管理（查看/删除/修复）
├── web/
│   ├── templates/           # Jinja2 模板
│   └── static/              # 静态文件
└── data/
    └── prefs.json           # 用户偏好（库路径、上次来源路径）
```

## 技术栈
- Python 3.10+
- Flet 0.85+ (桌面 GUI)
- FastAPI + Jinja2 (Web 服务)
- SQLite (数据库，WAL 模式，读写不互锁)
- OpenCV (视频时长 + 截图封面)
- send2trash (删除送回收站)
- python-multipart (Web 登录表单)

## 核心设计原则
1. **core/ 只做数据，不碰 UI** — 数据库、扫描、标签逻辑
2. **ui/ 只做界面，不直接操作 SQL** — 通过 core/ 访问数据
3. **components/ 一处修改，全局生效** — 所有共享 UI 组件统一在此
4. **后台线程 ≠ UI 线程** — 重活走 ThreadPoolExecutor，UI 刷新走 asyncio.run_coroutine_threadsafe
5. **路径统一 norm_path()** — 所有外部输入路径先过此函数
6. **删除只送回收站** — send2trash，不用 os.remove
7. **修改代码 = 修改注释** — 文档字符串和行注释必须同步

## 标签系统
### 标签树（三级）
```
喜好:   喜欢 / 无感 / 不喜欢
  └ 类型: 真人 / 2D / 3D
      └ 制作: AI制作 / 传统CG / 实拍 / 后期特效
          └ 时长: 短 / 长（根据配置自动判定）
```

### 时长配置（按制作方式独立）
```
AI制作:    3min → ≤3短, >3长
传统CG:    5min → ≤5短, >5长
实拍:     10min → ≤10短, >10长
后期特效:  5min → ≤5短, >5长
```

### 英文路径映射
封面图存储用英文路径，避免编码问题：
```
喜欢→like  无感→neutral  不喜欢→dislike
真人→real  2D→2d  3D→3d
AI制作→ai  传统CG→cg  实拍→live  后期特效→vfx
短→short  长→long
```

## 通用流程（所有异步操作遵循此模式）

### 批量任务（多个独立任务并行）
```
tasks = [lambda: file_hash(fp) for fp in files]
runner.run(tasks,
    on_progress=lambda done, total, result: update_ui(...),
    on_done=lambda total, success: show_result(...))
```

### 长任务（单任务，内部多次报进度）
```
def scan(report):
    report(0, 100, "开始扫描...")
    for i, fp in enumerate(files):
        hash = file_hash(fp)
        report(i+1, 100, f"处理 {os.path.basename(fp)}")
    return results

runner.run_long(scan,
    on_progress=lambda done, total, msg: update_progress(done, total, msg),
    on_done=lambda result: show_result(result))
```

### 强制规则
- **所有按钮回调中的重活（哈希、扫描、截图、解压）必须走 runner.run() 或 runner.run_long()**
- **禁止在 Flet 事件处理函数中执行耗时操作**
- **on_progress / on_done 只做控件属性赋值 + update()，不做 I/O**
- **如果操作会阻塞超过 100ms，必须进线程池**

## 线程清理
TaskRunner 使用 daemon 线程，关闭窗口时线程自动终止。ThreadPoolExecutor 在 `with` 块结束时自动 shutdown。
不需要手动清理线程。

如果遇到关闭窗口后进程残留，检查是否有非 daemon 线程或其他阻塞操作。

## 按钮响应规范

```
✅ 正确：按钮回调立即返回，重活进线程池
def on_scan(e):
    runner.run_long(scan_task, on_progress=..., on_done=...)

❌ 错误：按钮回调里直接做重活，UI 卡死
def on_scan(e):
    for fp in files:
        hash = file_hash(fp)  # 主线程卡住
```

## v2 踩坑记录（MediaVault 禁止事项）
- ❌ 每个页面重写标签下拉 —— 必须用 ui/components/tag_picker.py
- ❌ 后台线程里 self.page.update() —— 用 asyncio.run_coroutine_threadsafe
- ❌ os.path.join 混用正反斜杠 —— 用 norm_path() 统一
- ❌ cv2.imwrite 写中文路径 —— 先写临时英文路径再 shutil.move
- ❌ sqlite3.Row 用 .get() —— Row 不支持，用 r["col"] 直接取
- ❌ threading.Timer 轮询更新 UI —— 走 async + page.update()
- ❌ Lambda 闭包传参踩坑 —— 用 def 工厂函数确保捕获当前值
- ❌ 封面用 hash 命名全放一个目录 —— 和视频目录同构英文路径
- ❌ db 文件放根目录 —— 统一放 config/ 下
