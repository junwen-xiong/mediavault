"""Web 服务页面测试 — ui/server_page.py

覆盖:
  - 皮肤偏好读写（主题/背景/缩放/透明度）
  - 设备轮询回复解析（正常/空/错误/坏 JSON）
  - 速度测试 10 次 ping 完成流程
  - 开发模式启停（monkeypatch subprocess.Popen，不真起进程）
  不发起真实网络请求：QNetworkAccessManager 替换为 no-op 子类。
  UI 层测试带 QApplication 守卫（qapp fixture 为 None 时跳过）。
"""

import json

import pytest
from PySide6.QtCore import QByteArray, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply

import ui.server_page as sp_mod
from conftest import wait_page_loader


class _NoopNam(QNetworkAccessManager):
    """不发起真实网络请求的 QNAM，仅记录请求 URL。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.requests: list[str] = []

    def get(self, request):
        self.requests.append(request.url().toString())
        return None


class _FakeReply:
    """模拟 QNetworkReply 响应的鸭子类型。"""

    def __init__(self, err: int, payload: bytes = b"", path: str = "/api/devices"):
        self._err = err
        self._payload = payload
        self._path = path

    def url(self):
        return QUrl(f"http://localhost:8000{self._path}")

    def error(self):
        return self._err

    def readAll(self):
        return QByteArray(self._payload)

    def deleteLater(self):
        pass


class _FakePopen:
    """模拟 subprocess.Popen：记录参数，支持 poll/terminate/wait。"""

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.terminated = False
        self._poll = None

    def poll(self):
        return self._poll

    def terminate(self):
        self.terminated = True
        self._poll = 0

    def wait(self, timeout=None):
        return 0


def _new_page(qapp, setup_library, monkeypatch=None):
    if monkeypatch is not None:
        monkeypatch.setattr(sp_mod, "QNetworkAccessManager", _NoopNam)
    page = sp_mod.ServerPage()
    return page


# ═══════════════════════════════════════════════════════════════
# 初始化 / 皮肤偏好
# ═══════════════════════════════════════════════════════════════

def test_init_skin_defaults(qapp, setup_library, monkeypatch):
    """初始化应用已保存的皮肤偏好（含模板默认值）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.config import load_prefs
    page = _new_page(qapp, setup_library, monkeypatch)
    prefs = load_prefs()
    theme_keys = ["dark", "ocean", "forest", "amber", "light"]
    bg_keys = ["none", "gradient", "dots", "grid", "image"]
    fit_keys = ["cover", "contain", "auto"]
    assert theme_keys[page._theme_combo.currentIndex()] == prefs.get("web_theme", "dark")
    assert bg_keys[page._bg_combo.currentIndex()] == prefs.get("web_bg", "none")
    assert fit_keys[page._fit_combo.currentIndex()] == prefs.get("web_bg_fit", "cover")
    opacity_opts = [0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5]
    saved_opacity = prefs.get("web_bg_opacity", 0.25)
    assert opacity_opts[page._opacity_combo.currentIndex()] == saved_opacity
    assert page._loading is False
    page._cleanup()


def test_poll_devices_noop(qapp, setup_library, monkeypatch):
    """设备轮询走 no-op 网络层，记录请求 URL。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    assert any("/api/devices" in u for u in page._nam.requests)
    page._poll_devices()
    assert len(page._nam.requests) == 2
    page._cleanup()


def test_on_theme_changed(qapp, setup_library, monkeypatch):
    """主题变更写入偏好（index→key 映射）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.config import load_prefs
    page = _new_page(qapp, setup_library, monkeypatch)
    page._on_theme_changed(2)
    assert load_prefs().get("web_theme") == "forest"
    page._on_theme_changed(4)
    assert load_prefs().get("web_theme") == "light"


def test_on_theme_changed_invalid(qapp, setup_library, monkeypatch):
    """越界 index 不写入（保持原值）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.config import load_prefs
    page = _new_page(qapp, setup_library, monkeypatch)
    before = load_prefs().get("web_theme")
    page._on_theme_changed(99)
    assert load_prefs().get("web_theme") == before
    page._cleanup()


def test_on_bg_changed(qapp, setup_library, monkeypatch):
    """背景变更写入偏好并同步图片行显隐（走真实信号路径）。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.config import load_prefs
    page = _new_page(qapp, setup_library, monkeypatch)
    page._on_bg_changed(2)
    assert load_prefs().get("web_bg") == "dots"
    assert page._img_widget.isHidden()
    # 用户真实操作路径: 下拉变化触发 currentIndexChanged → _on_bg_changed
    page._bg_combo.setCurrentIndex(4)
    assert load_prefs().get("web_bg") == "image"
    assert not page._img_widget.isHidden()
    page._cleanup()


def test_on_fit_and_opacity_changed(qapp, setup_library, monkeypatch):
    """缩放/透明度变更写入偏好。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.config import load_prefs
    page = _new_page(qapp, setup_library, monkeypatch)
    page._on_fit_changed(1)
    assert load_prefs().get("web_bg_fit") == "contain"
    page._on_opacity_changed(5)
    assert load_prefs().get("web_bg_opacity") == 0.4
    page._cleanup()


# ═══════════════════════════════════════════════════════════════
# HTTP 响应分发 / 设备列表
# ═══════════════════════════════════════════════════════════════

def test_http_reply_dispatch(qapp, setup_library, monkeypatch):
    """_on_http_reply 按路径分发到对应处理器。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    calls = []
    page._on_devices_reply = lambda r: calls.append("devices")
    page._on_speed_ping_reply = lambda r: calls.append("ping")
    page._on_http_reply(_FakeReply(0, path="/api/devices"))
    page._on_http_reply(_FakeReply(0, path="/api/ping"))
    page._on_http_reply(_FakeReply(0, path="/api/unknown"))
    assert calls == ["devices", "ping"]
    page._cleanup()


