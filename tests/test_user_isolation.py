"""按用户隔离数据根 —— 单元 + 并发 + HTTP 头测试。

隔离规则（见 MediaVault/AGENTS.md「按用户隔离数据根」）：
  - 无 X-Console-User 头 → 旧全局数据根（D:\\ProgramData\\MediaVault）
  - 有头 → 必须经控制台会话验签且用户名一致，
    <CONSOLE_USER_DIR>/<用户名>/mediavault/（默认 E:\\User）
  - 并发请求各自一份 contextvar 状态，不能串库

本文件所有用例把全局数据根与 CONSOLE_USER_DIR 都指到 tmp_path，
不碰真实 D:\\ProgramData\\MediaVault 与 E:\\User。
"""
import contextlib
import json
import os
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

# ═══════════════════════════════════════ fixtures ═══

@pytest.fixture()
def iso_env(tmp_path, monkeypatch):
    """全局数据根 + 用户根都指向临时目录。"""
    from components import library, userctx

    global_dir = tmp_path / "global"
    users_dir = tmp_path / "users"
    global_dir.mkdir()
    users_dir.mkdir()
    monkeypatch.setenv("CONSOLE_USER_DIR", str(users_dir))

    prev = library.global_data_dir()
    library.set_global_data_dir(str(global_dir))
    try:
        yield {
            "library": library,
            "userctx": userctx,
            "global": str(global_dir),
            "users": str(users_dir),
            "media": str(tmp_path / "media"),
        }
    finally:
        library.set_global_data_dir(prev)
        userctx.set_current(None)


@contextlib.contextmanager
def _as_user(env, name):
    """在上下文里模拟「带 X-Console-User 头的请求」。"""
    ctx = env["userctx"].resolve(name)
    token = env["userctx"].set_current(ctx)
    try:
        env["library"].ensure_user_library(ctx)
        yield ctx
    finally:
        env["userctx"].reset(token)


def _make_lib(lib, media_dir: str, name: str = "testdb") -> dict:
    os.makedirs(os.path.join(media_dir, "video", "a"), exist_ok=True)
    os.makedirs(os.path.join(media_dir, "image", "a"), exist_ok=True)
    return lib.create(name, media_dir)


# ═══════════════════════════════════════ 路径/校验 ═══

def test_validate_username_rejects_traversal():
    from components import userctx
    assert userctx.validate("alice")
    assert userctx.validate("xql")
    assert userctx.validate("a.b-c_d@e")
    for bad in ("", "..", "../x", "a/b", "a\\b", ".hidden", "-lead",
                "x" * 65, "na me", "张三"):
        assert not userctx.validate(bad), bad


def test_resolve_uses_env_root(iso_env):
    from components import userctx
    ctx = userctx.resolve("alice")
    assert ctx["user"] == "alice"
    assert ctx["data_dir"] == os.path.join(iso_env["users"], "alice", "mediavault")
    assert ctx["user_root"] == os.path.join(iso_env["users"], "alice")


def test_no_context_means_global_root(iso_env):
    lib = iso_env["library"]
    assert iso_env["userctx"].current() is None
    assert lib.data_dir() == os.path.normpath(iso_env["global"])
    assert lib.current_id() == ""


# ═══════════════════════════════════════ 首次引导 ═══

