# MediaVault 文档管理

文档统一放这里，只有两个目录：

```text
docs/
├── adr/    决策与设计思路（「票据」）：为什么这么做、当时怎么想的、放弃了什么
│           命名：描述性文件名（hls.md / video.md …），大变更建议 ADR-YYYYMMDD-<slug>.md
│           新票据从 adr/TEMPLATE.md 复制
└── skill/  技能与角色定义：每个 skill 一个目录 + SKILL.md（name/description frontmatter）
            索引见 skill/README.md
```

规则：
- 写新功能/做架构决定 → 在 `adr/` 落一篇（背景 / 决策 / 后果），验证过就更新；
- 新增或调整 agent 角色/工作流 → 在 `skill/<name>/SKILL.md` 维护，并更新 `skill/README.md` 索引；
- 别再把文档散落在 ``、仓库根等地方。

迁移说明（2026-12-17）：原 `.claude/` 下的 `hls.md` / `video.md` 已入 `adr/`；
16 个 agent 角色定义已转为 `skill/<name>/SKILL.md`；`.claude/settings.json` 含明文凭证已删除
（凭证已进 git 历史，需吊销重签）。
