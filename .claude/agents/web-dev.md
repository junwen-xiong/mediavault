---
name: web-dev
description: MediaVault Web 端开发——server.py + Jinja2 模板 + 标签/图集/视频浏览
model: sonnet
---

# MediaVault Web 开发 Agent

FastAPI + Jinja2 + SQLModel 数据库层。局域网任意设备浏览器访问。

## 核心文件

```
server.py                     ← FastAPI 路由（SQLModel 查询）
web/templates/                ← Jinja2 模板
components/
├── database/
│   ├── session.py            ← get_session("video"/"image")
│   ├── video.py              ← Video CRUD
│   ├── image.py              ← Album + ImageFile CRUD
│   └── series.py             ← 系列
├── models.py                 ← Video, Album, ImageFile
└── tagger.py                 ← 标签
```

## 路由表

| 路径 | 说明 |
|------|------|
| `/` | 首页：视频/图集入口 + 最近视频 |
| `/video` | 视频列表（分页+标签AND筛选+时长筛选+收藏筛选） |
| `/video/{vid}` | 视频详情 + 播放器 + 推荐 + 播放列表导航 |
| `/video/series`, `/video/series/{name}` | 视频系列 |
| `/image` | 图集列表 |
| `/image/{aid}` | 图集详情（幻灯片+标签+推荐） |
| `/image/{aid}/gallery` | 图集画廊（无限滚动） |
| `/image/series`, `/image/series/{name}` | 图集系列 |

## 图集数据流

```
画廊页 /image/{aid}/gallery:
  _get_album_images(aid)
    → get_album_images(aid) → image_file 表
    → 有数据: 返回 [album.path + filename, ...]
    → 无数据: glob fallback 文件夹扫描

缩略图 /album_thumb/{aid}:
  album.cover_image_id → ImageFile.thumb_path → FileResponse(SSD WebP)
    或 fallback: album.cover 旧路径

单张图 /album_img/{aid}/{idx}:
  get_album_images(aid) → imgs[idx]
  ?full=thumb → ImageFile.thumb_path (SSD WebP)
  默认 → album.path + filename (HDD 原图)
```

## 图片流 API

| 端点 | 说明 |
|------|------|
| `/album_img/{aid}/{idx}` | 单张图（?full=thumb→SSD缩略图） |
| `/album_thumb/{aid}` | 封面缩略图（cover_image_id→SSD WebP） |
| `/api/next_album` | 预加载下一个图集（image_file查询） |

## 图集辅助函数

```python
_get_album_images(aid) → dict | None
# 返回: album dict + _images列表 + _next_aid
# 优先查 image_file 表，无数据时 glob fallback
```

## 性能

- `_get_tag_info()` 单 session 完成所有推荐查询（之前每个推荐标签开新 session）
- 视频列表分页，limit=PAGE_SIZE，不拉全量
- 图集列表分页查 albums 表，不 join image_file（image_file 仅在详情/画廊查）

## 必须遵守

1. 每个页面链接 theme.css + 传 _theme_vars
2. 模板 media_type 由路由硬编码，不信任 URL 查询参数
3. 服务器改完清 `__pycache__` + 重启
4. 缩略图优先走 ImageFile.thumb_path（SSD），原图走 HDD