def test_bootstrap_copies_config_not_big_db(iso_env):
    """首次建立用户数据根：复制 config/prefs/favorites，不复制库数据。"""
    from components.database import video as vdb

    lib = iso_env["library"]
    glib = _make_lib(lib, iso_env["media"], "globallib")
    video_id = vdb.add_one(os.path.join(iso_env["media"], "video", "a", "g.mp4"),
                           "md5-global-only")
    assert video_id

    with _as_user(iso_env, "alice") as ctx:
        root = ctx["data_dir"]
        assert lib.data_dir() == root
        assert os.path.isdir(os.path.join(root, glib["id"]))
        # 轻量配置被复制
        assert os.path.exists(os.path.join(root, glib["id"], "config.json"))
        assert os.path.exists(os.path.join(root, glib["id"], "prefs.json"))
        meta = json.loads(Path(os.path.join(root, "bootstrap.json")).read_text(encoding="utf-8"))
        assert meta["db_policy"] == "schema-only"
        assert f"{glib['id']}/config.json" in meta["copied"]
        assert meta["media_paths"][glib["id"]] == os.path.normpath(iso_env["media"])
        # 库是空 schema：全局那条记录没被复制过来
        assert vdb.get_by_md5("md5-global-only") is None
        cfg = json.loads(Path(os.path.join(root, glib["id"], "config.json")).read_text(encoding="utf-8"))
        assert cfg["library_path"] == os.path.normpath(iso_env["media"])

    # 全局库原样还在（复制而不是移动）—— 上下文已 reset，这里直接读全局库
    from components import library as _lib
    assert _lib.current_id() == glib["id"]
    assert vdb.get_by_md5("md5-global-only") is not None


def test_bootstrap_empty_global_creates_db1(iso_env):
    lib = iso_env["library"]
    with _as_user(iso_env, "bob") as ctx:
        root = ctx["data_dir"]
        assert os.path.isfile(os.path.join(root, "db1", "video.db"))
        assert os.path.isfile(os.path.join(root, "db1", "image.db"))
        cfg = json.loads(Path(os.path.join(root, "db1", "config.json")).read_text(encoding="utf-8"))
        assert cfg["library_path"] == ""
        assert lib.current_id() == "db1"
        # 幂等：再次 ensure 不重建
        lib.ensure_user_library(ctx)
        meta = json.loads(Path(os.path.join(root, "bootstrap.json")).read_text(encoding="utf-8"))
        assert meta["db_policy"] == "empty-db1"


# ═══════════════════════════════════════ 用户间隔离 ═══

def test_two_users_have_separate_state(iso_env):
    from components.database import video as vdb

    lib = iso_env["library"]
    _make_lib(lib, iso_env["media"], "globallib")

    with _as_user(iso_env, "alice") as ctx_a:
        root_a = ctx_a["data_dir"]
        assert vdb.add_one("F:/media/alice/a.mp4", "md5-alice")
        assert vdb.get_by_md5("md5-bob") is None

    with _as_user(iso_env, "bob") as ctx_b:
        root_b = ctx_b["data_dir"]
        assert root_b != root_a
        assert vdb.add_one("F:/media/bob/b.mp4", "md5-bob")
        assert vdb.get_by_md5("md5-alice") is None
        assert vdb.get_by_md5("md5-bob") is not None

    with _as_user(iso_env, "alice"):
        assert vdb.get_by_md5("md5-alice") is not None
        assert vdb.get_by_md5("md5-bob") is None

    # 两个用户的库文件确实不是同一个文件
    assert os.path.abspath(os.path.join(root_a, "db1", "video.db")) != \
        os.path.abspath(os.path.join(root_b, "db1", "video.db"))


def test_engine_cache_is_per_data_root(iso_env):
    """同一 N 个 engine 不能跨用户复用（engine 缓存 key 是 db 绝对路径）。"""
    from components.database import session as sess

    lib = iso_env["library"]
    _make_lib(lib, iso_env["media"], "globallib")
    with _as_user(iso_env, "alice"):
        a_fp = lib.current_db()
        a_engine = sess.get_engine(a_fp)
    with _as_user(iso_env, "bob"):
        b_fp = lib.current_db()
        b_engine = sess.get_engine(b_fp)
    assert a_fp != b_fp
    assert a_engine is not b_engine
    assert sess.get_engine(a_fp) is a_engine


# ═══════════════════════════════════════ 并发不串库 ═══

