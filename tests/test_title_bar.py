"""ui/title_bar.py — 自定义标题栏 + 渐变文字标签测试。

需要 QApplication 实例（QWidget/QPixmap 渲染）：声明 conftest 的 qapp fixture，
并用 `qapp is None` 守卫跳过。

运行方式: pytest tests/test_title_bar.py -v
"""

import pytest


def _mouse_event(event_type, x: float, y: float):
    """构造无弃用警告的 QMouseEvent（带 primaryPointingDevice）。"""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent, QPointingDevice

    return QMouseEvent(
        event_type, QPointF(x, y), QPointF(x, y),
        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
        QPointingDevice.primaryPointingDevice(),
    )


# ═══════════════════════════════════════════════════════════════
# GradientLabel — 渐变文字标签
# ═══════════════════════════════════════════════════════════════

def test_gradient_label_timer_runs(qapp):
    """创建即启动 200ms 流动定时器。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.title_bar import GradientLabel

    gl = GradientLabel("MediaVault")
    try:
        assert gl._timer.isActive()
        assert gl._timer.interval() == 200
    finally:
        gl.stop()


def test_gradient_label_tick_advances_offset(qapp):
    """每次 tick 偏移前进 0.012 并使 pixmap 缓存失效。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.title_bar import GradientLabel

    gl = GradientLabel("MediaVault")
    try:
        assert gl._offset == 0.0
        gl._tick()
        assert gl._offset == pytest.approx(0.012)
        assert gl._cache is None  # 缓存失效，等待下一次重绘
    finally:
        gl.stop()


def test_gradient_label_offset_wraps_in_range(qapp):
    """连续 tick 后偏移始终落在 [0, 1)。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.title_bar import GradientLabel

    gl = GradientLabel("MediaVault")
    try:
        for _ in range(300):
            gl._tick()
        assert 0.0 <= gl._offset < 1.0
    finally:
        gl.stop()


def test_gradient_label_stop(qapp):
    """stop() 停止流动定时器。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.title_bar import GradientLabel

    gl = GradientLabel("MediaVault")
    gl.stop()
    assert not gl._timer.isActive()


# ═══════════════════════════════════════════════════════════════
# TitleBar — 自定义标题栏
# ═══════════════════════════════════════════════════════════════

def test_title_bar_fixed_height(qapp):
    """标题栏固定 36px 高。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.title_bar import TitleBar

    tb = TitleBar()
    assert tb.minimumHeight() == 36
    assert tb.maximumHeight() == 36


def test_title_bar_window_buttons(qapp):
    """三个窗口控制按钮：最小化/最大化/关闭，SVG 图标键正确。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from PySide6.QtWidgets import QPushButton
    from ui.title_bar import TitleBar

    tb = TitleBar()
    btns = {b.toolTip(): b for b in tb.findChildren(QPushButton)}
    assert set(btns) == {"最小化", "最大化", "关闭"}
    assert btns["最小化"]._icon_key == "minimize"
    assert btns["最大化"]._icon_key == "maximize"
    assert btns["关闭"]._icon_key == "close-win"


def test_title_bar_button_click_emits_signals(qapp):
    """点击三个按钮分别发出 min/max/close 信号。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from PySide6.QtWidgets import QPushButton
    from ui.title_bar import TitleBar

    tb = TitleBar()
    emitted = []
    tb.min_clicked.connect(lambda: emitted.append("min"))
    tb.max_clicked.connect(lambda: emitted.append("max"))
    tb.close_clicked.connect(lambda: emitted.append("close"))

    btns = {b.toolTip(): b for b in tb.findChildren(QPushButton)}
    btns["最小化"].click()
    btns["最大化"].click()
    btns["关闭"].click()
    assert emitted == ["min", "max", "close"]


def test_title_bar_maximized_state_switch(qapp):
    """最大化状态切换：按钮图标与提示在 最大化/还原 间切换。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.title_bar import TitleBar

    tb = TitleBar()
    max_btn = tb._max_btn

    tb.set_maximized_state(True)
    assert max_btn._icon_key == "restore"
    assert max_btn.toolTip() == "还原"

    tb.set_maximized_state(False)
    assert max_btn._icon_key == "maximize"
    assert max_btn.toolTip() == "最大化"


def test_title_bar_double_click_emits_max(qapp):
    """标题栏空白双击发出 max_clicked。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from PySide6.QtCore import QEvent
    from ui.title_bar import TitleBar

    tb = TitleBar()
    emitted = []
    tb.max_clicked.connect(lambda: emitted.append("max"))

    ev = _mouse_event(QEvent.MouseButtonDblClick, 10, 10)
    tb.mouseDoubleClickEvent(ev)
    assert emitted == ["max"]


def test_title_bar_press_on_empty_area_safe(qapp):
    """标题栏空白按下：未显示窗口时静默返回（windowHandle 为 None，不触发系统移动）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from PySide6.QtCore import QEvent
    from ui.title_bar import TitleBar

    tb = TitleBar()
    ev = _mouse_event(QEvent.MouseButtonPress, 5, 5)
    tb.mousePressEvent(ev)  # 不抛异常即可


def test_title_bar_close_stops_gradient_timer(qapp):
    """关闭标题栏时停止渐变流动定时器。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.title_bar import TitleBar

    tb = TitleBar()
    assert tb._title._timer.isActive()
    tb.close()
    assert not tb._title._timer.isActive()


def test_title_bar_logo_pixmap(qapp):
    """Logo 图标已渲染出有效 pixmap。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from ui.title_bar import TitleBar

    tb = TitleBar()
    pix = tb._logo_icon.pixmap()
    assert pix is not None and not pix.isNull()
