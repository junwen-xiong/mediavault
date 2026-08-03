# 第三阶段：规范化 + 技术债清理

> 目标：agent 定义同步、代码整洁、类型/文档完善

---

## 3.1 Agent 定义文件更新（6 个文件过期）

### 3.1.1 desktop-dev

- **文件**: `.claude/agents/desktop-dev.md`
- **问题**:
  - 文件地图过期：`junk.py`/`renamer.py` 不存在，`album_manage_page.py`/`series_page.py` 不存在，未收录 `organizer.py`/`tag_manage.py`/`icons.py`/`collapsible_group.py`/`import_progress_dialog.py` 等
  - 窗口设计段落仍写 `WM_NCCALCSIZE → True 去掉顶部白边`（代码已删除该拦截）
  - 色板段落是旧 8 色，实际 styles.py 已是新场景色板
  - widget 目录缺少 `labels.py`/`dialog_helpers.py`/`utils.py`/`batch_rename_dialog.py`/`rename_file_dialog.py`/`repair_options_dialog.py`

### 3.1.2 web-dev

- **文件**: `.claude/agents/web-dev.md`
- **问题**:
  - `routes_media.py` 已死（无任何路由文件 import + `web/templates/` 目录不存在）
  - Jinja2 页面已被 SPA 取代
  - `MV_NGINX=1` 无人读取
  - X-Accel 文档与实践不符

### 3.1.3 web-vue-dev

- **文件**: `.claude/agents/web-vue-dev.md`
- **问题**:
  - 项目目录是 `web/` 不是 `web-vue/`
  - 路由 base 是 `/` 不是 `/app/`
  - 挂载路径是根路径不是 `/app/`

### 3.1.4 ingest-dev

- **文件**: `.claude/agents/ingest-dev.md`
- **问题**:
  - cv2 规则与实现冲突（第一阶段修复后同步更新文档）
  - 图集流程第 1 步写"指纹 → album_fingerprint() 查重"但实现未做（第二阶段修复后更新）

### 3.1.5 repair-dev

- **文件**: `.claude/agents/repair-dev.md`
- **问题**:
  - 文件地图写 `server.py ← /stream/...`，实际是 `components/server/routes_stream.py`
  - rules 5 对应 `ensure_hls` 传 format_name 未落实（第二阶段修复后更新）

### 3.1.6 db-dev

- **文件**: `.claude/agents/db-dev.md`
- **问题**:
  - 恢复流程伪代码缺 series_item 清理
  - "备份"节写"video.json 含所有字段"与实现不符（缺 quick_hash/cache_path/hls_path）

---

## 3.2 死代码清理

| # | 文件 | 内容 | 类型 |
|---|------|------|------|
| 1 | `components/image/scanner.py` | `album_thumb_path` / `generate_album_thumb` / `generate_album_thumbs`（JPEG 三件套） | 死函数 |
| 2 | `components/storage.py` | `file_bucket` / `reset_bucket_state` | 死函数 |
| 3 | `ui/worker.py` | `restart_worker` 无调用方 | 死函数 |
| 4 | `ui/widgets/utils.py` | `SearchDebouncer` 无调用方 | 死类 |
| 5 | `components/server/routes_media.py` | 整个文件未被 app.py 注册 | 死文件 |
| 6 | `web/src/components/TagEditor.vue` | 无任何引用 | 死组件 |
| 7 | `web/src/style.css` | `.glass` / `.glass-card` / `.glass-topbar` 无组件使用 | 死 CSS |
| 8 | `web/index.html` | `id="particles"` canvas 与 ParticleBg.vue 重复 | 重复元素 |
| 9 | `tests/test_all.py` | `skip_if` 装饰器定义后从未使用 | 死代码 |
| 10 | `tests/test_all.py` L74 | `library.DATA_DIR = os.path.join(..., "conftest.py")` 被立即覆盖 | 死语句 |
| 11 | `ui/import_page.py` L25 | `import QFileDialog` 未使用 | 死 import |
| 12 | `ui/db_page.py` L470-471 | 内联 import `get_session, Video, Album` 未使用 | 死 import |
| 13 | `ui/import_page.py` L37 + L676 | 重复 `from components.app import ingest_albums` | 重复 import |

---

## 3.3 类型标注补充

### components/ 层

| 文件 | 缺失 |
|------|------|
| `components/library.py` | `_next_id` / `_lib_dir` / `_cfg_path` / `current` / `_ensure_loaded` 缺 docstring + 返回类型 |
| `components/database/video.py` | `delete_one` / `update_one` / `set_tags` 缺返回类型 |
| `components/database/image.py` | 同上 |
| `components/database/series.py` | `rename_series` / `remove_from_series` / `reorder_series` 缺返回类型 |
| `components/backup.py` | `dump_video` / `dump_image` / `restore_video` / `restore_image` 缺返回类型 |
| `components/hashing.py` | `image_ext: set = None` 缺泛型参数 |
| `components/tagger.py` | `__import__("sqlmodel")` hack 改正常顶部导入 |

