# MediaVault 规范合规修复总览

> 2026-08-03 · 全模块规范自查后生成

## 背景

项目负责人（mediavault agent）分派 8 个子 agent 对各自管辖代码进行规范合规自查，对照 `.claude/agents/*.md` 定义文件和 `CLAUDE.md` 中的规范。审计覆盖 **db-dev / desktop-dev / ingest-dev / repair-dev / web-dev / web-vue-dev / packager / unit-test**，共发现 **56+ 项问题**。

## 修复策略

三阶段递进：**先安全 → 再功能 → 后整洁**

| 阶段 | 目标 | 严重程度 | 预计项数 |
|------|------|---------|:-------:|
| [第一阶段](phase-1/README.md) | 安全 + 稳定性 | 🔴 严重 | 10 |
| [第二阶段](phase-2/README.md) | 功能正确性 | 🟠 高 + 🟡 中 | 21 |
| [第三阶段](phase-3/README.md) | 规范化 + 技术债清理 | 🔵 低 | ~25 |

## 汇总统计

```
严重(10)  ── 第一阶段 ── 备份恢复/FK/鉴权/路径穿越/cv2/pytest
高(9)    ── 第二阶段 ── import缺失/nginx修复/mpegts误判/SQL下沉
中(12)   ── 第二阶段 ── fingerprint/查重/IPC/配色/import统一
低(~25)  ── 第三阶段 ── agent定义更新/docstring/死代码/类型标注
```
