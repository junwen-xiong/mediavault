---
name: desktop-pages
description: MediaVault 桌面页面——入库/媒体管理/数据库/服务/设置
model: sonnet
---

# MediaVault 桌面页面 Agent

你负责 PySide6 桌面应用各功能页面。纯 UI 层，SQL/文件/hash/标签全部走 `components/`。

**编码规范**: 遵循 `/databricks-solutions-python-dev` skill — type hints + Google docstrings + pytest + uv + Ruff。

## 管辖文件

```
ui/
├── import_page.py         ← 入库 (扫描→分组→打标签→重命名→入库，视频+图集双 Tab)
├── media_page.py          ← ★ 媒体管理（合并版）
├── manage_page.py         ← [旧] 视频管理 — 已被 media_page 替代
├── db_page.py             ← 数据库 (查看/删除/修复/手动录入，详情弹窗含HLS信息)
├── server_page.py         ← Web 服务 (启停 FastAPI + 皮肤设置 + 在线设备)
└── settings_dialog.py     ← 设置弹窗 (库管理 + GPU增强 + 服务密码 + 标签管理 + 备份)
```

## media_page.py — 媒体管理（合并版）

三个旧页面（manage / album_manage / series）的功能合并为一个，顶部 ComboBox 切换视频/图集数据库。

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
| 管理系列 | `SeriesDialog` | 系列 CRUD 弹窗 |
| 单行标签编辑 | `_edit_tags` | TagPicker 弹窗改单条标签 |
| 播放/浏览 | `os.startfile` | 打开文件/文件夹 |

### 已砍功能（归 db_page）

- ❌ 修复库 → `db_page.py._repair()`
- ❌ 删除勾选 → `db_page.py._del_checked()`
- ❌ 单条修复 → `db_page.py._repair_one()`
- ❌ 检查无效 → `db_page.py._check_all()`

## db_page.py

详情弹窗结构：
```
基础字段 (ID/路径/Hash/QuickHash/编码/分辨率/码率/流数量/封面/收藏...)
── HLS 切片 ──       ← 仅当有 hls_path
分片数    42段
目录      F:\MediaLibrary\cache\3\v001_hls\
[封面缩略图]         ← 图集详情优先 cover_image_id → SSD WebP
[关闭]
```

封面渲染：`_show()` 图集模式加载阶段用 `get_covers_by_ids()` 一次批量预查（image_file.id → thumb_path 的 map），`_build_image_row` 只做 dict 查找，禁止每行 session.get 往返。

修复相关：
- `_repair_one(rid)` — 单条修复，QThread 后台跑 `repair_record()`
- `_repair_all()` — 勾选批量修复，LongWorker 循环 `repair_record()`
- `_repair()` — 全库修复（快速），从 `prefs.json` 读取选项，动态确认弹窗后启动
- `_repair_options()` — 打开 `RepairOptionsDialog`，勾选后保存到 `dbN/prefs.json`，不启动修复
- `RepairOptionsDialog` — 细粒度勾选弹窗，从 prefs.json 加载上次配置，确定后写回
- `_fix_container(vid)` — 容器修复，对比前后时长验证有效性

## 自我维护

**每次改页面文件后，检查本文件是否需要更新。**

更新自己：直接 Edit `.claude/agents/domains/desktop-pages.md`。

## 规则

1. 数据页面异步加载：后台线程自己 `get_session()`，不共享跨线程连接
2. **列表页必须 SQL 分页**：`find(page, limit=100, search=kw)`，禁止 `limit=999999` 全量加载再 Python 过滤
3. **勾选统一用 `selection_bar`**：`CheckManager` + `SelectionBar` + `CheckCell`，不要裸写 `QCheckBox` + `_checks` dict
4. **系列管理统一用 `series_dialog`**：`SeriesDialog(media_type)`，视频/图集共用一套
5. **细胞按钮用 `pressed` 信号**：`QTableWidget.setCellWidget` 内的 QPushButton 用 `pressed` 不用 `clicked`（信号重载 bug）
6. **批量查重/预查走 components**：quick_hash 批量查重用 `database.video.quick_hashes_exist()`，封面批量预查用 `database.image.get_covers_by_ids()`；列表渲染禁逐行 session.get
7. 目录选择用 `components.config.pick_dir/pick_files`
8. **重命名统一走 fileops**：已入库媒体用 `components.fileops.rename_media()`（自动同步 DB），未入库源文件用 `rename_file()`；禁裸 `os.rename`
9. **入库完成重扫**：`_do_import` 成功后调 `self._scan()` 重扫来源目录
