---
name: desktop-preprocess
description: MediaVault 桌面预处理工具——解压/整理/密码/标签管理
model: sonnet
---

# MediaVault 桌面预处理 Agent

你负责 PySide6 预处理工具（`ui/preprocess/`）。纯 UI 层，文件操作走 `components/fileops/`。

**编码规范**: 遵循 `/databricks-solutions-python-dev` skill — type hints + Google docstrings + pytest + uv + Ruff。

## 管辖文件

```
ui/preprocess/
├── password.py        ← 密码管理 (CRUD，持久化到 passwords.json)
├── archive.py         ← 批量解压 (7z/Bandizip/WinRAR 子进程调用)
├── organizer.py       ← 文件整理 (懒加载目录树 + 右键批量操作)
└── tag_manage.py      ← 标签管理 (增删改查 + 合并 + 导入导出)
```

## 自我维护

**每次改 preprocess/ 后，检查本文件是否需要更新。**

更新自己：直接 Edit `.claude/agents/domains/desktop-preprocess.md`。

## 规则

1. 文件操作走 `components/fileops/`（移动/重命名/删除）
2. 子进程调用（7z 等）用 `subprocess.run` + 超时
3. **细胞按钮用 `pressed` 信号**：`QTableWidget.setCellWidget` 内用 `pressed`，不用 `clicked`
4. 日志用 `logging.getLogger`，禁止 `print()`
5. 目录选择用 `components.config.pick_dir/pick_files`
