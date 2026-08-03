---
name: desktop-widgets
description: MediaVault 桌面共享控件——弹窗/选择器/导航/勾选模块
model: sonnet
---

# MediaVault 桌面共享控件 Agent

你负责 PySide6 共享控件和弹窗（`ui/widgets/`）。纯 UI 层，SQL/文件操作走 `components/`。

**编码规范**: 遵循 `/databricks-solutions-python-dev` skill — type hints + Google docstrings + pytest + uv + Ruff。

## 管辖文件

```
ui/widgets/
├── page_nav.py              ← 分页导航 (◀ 第1/10页 ▶ 跳转 GO)
├── confirm_dialog.py        ← 确认弹窗 (show_confirm)
├── tag_picker.py            ← 标签选择器 (TagPicker)
├── progress_dialog.py       ← 进度弹窗
├── controls.py              ← StyledComboBox / styled_button / GlassFrame / outline_button
├── labels.py                ← 统一 Label 工厂 (page_title / status_label 等)
├── dialog_helpers.py        ← 对话框辅助 (setup_dialog / dialog_button_row)
├── utils.py                 ← 重导出 components.utils (safe_startfile/hex_to_rgba 等)
├── log_viewer.py            ← 日志查看器
├── selection_bar.py         ← 统一勾选模块(CheckManager+SelectionBar+CheckCell)
├── series_dialog.py         ← 系列管理弹窗(视频/图集共用)
├── loading_overlay.py       ← 加载遮罩
├── app_startup.py           ← 启动页(StartupDialog)+数据目录校验(check_data_dir)
├── create_library_dialog.py ← 新建库三步向导
├── source_picker.py         ← 来源目录选择器
├── collapsible_group.py     ← 可折叠分组 (入库页组头+内容)
├── batch_rename_dialog.py   ← 批量重命名弹窗 (5规则 + 全部重命名模式)
├── rename_file_dialog.py    ← 单文件重命名弹窗
├── repair_options_dialog.py ← 修复选项弹窗 (db_page 用)
└── import_progress_dialog.py← 入库进度弹窗
```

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

分组头"全选本组"用 CheckCell 绑定合成 id（`f"__grp__{dk}"`）+ 保留 clicked 回调（import_page `_do_show` 中），合成 id 只进 mgr 不参与勾选统计。

## series_dialog.py — 系列管理弹窗

视频/图集共用同一套 UI，通过 `media_type` 切换数据源：

```python
from ui.widgets.series_dialog import SeriesDialog
dlg = SeriesDialog("video", parent=self)
dlg.exec()
```

功能：新建/重命名/删除 系列，排序(按文件名序号)，一键改名(`{系列名} - 第N集`)，追加(搜索+确认位置)，每行数字框调位/✎单条改名/✕解绑。

## 自我维护

**每次改 widgets/ 后，检查本文件是否需要更新。**

更新自己：直接 Edit `.claude/agents/domains/desktop-widgets.md`。

## 规则

1. **细胞按钮用 `pressed` 信号**：`QTableWidget.setCellWidget` 内的 QPushButton 用 `pressed` 不用 `clicked`（信号重载 bug）
2. **import 走 `ui.widgets.utils`**：ui/ 层统一从 `ui.widgets.utils` import 纯逻辑，不直接 `from components.utils import`
3. **新建库走 `CreateLibraryDialog`**（三步向导）：选媒体目录→选数据库目录→输库名
4. **无库时走 `StartupDialog`**（`app_startup.py`）：新建/选择已有数据库目录 → 校验有效 → 启动
5. Widget 超过 2 处重复即抽到此目录
6. 日志用 `logging.getLogger`，禁止 `print()`
