# 修复：TagPicker 打开时 hex_to_rgba() HSL 崩溃

**日期**：2026-08-04  
**来源**：TagPicker 打开即崩溃，`hex_to_rgba()` 收到 HSL 格式颜色字符串

## 根因

`tagger.py:_auto_color()` 对非预设标签返回 `hsl(h, 60%, 55%)`，而 `utils.py:hex_to_rgba()` 只接受 `#RRGGBB`，`int("hs", 16)` 抛出 ValueError。

## 修改文件

| 文件 | 改动 |
|------|------|
| `components/utils.py` | `hex_to_rgba()` 新增 HSL/HSLA 解析分支 + `_hsl_to_rgb()` 辅助函数 |
| `components/tagger.py` | `_auto_color()` 改为返回 `#RRGGBB` hex（MD5 前 6 位） |
| `tests/test_utils.py` | 新增 `test_hex_to_rgba_handles_hsl` / `test_hex_to_rgba_handles_hsla` |
| `tests/test_tagger.py` | `test_auto_color_unknown_is_hsl` → `test_auto_color_unknown_is_hex` |

## QA 结果

| 检查 | 结果 |
|------|------|
| Ruff check | 0 错误（12 项历史遗留自动修复） |
| Ruff format | 通过 |
| py_compile | 通过 |
| pytest 全量 | 328 passed, 5 skipped |
| mypy 新增错误 | 0 |

## 防护

- `hex_to_rgba()` 兜底所有历史 HSL 存量数据
- `_auto_color()` 不再产生 HSL，增量与预设标签统一 hex
