"""components/workshop.py — 工坊 HTML 解析 / URL / 下载挂钩测试（不发真实网络请求）。"""
from platform_backend.wallpaper import workshop


SAMPLE_HTML = """
<a href="https://steamcommunity.com/sharedfiles/filedetails/?id=111"><img src="https://cdn.example/p1.jpg"></a>
<a href="https://steamcommunity.com/sharedfiles/filedetails/?id=111">A &amp; B</a>
<a href="https://steamcommunity.com/sharedfiles/filedetails/?id=222"><img src="https://cdn.example/p2.jpg"></a>
<a href="https://steamcommunity.com/sharedfiles/filedetails/?id=222">Second &lt;壁纸&gt;</a>
<script>{"total_count" : 1234}</script>
"""


def test_build_browse_url():
    url = workshop.build_browse_url("forest", page=2, sort="trend", days=7)
    assert "appid=431960" in url
    assert "browseSort=trend" in url or "browsesort=trend" in url
    assert "p=2" in url
    assert "searchtext=forest" in url
    assert "days=7" in url
    assert "days=" not in workshop.build_browse_url("", page=1, sort="mostrecent", days=7)


def test_parse_browse_html():
    data = workshop.parse_browse_html(SAMPLE_HTML)
    assert data["total"] == 1234
    assert data["has_more"] is False  # 只有 2 条
    items = data["items"]
    assert [i["id"] for i in items] == ["111", "222"]
    assert items[0]["title"] == "A & B"
    assert items[0]["preview_url"] == "https://cdn.example/p1.jpg"
    assert items[1]["title"] == "Second <壁纸>"
    assert items[1]["url"].endswith("id=222")


def test_parse_empty_html():
    data = workshop.parse_browse_html("")
    assert data == {"items": [], "total": 0, "has_more": False}


def test_download_without_config(monkeypatch):
    monkeypatch.delenv("WORKSHOP_DOWNLOAD_CMD", raising=False)
    res = workshop.download("123")
    assert res["ok"] is False
    assert res["code"] == "no_downloader"
    assert "123" in res["steam_url"]


def test_download_rejects_bad_id():
    res = workshop.download("abc;rm -rf")
    assert res["code"] == "bad_id"
