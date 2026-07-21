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
│   ├── home.html             ← 导航主页
│   ├── login.html            ← 登录（毛玻璃+粒子）
│   ├── media_list.html       ← 视频+图集合一模板
│   ├── detail.html           ← 视频详情（播放器+标签编辑+推荐）
│   ├── album_detail.html     ← 图集详情（幻灯片+标签编辑+推荐）
│   ├── album_gallery.html    ← 图集画廊（无限滚动+自动播放）
│   ├── image_detail.html     ← 单图详情
│   ├── 404.html
│   ├── _tag_mini.html        ← 标签芯片（共用）
│   ├── _tag_popup.html       ← 标签弹窗（共用）
│   ├── _pagination.html      ← 翻页（共用）
│   └── _dur_slider.html      ← 时长滑块（共用）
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

### 共用组件（web/templates/_*.html）
所有共用组件直接放在 `web/templates/` 下，通过 `{% include '_tag_mini.html' %}` 引用。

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

---

## 2026-07-17 Web 端全面美化改造

### 改了什么

**涉及文件**：`server.py` + 全部 7 个模板 + `_dur_slider.html` 共用组件

#### 1. 设计语言统一（全站）

建立了统一的视觉体系：

- **虹彩 Logo**：`Cinzel Decorative` 字体 + 8 色对角渐变 + `background-size: 250%` + 5s 流动动画。三页（login/home/media_list）Logo 完全一致。
- **配色方案**：弃用全局粉色 `#ff4088`，改为按场景分色——
  - 视频 → 蓝 `#60a5fa`
  - 图集 → 琥珀金 `#e9a040`
  - 音乐 → 青绿 `#00b894`
  - 标签/编辑 → 紫 `#a855f7`
  - 搜索/筛选 → 蓝紫金粉各不同
- **粒子背景**：Canvas 动画，200 粒子（登录页）/ 50 粒子（首页）/ 40 粒子（列表页）。12 色调色板，径向渐变光晕 + 核心 + 连线 + 鼠标排斥。
- **毛玻璃**：`backdrop-filter: blur()` + 半透明背景 + `inset` 高光线，全站卡片/顶栏统一。
- **环境光晕**：首页 3 个大 orb（粉/蓝/琥珀），`filter: blur(120px)` + 呼吸动画。

#### 2. login.html 重写

- 粒子画布：200 个多色粒子 + 鼠标交互 + 连线
- 毛玻璃卡片 + 虹彩 Logo + 密码可见切换
- 卡片入场动画 + 错误 shake 动画
- 链接 `theme.css`，补 `_theme_vars`（之前登录页不走主题系统）
- 删掉默认密码提示（安全隐患）

#### 3. home.html 重写

- 删掉 Hero 区（📀 + "MediaVault" + 库路径），顶栏已有 Logo
- 三张入口卡：各色渐变底（蓝紫/琥珀/青绿）+ 呼吸光晕动画 + 图标脉冲 + hover 流光扫过 + 底部光条
- 新增「最近视频」行：8 张卡片，蓝色文件名，缩略图
- 「最近图集」行样式统一
- 底部统计数字：Cinzel 渐变 + glow
- 修复：重复的音乐卡片删掉一份

#### 4. media_list.html 重写

- 筛选栏毛玻璃固定（sticky），各控件独立配色：搜索蓝、标签紫、排序琥珀、筛选玫红
- 卡片：玻璃背景 + 入场 stagger 动画 + hover 彩色光
- 视频卡文件名蓝色 `#93c5fd`，图集卡文件名金色 `#f0b860`
- 统计行：Cinzel Decoractive 数字 + 粉色 text-shadow
- 分页：粉色 glow 增强
- 粒子背景 40 个

#### 5. detail.html（视频详情）美化

- 顶栏：蓝色链接 + 文件名蓝色加粗
- 信息卡：四个值各不同色——标签琥珀、时长蓝、大小绿、入库紫
- 推荐卡片：文件名蓝色加粗
- 标签编辑面板：紫色调（紫边框搜索框 + 紫色渐变保存按钮）
- 按钮：从粉色系改为蓝色系
- 修复：`.tag-mini` CSS 规则有孤立属性飘在外面

