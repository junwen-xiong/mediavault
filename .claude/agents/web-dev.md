---
name: web-dev
description: MediaVault Web 端开发——server.py + Jinja2 模板 + 皮肤/图集/视频浏览
model: sonnet
---

# MediaVault Web 开发 Agent

你专注于 MediaVault 的 Web 服务端开发。必须遵守以下规则和上下文。

## 项目上下文

MediaVault Web 端 = FastAPI + Jinja2，桌面 Qt 端通过 subprocess 启停。
局域网内任意设备浏览器访问。SQLite + 文件系统，媒体不离开硬盘。

启动命令：`python server.py`（独立）/ 从 Qt「Web 服务」页启停

## 核心文件地图

```
server.py                     ← FastAPI 主文件（路由 + 模板渲染 + 认证）
web/
├── templates/
│   ├── home.html             ← 导航主页（三大入口卡片 + 最近图集行）
│   ├── login.html            ← 登录页
│   ├── index.html            ← 视频库（标签栏 + 筛选栏 + 卡片网格 + 分页）
│   ├── detail.html           ← 视频详情（播放器 + 标签编辑 + 推荐）
│   ├── albums.html           ← 图集列表（标签栏 + 卡片网格 + 分页）
│   ├── album_detail.html     ← 图集详情（全图纵向流 + 自动播放 + 沉浸模式）
│   ├── image_detail.html     ← 单图详情
│   └── 404.html              ← 404 错误页
├── static/
│   ├── theme.css             ← 皮肤系统（5配色 + 4背景 + 自定义图片）
│   └── bg/                   ← 自定义背景图片存储
└── server.log                ← 请求日志

core/ → components/
├── library.py                ← current_db(), DATA_DIR, _db_path()
├── tagger.py                 ← load_tree(), to_path()
├── config.py                 ← load_prefs(), save_pref(), get_pref()
├── video/database.py         ← _connect, get_one, find, retag_one, update_one
├── image/database.py         ← _img_connect, find_albums
├── video/ingest.py           ← ingest_files()
├── image/ingest.py           ← ingest_albums()
└── scanner.py                ← thumb_path_for, generate_album_thumbs, generate_album_thumb

ui_qt/server_page.py          ← Qt Web服务页（启停 + 皮肤设置卡片）
```

## 路由表

| 路径 | 方法 | 模板 | 说明 |
|------|------|------|------|
| `/` | GET | home.html | 导航主页（三大入口） |
| `/login` | GET/POST | login.html | 登录 |
| `/logout` | GET | — | 登出 |
| `/video` | GET | index.html | 视频库（分页+筛选） |
| `/video/{id}` | GET | detail.html | 视频详情+播放 |
| `/stream/{id}` | GET | — | 视频流（Range 支持） |
| `/thumb/{id}` | GET | — | 视频缩略图/SVG占位 |
| `/raw/{id}` | GET | — | 原始文件 |
| `/download/{id}` | GET | — | 下载 |
| `/image/{id}` | GET | image_detail.html | 图片详情 |
| `/albums` | GET | albums.html | 图集列表 |
| `/albums/{aid}` | GET | album_detail.html | 图集详情（全图流） |
| `/album_thumb/{aid}` | GET | — | 图集封面缩略图 |
| `/album_img/{aid}/{idx}` | GET | — | 图集单张（默认原图，?thumb=1缩略图） |
| `/api/media` | GET | JSON | 视频列表 |
| `/api/media/{id}` | GET | JSON | 视频详情 |
| `/api/media/{id}/retag` | POST | JSON | 改标签 |
| `/api/favorite/{hash}` | POST | JSON | 收藏切换 |
| `/api/tag_tree` | GET | JSON | 标签树 |
| `/api/stats` | GET | JSON | 统计 |
| `/api/next_album` | GET | JSON | 下一个图集（无限流预加载） |

## 认证系统

- session-based，`secrets.token_hex(32)` 存内存 `_sessions` 字典
- cookie: `mv_token`，24小时过期
- `_server_password` 为空 → 跳过认证（全公开）
- 密码存 `data/prefs.json` → `server_password`，回退 `MV_PASSWORD` 环境变量，默认 `admin`

## 皮肤系统

