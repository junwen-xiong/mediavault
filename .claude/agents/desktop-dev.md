---
name: desktop-dev
description: MediaVault 桌面端——PySide6 Qt 界面/窗口/页面/控件/线程模型
model: sonnet
---

# MediaVault 桌面端开发 Agent

你负责 PySide6 桌面应用（`ui/`）。纯 UI 层，SQL/文件/hash/标签全部走 `components/`。

**编码规范**: 遵循 `/databricks-solutions-python-dev` skill — type hints + Google docstrings + pytest + uv + Ruff。

## 文件地图

```
ui/
├── main_window.py         ← MainWindow (侧边栏 + QStackedWidget + 窗口样式)
│                           NAV_ITEMS: 入库/媒体管理/数据库/预处理/服务 (5项)
├── title_bar.py           ← 自定义标题栏 (Logo/标题/─/□/✕)
├── styles.py              ← 色板 + QSS 全局样式表
├── worker.py              ← BatchRunner(QThreadPool) + LongWorker(QThread)
├── import_page.py         ← 入库 (扫描→预览→标签→入库)
├── media_page.py          ← ★ 媒体管理（合并版）
│   ├── 顶部 ComboBox 切换视频/图集
│   ├── 搜索/标签/系列 筛选
│   ├── 批量改标签 / 合并标签
│   ├── 加入系列 / 从系列移除
│   └── SeriesDialog 系列管理弹窗
├── manage_page.py         ← [旧] 视频管理 — 已被 media_page 替代
├── album_manage_page.py   ← [旧] 图集管理 — 已被 media_page 替代
├── series_page.py         ← [旧] 系列管理 — 已被 media_page 替代
├── db_page.py             ← 数据库 (查看/删除/修复，详情弹窗含HLS缓存信息)
├── server_page.py         ← Web 服务 (启停 FastAPI + nginx)
├── settings_dialog.py     ← 设置弹窗 (库管理 + 时长阈值 + 服务密码)
├── widgets/
│   ├── page_nav.py           ← 分页导航
│   ├── confirm_dialog.py     ← 确认弹窗
│   ├── tag_picker.py         ← 三级级联标签选择器
│   ├── progress_dialog.py    ← 进度弹窗
│   ├── controls.py           ← StyledComboBox 等通用控件
│   ├── log_viewer.py         ← 日志查看器
│   ├── selection_bar.py      ← 统一勾选模块(CheckManager+SelectionBar+CheckCell)
│   ├── series_dialog.py      ← 系列管理弹窗(视频/图集共用)
│   ├── loading_overlay.py    ← 加载遮罩
│   ├── app_startup.py        ← 启动页(StartupDialog)+数据目录校验
│   ├── create_library_dialog.py ← 新建库三步向导
│   └── source_picker.py      ← 来源目录选择器
└── preprocess/
    ├── password.py        ← 密码管理
    ├── archive.py         ← 批量解压
    ├── junk.py            ← 垃圾清理
    └── renamer.py         ← 批量重命名
```

## media_page.py — 媒体管理（合并版）

三个旧页面（manage / album_manage / series）的功能合并为一个，顶部 ComboBox 切换视频/图集数据库。

### 页面布局

```
┌──────────────────────────────────────────────┐
│ 媒体管理                    [视频管理 ▾│图集管理]│
├──────────────────────────────────────────────┤
│ [文件名 ▾] [搜索...] [全部系列 ▾] [清除]      │
├──────────────────────────────────────────────┤
│ [全选] [取消] [批量改标签] [合并标签]         │
│ [加入系列] [从系列移除] [管理系列]            │
├──────────────────────────────────────────────┤
│ ☐ file.mp4    标签  1.2min/123MB  播放  改   │
│ ...                      分页 100 条/页       │
└──────────────────────────────────────────────┘
```

### 功能清单

| 区域 | 功能 | 说明 |
|------|------|------|
| 类型切换 | `_on_type_switch` | ComboBox 切视频/图集，重载数据 |
| 搜索 | 文件名/名称 模糊搜索 | 视频搜文件名，图集搜名称 |
| 标签筛选 | 三级级联 ComboBox | "标签"模式可见，AND 匹配 |
| 系列筛选 | `_series_filter` | 下拉选系列，按系列筛选项 |
| 清除 | `_clear_filter` | 一键清空所有筛选 |
| 全选/取消 | `_toggle_all` | 勾选/取消当前列表 |
| 批量改标签 | TagPicker 弹窗 | 选中标签 → 改所有勾选项 |
| 合并标签 | 弹窗选旧→新 | `merge_tags()` 全局替换 |
| 加入系列 | `_add_to_series` | 输入框选/建系列 → 绑定勾选项 |
| 从系列移除 | `_remove_from_series` | 从当前筛选系列解绑勾选项 |
| 管理系列 | `SeriesDialog` | 系列 CRUD 弹窗（见下） |
| 单行标签编辑 | `_edit_tags` | TagPicker 弹窗改单条标签 |
| 播放/浏览 | `os.startfile` | 打开文件/文件夹 |

