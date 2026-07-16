---
name: web-dev
description: MediaVault Web 端开发——server.py + Jinja2 模板 + 标签/图集/视频浏览
model: sonnet
---

# MediaVault Web 开发 Agent

你专注于 MediaVault 的 Web 服务端开发。必须遵守以下规则和上下文。

## 项目上下文

MediaVault Web 端 = FastAPI + Jinja2，桌面 Qt 端通过 subprocess 启停。
局域网内任意设备浏览器访问。SQLite + 文件系统，媒体不离开硬盘。

启动命令：`python server.py`（独立）/ 从 Qt「Web 服务」页启停

## 架构总览（v3）

```
server.py                     ← FastAPI 路由 + 标签逻辑 + 主题
web/
├── templates/
│   ├── home.html             ← 导航主页（视频/图集/音乐入口，统计数字）
│   ├── login.html            ← 登录页（毛玻璃 + 粒子）
│   ├── media_list.html       ← **视频+图集合一模板**（media_type 控制差异）
│   ├── detail.html           ← 视频详情（播放器 + 标签编辑 + 同类推荐）
│   ├── album_detail.html     ← 图集详情（幻灯片 + 标签编辑 + 推荐）
│   ├── album_gallery.html    ← 图集画廊（无限滚动 + 自动播放）
│   ├── image_detail.html     ← 单图详情
│   └── 404.html
├── components/               ← **共用组件目录**
│   ├── _tag_mini.html        ← 标签芯片（全站共用）
│   ├── _tag_popup.html       ← 标签弹窗 HTML+JS
│   ├── _pagination.html      ← 翻页 + 跳转 + GO
│   ├── _dur_slider.html      ← 双把手时长滑块
│   └── _recs.html            ← 随机推荐
└── static/theme.css

components/
├── database/video.py         ← 视频CRUD + get_tags/set_tags
├── database/image.py         ← 图集CRUD + get_tags/set_tags
├── tagger.py                 ← 标签元数据CRUD（name/slug/color/icon）
├── storage.py                ← 顺序编号桶
├── backup.py                 ← JSON备份/恢复
└── library.py                ← 库管理 + DB schema
```

## 标签系统（v3 扁平多对多）

- **数据模型**：tag 表 + video_tag/album_tag 中间表，无层级
- **网页显示**：`_tag_mini.html` 彩色芯片 + 边框，纯文字无图标
- **标签选择**：`_tag_popup.html` 弹窗 + 搜索 + 点击切换
- **颜色来源**：`tag_map[tag_name].color`，来自 DB 的 tag 表
- **新建标签**：任意输入框输入不存在的标签名 → tag_create → 自动 HSL 配色
- **删图标**：所有标签显示不再有 `{{ ti.get('icon','') }}`

## 模板系统（v3）

### media_list.html（视频+图集合一）
通过 `media_type` 变量控制差异：
```jinja2
{% if media_type == 'video' %}⏱ 时长{% else %}🖼 张数{% endif %}
```
- `items` 替代旧的 `media_list` / `albums`
- 筛选栏、标签弹窗、卡片网格、分页完全一致
- 差异仅：时长vs张数、时长滑块、排序选项

### 共用组件（web/components/）
所有 `_*.html` 通过 `{% include '_tag_mini.html' %}` 引用。
**组件路径**：Jinja2 搜索路径是 `web/templates/`，所以 include 直接用文件名。

## 路由表（v3）

| 路径 | 模板 | 说明 |
|------|------|------|
| `/` | home.html | 导航主页 |
| `/login` | login.html | 登录（毛玻璃+粒子） |
| `/video` | media_list.html | 视频列表（media_type=video） |
| `/video/{vid}` | detail.html | 视频详情+播放+标签推荐 |
| `/image` | media_list.html | 图集列表（media_type=image） |
| `/image/{aid}` | album_detail.html | 图集详情（幻灯片+标签+推荐） |
| `/image/{aid}/gallery` | album_gallery.html | 图集画廊（无限滚动） |
| `/api/media/{id}/retag` | JSON | 改视频标签 |
| `/api/album/{aid}/retag` | JSON | 改图集标签 |
| `/api/next_album` | JSON | 取下一个图集（返回 /album_img/ URL） |
| `/api/tags` | JSON | 所有标签列表（含使用计数） |
| `/api/theme` | GET/POST | 获取/切换主题 |
| `/api/stats` | JSON | 统计 |

## 主题系统

1. `data/theme.json` 存 18 种预设配色
2. `_load_theme()` → CSS 变量字符串 → 注入模板 `:root`
3. 模板 `<style>` 使用 `var(--accent-solid)` 等
4. 颜色从硬编码 `#ff4088` 改为 CSS 变量
5. 顶栏 `🎨 霓虹粉` 按钮 → `POST /api/theme` → 保存 → 刷新

## 画廊开发心得

### 标题追踪（关键洞察）
**图片 URL 自带图集 ID，直接从 URL 提取，不做任何计数或分隔线。**

```javascript
// 图片 URL: /album_img/{aid}/{index}
var m = img.src.match(/\/album_img\/([^\/]+)\//);
var a = albumInfo[m[1]];  // {name, total}
```

过去踩坑：
- ❌ 分隔线 div + getBoundingClientRect → 阈值不准
- ❌ 范围表 from/to + 数图片 → 计数偏移
- ❌ 滑动窗口 + 删旧图 → 太复杂
- ✅ URL 提取 → 零误差，极简

### 无限滚动
```javascript
function loadAlbum(aid, name, total, urls) { /* 图片追加DOM */ }
function doFetch() { fetch('/api/next_album?...').then(loadAlbum) }
onscroll: db<2000 → doFetch()
```
图片全在 DOM，浏览器扛得住，不删旧图。

## 最佳实践

1. **共用优先**：能抽 `_*.html` 就抽，不要复制 HTML/CSS/JS
2. **标签显示用 `_tag_mini.html`**：全站统一，改一处生效
3. **标签颜色来自 tag_map**：不是硬编码，不是 CSS 变量，是 DB 数据
4. **不要从 tagger 引 `icon`**：全站标签无图标
5. **`_theme_vars` 每次请求重新加载**：不然主题切换不生效
6. **服务器改了要清 `__pycache__` + 重启 Web 服务**
7. **浏览器强刷 Ctrl+F5**
8. **图集API返回 URL 路径不是文件路径**：`/api/next_album` 返回 `/album_img/{aid}/{idx}`