def test_devices_reply_error(qapp, setup_library, monkeypatch):
    """服务未启动（错误响应）: 列表显示"服务未启动"。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    page._device_list.clear()
    page._on_devices_reply(_FakeReply(QNetworkReply.ConnectionRefusedError))
    assert page._device_list.count() == 1
    assert page._device_list.item(0).text() == "服务未启动"
    page._cleanup()


def test_devices_reply_empty(qapp, setup_library, monkeypatch):
    """服务在线但无设备: 列表显示"暂无设备连接"。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    page._device_list.clear()
    payload = json.dumps({"devices": []}).encode("utf-8")
    page._on_devices_reply(_FakeReply(QNetworkReply.NoError, payload))
    assert page._device_list.count() == 1
    assert page._device_list.item(0).text() == "暂无设备连接"
    page._cleanup()


def test_devices_reply_ok(qapp, setup_library, monkeypatch):
    """在线设备响应: 每行含名称/IP/最后活跃时间。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    page._device_list.clear()
    payload = json.dumps({"devices": [
        {"name": "iPhone", "ip": "192.168.1.5", "last_seen": 3, "rtt_ms": 12},
        {"name": "iPad", "ip": "192.168.1.6", "last_seen": 10, "rtt_ms": 200},
    ]}).encode("utf-8")
    page._on_devices_reply(_FakeReply(QNetworkReply.NoError, payload))
    assert page._device_list.count() == 2
    assert "iPhone" in page._device_list.item(0).text()
    assert "192.168.1.5" in page._device_list.item(0).text()
    assert "3s前" in page._device_list.item(0).text()
    page._cleanup()


def test_devices_reply_bad_json(qapp, setup_library, monkeypatch):
    """坏 JSON 响应: 回退到"服务未启动"。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    page._device_list.clear()
    page._on_devices_reply(_FakeReply(QNetworkReply.NoError, b"not json at all"))
    assert page._device_list.count() == 1
    assert page._device_list.item(0).text() == "服务未启动"
    page._cleanup()


# ═══════════════════════════════════════════════════════════════
# 测速
# ═══════════════════════════════════════════════════════════════

def test_speed_test_completes(qapp, setup_library, monkeypatch):
    """10 次 ping 全部完成后: 按钮恢复、展示平均/最大/最小。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    page._speed_test()
    assert page._speed_btn.isEnabled() is False
    for _ in range(10):
        page._on_speed_ping_reply(_FakeReply(QNetworkReply.NoError, b"{}",
                                             path="/api/ping"))
    assert page._speed_btn.isEnabled() is True
    assert "(10次)" in page._speed_label.text()
    assert "平均" in page._speed_label.text()
    page._cleanup()


def test_speed_test_all_errors(qapp, setup_library, monkeypatch):
    """10 次全部失败: 提示"测试失败"。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    page._speed_test()
    for _ in range(10):
        page._on_speed_ping_reply(_FakeReply(QNetworkReply.ConnectionRefusedError,
                                             path="/api/ping"))
    assert page._speed_btn.isEnabled() is True
    assert page._speed_label.text() == "测试失败"
    page._cleanup()


# ═══════════════════════════════════════════════════════════════
# 启停（开发模式）
# ═══════════════════════════════════════════════════════════════

def test_start_dev_mode(qapp, setup_library, monkeypatch):
    """启动服务（非 frozen）: 拉起子进程并更新状态 UI。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    monkeypatch.setattr(sp_mod.subprocess, "Popen", _FakePopen)
    page = _new_page(qapp, setup_library, monkeypatch)
    page._start()
    assert isinstance(page._server, _FakePopen)
    assert page._status_text.text() == "运行中"
    assert page._url_text.text() == "http://localhost:8000/"
    # 没有 nginx 在跑时不能设置 MV_NGINX，否则 server.py 会因为
    # "127.0.0.1:81 connection refused" 直接退出
    assert "MV_NGINX" not in page._server.kwargs["env"]
    page._cleanup()


def test_start_sets_nginx_env_when_nginx_running(qapp, setup_library, monkeypatch):
    """nginx 真在跑时才设置 MV_NGINX=1。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    monkeypatch.setattr(sp_mod.subprocess, "Popen", _FakePopen)
    monkeypatch.setattr(sp_mod, "_nginx_running", lambda: True)
    page = _new_page(qapp, setup_library, monkeypatch)
    page._start()
    assert page._server.kwargs["env"].get("MV_NGINX") == "1"
    page._cleanup()


def test_start_guard_when_running(qapp, setup_library, monkeypatch):
    """服务已在运行时再次启动: 不重复拉起进程。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    monkeypatch.setattr(sp_mod.subprocess, "Popen", _FakePopen)
    page = _new_page(qapp, setup_library, monkeypatch)
    page._start()
    first = page._server
    page._start()
    assert page._server is first  # 未新建子进程
    page._cleanup()


def test_stop_dev_mode(qapp, setup_library, monkeypatch):
    """停止服务: 终止子进程并复位状态 UI。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    monkeypatch.setattr(sp_mod.subprocess, "Popen", _FakePopen)
    page = _new_page(qapp, setup_library, monkeypatch)
    page._start()
    page._stop()
    assert page._server.terminated is True
    assert page._status_text.text() == "服务未启动"
    assert page._url_text.text() == ""
    page._cleanup()


def test_stop_without_start(qapp, setup_library, monkeypatch):
    """未启动时停止: 不崩溃，状态复位。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    page = _new_page(qapp, setup_library, monkeypatch)
    page._stop()
    assert page._status_text.text() == "服务未启动"
    page._cleanup()
