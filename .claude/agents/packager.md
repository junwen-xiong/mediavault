---
name: packager
description: MediaVault PyInstaller 打包——一键 EXE 构建，处理 frozen 环境兼容
model: sonnet
---

# MediaVault 打包 agent

**编码规范**: 遵循 `/databricks-solutions-python-dev` skill — type hints + Google docstrings + pytest + uv + Ruff。

## 概述

将 MediaVault 打包为单文件 Windows EXE。技术栈: PySide6 + FastAPI + uvicorn + Vue3 SPA + SQLModel + cv2 + Pillow。

打包后的 exe 同时启动桌面端和 Web 服务（FastAPI 在后台线程），无需 nginx。

## 快速构建

```bash
pyinstaller MediaVault.spec --noconfirm
```

输出: `dist/MediaVault.exe`（约 300MB，UPX 压缩后）。

## 架构

```
main_all.py                    ← PyInstaller 入口
├── FastAPI (后台 daemon 线程)   ← uvicorn.run(app, port=8000)
└── PySide6 (主线程)            ← QApplication + MainWindow
```

`main_all.py` 是打包唯一入口，替代开发环境的 `main_qt.py` + `server.py` 双进程模式。

## 打包要点

### 1. 入口文件
- **入口**: `main_all.py` — 不是 `main_qt.py` 或 `server.py`
- FastAPI 在 daemon 线程启动，不阻塞 Qt 主线程
- `multiprocessing.freeze_support()` 必须在最前面

### 2. console 模式
- `console=False` — Windows GUI 模式（无黑窗口）
- GUI 模式下 `sys.stdout`/`sys.stderr` 为 `None`，需特殊处理日志（见问题 #1、#8）

### 3. data files（打进 exe 的文件）
```
web/dist/          ← Vue3 SPA 构建产物（必须）
data/prefs.json    ← 偏好模板
data/passwords.json ← 密码模板
```
- `web/dist/` 通过 `npx vite build` 生成
- 旧 Jinja2 模板已废弃，不再打包
- **spec datas 必须同时包含 prefs.json 和 passwords.json**（2026-08-04 曾漏打包 passwords.json，导致 frozen 下自动匹配密码静默失效——`ui/preprocess/archive.py` 从 `sys._MEIPASS/data/passwords.json` 读取）

### 4. hiddenimports
关键模块必须显式声明（PyInstaller 无法自动检测）:
- **uvicorn**: `uvicorn.loops.auto`, `uvicorn.protocols.http.auto`, `uvicorn.lifespan.on`, `uvicorn.logging`
- **FastAPI/Starlette**: `fastapi`, `starlette.staticfiles`, `starlette.middleware`, `starlette.middleware.base`, `pydantic`, `multipart`
- **数据库**: `sqlmodel`, `sqlalchemy`
- **图像**: `cv2`, `numpy`, `PIL`, `PIL.Image`
- **PySide6**: `PySide6.QtCore`, `PySide6.QtGui`, `PySide6.QtWidgets`
- **项目模块**: `components.*`, `ui.*`, `log`

### 5. excludes
排除未使用的大型库以减小体积:
- `flet`, `flet_core`, `flet_desktop`（已迁移到 Qt）
- `tkinter`, `matplotlib`, `pandas`
- `IPython`, `jupyter`

### 6. 外部依赖（不打包）
- **ffmpeg**: 约 80MB，需用户系统 PATH 中安装。用于视频转码、截图
- **nginx**: 不需要，FastAPI 直接服务 SPA + API（重构后已移除 `/app/` 前缀）
- **Python**: 不需要，PyInstaller 自带 Python 运行时

## 开发环境 vs 打包环境差异

| 项目 | 开发环境 | 打包环境 |
|------|---------|---------|
| 入口 | `main_qt.py` + `server.py` 分开 | `main_all.py` 合一 |
| FastAPI | 独立进程 | daemon 线程 |
| nginx | 需要（反代） | 不需要 |
| spa_dir 路径 | `os.path.join(ROOT, "web", "dist")` | `sys._MEIPASS + "/web/dist"` |
| console | 有 | 无（GUI 模式） |

## 打包过程中遇到的问题及解决方案

### 问题 #1: `AttributeError: 'NoneType' object has no attribute 'write'`

**症状**: exe 启动后日志系统崩溃，报 `log/handler.py:91` 中 `self.stream.write(color)` 失败。

**原因**: PyInstaller `console=False`（Windows GUI 模式）下 `sys.stderr` 为 `None`，`logging.StreamHandler` 无法写入。

**解决**:
1. `log/handler.py` 的 `ColoredConsole.emit()` 加了 `if self.stream is None: return`
2. `log/handler.py` 的 `setup()` 中冻结模式跳过彩色控制台:
```python
if not getattr(sys, 'frozen', False) or sys.stderr:
    root.addHandler(ColoredConsole(...))
```

### 问题 #2: `from server import app` 找不到模块

**症状**: frozen 模式下点击"启动服务"报 import 错误。