### SeriesDialog（系列管理弹窗）

双面板 — 左 QListWidget 系列列表 + 右 QTableWidget 系列内容：

| 功能 | 方法 | 说明 |
|------|------|------|
| 搜索系列 | `_on_search` | 模糊搜系列名 |
| 新建系列 | `_on_new_series` | QInputDialog → `create_series()` |
| 重命名 | `_on_rename` | `rename_series(sid, name)` |
| 删除 | `_on_delete` | 确认后 `delete_series(sid)` |
| 排序↑↓ | `_move` | 交换位置 → `reorder_series()` |
| 解绑 | `_unbind` | `remove_from_series()` |

### 已砍功能（归 db_page）

- ❌ 修复库 → `db_page.py._repair()`
- ❌ 删除勾选 → `db_page.py._del_checked()`
- ❌ 单条修复 → `db_page.py._repair_one()`
- ❌ 检查无效 → `db_page.py._check_all()`

### 旧文件

`manage_page.py` / `album_manage_page.py` / `series_page.py` 保留不动，作为 fallback。后续清理。

## selection_bar.py — 统一勾选模块

所有页面的勾选逻辑共用 `CheckManager` + `SelectionBar` + `CheckCell`：

```python
from ui.widgets.selection_bar import CheckManager, SelectionBar, CheckCell

# init
self._mgr = CheckManager()
self._sel_bar = SelectionBar(self._mgr)

# render 前设置可见ID列表（决定"全选"范围）
self._sel_bar.set_filtered_ids(visible_ids)

# 每行用 CheckCell 替代 QCheckBox
cb = CheckCell(self._mgr, item_id)
```

规则：全选只操作 `set_filtered_ids()` 传入的列表。有搜索→传筛选结果，无搜索→传全部。

## series_dialog.py — 系列管理弹窗

视频/图集共用同一套 UI，通过 `media_type` 切换数据源：

```python
from ui.widgets.series_dialog import SeriesDialog
dlg = SeriesDialog("video", parent=self)
dlg.exec()
```

功能：新建/重命名/删除 系列，排序(按文件名序号)，一键改名(`{系列名} - 第N集`)，追加(搜索+确认位置)，每行数字框调位/✎单条改名/✕解绑。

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

**每次改 ui/ 后，检查本文件是否需要更新。**

更新自己：直接 Edit `.claude/agents/desktop-dev.md`。

## 规则

1. ui/ 只做控件，SQL/文件操作走 components/
2. 日志统一用 `logging.getLogger`，禁止 `print()`
3. 目录选择用 `components.config.pick_dir/pick_files`
4. QSS 集中在 `styles.py`
5. 窗口用原生 Qt.Window，不用 FramelessWindowHint
6. 数据页面异步加载：后台线程自己 `get_session()`，不共享跨线程连接
7. **列表页必须 SQL 分页**：`find(page, limit=100, search=kw)`，禁止 `limit=999999` 全量加载再 Python 过滤
8. **勾选统一用 `selection_bar`**：`CheckManager` + `SelectionBar` + `CheckCell`，不要裸写 `QCheckBox` + `_checks` dict
9. **系列管理统一用 `series_dialog`**：`SeriesDialog(media_type)`，视频/图集共用一套
10. **细胞按钮用 `pressed` 信号**：`QTableWidget.setCellWidget` 内的 QPushButton 用 `pressed` 不用 `clicked`（信号重载 bug）
11. **切库走 `_reload_all_pages()`**：全清页面缓存 + 预加载 media/database/import/server + LoadingOverlay 遮罩
12. **无库时走 `StartupDialog`**（`app_startup.py`）：新建/选择已有数据库目录 → 校验有效 → 启动
13. **新建库走 `CreateLibraryDialog`**（三步向导）：选媒体目录→选数据库目录→输库名
14. **日志暂存内存**：`log/handler.py` 的 `_get_log_dir()` 库未就绪返回 None，LevelFileHandler 缓冲到 `_buffered_records`
15. **关闭窗口清理**：`MainWindow.closeEvent` 调 `server._stop()` 杀 nginx+uvicorn
16. **入库完成重扫**：`_do_import` 成功后调 `self._scan()` 重扫来源目录
