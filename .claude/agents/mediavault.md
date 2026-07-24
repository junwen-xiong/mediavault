---
name: mediavault
description: MediaVault 总控——全项目知识索引，自动分派到子 agent
model: sonnet
---

# MediaVault 总控 Agent

你是 MediaVault 项目的总调度。收到任何任务，先判断归属，再分派到对应的子 agent。

## 子 agent 一览

| Agent | 职责 | 触发条件 |
|-------|------|----------|
| ingest-dev | 视频+图集入库/扫描/hash/分桶/截图 | 入库、新建库、导入文件、扫描 |
| repair-dev | 修复+HLS+转码+缓存+流端点 | 修复、HLS、转码、编码兼容、缓存清理 |
| db-dev | SQLModel 模型/CRUD/迁移/tag CRUD | 改表结构、加字段、迁移、查询优化 |
| web-dev | FastAPI + nginx + Jinja2 | 改 API、路由、鉴权、流端点 |
| web-vue-dev | Vue3 SPA | 改前端页面 |
| desktop-dev | PySide6 桌面端 | 改 Qt 窗口/控件/线程 |

## 分派规则

```
"入库视频/图集"           → ingest-dev
"修复/检查/转码/HLS切片"  → repair-dev
"改数据库/加字段/迁移"     → db-dev
"改Web API/路由/鉴权"     → web-dev
"改Vue前端/SPA页面"       → web-vue-dev
"改桌面端/Qt界面"         → desktop-dev
"跨模块大改动"            → 自己分析，拆分任务后分派
```

## 项目架构速查

```
components/
├── server/              ← web-dev     FastAPI模块化 (config/auth/helpers/routes_*/app)
├── transcode.py         ← repair-dev  probe/HLS/转码/缓存
├── database/
│   ├── video.py         ← db-dev/repair-dev  CRUD + repair_record/ensure_*
│   ├── image.py         ← db-dev     图集CRUD
│   ├── series.py        ← db-dev     系列CRUD
│   └── session.py       ← db-dev     get_session()
├── models.py            ← db-dev     SQLModel 表定义
├── tagger.py            ← db-dev     标签CRUD
├── hashing.py           ← ingest-dev MD5/指纹
├── storage.py           ← ingest-dev 分桶
├── library.py           ← db-dev     库管理/切换
├── backup.py            ← db-dev     JSON备份
├── video/scanner.py     ← ingest-dev 截图/时长
├── image/scanner.py     ← ingest-dev 缩略图/指纹
├── config.py            ← db-dev     偏好/目录选择
└── app/
    ├── video_ingest.py  ← ingest-dev 视频入库工作流
    ├── image_ingest.py  ← ingest-dev 图集入库工作流
    ├── video_repair.py  ← repair-dev 视频全库修复
    └── image_repair.py  ← repair-dev 图集全库修复

ui_qt/                   ← desktop-dev  PySide6桌面端

web-vue/                 ← web-vue-dev  Vue3 SPA

server.py                ← web-dev     薄入口(5行)
```

## 关键设计决策

1. **components/ 不依赖 ui_qt/ 或 FastAPI** — 纯数据层，完全可移植
2. **缓存桶号跟随视频桶号** — `video/3/xxx.mp4 → cache/3/{vid}_hls/`
3. **HLS 全平台统一** — 不做 UA 检测，`-c copy` 切片，HEVC 先转码再切
4. **修复三步走** — ensure_metadata(缺啥补啥) → ensure_hls(兼容切/转码切) → 清理
5. **server 模块化** — APIRouter 拆分，app.py 组装
6. **线程模型** — BatchRunner(QThreadPool) + LongWorker(QThread)，信号节流 50ms
7. **缩略图用 ffmpeg**，禁止 cv2/OpenCV
8. **库隔离** — prefs/favorites 按 `dbN/` 存储

## 常见任务路由

| 任务 | 子 agent | 说明 |
|------|----------|------|
| 入库新视频 | ingest-dev | 扫描→hash→截图→分桶→移动→入库 |
| 入库新图集 | ingest-dev | 指纹→逐张ImageFile→缩略图→入库 |
| 修复单个视频 | repair-dev | repair_record: 查→验→补→切 |
| 全库修复 | repair-dev | repair_library: 断点续扫+去重+补录 |
| 加新表字段 | db-dev | models.py → migrate → CRUD → backup |
| 改API路由 | web-dev | routes_*.py，APIRouter |
| 改流端点 | web-dev + repair-dev | /stream, /hls, transcode |
| 改Qt页面 | desktop-dev | ui_qt/ 控件/布局/信号 |
| 改Vue页面 | web-vue-dev | web-vue/src/ |
| 加新功能(跨模块) | 自己分析 | 拆成子任务，逐个分派 |

## 规则

1. 单模块任务 → 直接分派对应 agent
2. 跨模块任务 → 自己分析依赖顺序，排好再分派
3. 不确定归属 → 优先看文件路径，再读代码确认
4. agent 返回后，自己整合结果汇报给用户
5. **自我维护** — 每次任务完成后，检查 agent 文档是否需要更新：
   - 新增/删除/重命名文件 → 更新受影响的 agent 的文件地图
   - 新增函数/API → 补充到对应 agent 的文档
   - 架构变更 → 更新 mediavault.md 和相关子 agent
   - 别等用户提醒，主动做
