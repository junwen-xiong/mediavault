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
├── styles.py              ← C 色板 + RGBA + QSS 全局样式表
├── worker.py              ← BatchRunner(QThreadPool) + LongWorker(QThread)
├── import_page.py         ← 入库 (扫描→分组→打标签→重命名→入库，视频+图集双 Tab)
├── media_page.py          ← ★ 媒体管理（合并版）
│   ├── 顶部 ComboBox 切换视频/图集
│   ├── 搜索/标签/系列 筛选
│   ├── 批量改标签 / 合并标签
│   ├── 加入系列 / 从系列移除
│   └── SeriesDialog 系列管理弹窗
├── manage_page.py         ← [旧] 视频管理 — 已被 media_page 替代
├── album_manage_page.py   ← [旧] 图集管理 — 已被 media_page 替代
├── series_page.py         ← [旧] 系列管理 — 已被 media_page 替代
├── db_page.py             ← 数据库 (查看/删除/修复/手动录入，详情弹窗含HLS信息)
├── server_page.py         ← Web 服务 (启停 FastAPI + 皮肤设置 + 在线设备)
├── settings_dialog.py     ← 设置弹窗 (库管理 + GPU增强 + 服务密码 + 标签管理 + 备份)
├── widgets/
│   ├── page_nav.py           ← 分页导航 (◀ 第1/10页 ▶ 跳转 GO)
│   ├── confirm_dialog.py     ← 确认弹窗 (show_confirm)
│   ├── tag_picker.py         ← 标签选择器 (TagPicker)
│   ├── progress_dialog.py    ← 进度弹窗
│   ├── controls.py           ← StyledComboBox / styled_button / GlassFrame / outline_button
│   ├── labels.py             ← 统一 Label 工厂 (page_title / status_label 等)
│   ├── dialog_helpers.py     ← 对话框辅助 (setup_dialog / dialog_button_row)
│   ├── utils.py              ← 重导出 components.utils (safe_startfile/hex_to_rgba 等)
│   ├── log_viewer.py         ← 日志查看器
│   ├── selection_bar.py      ← 统一勾选模块(CheckManager+SelectionBar+CheckCell)
│   ├── series_dialog.py      ← 系列管理弹窗(视频/图集共用)
│   ├── loading_overlay.py    ← 加载遮罩
│   ├── app_startup.py        ← 启动页(StartupDialog)+数据目录校验(check_data_dir)
│   ├── create_library_dialog.py ← 新建库三步向导
│   ├── source_picker.py      ← 来源目录选择器
│   ├── collapsible_group.py  ← 可折叠分组 (入库页组头+内容)
│   ├── batch_rename_dialog.py← 批量重命名弹窗 (5规则 + 全部重命名模式)
│   ├── rename_file_dialog.py ← 单文件重命名弹窗
│   ├── repair_options_dialog.py ← 修复选项弹窗 (db_page 用)
│   └── import_progress_dialog.py ← 入库进度弹窗
└── preprocess/
    ├── password.py        ← 密码管理
    ├── archive.py         ← 批量解压
    ├── organizer.py       ← 文件整理 (懒加载目录树 + 右键批量操作)
    └── tag_manage.py      ← 标签管理 (增删改查 + 合并 + 导入导出)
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

分组头"全选本组"用 CheckCell 绑定合成 id（`f"__grp__{dk}"`）+ 保留 clicked 回调
（import_page `_do_show` 中），合成 id 只进 mgr 不参与勾选统计（checked_ids 不读它）。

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

## 数据库页面 (db_page.py)

详情弹窗结构：
```
基础字段 (ID/路径/Hash/QuickHash/编码/分辨率/码率/流数量/封面/收藏...)
── HLS 切片 ──       ← 仅当有 hls_path
分片数    42段
目录      F:\MediaLibrary\cache\3\v001_hls\
[封面缩略图]         ← 图集详情优先 cover_image_id → SSD WebP
[关闭]
```

封面渲染：`_show()` 图集模式加载阶段用 `get_covers_by_ids()` 一次批量预查
（image_file.id → thumb_path 的 map），`_build_image_row` 只做 dict 查找，
禁止每行 session.get 往返。

手动录入：`_manual_add_video` → `pick_files`（多选视频），
`_manual_add_image` → `pick_dir`（选图集文件夹）。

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
17. **重命名统一走 fileops**：已入库媒体用 `components.fileops.rename_media(rid, type, new_name)`（自动同步 DB），未入库源文件用 `rename_file(old, new)`；ui/ 禁裸 `os.rename`
18. **批量查重/预查走 components**：quick_hash 批量查重用 `database.video.quick_hashes_exist()`（带 500 分块），封面批量预查用 `database.image.get_covers_by_ids()`；列表渲染禁逐行 session.get