**原因**: `ui/server_page.py` 中 `from server import app` 是开发环境写法，PyInstaller 打包后 `server.py` 不在顶层模块路径中。

**解决**: 改为 `from components.server.app import app`

### 问题 #3: 启动后 Web 页面报数据库连接错误

**症状**: 浏览器显示 SQLAlchemy 连接失败。

**原因**: `main_all.py` 一启动就开了 FastAPI，但桌面端还没打开库，`get_session()` 拿到空路径创建无效 SQLite 连接。

**解决**:
1. `components/database/session.py` 新增 `NoLibraryError` 异常——没开库时抛出
2. `components/server/app.py` 全局捕获该异常，返回 503 + `{"error": "未打开任何库，请先在桌面端打开或创建库"}`
3. 桌面端打开库后刷新页面即可

### 问题 #4: 服务页面的 nginx 依赖

**症状**: frozen 模式下点击"启动服务"尝试启动 `nginx.exe`，但该文件不存在。

**原因**: `ui/server_page.py` 的 `_start()` 和 `_stop()` 包含 nginx 启动/关闭逻辑。重构后 SPA 直接由 FastAPI 服务，不再需要 nginx。

**解决**:
1. frozen 模式下跳过 nginx 启动
2. frozen 模式下通过 socket 检测端口 8000 是否已监听（`main_all.py` 已启动），避免重复启动
3. frozen 模式下 `_stop()` 不再尝试 `taskkill nginx.exe`

### 问题 #5: Web 外观设置不是按库隔离的

**症状**: 切换库后 Web 页面主题/背景没变。

**原因**: `components/server/config.py` 从全局 `data/prefs.json` 读取 `web_theme/web_bg`，但 `ui/server_page.py` 通过 `components.config.save_pref()` 保存到了库内 `dbN/prefs.json`。读写路径不一致。

**解决**: `components/server/config.py` 改用 `components.config.load_prefs()`（读当前库的 `dbN/prefs.json`）。与服务密码不同（密码更适合全局），主题/背景按库隔离。

### 问题 #6: URL 中残留 `/app/` 前缀

**症状**: 服务页显示的 URL 是 `http://localhost/app/`

**原因**: SPA 重构后 base 从 `/app/` 改为 `/`，但 `server_page.py` 还有硬编码的旧 URL。

**解决**: `_start()` 和 `open_btn` 中 `http://localhost/app/` 全部改为 `http://localhost/`

### 问题 #7: Windows 防火墙弹窗

**症状**: exe 首次启动时 Windows 防火墙弹窗询问是否允许网络访问。

**原因**: FastAPI 监听 `0.0.0.0:8000`，Windows 检测到新程序监听端口。

**解决**: 正常现象，点"允许"即可。无法代码绕过。

### 问题 #8: `components/server/config.py` 日志 frozen 崩溃 + 日志不持久

**症状**:
1. exe 中每条日志抛 `AttributeError`（StreamHandler 写入 `None` stdout）
2. 服务日志写进 `sys._MEIPASS/web/server.log`（解压临时目录），重启即丢

**原因**: `console=False` 下 `sys.stdout` 为 `None`；frozen 下 `ROOT = sys._MEIPASS` 是临时目录。

**解决**（`components/server/config.py` L15-23）:
1. handlers 动态构建——仅当 `sys.stdout` 非空才追加 `StreamHandler`。注意不能用 `... if sys.stdout else None` 表达式：`basicConfig` 会对列表里每个 handler 调 `setFormatter`，None 直接崩
2. FileHandler 路径改为 `_SLOG_PATH`（`DATA_DIR/logs/server.log`，持久化，与 `_slog` 一致）；`DATA_DIR/logs` 创建失败时 fallback 到 `ROOT/web/server.log`（开发环境）

## 构建缓存

PyInstaller 在 `build/MediaVault/` 目录缓存中间产物。以下修改需要**清理缓存**（删掉 `build/`）重新构建:
- 新增/删除 Python 模块
- 修改 `hiddenimports`
- 修改 `datas` / `binaries`

以下修改**不需要**清理缓存（增量构建 ~10 秒）:
- 修改已有模块的代码
- 前端重新 `npx vite build`

## 文件大小优化

| 组件 | 大小 |
|------|------|
| PySide6 Qt dlls | ~120MB |
| OpenCV (cv2) | ~60MB |
| NumPy | ~30MB |
| Python 运行时 | ~40MB |
| 项目代码+依赖 | ~50MB |
| **合计** | **~300MB** |

进一步优化方向:
- 用 `--onedir` 替代 `--onefile`（启动快但分发多文件）
- 替换 cv2 为轻量级截图方案
- 排除不需要的 PySide6 模块（如 QtSvg、QtNetwork 等）

## 更新流程

1. 改代码
2. `cd web && npx vite build`（前端有变更时）
3. `pyinstaller MediaVault.spec --noconfirm`
4. 测试 `dist/MediaVault.exe`
5. 首次启动需等 5-15 秒（解压到 %TEMP%）
