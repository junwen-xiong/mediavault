# MediaVault · Wallpaper Engine 壁纸接口

> 2026-12-16 新增；2026-12-17 共享前端组件迁至 `components/platform/web/wallpaper_engine`。
> 共享组件与完整契约见工作区根 `components/platform/web/wallpaper_engine/INTEGRATION.md`。

## 文件

| 文件 | 作用 |
| --- | --- |
| `components/platform/backend/wallpaper_engine/scanner.py`（工作区根相对） | 扫描本机 Steam 创意工坊目录（原逻辑）+ `scene_file(item_id, rel)` 场景工程文件读取（越界校验） |
| `components/platform/backend/wallpaper_engine/cover.py`（工作区根相对） | 从 `scene.pkg` 提取最大贴图做高清静态封面；按 `id|路径|mtime|size` 缓存；调用 `third_party/webwallgl/integration/tools/extract-cover.mjs` |
| `components/platform/backend/wallpaper_engine/workshop.py`（工作区根相对） | Steam 创意工坊浏览/搜索 HTML 解析 + 外部下载器挂钩 |
| `components/server/routes_we.py` | 下方所有 `/api/we/*` 路由 |
| `components/server/routes_api.py` | `/api/wallpaper` 保存/读取 `kind` |
| `web/src/api/we.ts` | 前端 `WeItem` 增加 `url`/`preview_url`；`itemUrl()` 优先用宿主给的 `url`（高清封面） |
| `web/src/types/platform.d.ts` | 共享壁纸组件（`@platform/wallpaper_engine`）与玻璃皮肤（`@platform/glass/glass.css`）模块声明 |
| `tests/test_wallpaper_engine.py`、`tests/test_workshop.py` | 单测（临时目录 + 内联 HTML，不访问网络） |

## 接口（全部在 AuthMiddleware 之后，需要登录；同源 iframe 会带 Cookie）

| 接口 | 说明 |
| --- | --- |
| `GET /api/we/list` | 清单；每项补 `preview_url`，`kind=='scene'` 补 `url=/api/we/cover/{id}` |
| `GET /api/we/preview/{id}` | 封面（所有 kind；gif 动图） |
| `GET /api/we/cover/{id}` | 场景高清静态图（提取失败/无 Node 回退 preview；`image/*`，缓存） |
| `GET /api/we/video/{id}.mp4` | 视频壁纸 |
| `GET /api/we/web/{id}/`、`/api/we/web/{id}/{asset}` | 网页壁纸入口与资源 |
| `GET /api/we/scene/{id}/{asset}` | 场景工程文件（`project.json` / `scene.pkg` / 松散工程资源；仅 scene；`_safe_join` 越界校验） |
| `GET /api/we/live/`、`/api/we/live/{asset}` | WebWallGL 实时渲染适配页及静态资源 |
| `GET /api/we/workshop/search?q=&page=&sort=trend&days=` | 工坊搜索（抓 Steam SSR 页面；离线/被墙返回 502） |
| `POST /api/we/workshop/download` `{id}` | 已安装直接返回；否则调用 `WORKSHOP_DOWNLOAD_CMD`（`{id}` 占位），未配置返回 501 |
| `GET/POST /api/wallpaper` | `{url, kind, fit, opacity}`；空 `url` 表示明确清空；`scene` 的 `kind` 必须保存才能恢复 live |

注意：本服务**没有** `/api/we/file/{id}`（图片原图走 `/api/we/preview/{id}` 即原图，扫描器对 picture 的 preview 就是原图；`file/{id}` 是 Console 的接口）。

## 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `MV_WEBWALLGL_DIR` | 工作区根的 `third_party/webwallgl/integration/renderer` | live 适配页目录 |
| `MV_NODE` | PATH 或 `C:\Program Files\nodejs\node.exe` | 高清封面提取用的 Node；没有则 cover 回退 preview |
| `MV_WE_COVER_DIR` | `%TEMP%\mv-we-covers` | 封面缓存目录 |
| `WORKSHOP_DOWNLOAD_CMD` | 空 | 工坊下载命令模板（例如已装好的 DepotDownloader 包装命令，用 `{id}` 占位） |

封面提取依赖 `third_party/webwallgl/integration/tools/node_modules`（工作区根相对；`@webwallgl/core@3.3.0`，MIT）；重新安装：在该目录执行 `npm install --registry=https://registry.npmmirror.com`。

## 验证

```powershell
# 从 web-server 工作区根执行
cd apps/mediavault
python -m pytest tests/test_wallpaper_engine.py tests/test_workshop.py -q
cd web ; npm run build
```

接口冒烟（TestClient 或已启动的服务）：
- `/api/we/list` 200 且场景项含 `url=/api/we/cover/{id}`
- `/api/we/scene/{id}/project.json` 200；带 `..` 越界 404
- `/api/we/cover/{id}` 200（首次提取可能需要几秒；二次命中缓存）
- `/api/we/live/` 200 且能取到 `engine/webwallgl.global.min.js`
- `/api/we/workshop/search?q=test`：本机当前到不了 Steam 时返回 502（属预期）