### ui/ 层

| 文件 | 缺失 |
|------|------|
| `ui/title_bar.py` | `TitleBar.__init__(self, parent=None)` 无类型标注 |
| `ui/widgets/tag_picker.py` | `selected: list` 无泛型 |
| `ui/worker.py` | `restart_worker` 的 `holder` / `task_fn` 无类型标注 |
| `ui/preprocess/organizer.py` | 1229 行旧风格，全文件缺类型 |

### server/ 层

| 文件 | 缺失 |
|------|------|
| `components/server/helpers.py` | `_enrich_media` / `_serve_file` / `_fav_connect` / `_migrate_favs` 缺返回类型 |
| `components/server/auth.py` | `require_auth` 缺返回类型 |
| `components/server/routes_media.py` | `_render_index` / `_empty_index_response` 零类型 hint |

---

## 3.4 docstring 补充

- **db-dev 管辖**: `library.py` 内部函数全部无 docstring；CRUD 函数多为单行摘要非 Google 风格
- **ingest-dev 管辖**: `extract_pattern` / `scan_videos` / `get_video_resolution` / `check_video_valid` / `scan_images` / `scan_album_folders` 无 docstring
- **server/**: 全目录 Google docstrings 几乎为零，仅 `routes_series.py` 和 `routes_api.py` 少数几处有
- **ui/preprocess/**: organizer.py / tag_manage.py / archive.py 大量函数无 docstring

---

## 3.5 其他规范化

### 3.5.1 tagger.py 与 tag_manager.py 功能重复

- **文件**: `components/tagger.py`, `components/tag_manager.py`
- **来源**: db-dev (L6)
- **修复**: tag_manager 整体委托 tagger（`tag_delete`/`delete`、`merge_tags`/`merge`、`tag_list`/`list_all`、`tag_search`/`search` 近乎相同）

### 3.5.2 import_page 调试残留

- **文件**: `ui/import_page.py`
- **来源**: ingest-dev (问题 10)
- **修复**: 删除 L1133 `_log.info(f"GROUP_CHECKBOXES: {group_states}")`

### 3.5.3 tagger.py `__import__("sqlmodel")` hack

- **文件**: `components/tagger.py`
- **来源**: db-dev (L3)
- **修复**: L84/279/296 改为顶部正常 `from sqlmodel import select, func, ...`

### 3.5.4 视频流程文档与实际顺序对齐

- **文件**: `.claude/agents/ingest-dev.md`
- **来源**: ingest-dev (问题 11)
- **修复**: 更新流程图：实际顺序是时长→分桶→移动→截图（文档写截图在移动前）

### 3.5.5 内联 setStyleSheet 色值收拢

- **范围**: `ui/db_page.py` 40+ 处、`ui/import_page.py` 60+ 处
- **问题**: `color: red`、`#00b894` 等硬编码色值不在色板 C 中
- **修复**: 逐步替换为 styles.py 色板引用

### 3.5.6 nginx conf 盘符范围扩展

- **文件**: `nginx/conf/nginx.conf`
- **问题**: 盘符硬编码 C–H，库在其他盘会 404
- **修复**: 改为泛用正则或加盘符

### 3.5.7 frozen 下自定义背景持久化

- **文件**: `ui/server_page.py`, `components/server/app.py`
- **来源**: packager (问题 4)
- **问题**: frozen 下背景图拷入 `sys._MEIPASS/web/static/bg/`，重启丢失
- **修复**: frozen 模式写入 `DATA_DIR` 或当前库目录

### 3.5.8 frozen 下服务状态更新

- **文件**: `ui/server_page.py`
- **来源**: packager (问题 5)
- **问题**: frozen 下端口已监听时 `_start()` 提前 return，状态卡片仍显示"服务未启动"
- **修复**: 提前 return 前刷新状态 UI

### 3.5.9 测试文件拆分

- **文件**: `tests/test_all.py`
- **来源**: unit-test
- **修复**: 拆分为 `test_utils.py` / `test_hashing.py` / `test_tagger.py` / `test_fileops.py` / `test_worker.py` 等逐模块文件

---

## 执行说明

第三阶段为持续改进项，建议在后续日常开发中逐步完成，不要求一次全部修完。优先完成：

1. **3.1 Agent 定义文件更新**（保持文档与代码同步）
2. **3.2 死代码清理**（减小维护负担）
3. **3.3/3.4 类型标注 + docstring**（新代码严格执行，旧代码渐进补充）
