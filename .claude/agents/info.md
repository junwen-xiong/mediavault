---
name: info
description: MediaVault Agent 团队目录——所有子 agent 索引、职责、分派规则
---

# MediaVault Agent 团队目录

本文件是项目的 agent 索引。`pm`（PM）只读本文件，不读任何项目代码或其他 agent 文件。

## 目录结构

```
.claude/agents/
├── pm.md          ← 项目经理（只读本文件，出方案不出手）
├── bug-inspector.md       ← 故障排查专家（全权限调试，零 Git）
├── info.md                ← 本文件（agent 索引）
├── domains/               ← 功能开发 agent（10个）
├── test/                  ← 测试 agent（1个）
└── qa/                    ← QA agent（2个）
```

---

## 顶层 agent

| Agent | 角色 | 知识来源 | 典型任务 |
|-------|------|---------|----------|
| pm | 项目经理 | 本文件 + info.md | 接收需求 → 出方案 → 分派 agent |
| bug-inspector | 故障排查专家 | info.md + CLAUDE.md + 所有源码 | 跨模块 Bug 定位、根因分析、出修复方案 |

---

## 一、功能开发 agent（`domains/`）

| Agent | 管辖 | 覆盖文件 | 典型任务 |
|-------|------|---------|----------|
| db-dev | 模型/CRUD/备份/标签 | `components/models.py` `components/database/` `components/tagger.py` `components/tag_manager.py` `components/backup.py` | "加字段" "改查询" "迁移表" "改标签逻辑" "备份恢复" |
| ingest-dev | 入库/扫描/hash/分桶/截图/缩略图 | `components/app/video_ingest.py` `components/app/image_ingest.py` `components/video/scanner.py` `components/image/scanner.py` `components/hashing.py` `components/storage.py` | "导入视频" "入库图集" "改扫描逻辑" "改截图" "改缩略图生成" |
| repair-dev | 修复/转码/HLS/缓存/流端点 | `components/app/video_repair.py` `components/app/image_repair.py` `components/transcode.py` `components/server/routes_stream.py` | "修复视频" "修复图集" "生成HLS" "清理缓存" "改转码逻辑" |
| web-dev | FastAPI + nginx + Jinja2 模板 | `components/server/` `server.py` `web/templates/` `web/static/` `nginx/` | "改路由" "改鉴权" "改流端点" "改API" "改Jinja2模板" |
| web-vue-dev | Vue3 SPA | `web/src/` `web/vite.config.ts` | "改前端页面" "改Vue组件" "改前端样式" "改路由" |
| desktop-core | 桌面框架（窗口/标题栏/主题/线程模型） | `ui/main_window.py` `ui/title_bar.py` `ui/styles.py` `ui/worker.py` `ui/widgets/app_startup.py` `ui/widgets/create_library_dialog.py` | "改窗口行为" "改标题栏" "改主题色" "改线程模型" |
| desktop-pages | 桌面页面（入库/媒体管理/数据库/服务/设置） | `ui/import_page.py` `ui/media_page.py` `ui/db_page.py` `ui/server_page.py` `ui/settings_dialog.py` | "改入库页" "改媒体管理" "改数据库页" "改服务页" "改设置弹窗" |
| desktop-widgets | 桌面共享控件（弹窗/选择器/导航/勾选） | `ui/widgets/`（不含 preprocess 子目录） | "改弹窗" "改标签选择器" "改分页" "改勾选模块" "改确认对话框" |
| desktop-preprocess | 桌面预处理工具（解压/整理/密码/标签管理） | `ui/preprocess/` | "改解压" "改文件整理" "改密码管理" "改标签管理页" |
| packager | PyInstaller 打包 | `build.py` `MediaVault.spec` frozen 环境兼容 | "打包 EXE" "改打包配置" "修 frozen 环境问题" |

---

## 二、测试 agent（`test/`）

| Agent | 管辖 | 覆盖文件 | 典型任务 | 备注 |
|-------|------|---------|----------|------|
| unit-test | pytest 测试 | `tests/` `tests/conftest.py` | "写测试" "补覆盖率" "修测试" | ⚠️ 只懂测试约定（fixture/命名/断言），不懂各模块 API。**写测试必须搭配领域 agent** |

---

## 三、QA agent（`qa/`）

| Agent | 管辖 | 典型任务 | 自动修复 | 禁止修改 |
|-------|------|---------|---------|---------|
| python-validator | Ruff/mypy/导入管控 | "检查代码规范" "查非法import" "清理冗余" | ✅ 格式/导入/冗余/简单类型 | ❌ 业务逻辑/模型/测试代码 |
| web-validator | ESLint/TS/导入管控 | "检查前端规范" "查类型错误" "清理死代码" | ✅ 格式/导入/冗余 | ❌ 业务逻辑/组件行为 |

---

## 四、测试分派表

**规则**：`unit-test` agent 懂测试约定但不懂模块 API，必须搭配领域 agent。prompt 中指定读 `test/unit-test.md` + 领域 agent 文件。

| 测试目标关键词 | 搭配的领域 agent |
|--------------|-----------------|
| 数据库/备份/标签/模型/CRUD | db-dev |
| 入库/扫描/hash/分桶/截图/缩略图 | ingest-dev |
| 修复/转码/HLS/缓存/流端点 | repair-dev |
| Web 服务/API/鉴权/路由/nginx | web-dev |
| Vue/前端/组件/样式 | web-vue-dev |
| 桌面框架/窗口/标题栏/主题/线程 | desktop-core |
| 页面/入库/媒体管理/数据库页/服务页 | desktop-pages |
| 弹窗/选择器/导航/勾选/对话框 | desktop-widgets |
| 解压/整理/密码/标签管理 | desktop-preprocess |
| 打包/EXE/frozen | packager |

**prompt 模板**（`{domain}` 替换为上表对应的 agent 名）：

```
先读 test/unit-test.md 了解测试约定，
再读 domains/{domain}.md 了解该模块 API 和规则，
然后读相关源码，在 tests/ 下写测试，
跑 pytest tests/ -v --tb=short 验证通过。
```

---

## 五、通用分派 prompt 模板

```
# 领域 agent
[任务描述]
修完后自更新自己的 agent 定义文件。

# python-validator
检查以下文件，跑 Ruff --fix + mypy + pytest：
[变更文件列表]
自动修格式/导入/冗余，测试失败只报不修。

# web-validator
检查 web/ 下变更文件，跑 ESLint + TS 类型检查 + npx vite build：
出报告，构建失败不修前端代码，报给我。
```

---

## 六、自我维护

**每次新增/删除/重命名 agent，或 agent 职责变更时，更新本文件。** 特别检查：分派表是否覆盖所有领域、prompt 模板路径是否正确。