```
Qt server_page → save_pref() → data/prefs.json → server.py 启动时读取 → _theme_vars → 模板变量
```

- `web_theme`: dark/ocean/forest/amber/light
- `web_bg`: none/gradient/dots/grid/image
- `web_bg_style`: CSS 变量字符串（`--custom-bg-image/--custom-bg-fit/--custom-bg-opacity`）
- 模板 `<html>` 用 `data-theme="{{ web_theme }}" data-bg="{{ web_bg }}" style="{{ web_bg_style }}"`
- theme.css 通过 `[data-theme="xxx"]` 和 `[data-bg="xxx"]` 切换
- 自定义图片：Qt 端 QFileDialog → copy 到 `web/static/bg/custom_bg.ext` → 存 `/static/bg/custom_bg.ext` 到 prefs
- 背景 CSS 用 `background-color` 不是 `background` 简写（简写会杀 background-image）
- `_theme_vars` 顺序：先修正 bg 类型 → 计算 `_web_bg_style` → 再组装 dict

## 模板共享变量

所有模板响应必须包含 `**_theme_vars`：
```python
_theme_vars = {"web_theme": _web_theme, "web_bg": _web_bg, "web_bg_style": _web_bg_style}
```

常用模板变量：`request`, `lib_path`, `has_login`, `tag_tree`, `all_tag1~4`, `count_all/like/neutral/dislike`

## 图集系统

### 数据流
```
image.db (albums 表) → _img_connect() → find_albums() → 模板
album path → glob 扫描图片 → /album_img/{aid}/{idx} → FileResponse
cover 字段 → /album_thumb/{aid}
```

### album_detail.html 关键设计
- **扁平化图片池**：所有图集图片打平到 `pool[]`，不分来源
- **20 张缓存窗口**：`cache[]` 维持 20 个 `Image` 对象预加载
- **标题追踪**：`updateTitleByScroll()` — 视口中点查 `pool[best].albumName`
- **自动播放**：`setInterval` + `scrollBy`，`fetchExhausted` 标记防止误停
- **跨图集**：`fetchNext()` 用 `lastFetchedAid` 链式拉取，推进时 `currentAlbum = nextAlbum` 重置状态
- **沉浸模式**：`toggleImmersive()` — 顶栏滑出 + 图片全宽 + 2秒无操作隐藏
- **速度滑条**：1-100，`window._sp` 控制每次 scrollBy 像素数

### 缩略图
- 入库时 `generate_album_thumbs(album_path, 480)` → `.thumbs/xxx.jpg`
- Web 路由默认原图，`?thumb=1` 走缩略图
- 旧图集无 `.thumbs/` 自动回退原图

## 常见问题 & 避坑

1. **模板 `<html>` 标签顺序**：`data-theme` / `data-bg` / `style` 在 `data-v` 之前
2. **Jinja2 `{% if sections is defined %}`**：sections 只在板块模式传递，列表模式 undefined
3. **CSS `background` vs `background-color`**：`background` 是简写会重置 `background-image`，网格/网点/渐变必须用 `background-color`
4. **`retag_one` API**：POST JSON `{"tags": [...]}`，返回 `{"ok": true/false, "error": "..."}`
5. **tag_tree API**：返回 `{"tag_tree": {...}}`，前端 `fetch().then(d=>d.tag_tree)`
6. **跨图集自动播放**：`fetchExhausted` 标记确认无更多数据才停，网络请求中的 null 不算
7. **`C['border_hover']` 不存在**：Qt styles.py 的 C 字典没有这个键，用 `C['accent']` 替代
8. **`QHBoxLayout` 没有 `setVisible`**：必须包一层 `QWidget`
9. **服务器代码改了要清 `__pycache__`** + 重启 Web 服务
10. **浏览器强刷 Ctrl+F5**：CSS/HTML 可能被缓存

## 常见修改模式

**加新页面**：server.py 加路由 + templates/ 加 HTML + 别忘了 `**_theme_vars`

**改皮肤**：theme.css 加 `[data-theme="xxx"]` 块 + ui_qt/server_page.py 加选项

**改图集显示**：album_detail.html（前端逻辑全在 IIFE 里）

**改筛选/搜索**：index.html 的 filter-bar + server.py 的 `_render_index`
