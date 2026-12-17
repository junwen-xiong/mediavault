# 第二阶段：功能正确性修复

> 目标：修会导致错误结果/UI 异常的 bug + 补全关键缺失的实现

---

## 2.1 ensure_metadata() NameError

- **文件**: `components/database/video.py`
- **来源**: db-dev (M1)
- **根因**: L569 `file_hash(fp)` / L577 `quick_hash(fp)` 未 import（只导入了 `get_video_duration, capture_thumb, thumb_path_for`）
- **影响**: repair_record 遇到缺 md5 的旧记录时抛出 NameError，被外层 except 吞掉，修复以误导性错误失败
- **修复**: 补 `from components.hashing import file_hash, quick_hash`

---

## 2.2 ensure_hls 未传 format_name

- **文件**: `components/database/video.py`
- **来源**: repair-dev (问题 1)
- **根因**: L719 `is_browser_compatible(vc, ac, ext)` 缺第 4 参数 `format_name`，probe_info 就在手里
- **影响**: mpegts 伪装成 .mp4 被误判兼容 → `-c copy` 切出坏流
- **修复**: 改为 `is_browser_compatible(vc, ac, ext, probe_info.get("format_name", ""))`

---

## 2.3 check_all_records 中文目录名

- **文件**: `components/database/video.py`
- **来源**: repair-dev (问题 6)
- **根因**: L848 `video_dir = os.path.join(library_root, "视频")`，实际库目录是英文 `video`
- **影响**: "视频" 目录不存在 → lib_files 为空 → 所有丢失文件"可找回"功能失效
- **修复**: 改为 `"video"`

---

## 2.4 passwords.json 未打包

- **文件**: `MediaVault.spec`
- **来源**: packager (问题 1)
- **根因**: datas 缺 `('data/passwords.json', 'data')`
- **影响**: exe 中"解压自动匹配密码"功能静默失效
- **修复**: datas 加一行 `('data/passwords.json', 'data')`；注意需要清 `build/` 后重新构建

---

## 2.5 frozen 环境 StreamHandler 防护

- **文件**: `components/server/config.py`
- **来源**: packager (问题 2)
- **根因**: `logging.StreamHandler(sys.stdout)` 在 console=False 下 stdout 为 None，且 `logging.FileHandler(ROOT/web/server.log)` 写临时目录、重启丢失
- **修复**: StreamHandler 加 `if sys.stdout` 守卫；FileHandler 改用 `DATA_DIR/logs/server.log`

---

## 2.6 图集 fingerprint 查重缺失

- **文件**: `components/app/image_ingest.py`, `components/image/scanner.py`
- **来源**: ingest-dev (问题 2)
- **根因**: `scan_album_images` 内联计算 fingerprint 但从未调用 `album_fingerprint()` / `get_by_fingerprint()`；重复图集被 UNIQUE 约束兜底报 error 而非 dup
- **修复**: 入库前调用 `get_by_fingerprint(fp)` 查重，重复则返回 dup 状态而非靠 DB 报错

---

## 2.7 图集先落库后移动 → 移动失败留脏数据

- **文件**: `components/app/image_ingest.py`
- **来源**: ingest-dev (问题 3)
- **根因**: `album_add + add_images_batch` → `shutil.move`，移动失败 DB 不回滚，且 fingerprint UNIQUE 阻止重试
- **修复**: 移动失败时 `delete_one(aid)` + `delete_album_images(aid)` 回滚，或改为先移动后落库（与视频流程一致）

---

## 2.8 `_BEHIND_NGINX` 复活

- **文件**: `components/server/config.py`
- **来源**: web-dev (问题 2, 6)
- **根因**: `_BEHIND_NGINX = False`（注释说 nginx 盘符重复），但 nginx 侧已修好（前缀匹配），X-Accel 分支全成死代码
- **影响**: 所有视频/TS/图片/缩略图全都经 Python FileResponse 转发，大文件性能极差
- **修复**: 改为 `_BEHIND_NGINX = os.environ.get("MV_NGINX") == "1"`，开发环境传 `MV_NGINX=1`；测试 nginx 前缀匹配与 `_serve_file` header 格式兼容性

---

## 2.9 404 处理器覆盖 HTTPException

- **文件**: `components/server/app.py`
- **来源**: web-dev (问题 3)
- **根因**: 所有非 `/api` 的 404（含 `/stream/{vid}` 不存在的视频、HLS 分片缺失）都返回 SPA index.html（200）
- **影响**: `<video>` 标签拿到 HTML 而非 404，播放器无法正确处理
- **修复**: 区分 API 404（返回 JSON）和 SPA 路由（返回 index.html）；或至少对 `/stream/*` `/hls/*` `/album_img/*` 返回真正的 404

---

## 2.10 Web 端 fixed + backdrop-filter 全量排查

