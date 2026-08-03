# 第一阶段：安全 + 稳定性修复

> 目标：堵安全漏洞 + 修会导致崩溃/数据丢失的 bug

## 1.1 备份恢复：标签全部丢失

- **文件**: `components/backup.py`
- **来源**: db-dev (H1)
- **根因**: `dump_video`/`dump_image` 只序列化媒体表，不写顶层 `"tags"` key；`restore_*` 从 `data.get("tags", [])` 读永远为空
- **影响**: 备份恢复后所有标签（tag 表 + video_tag/album_tag 关联）静默丢失
- **修复**:
  1. `dump_video()` 增加 `"tags"` 层：遍历 video.db 的 tag 表 + video_tag 表完整序列化
  2. `dump_image()` 增加 `"tags"` 层：遍历 image.db 的 tag 表 + album_tag 表完整序列化
  3. `dump_video()` 补 `quick_hash`/`cache_path`/`hls_path` 字段
  4. `dump_image()` 确认 albums + image_file 所有字段完整
- **关联**: 问题 1.2（FK 崩溃同源）

---

## 1.2 备份恢复：series_item FK 崩溃

- **文件**: `components/backup.py`
- **来源**: db-dev (H2)
- **根因**: `restore_video`/`restore_image` 清表序列缺 `DELETE FROM series_item`，但 `PRAGMA foreign_keys=ON` 且 `series_item.video_id/album_id` 有 FK → videos/albums
- **影响**: 库里有任何系列绑定时恢复即抛 `IntegrityError`，整个 restore 失败
- **修复**: 清表顺序补上 `session.exec(text("DELETE FROM series_item"))`（在 DELETE videos/albums 之前）
- **注意**: 同步修复 `.claude/agents/db-dev.md` 的恢复流程伪代码

---

## 1.3 Web 鉴权裸奔

- **文件**: `components/server/auth.py`, `routes_stream.py`, `routes_album.py`, `routes_api.py`
- **来源**: web-dev (问题 5)
- **根因**: 没有鉴权中间件，各路由零散手写 `_check_auth(request)` 覆盖严重不齐
- **影响**: 设了密码后以下端点仍裸奔：全部 `/stream/*`、`/hls/*`、`/raw/*`、`/thumb/*`、`/download/*`、`/album_img/*`、`/album_thumb/*`、`/api/media*`、`/api/tags*`、`/api/favorite`、`/api/stats` 等
- **修复**:
  1. 在 `app.py` 添加 `AuthMiddleware`（BaseHTTPMiddleware），对所有路由统一鉴权
  2. 白名单放行: `/api/login`、`/api/ping`、`/static/*`
  3. 清理各路由文件中的零散 `_check_auth` 调用和未使用 import

---

## 1.4 `/logout` 路由从未注册

- **文件**: `components/server/auth.py`
- **来源**: web-dev (问题 1)
- **根因**: `@app.get("/logout")` + `async def logout` 嵌套在 `_check_auth` 函数内部、位于无条件 `return True` 之后——Python AST 解析为 `_check_auth` 函数体延续，路由装饰器永不执行
- **影响**: `GET /logout` 从未注册，用户只能等 token 过期
- **修复**: 把 `logout` 路由移到模块顶层（或用 APIRouter 注册到 app）

---

## 1.5 HLS 路径穿越（安全漏洞）

- **文件**: `components/server/routes_stream.py`
- **来源**: web-dev (问题 2) + repair-dev (问题 7)
- **根因**: `/hls/{vid}/{file}` 的 `file` 参数无净化，`os.path.join(hls_dir, file)` 接受 `../`
- **影响**: 可读取 HLS 目录外的任意 .ts/.m3u8 文件（配合鉴权裸奔可读服务器任意文件）
- **修复**:
  1. `file = os.path.normpath(file)` 后校验 `os.path.commonpath([hls_dir, resolved]) == hls_dir`
  2. 或简化为：`if ".." in file or file.startswith("/"): raise HTTPException(400)`

---

## 1.6 cv2 违规（ingest-dev 规则 3）

- **文件**: `components/video/scanner.py`
- **来源**: ingest-dev (问题 1)
- **根因**: 3 处 `import cv2`：`_get_video_resolution_inner()`(L54)、`_check_video_valid_inner()`(L82)、`_get_video_duration_inner()`(L147)。agent 定义文件明确"**禁止 cv2/OpenCV。只用 ffmpeg**"
- **影响**: cv2 VideoCapture 挂起无超时、timeout_wrapper 整个模块只为此存在、packager 需打包 60MB cv2；`probe()` 已有现成 ffprobe 封装且 video_ingest 已在用
- **修复**:
  1. 分辨率 → `probe()` 的 `width`/`height` 字段
  2. 有效性 → `probe()` 返回 None 即无效
  3. 时长 → `probe()` 的 `duration` 字段
  4. 删除 `components/video/timeout_wrapper.py`
  5. 如果 cv2 无其他调用方，从 `MediaVault.spec` hiddenimports 移除

---

## 1.7 stream_transcode 无并发限制 + 绕过 nginx

- **文件**: `components/server/routes_stream.py`
- **来源**: repair-dev (问题 2, 3)
- **根因**:
  1. `_bg_transcode` 用裸 `threading.Thread`，每请求一个，与 `pre_transcode` 的 `BoundedSemaphore(2)` 脱节
  2. `return FileResponse(src, ...)` 大文件直接经 Python 流出
- **影响**: 并发请求无限拉 ffmpeg + Python 转发大文件
- **修复**:
  1. 复用 `pre_transcode(vid, ..., wait=False)`（已内置 Semaphore + GPU 路径）
  2. `return _serve_file(src, _guess_mime(src))` 走 X-Accel-Redirect

---

## 1.8 pytest 恒绿

- **文件**: `tests/test_all.py`
- **来源**: unit-test (P1-1, P1-2)
- **根因**: 自定义 `@test` 装饰器捕获所有 `AssertionError`/`Exception` 后只计数不重抛 → pytest 永远 PASS
- **影响**: CI 和覆盖率全部失真
- **修复**:
  1. 删除 `@test`/`@skip_if` 装饰器
  2. 改为标准 pytest 函数 + `monkeypatch`/`tmp_path` fixture
  3. conftest.py 全局临时目录改 session fixture

---

## 1.9 utils.py 零测试覆盖

- **文件**: `tests/`（缺失 `test_utils.py`）
- **来源**: unit-test (P1-4)
- **根因**: `components/utils.py`（safe_startfile / hex_to_rgba / extract_episode / paginate）是 CRITICAL 优先级但零覆盖
- **修复**: 新建 `tests/test_utils.py`，覆盖：
  - `extract_episode`（阿拉伯数字 + 中文数字）
  - `hex_to_rgba`（默认 alpha + 指定 alpha）
  - `paginate`（首页/中间/末页/空列表）
  - `safe_startfile`（monkeypatch `os.startfile`）

---

## 1.10 `/stream_ios` 遗留端点

- **文件**: `components/server/routes_stream.py`
- **来源**: web-dev (问题 3)
- **根因**: CLAUDE.md 的旧 UA 分流方案未清理，与"不做 UA 检测、全平台统一"规则冲突
- **修复**: 评估后删除或标记 deprecated；若保留需加鉴权