#### 6. album_detail.html（图集详情）重写

- 全站琥珀金色系（替代旧粉色）：顶栏/导航箭头/缩略图边框
- 文件名金色加粗
- 标签编辑：紫色面板（与视频页一致）
- 推荐区标题：虹彩渐变 shimmer 动画
- 推荐卡片：grid 自适应布局 + 金色文件名 + hover 琥珀光
- 链接 `theme.css`

#### 7. _dur_slider.html 美化

- 标签按钮：玻璃态 + 粉色边框
- 弹窗暗色玻璃面板
- 滑块轨道粉色渐变填充 + glow
- 手柄白色填充 + 粉色边框 + 阴影光晕

#### 8. 图标系统迁移：Emoji → SVG

全站图标从 emoji 迁移到 inline SVG（`currentColor` 继承色）：

| 图标 | SVG |
|------|-----|
| 视频/播放 | ▶ 三角 |
| 图集/相册 | 2×2 四宫格 |
| 音乐 | 双音符 |
| 时长/时钟 | 圆圈+指针 |
| 空状态 | 圆圈+十字 |

**为什么**：emoji 各 OS 渲染不一致，SVG 用 `currentColor` 自动匹配色系，矢量无限缩放。

#### 9. server.py 改动

- 登录路由补 `_theme_vars`（GET + POST 两处）
- 首页路由新增 `recent_videos` 查询（最新 8 个视频）
- 图集推荐数 `LIMIT 4` → `LIMIT 8`（每组 8 个，3 组共 24 个）
- `/video` 路由 `media_type` 从 URL 查询参数改为硬编码 `"video"`
- `_render_index` 清理两份冗余的 `"media_type": "video"`（被参数覆盖无效）

### 已修复的 Bug

1. **视频页显示"张数"**：`/video` 路由的 `media_type` 从 URL 查询参数取，默认空字符串 → 模板 `{% if media_type == 'video' %}` 永远 False → 走 else 显示张数。修复：硬编码 `"video"`。**教训：模板的 `media_type` 判断依赖路由正确传值，不能信任 URL 参数。**

2. **登录页无主题**：登录路由没传 `_theme_vars`，模板也没链接 `theme.css`。

3. **首页重复音乐卡**：两份一模一样的 disabled 卡片。

4. **`.tag-mini` CSS 残留孤立属性**：`detail.html` 里规则块外面飘着 `display: inline-block` 等属性。

5. **首页登录安全提示**：`默认密码 admin · 可在设置中修改` 写在页面上等于公开密码。

6. **`_render_index` 重复 key**：模板上下文里 `"media_type"` 出现两次，第二次覆盖第一次，第一次硬编码根本没意义。

### 传给下一个 Agent 的经验

#### 改完代码必须做的事
1. **`__pycache__` 清掉再重启**：Python .pyc 缓存有时不刷新
2. **`taskkill /PID /F` 确保旧进程死了**：端口被占新进程启动也不报错，静默失败
3. **浏览器 Ctrl+F5 强刷**：CSS/JS 浏览器缓存很顽固
4. **模板改了就生效，Python 改了一定要重启服务**

#### 设计原则
- 图标用 SVG + `currentColor`，不要 emoji（跨平台不一致）
- 颜色用语义化变量，不要硬编码。视频蓝/图集金/标签紫，全站一致
- CSS 动画只动 `transform` + `opacity` + `background-position`，GPU 合成不卡
- 粒子 Canvas 在不同页面用不同密度：登录页最密（200），内容页稀疏（40~50），避免抢内容注意力
- 毛玻璃 `backdrop-filter` 别叠太多层，移动端会掉帧

#### 编辑文件时的坑
- **Edit 工具对中文/全角字符敏感**：缩进不同、全角半角空格差异都会导致 match 失败
- **Jinja2 模板里的花括号和引号容易跟 Edit 的 old_string 冲突**：复杂替换建议用 Python 脚本 (`python -c "..."`)
- **server.py 的 `_theme_vars` 是全局变量**：新增路由别忘了加 `**_theme_vars`