def test_concurrent_users_do_not_cross_talk(iso_env, tmp_path):
    """两个线程各自持有一个用户的上下文，交替写/读，验证不串库。"""
    from components.database import video as vdb

    lib = iso_env["library"]
    _make_lib(lib, iso_env["media"], "globallib")
    users = ["alice", "bob"]
    n = 25
    barrier = threading.Barrier(len(users), timeout=30)
    errors: list[str] = []

    def worker(name: str):
        other = "bob" if name == "alice" else "alice"
        ctx = iso_env["userctx"].resolve(name)
        token = iso_env["userctx"].set_current(ctx)
        try:
            lib.ensure_user_library(ctx)
            own_root = lib.data_dir()
            barrier.wait()
            for i in range(n):
                if lib.data_dir() != own_root:
                    errors.append(f"{name}: data_dir crossed to {lib.data_dir()}")
                    return
                vdb.add_one(f"F:/media/{name}/{i}.mp4", f"md5-{name}-{i}")
                if vdb.get_by_md5(f"md5-{other}-{i}") is not None:
                    errors.append(f"{name}: saw {other}'s row {i}")
                    return
                if vdb.get_by_md5(f"md5-{name}-{i}") is None:
                    errors.append(f"{name}: lost own row {i}")
                    return
        finally:
            iso_env["userctx"].reset(token)

    with ThreadPoolExecutor(max_workers=len(users)) as pool:
        futs = [pool.submit(worker, u) for u in users]
        for f in futs:
            f.result(timeout=120)

    assert not errors, errors
    for name, other in (("alice", "bob"), ("bob", "alice")):
        with _as_user(iso_env, name):
            assert vdb.stats()["total"] == n
            for i in range(n):
                assert vdb.get_by_md5(f"md5-{name}-{i}") is not None
                assert vdb.get_by_md5(f"md5-{other}-{i}") is None


# ═══════════════════════════════════════ HTTP 层 ═══

def _console_headers(name: str, token: str | None = None) -> dict[str, str]:
    """模拟控制台网关：X-Console-User 头 + 对应登录会话的 console_session cookie。

    token 默认用 ``tok-<name>``（测试里的假验签把它映射回 name）。
    """
    return {
        "X-Console-User": name,
        "Cookie": f"console_session={token if token is not None else f'tok-{name}'}",
    }


@pytest.fixture()
def api(iso_env, monkeypatch):
    """TestClient；绕过服务密码，并注入零网络的假控制台验签。

    只替换网络层 ``_verify_console_token``（控制台 /api/auth/verify 的返回），
    ``_console_user`` 的 20s 缓存与用户名比较仍走真实实现。
    """
    import components.server.auth as auth_mod
    monkeypatch.setattr(auth_mod, "_server_password", "")
    monkeypatch.setattr(auth_mod, "_sso_cache", {})

    def fake_verify_console_token(token: str) -> str:
        from components import userctx
        if token.startswith("tok-"):
            name = token[4:]
            return name if userctx.validate(name) else ""
        return ""

    monkeypatch.setattr(auth_mod, "_verify_console_token", fake_verify_console_token)
    from fastapi.testclient import TestClient

    from components.server.app import app
    return TestClient(app)


def _seed_user(iso_env, name: str, media_dir: str):
    with _as_user(iso_env, name):
        iso_env["library"].create(f"{name}lib", media_dir)
        from components.database import video as vdb
        vdb.add_one(os.path.join(media_dir, "video", "a", f"{name}.mp4"),
                    f"md5-{name}-only")


