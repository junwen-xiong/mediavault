---
name: main-window-white-flash
description: 主窗口白闪——WM_NCCALCSIZE 拦截破坏了 Windows 默认客户区计算
metadata:
  type: project
---

# 主窗口白闪 Bug（2026-08-03 修复）

## 症状
选标签、打开浏览器等操作时主窗口边框白闪，顶部有白线。

## 根因
**`nativeEvent` 拦截了 `WM_NCCALCSIZE` 返回 `True`**，阻止了 Windows 对 DWM 扩展后的客户区边界进行默认计算→边界错位→白边→`WM_NCACTIVATE` 时边框白闪。

## 错误方向（全部废弃）
以下分析全部错误，与根因无关：
- ❌ `WA_TranslucentBackground` 透明→白底
- ❌ DWM 玻璃层与 Qt 不同步
- ❌ `WM_ERASEBKGND` 白底刷
- ❌ `paintEvent` 暗色填充
- ❌ `DWMWA_BORDER_COLOR`/`DWMWA_CAPTION_COLOR`
- ❌ `setAutoFillBackground`/暗色调色板
- ❌ `FramelessWindowHint` 替代方案

## 正确修复
**删掉 `WM_NCCALCSIZE` 拦截**。标准方案保留：
- `Qt.Window` + `WA_TranslucentBackground`
- 去 `WS_CAPTION`，保留 `WS_THICKFRAME`
- `DwmExtendFrameIntoClientArea(top=32)`
- `DWMWA_USE_IMMERSIVE_DARK_MODE`
- `WM_NCHITTEST` 只处理标题栏拖拽（`HTCAPTION`）

Windows 自己算客户区边界，不需要我们干预。

## 教训
**遮盖思路天生不稳。** 遇到 Windows 原生渲染问题，先想"是不是我们拦了 Windows 的默认行为"，而不是"怎么盖住它"。