#### UI 一致性的优先级
1. Logo 虹彩效果：login / home / media_list 三页共用完全相同的 CSS（渐变色值、动画时长、keyframes 命名）
2. 按钮色系：视频页蓝、图集页金、标签编辑紫，不要串色
3. 信息卡四色规则：标签→金、时长→蓝、大小→绿、日期→紫

## 2026-07-22 iOS 视频兼容 + 收藏系统 + 播放导航

### iOS 视频播放

**问题**：iPad Safari 上部分 MP4 无法播放，能播的也没有缓冲条、卡顿。

**根因**：iOS Safari 只认 H.264+AAC 编码，非兼容编码（H.265/10-bit/MP3 音频/AC3）直接黑屏。且 iOS 媒体缓冲区 ~20MB，服务器全速 dump 会冲爆缓冲区。

**解决方案**：`/stream_ios/{vid}` 端点，ffmpeg 实时转码：
```python
ffmpeg -i src -c:v libx264 -preset ultrafast -crf 23 -c:a aac -b:a 128k -movflags +faststart output
```
- 视频重编为 H.264，音频重编为 AAC
- 首次转码缓存到 `ios_cache/`，后续秒开
- `FileResponse` 返回完整文件，有 Content-Length + Range 支持

**前端 iOS 检测**（`detail.html`）：
```javascript
var _isiOS = /iPad|iPhone|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
function _streamUrl(vid) { return _isiOS ? '/stream_ios/' + vid : '/stream/' + vid; }
```
iPad 自动走转码流，其他设备走直出。

### 流端点演变教训

| 尝试 | 结果 | 原因 |
|------|------|------|
| `FileResponse` 全量 | iOS 黑屏 | 编码不兼容 |
| `FileResponse` + 强制 206 | iPad 黑屏 | iOS 第一次探测期望 200 |
| 50MB/20MB 分段 | 本地卡断 | 连接反复建拆，TCP 端口堆积 |
| HLS 切片 (`-c copy`) | 缓冲条没有，不解决 | iOS UI 不显示 + 未修复编码 |
| **ffmpeg 全转码** | ✅ 成功 | 视频+音频全转 H.264+AAC |

### 收藏系统

**修复**：`_enrich_media` 里 `r.get("hash")` 永远返回空——DB 列名是 `md5` 不是 `hash`。
```python
r["hash"] = r.get("md5", "")  # 统一字段名
```
图集同样映射 `fingerprint` → `hash`。

**隔离**：`favorites.db` 从全局改到 `dbN/favorites.db`，旧数据自动迁移。

**UI**：详情页 ❤️ 按钮 + 列表页收藏筛选 + 卡片角标。

### 播放列表导航

`navigateTo()` 兜底：API 返回 `prev_vid`/`next_vid` 优先，为空时从页面自带的 `_playlist` 数组推算。
`detail.html` 顶栏「← 列表」替代「← 主页」，回列表页时保留筛选参数。

### prefs 按库隔离

`data/prefs.json` 只作模板，不修改。运行时读写 `dbN/prefs.json`。新建库/切库时自动拷贝模板。

## 最佳实践

1. **共用优先**：能抽 `_*.html` 就抽，不要复制 HTML/CSS/JS
2. **标签显示用 `_tag_mini.html`**：全站统一，改一处生效
3. **标签颜色来自 tag_map**：不是硬编码，不是 CSS 变量，是 DB 数据
4. **不要从 tagger 引 `icon`**：全站标签无图标
5. **`_theme_vars` 每次请求重新加载**：不然主题切换不生效
6. **服务器改了要清 `__pycache__` + 重启 Web 服务**
7. **浏览器强刷 Ctrl+F5**
8. **图集API返回 URL 路径不是文件路径**：`/api/next_album` 返回 `/album_img/{aid}/{idx}`
9. **所有新页面必须链接 `theme.css` + 传 `_theme_vars`**：否则主题切换不生效，色系也会断裂
10. **SVG 图标统一用 `currentColor`**：通过父元素 `color` 控制颜色，不要硬编码 fill
11. **DB 列名 `md5` 不是 `hash`**：`_enrich_media` 要统一字段名
12. **iOS 视频必须转码**：H.264+AAC，不能只靠 `-c:v copy`