def test_http_session_reports_user(iso_env, api):
    r = api.get("/api/session")
    assert r.status_code == 200
    assert r.json()["isolated"] is False
    # 用户名头 + 已验签且一致的控制台会话 → 隔离到该用户
    r = api.get("/api/session", headers=_console_headers("alice"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["isolated"] is True
    assert body["user"] == "alice"


def test_http_rejects_bad_header(iso_env, api):
    for bad in ("..", "a/b", "a\\b"):
        r = api.get("/api/session", headers={"X-Console-User": bad})
        assert r.status_code == 400, (bad, r.text)
        # 非法用户名先于会话校验被拒（不接受任何凭据把它「修好」）
        r = api.get("/api/session", headers=_console_headers(bad))
        assert r.status_code == 400, (bad, r.text)


def test_http_rejects_unverified_console_header(iso_env, api):
    """有头但无控制台会话、会话无效、或是别人的会话：一律 403，不能落回全局根。"""
    _make_lib(iso_env["library"], iso_env["media"], "globallib")
    from components.database import video as vdb
    vdb.add_one(os.path.join(iso_env["media"], "video", "a", "globalonly.mp4"),
                "md5-global")

    # 没有任何 console_session
    r = api.get("/api/videos", params={"search": "media"},
                headers={"X-Console-User": "alice"})
    assert r.status_code == 403, r.text
    assert r.json()["ok"] is False

    # 无效 / 过期的会话 token
    r = api.get("/api/videos", params={"search": "media"},
                headers=_console_headers("alice", token="not-a-session"))
    assert r.status_code == 403, r.text

    # 自己的合法会话，但头写的是别人的用户名（经典冒充）
    r = api.get("/api/videos", params={"search": "media"},
                headers=_console_headers("alice", token="tok-bob"))
    assert r.status_code == 403, r.text
    # 反过来也不行
    r = api.get("/api/videos", params={"search": "media"},
                headers=_console_headers("bob", token="tok-alice"))
    assert r.status_code == 403, r.text

    # 被拒的请求没有引导/创建任何用户数据根，也没有静默落回全局根
    assert not os.path.exists(os.path.join(iso_env["users"], "alice"))
    assert not os.path.exists(os.path.join(iso_env["users"], "bob"))
    assert vdb.get_by_md5("md5-global") is not None


def test_verify_console_token_reads_username(monkeypatch):
    """控制台 /api/auth/verify 的响应解析：取 user.username，失败一律空串（不联网）。"""
    import components.server.auth as auth_mod
    monkeypatch.setattr(auth_mod, "CONSOLE_VERIFY_URL",
                        "http://console.invalid/api/auth/verify")

    class FakeResponse:
        def __init__(self, payload: dict):
            self.status = 200
            self._body = json.dumps(payload).encode("utf-8")

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(req, timeout=0):
        assert req.full_url == "http://console.invalid/api/auth/verify"
        assert req.get_header("Cookie") == "console_session=tok-1"
        return FakeResponse({"ok": True, "user": {"username": "alice"}})

    monkeypatch.setattr(auth_mod.urllib.request, "urlopen", fake_urlopen)
    assert auth_mod._verify_console_token("tok-1") == "alice"

    for payload in ({"ok": False, "user": {"username": "alice"}}, {"ok": True}):
        monkeypatch.setattr(auth_mod.urllib.request, "urlopen",
                            lambda req, timeout=0, p=payload: FakeResponse(p))
        assert auth_mod._verify_console_token("tok-1") == ""


def test_http_password_session_cannot_spoof_console_header(iso_env, api, monkeypatch):
    """仅凭 MediaVault 自己的 mv_token 会话，不能借 X-Console-User 切到别人的数据根。"""
    import components.server.auth as auth_mod
    monkeypatch.setattr(auth_mod, "_server_password", "secret")
    monkeypatch.setitem(auth_mod._sessions, "pw-session", time.time() + 3600)

    # 密码会话 + 无头：仍然走旧全局模式（行为不变）
    r = api.get("/api/session", headers={"Cookie": "mv_token=pw-session"})
    assert r.status_code == 200, r.text
    assert r.json()["authed"] is True
    assert r.json()["isolated"] is False

    # 密码会话 + 自选头：没有控制台会话可验证 → 403
    r = api.get("/api/session",
                headers={"X-Console-User": "alice", "Cookie": "mv_token=pw-session"})
    assert r.status_code == 403, r.text

    # 密码会话 + 别人的控制台会话 + 别人的头：仍要 403
    r = api.get("/api/session", headers={
        "X-Console-User": "alice",
        "Cookie": "mv_token=pw-session; console_session=tok-bob",
    })
    assert r.status_code == 403, r.text

    # 密码会话 + 与头一致的控制台会话：放行且隔离到该用户
    r = api.get("/api/session", headers={
        "X-Console-User": "alice",
        "Cookie": "mv_token=pw-session; console_session=tok-alice",
    })
    assert r.status_code == 200, r.text
    assert r.json()["user"] == "alice"
    assert r.json()["isolated"] is True


def test_http_header_selects_data_root(iso_env, api):
    _make_lib(iso_env["library"], iso_env["media"], "globallib")
    from components.database import video as vdb
    # 无上下文 = 全局库（旧行为，对应「不带 X-Console-User 头」）
    vdb.add_one(os.path.join(iso_env["media"], "video", "a", "globalonly.mp4"),
                "md5-global")
    _seed_user(iso_env, "alice", iso_env["media"])
    _seed_user(iso_env, "bob", iso_env["media"])

    r = api.get("/api/videos", params={"search": "media"})
    glob = r.json()
    assert r.status_code == 200
    assert [it["md5"] for it in glob["items"]] == ["md5-global"]

    r = api.get("/api/videos", params={"search": "alice"},
                headers=_console_headers("alice"))
    assert r.status_code == 200, r.text
    alice = r.json()
    assert [it["md5"] for it in alice["items"]] == ["md5-alice-only"]

    r = api.get("/api/videos", params={"search": "bob"},
                headers=_console_headers("bob"))
    assert r.status_code == 200, r.text
    bob = r.json()
    assert [it["md5"] for it in bob["items"]] == ["md5-bob-only"]


def test_http_concurrent_requests_stay_isolated(iso_env, api):
    _make_lib(iso_env["library"], iso_env["media"], "globallib")
    _seed_user(iso_env, "alice", iso_env["media"])
    _seed_user(iso_env, "bob", iso_env["media"])
    rounds = 15

    def hit(name: str, i: int):
        r = api.get("/api/videos", params={"search": "media"},
                    headers=_console_headers(name))
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        md5s = {it["md5"] for it in items}
        if md5s != {f"md5-{name}-only"}:
            return f"{name}#{i} got {md5s}"
        return ""

    jobs = [(name, i) for i in range(rounds) for name in ("alice", "bob")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        bad = [x for x in pool.map(lambda a: hit(*a), jobs) if x]
    assert not bad, bad[:5]


# ═══════════════════════════════════════ 自愈 / _ready 失效重引导 ═══

def test_stale_ready_rebootstraps_when_root_emptied(iso_env):
    """引导过之后数据根又被清空：_ready 命中也要重新引导，不能返回 500。"""
    lib = iso_env["library"]
    glib = _make_lib(lib, iso_env["media"], "globallib")
    with _as_user(iso_env, "carol") as ctx:
        root = ctx["data_dir"]
        assert os.path.isfile(os.path.join(root, glib["id"], "video.db"))
        assert lib.root_needs_bootstrap(root) is False

        # 模拟「目录被清空」（junction 被替换成空目录 / 整个 dbN 被删）
        # Windows 上 SQLite 连接会持有文件句柄，先释放再删（真实场景是进程重启后重建）
        from components.database.session import dispose_engines
        dispose_engines()
        shutil.rmtree(os.path.join(root, glib["id"]))
        assert lib.root_needs_bootstrap(root) is True
        # 此时 _ready 里仍有这个根；ensure 必须重新引导而不是跳过
        lib.ensure_user_library(ctx)
        assert os.path.isfile(os.path.join(root, glib["id"], "video.db"))
        assert os.path.isfile(os.path.join(root, glib["id"], "image.db"))
        # 再调一次：幂等，不重建、不报错
        lib.ensure_user_library(ctx)
        meta = json.loads(Path(os.path.join(root, "bootstrap.json")).read_text(encoding="utf-8"))
        assert meta["db_policy"] == "schema-only"
        # 重新引导后「当前库」也能重新打开（不残留旧 dbN 状态）
        assert lib.current_id() == glib["id"]


def test_stale_ready_repairs_missing_db_file(iso_env):
    """只删库文件（config.json 还在）：补建 *.db，不整根重建。"""
    lib = iso_env["library"]
    glib = _make_lib(lib, iso_env["media"], "globallib")
    with _as_user(iso_env, "dave") as ctx:
        root = ctx["data_dir"]
        from components.database.session import dispose_engines
        dispose_engines()   # Windows 上先释放 SQLite 句柄才能删库文件
        os.remove(os.path.join(root, glib["id"], "video.db"))
        assert lib.root_needs_bootstrap(root) is True
        lib.ensure_user_library(ctx)
        assert os.path.isfile(os.path.join(root, glib["id"], "video.db"))
        assert lib.root_needs_bootstrap(root) is False


# ═══════════════════════════════════════ 启动 seed ═══

def test_seed_user_roots_bootstraps_existing_skeletons(iso_env):
    """启动 seed 只处理已存在的 mediavault 骨架：u1 就位、u2 不代建、_ 开头/非法名跳过。"""
    lib = iso_env["library"]
    glib = _make_lib(lib, iso_env["media"], "globallib")
    users = iso_env["users"]
    os.makedirs(os.path.join(users, "u1", "mediavault"))       # 控制台建的骨架
    os.makedirs(os.path.join(users, "u2"))                     # 没有 mediavault
    os.makedirs(os.path.join(users, "_recycle", "old", "mediavault"))
    os.makedirs(os.path.join(users, "bad name", "mediavault"))  # 非法用户名

    from components.server.app import seed_user_roots
    stats = seed_user_roots()

    u1 = os.path.join(users, "u1", "mediavault")
    assert os.path.isfile(os.path.join(u1, glib["id"], "video.db"))
    assert os.path.isfile(os.path.join(u1, glib["id"], "image.db"))
    assert os.path.isfile(os.path.join(u1, glib["id"], "config.json"))
    assert os.path.isfile(os.path.join(u1, glib["id"], "prefs.json"))
    assert os.path.isfile(os.path.join(u1, "bootstrap.json"))
    assert not os.path.exists(os.path.join(users, "u2", "mediavault"))
    assert not os.path.exists(os.path.join(users, "_recycle", "old", "mediavault", glib["id"]))
    assert not os.path.exists(os.path.join(users, "bad name", "mediavault", glib["id"]))
    assert stats == {"scanned": 2, "seeded": 1, "skipped": 1, "failed": 0}

    # 再跑一次（服务重启）：已就位，重复 seed 不重建
    stats2 = seed_user_roots()
    assert stats2["seeded"] == 1 and stats2["failed"] == 0


# ═══════════════════════════════════════ junction（xql 的迁移态） ═══

@pytest.mark.skipif(os.name != "nt", reason="junction 只在 Windows 上")
def test_junction_data_root_bootstrap_and_stale(iso_env):
    """<user>/mediavault 是 junction 时按普通目录用；换回空目录后重新引导。"""
    lib = iso_env["library"]
    glib = _make_lib(lib, iso_env["media"], "globallib")
    users = iso_env["users"]
    user_dir = os.path.join(users, "juser")
    target = os.path.join(users, "junction-target")
    os.makedirs(user_dir)
    os.makedirs(target)
    link = os.path.join(user_dir, "mediavault")
    subprocess.run(["cmd", "/c", "mklink", "/J", link, target],
                   check=True, capture_output=True)
    assert os.path.isdir(link)

    ctx = iso_env["userctx"].resolve("juser")
    token = iso_env["userctx"].set_current(ctx)
    try:
        lib.ensure_user_library(ctx)
        # 引导写进 junction 的目标目录，经 junction 可读
        assert os.path.isfile(os.path.join(target, glib["id"], "video.db"))
        assert os.path.isfile(os.path.join(link, glib["id"], "video.db"))
        assert lib.root_needs_bootstrap(link) is False

        # junction 被换成空真实目录（「目录变空」场景）：_ready 命中也要重新引导
        os.rmdir(link)
        assert not os.path.exists(link)
        os.makedirs(link)
        lib.ensure_user_library(ctx)
        assert os.path.isfile(os.path.join(link, glib["id"], "video.db"))
        assert lib.root_needs_bootstrap(link) is False
    finally:
        iso_env["userctx"].reset(token)
