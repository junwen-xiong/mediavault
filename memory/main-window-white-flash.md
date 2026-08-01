---
name: main-window-white-flash
description: 主窗口白闪 bug——WA_TranslucentBackground 让 Windows 先画白底，DWM 玻璃层与 Qt 不同步导致每次子控件更新闪白
metadata:
  type: project
---

# 主窗口白闪 Bug（2026-08-01）

## 症状
任何子控件更新（选标签、打开浏览器、列表刷新）都会触发主窗口短暂白闪：
- 边框变白
- 主窗口区域"先画白窗口再画主窗口"
- 白窗一闪而过

## 根因
**`WA_TranslucentBackground`** 让主窗口背景透明。去掉 `WS_CAPTION` 后，Windows 用默认白底刷窗口背景（`WM_ERASEBKGND`），Qt 暗色 QSS 绘制有延迟→两层叠加→先看到白底。

同时 `DwmExtendFrameIntoClientArea(top=32)` 创建的 32px 玻璃层由 DWM 独立渲染，与 Qt 绘制管线不同步→视觉上"下面画了一个新窗口"。

## 修复（`ui/main_window.py`）

1. **去掉 `WA_TranslucentBackground`**——不再让窗口透明
2. **DWM 玻璃扩展 margin 全设 0**——不用 DWM 渲染任何东西
3. **`WM_ERASEBKGND` 拦截**——用暗色画刷 `CreateSolidBrush(0x00170E0A)` + `FillRect` 代替 Windows 默认白底
4. **`DWMWA_USE_IMMERSIVE_DARK_MODE = 20`**——Win10+ 沉浸深色模式
5. **主窗口/outer/body/sidebar `autoFillBackground(True)` + 暗色调色板**——Qt 自己就用暗色填充

## 关键代码位置
- `ui/main_window.py:167-177` — `__init__` 窗口属性设置
- `ui/main_window.py:210-212` — `paintEvent` 暗色填充
- `ui/main_window.py:237-260` — `_fix_to_frameless` DWM 深色模式 + 暗色边框
- `ui/main_window.py:272-280` — `nativeEvent` WM_ERASEBKGND 拦截

## 验证方法
`python tests/test_mainwindow.py` — 4 变体窗口对比。但该测试文件未同步最新修复，仅作参考。

## 相关
- `ui/styles.py` — `C["bg"]` = `#0a0e17`
- `ui/title_bar.py` — 自定义 TitleBar 控件
