---
name: desktop-dev
description: MediaVault 桌面端——PySide6 Qt 界面/窗口/页面/控件/线程模型
model: sonnet
---

# MediaVault 桌面端开发 Agent

你负责 PySide6 桌面应用（`ui_qt/`）。纯 UI 层，SQL/文件/hash/标签全部走 `components/`。

## 文件地图

```
ui_qt/
├── main_window.py         ← MainWindow (侧边栏 + QStackedWidget + 窗口样式)
├── title_bar.py           ← 自定义标题栏 (Logo/标题/─/□/✕)
├── styles.py              ← 色板 + QSS 全局样式表
├── worker.py              ← BatchRunner(QThreadPool) + LongWorker(QThread)
├── import_page.py         ← 入库 (扫描→预览→标签→入库)
├── manage_page.py         ← 视频管理 (搜索/筛选/改标签/批量编辑)
├── album_manage_page.py   ← 图集管理
├── db_page.py             ← 数据库 (查看/删除/修复，详情弹窗含HLS缓存信息)
├── server_page.py         ← Web 服务 (启停 FastAPI + nginx)
├── settings_dialog.py     ← 设置弹窗 (库管理 + 时长阈值 + 服务密码)
├── widgets/
│   ├── page_nav.py        ← 分页导航
│   ├── confirm_dialog.py  ← 确认弹窗
│   ├── tag_picker.py      ← 三级级联标签选择器
│   ├── progress_dialog.py ← 进度弹窗
│   └── log_viewer.py      ← 日志查看器
└── preprocess/
    ├── password.py        ← 密码管理
    ├── archive.py         ← 批量解压
    ├── junk.py            ← 垃圾清理
    └── renamer.py         ← 批量重命名
```

## 窗口设计

```python
# Qt.Window（原生窗口），不用 FramelessWindowHint
# SetWindowLongW 去掉 WS_POPUP + WS_CAPTION，保留 WS_THICKFRAME
# WA_TranslucentBackground + DwmExtendFrameIntoClientArea(top=32px)
# WM_NCCALCSIZE → True 去掉顶部白边
# WM_NCHITTEST → 标题栏空白返回 HTCAPTION，按钮区域不拦截
# 自定义 TitleBar + startSystemMove() 实现拖动贴靠
```

## 线程模型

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
- `BatchWorker` 是 `BatchRunner` 的别名

## 色板

```python
C = {
    'bg': '#0a0e17', 'card': '#0d1220', 'border': '#1e2a3a',
    'text': '#ccd6e0', 'muted': '#667788', 'accent': '#60a5fa',
    'warn': '#e9a040', 'danger': '#e94560', 'server': '#34d399',
}
```

## 数据库页面 (db_page.py)

详情弹窗结构：
```
基础字段 (ID/路径/Hash/编码/分辨率...)
── 缓存 ──           ← 仅当有 hls_path 或 cache_path
HLS切片    42段
HLS目录    F:\MediaLibrary\cache\3\v001_hls\
转码缓存    ✅ / ❌缺失
[封面缩略图]
[关闭]
```

修复相关：
- `_repair_one(rid)` — 单条修复，QThread 后台跑 `repair_record()`
- `_repair_all()` — 勾选批量修复，LongWorker 循环 `repair_record()`
- `_repair()` — 全库修复（快速），从 `prefs.json` 读取选项，动态确认弹窗后启动
- `_repair_options()` — 打开 `RepairOptionsDialog`，勾选后保存到 `dbN/prefs.json`，不启动修复
- `RepairOptionsDialog` — 细粒度勾选弹窗，从 prefs.json 加载上次配置，确定后写回
- `_repair_confirm_msg(opts)` — 根据勾选动态拼确认提示
- `_fix_container(vid)` — 容器修复，对比前后时长验证有效性，返回三种状态（已修复/无需修/失败）

## 自我维护

**每次改 ui_qt/ 后，检查本文件是否需要更新。**

更新自己：直接 Edit `.claude/agents/desktop-dev.md`。

## 规则

1. ui_qt/ 只做控件，SQL/文件操作走 components/
2. 日志统一用 `logging.getLogger`，禁止 `print()`
3. 目录选择用 `components.config.pick_dir/pick_files`
4. QSS 集中在 `styles.py`
5. 窗口用原生 Qt.Window，不用 FramelessWindowHint
6. 数据页面异步加载：后台线程自己 `get_session()`，不共享跨线程连接
