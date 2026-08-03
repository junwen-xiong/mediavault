"""设置弹窗测试 — ui/settings_dialog.py

覆盖:
  - 模块级 prefs 存取（_load_prefs / _save_pref，monkeypatch PREFS 到临时目录）
  - GPU 增强开关联动 / 保存到库偏好
  - 服务密码保存 / 备份导出 / 恢复取消分支
  UI 层测试带 QApplication 守卫（qapp fixture 为 None 时跳过）。
"""

import os

import pytest
from PySide6.QtWidgets import QMessageBox

import ui.settings_dialog as sd
from conftest import wait_page_loader


# ═══════════════════════════════════════════════════════════════
# 模块级 prefs（隔离到临时路径）
# ═══════════════════════════════════════════════════════════════

def test_load_prefs_missing(data_dir, monkeypatch):
    """prefs 文件不存在: 返回空 dict。"""
    prefs_path = os.path.join(data_dir, "settings_test", "prefs.json")
    monkeypatch.setattr(sd, "PREFS", prefs_path)
    assert sd._load_prefs() == {}


def test_save_pref_roundtrip(data_dir, monkeypatch):
    """_save_pref 写入后可读回。"""
    prefs_path = os.path.join(data_dir, "settings_test", "prefs.json")
    monkeypatch.setattr(sd, "PREFS", prefs_path)
    sd._save_pref("server_password", "s3cret")
    assert os.path.exists(prefs_path)
    assert sd._load_prefs()["server_password"] == "s3cret"


# ═══════════════════════════════════════════════════════════════
# SettingsDialog — 需 QApplication + 库
# ═══════════════════════════════════════════════════════════════

def test_dialog_init(qapp, setup_library):
    """初始化: 默认密码 admin，GPU 增强默认关闭，库下拉已填充。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    dlg = sd.SettingsDialog()
    assert dlg._pwd_field.text() == "admin"
    assert dlg._gpu_enabled_cb.isChecked() is False
    assert dlg._lib_switcher.count() >= 1
    assert dlg._lib_switcher.currentData() == setup_library["id"]


def test_on_gpu_toggle(qapp, setup_library):
    """GPU 开关联动: 关闭时子项禁用，开启时启用。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    dlg = sd.SettingsDialog()
    dlg._on_gpu_toggle(False)
    for cb in (dlg._gpu_sharpen_cb, dlg._gpu_deband_cb,
               dlg._gpu_denoise_cb, dlg._gpu_old_cb, dlg._gpu_fi_cb):
        assert cb.isEnabled() is False
    dlg._on_gpu_toggle(True)
    for cb in (dlg._gpu_sharpen_cb, dlg._gpu_deband_cb,
               dlg._gpu_denoise_cb, dlg._gpu_old_cb, dlg._gpu_fi_cb):
        assert cb.isEnabled() is True


def test_save_gpu(qapp, setup_library):
    """保存 GPU 设置: 写入当前库偏好。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    from components.config import get_pref
    dlg = sd.SettingsDialog()
    dlg._gpu_enabled_cb.setChecked(True)
    dlg._gpu_sharpen_cb.setChecked(True)
    dlg._gpu_denoise_cb.setChecked(True)
    dlg._gpu_fi_cb.setChecked(False)
    dlg._save_gpu()
    cfg = get_pref("gpu_enhance")
    assert cfg["enabled"] is True
    assert cfg["sharpen"] is True
    assert cfg["denoise"] is True
    assert cfg["frame_interp"] is False
    assert dlg._gpu_msg.text() == "已保存"


def test_save_pwd(qapp, setup_library, data_dir, monkeypatch):
    """保存密码: 写入模块 prefs 文件。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    prefs_path = os.path.join(data_dir, "settings_test", "prefs.json")
    monkeypatch.setattr(sd, "PREFS", prefs_path)
    dlg = sd.SettingsDialog()
    dlg._pwd_field.setText("newpass123")
    dlg._save_pwd()
    assert sd._load_prefs()["server_password"] == "newpass123"
    assert dlg._pwd_msg.text() == "已保存"


def test_on_settings_lib_switch_same_lib(qapp, setup_library):
    """切换到当前库: 直接返回，不切换不写偏好。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    dlg = sd.SettingsDialog()
    dlg._on_settings_lib_switch(0)  # 唯一库 = 当前库
    assert dlg._lib_switcher.isEnabled() is True
    assert dlg._lib_status.text().startswith("数据目录:")


def test_export_backup(qapp, setup_library):
    """导出备份: 在库目录生成 video.json + image.json。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    # 先触碰两个 DB 保证文件存在，dump_all 才会真正导出
    from components.database.video import stats as v_stats
    from components.database.image import album_stats as i_stats
    v_stats()
    i_stats()
    dlg = sd.SettingsDialog()
    dlg._export_backup()
    assert dlg._backup_msg.text() == "已导出 video.json + image.json"
    from components import library
    lib_dir = os.path.join(library.DATA_DIR, library.current_id())
    assert os.path.exists(os.path.join(lib_dir, "video.json"))
    assert os.path.exists(os.path.join(lib_dir, "image.json"))


def test_restore_backup_cancel(qapp, setup_library, monkeypatch):
    """恢复备份取消: 不执行恢复，消息不变。"""
    if qapp is None:
        pytest.skip("No QApplication instance")
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.No))
    dlg = sd.SettingsDialog()
    dlg._restore_backup()
    assert dlg._backup_msg.text() == ""
