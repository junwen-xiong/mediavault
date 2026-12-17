"""components/wallpaper_engine.py — 创意工坊扫描/资源解析/越界防护测试。

不读真实 Steam：全部用 tmp_path 搭假目录，通过 steam_roots 注入。
运行方式: pytest tests/test_wallpaper_engine.py -v
"""

import json
import os
import shutil
import tempfile
import uuid

import pytest

from platform_backend.wallpaper import engine as we


@pytest.fixture(autouse=True)
def _clean_cache():
    """模块级 TTL 缓存会串测试，每个用例前后清掉。"""
    we.clear_cache()
    yield
    we.clear_cache()


@pytest.fixture
def workdir():
    """临时目录用默认权限创建：pytest 的 tmp_path 以 0o700 建目录，
    在部分 Windows 环境下子目录会继承出不可写的 DACL。"""
    base = os.path.join(tempfile.gettempdir(), "mv-we-" + uuid.uuid4().hex)
    os.makedirs(base)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _write(path: str, content: str = "") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def _touch(path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x00")
    return path


def _write_project(item_dir: str, data: dict) -> None:
    _write(os.path.join(item_dir, "project.json"), json.dumps(data, ensure_ascii=False))


@pytest.fixture
def steam_root(workdir) -> str:
    """搭一个最小 Steam 目录：4 个可用壁纸 + 3 个应被跳过的项目。"""
    steam = os.path.join(workdir, "steam")
    workshop = os.path.join(steam, "steamapps", "workshop", "content", we.APP_ID)
    we_dir = os.path.join(steam, "steamapps", "common", "wallpaper_engine")
    os.makedirs(workshop, exist_ok=True)
    os.makedirs(os.path.join(we_dir, "bin"), exist_ok=True)

    # scene：有 preview.gif
    scene_dir = os.path.join(workshop, "111")
    _write_project(scene_dir, {"title": "场景壁纸", "type": "scene",
                               "preview": "preview.gif", "file": "scene.pkg"})
    _touch(os.path.join(scene_dir, "preview.gif"))
    _touch(os.path.join(scene_dir, "scene.pkg"))

    # video：file 指向 mp4
    video_dir = os.path.join(workshop, "222")
    _write_project(video_dir, {"title": "视频壁纸", "type": "video",
                               "preview": "preview.jpg", "file": "video.mp4"})
    _touch(os.path.join(video_dir, "preview.jpg"))
    _touch(os.path.join(video_dir, "video.mp4"))

    # web：index.html + 子资源
    web_dir = os.path.join(workshop, "333")
    _write_project(web_dir, {"title": "网页壁纸", "type": "web",
                             "preview": "preview.png", "file": "index.html"})
    _write(os.path.join(web_dir, "index.html"), "<html></html>")
    _touch(os.path.join(web_dir, "assets", "app.js"))
    _touch(os.path.join(web_dir, "preview.png"))

    # preset：只有 preview 原图
    pic_dir = os.path.join(workshop, "444")
    _write_project(pic_dir, {"title": "图片壁纸", "type": "preset", "preview": "preview.jpg"})
    _touch(os.path.join(pic_dir, "preview.jpg"))

    # 缺少 project.json → 跳过
    os.makedirs(os.path.join(workshop, "555"), exist_ok=True)
    # 坏 JSON → 跳过
    _write(os.path.join(workshop, "666", "project.json"), "{broken")
    # application 类型且无封面 → 跳过
    _write_project(os.path.join(workshop, "777"), {"title": "应用", "type": "application"})

    # WE 配置：记录当前选中的是 222
    _write(os.path.join(we_dir, "config.json"), json.dumps({
        "Administrator": {
            "general": {
                "wallpaperconfig": {
                    "selectedwallpapers": {
                        "Monitor0": {"file": "D:/steam/steamapps/workshop/content/431960/222/video.mp4"}
                    }
                }
            }
        }
    }))
    return steam


def test_scan_finds_playable_items(steam_root):
    data = we.scan(steam_roots=[steam_root])
    assert data["ok"] is True
    assert data["available"] is True
    assert data["count"] == 4
    kinds = {it["id"]: it["kind"] for it in data["items"]}
    assert kinds == {"111": "scene", "222": "video", "333": "web", "444": "picture"}


def test_scan_skips_invalid_projects(steam_root):
    ids = {it["id"] for it in we.scan(steam_roots=[steam_root])["items"]}
    assert ids.isdisjoint({"555", "666", "777"})


def test_scan_marks_selected_wallpaper(steam_root):
    data = we.scan(steam_roots=[steam_root])
    active = [it["id"] for it in data["items"] if it["active"]]
    assert active == ["222"]
    assert data["items"][0]["id"] == "222"  # 使用中的排最前


def test_asset_lookup_by_kind(steam_root):
    we.scan(steam_roots=[steam_root])

    assert we.preview_file("111").endswith("preview.gif")
    assert we.video_file("222").endswith("video.mp4")
    assert we.web_index("333").endswith("index.html")
    assert we.web_asset("333", "assets/app.js").endswith(os.path.join("assets", "app.js"))

    # 类型不匹配 → None
    assert we.video_file("111") is None
    assert we.web_index("222") is None
    assert we.preview_file("222") is not None


def test_unknown_and_traversal_ids_rejected(steam_root):
    we.scan(steam_roots=[steam_root])
    assert we.get_item("999") is None
    assert we.get_item("abc") is None
    assert we.get_item("../431960/111") is None
    assert we.preview_file("../../etc/passwd") is None


def test_web_asset_traversal_rejected(steam_root):
    we.scan(steam_roots=[steam_root])
    assert we.web_asset("333", "../../../project.json") is None
    assert we.web_asset("111", "preview.gif") is None  # 非 web 类型
    assert we.web_asset("333", "missing.js") is None


def test_no_steam_available(workdir):
    data = we.scan(steam_roots=[os.path.join(workdir, "none")])
    assert data["available"] is False
    assert data["count"] == 0


def test_general_nodes_supports_flat_and_nested_config():
    assert list(we._general_nodes({"general": {"a": 1}})) == [{"a": 1}]
    nested = {"anyuser": {"general": {"b": 2}}}
    assert list(we._general_nodes(nested)) == [{"b": 2}]
    assert list(we._general_nodes({})) == []


def test_scene_file_lookup_and_traversal(steam_root):
    we.scan(steam_roots=[steam_root])

    assert we.scene_file("111", "project.json").endswith("project.json")
    assert we.scene_file("111", "scene.pkg").endswith("scene.pkg")
    assert we.scene_file("111", "../project.json") is None
    assert we.scene_file("111", "missing.txt") is None
    assert we.scene_file("222", "project.json") is None  # 非场景类型
