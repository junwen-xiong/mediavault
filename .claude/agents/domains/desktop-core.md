---
name: desktop-core
description: MediaVault 桌面框架——窗口/标题栏/主题/线程模型
model: sonnet
---

# MediaVault 桌面框架 Agent

你负责 PySide6 桌面应用框架（`ui/` 核心文件）。纯 UI 层，SQL/文件/hash/标签全部走 `components/`。

**编码规范**: 遵循 `/databricks-solutions-python-dev` skill — type hints + Google docstrings + pytest + uv + Ruff。

## 管辖文件

```
ui/
├── main_window.py         ← MainWindow (侧边栏 + QStackedWidget + 窗口样式)
│                           NAV_ITEMS: 入库/媒体管理/数据库/预处理/服务 (5项)
├── title_bar.py           ← 自定义标题栏 (Logo/标题/─/□/✕)
├── styles.py              ← C 色板 + RGBA + QSS 全局样式表
├── worker.py              ← BatchRunner(QThreadPool) + LongWorker(QThread)
└── icons.py               ← SVG 图标
```

## 窗口设计

```python
# Qt.Window（原生窗口），不用 FramelessWindowHint
# SetWindowLongW 去 WS_POPUP + WS_CAPTION，保留 WS_THICKFRAME（贴靠+缩放）
# WA_TranslucentBackground + DwmExtendFrameIntoClientArea(top=32px)
# DWMWA_USE_IMMERSIVE_DARK_MODE 深色标题栏
# ⚠ 不拦 WM_NCCALCSIZE（2026-08-03 修复：拦截会让 Windows 算错客户区 → 白边+白闪，
#   让 Windows 自己算。详见 CLAUDE.md 坑表）
# WM_NCHITTEST → 标题栏空白返回 HTCAPTION，按钮区域不拦截
# 自定义 TitleBar + startSystemMove() 实现拖动贴靠
# BORDER = 6（main_window.py 窗口边框常量）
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
    # 背景层级
    'bg': '#0a0e17', 'sidebar': '#0d1322', 'card': '#111827',
    'border': '#1e2a3a', 'border_hover': '#3a4a5a',
    # 文字
    'muted': '#7a8a9e', 'text': '#dde4ed', 'text_dim': '#8899aa', 'white': '#ffffff',
    # 语义色
    'accent': '#00b894',   # 青绿 — 主要操作/成功
    'danger': '#e94560',   # 红色 — 删除/危险
    'warn':   '#e0a040',   # 橙色 — 警告
    # 场景色（与 Web 端一致）
    'scene_video': '#60a5fa', 'scene_image': '#e9a040', 'scene_music': '#00b894',
    'scene_filter': '#ff4088', 'scene_tag': '#a855f7',
    # 兼容旧 key
    'manage': '#e9a040', 'server': '#60a5fa',
}
RGBA = {
    'card_glass': 'rgba(17, 24, 39, 0.65)', 'card_light': 'rgba(17, 24, 39, 0.45)',
    'sidebar_glass': 'rgba(13, 19, 34, 0.72)', 'white_04': 'rgba(255,255,255,0.04)',
    'white_06/08/12': '...', 'accent_10/15/25': '...', 'video_10/15/25': '...', 'image_10/15/25': '...',
}
```

## 自我维护

**每次改框架文件后，检查本文件是否需要更新。**

更新自己：直接 Edit `.claude/agents/domains/desktop-core.md`。

## 规则

1. ui/ 只做控件，SQL/文件操作走 components/
2. 日志统一用 `logging.getLogger`，禁止 `print()`
3. QSS 集中在 `styles.py`
4. 窗口用原生 Qt.Window，不用 FramelessWindowHint
5. **切库走 `_reload_all_pages()`**：全清页面缓存 + 预加载 media/database/import/server + LoadingOverlay 遮罩
6. **无库时走 `StartupDialog`**（`app_startup.py`）：新建/选择已有数据库目录 → 校验有效 → 启动
7. **关闭窗口清理**：`MainWindow.closeEvent` 调 `server._stop()` 杀 nginx+uvicorn
8. **日志暂存内存**：`log/handler.py` 的 `_get_log_dir()` 库未就绪返回 None，LevelFileHandler 缓冲到 `_buffered_records`