- **文件**: `web/src/views/VideoDetailView.vue`, `web/src/components/TagFilterButton.vue`
- **来源**: web-vue-dev (P1)
- **根因**: `.playlist-panel`（L271-274）和 `.tag-popup`（L106 inline style）同时 `position: fixed` + `backdrop-filter: blur()`
- **影响**: 与已记录的 AppTopbar bug 同构——fixed + blur 创建渲染层导致定位跟随滚动
- **修复**: 去掉 backdrop-filter，该用半透明纯色 `rgba(10,15,26,.97)` 替代

---

## 2.11 自动播下一集丢失筛选上下文

- **文件**: `web/src/views/VideoDetailView.vue`
- **来源**: web-vue-dev (P2)
- **根因**: L79 `router.push(\`/video/${next_vid}\`)` 未带 `route.query`
- **影响**: 自动播放后 tags/sort/fav/series 等筛选全部丢失
- **修复**: 改为 `router.push({ path: \`/video/${next_vid}\`, query: route.query })`

---

## 2.12 图集详情推荐标题色偏离

- **文件**: `web/src/views/AlbumDetailView.vue`
- **来源**: web-vue-dev (P3)
- **根因**: L382 `.rec-group h4 { color: var(--text-dim) }`，定义要求 `#e9a040` 金
- **修复**: 改为 `color: #e9a040`

---

## 2.13 ui 层直接 SQL

- **文件**: `ui/import_page.py`, `ui/db_page.py`
- **来源**: desktop-dev (问题 1)
- **根因**:
  1. import_page.py:834-844 内联 `select(Video.quick_hash)` 在主线程回调中执行，阻塞 UI
  2. db_page.py:359-364 渲染每行时主线程 `session.get(ImageFile, ...)`，N 行 N 次 DB 往返
- **修复**: 封装成 `components/database/video.py` 的 `get_quick_hashes()` 和 `image.py` 的 `get_cover_map()` 批量接口

---

## 2.14 ui 层直接文件操作

- **文件**: `ui/db_page.py`, `ui/import_page.py`, `ui/server_page.py`, `ui/widgets/rename_file_dialog.py`
- **来源**: desktop-dev (问题 2)
- **根因**: 5 处 `os.rename`/`os.remove`/`shutil.copy2` 裸用，规则 1 要求走 `components/fileops`
- **修复**: 替换为 `components.fileops.rename_media` / `safe_move` 等

---

## 2.15 tag_manage 细胞按钮用 clicked

- **文件**: `ui/preprocess/tag_manage.py`
- **来源**: desktop-dev (问题 4)
- **根因**: L204/215 `edit_btn.clicked.connect(...)` / `del_btn.clicked.connect(...)`，按钮在 QTableWidget.setCellWidget 中
- **影响**: PySide6 cellWidget 内的 clicked 信号有重载 bug
- **修复**: 改为 `.pressed.connect(...)`

---

## 2.16 import 未走 ui.widgets.utils 重导出

- **文件**: `ui/import_page.py`, `ui/media_page.py`, `ui/widgets/series_dialog.py`, `ui/widgets/tag_picker.py`, `ui/widgets/page_nav.py`
- **来源**: desktop-dev (问题 5)
- **根因**: 5 处 `from components.utils import` 应改为 `from ui.widgets.utils import`
- **修复**: 批量替换 import 路径

---

## 2.17 NVENC 驱动版本检查缺失

- **文件**: `components/transcode.py`
- **来源**: repair-dev (问题 4)
- **根因**: `_check_nvenc` 只查 `"h264_nvenc" in stdout`，未校验驱动 ≥610.74 (API 13.1)
- **影响**: 老驱动可能失败但无提示
- **修复**: 解析 ffmpeg stdout 的 NVENC API 版本号，或至少 `nvidia-smi` 查驱动版本

---

## 2.18 目录选择未统一走 pick_dir/pick_files

- **文件**: 8 处（db_page/settings_dialog/server_page/app_startup 等）
- **来源**: desktop-dev (问题 3)
- **根因**: 裸用 QFileDialog，规则 3 要求统一走 `components.config.pick_dir/pick_files`
- **修复**: 替换为 pick_dir（单选目录）/ pick_files（多选文件）

---

## 2.19 database/image.py 反向 import app 层

- **文件**: `components/database/image.py`
- **来源**: repair-dev (问题 5)
- **根因**: L546 函数内 `from components.app.image_repair import _sync_image_files, _fix_cover`——数据层反向依赖应用层
- **修复**: `_sync_image_files`/`_fix_cover` 下沉到 `components/database/image.py`，app 层改为向下 import

---

## 2.20 image_repair.py docstring 描述已废弃流程

- **文件**: `components/app/image_repair.py`
- **来源**: repair-dev (问题 8)
- **根因**: 模块 docstring 写"发现新图集 → 入库"，实际以 DB 为准（CLAUDE.md 注意事项 7）
- **修复**: 更新 docstring 为实际行为

---

## 2.21 import_page 勾选未用 CheckCell

- **文件**: `ui/import_page.py`
- **来源**: desktop-dev (问题 6)
- **根因**: 已 import CheckCell 但不用，全程裸 QCheckBox + 手动 toggle
- **修复**: 图集行/文件行替换为 CheckCell
