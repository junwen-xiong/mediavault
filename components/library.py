r"""
库管理 — dbN=存储位置，每个位置内含 video.db + image.db

D:\ProgramData\MediaVault\
├── db1/                         ← F:\媒体管理库
│   ├── video.db                 ← videos 表
│   ├── image.db                 ← albums 表
│   ├── config.json              ← 共用配置
│   └── thumbs/
│       ├── video/
│       └── image/
├── db2/                         ← 将来的另一个存储位置
└── logs/

同一个 dbN 内 switch_type("video"/"image") 切换
换存储位 switch("db2")
"""
import os, json, sqlite3, logging
from datetime import datetime

_log = logging.getLogger("library")

DATA_DIR = os.environ.get("MV_DATA_DIR", r"D:\ProgramData\MediaVault")
_VIDEO_TMPL = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "video_library.json")
_IMAGE_TMPL = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "image_library.json")

_current: dict = {"id": "", "name": "", "path": "", "type": "video"}
SHARD_SIZE = 1000

_VIDEO_SCHEMA = """
    CREATE TABLE IF NOT EXISTS videos (
        id TEXT PRIMARY KEY, path TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,
        quick_hash TEXT DEFAULT '', file_size INTEGER, duration_min REAL,
        tags TEXT DEFAULT '[]', tag1 TEXT DEFAULT '', tag2 TEXT DEFAULT '',
        tag3 TEXT DEFAULT '', tag4 TEXT DEFAULT '', thumb TEXT DEFAULT '',
        added_at TEXT, notes TEXT DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_hash ON videos(hash);
    CREATE INDEX IF NOT EXISTS idx_qhash ON videos(quick_hash);
    CREATE INDEX IF NOT EXISTS idx_path ON videos(path);
    CREATE INDEX IF NOT EXISTS idx_tag1 ON videos(tag1);
    CREATE INDEX IF NOT EXISTS idx_tag2 ON videos(tag2);
    CREATE INDEX IF NOT EXISTS idx_tag3 ON videos(tag3);
"""

_IMAGE_SCHEMA = """
    CREATE TABLE IF NOT EXISTS albums (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL,
        fingerprint TEXT NOT NULL,
        image_count INTEGER DEFAULT 0, file_size INTEGER DEFAULT 0,
        tags TEXT DEFAULT '[]', tag1 TEXT DEFAULT '', tag2 TEXT DEFAULT '',
        tag3 TEXT DEFAULT '', tag4 TEXT DEFAULT '', cover TEXT DEFAULT '',
        added_at TEXT, notes TEXT DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_albums_fp ON albums(fingerprint);
    CREATE INDEX IF NOT EXISTS idx_albums_tag1 ON albums(tag1);
    CREATE INDEX IF NOT EXISTS idx_albums_tag2 ON albums(tag2);
    CREATE INDEX IF NOT EXISTS idx_albums_tag3 ON albums(tag3);
"""


# ═══════════════════════════════════════ 列表 ═══

def list_all() -> list[dict]:
    os.makedirs(DATA_DIR, exist_ok=True)
    result = []
    for fn in sorted(os.listdir(DATA_DIR)):
        if not fn.startswith("db"): continue
        d = os.path.join(DATA_DIR, fn)
        if not os.path.isdir(d): continue
        cfg_file = os.path.join(d, "config.json")
        if not os.path.exists(cfg_file): continue
        info = {"id": fn, "name": fn, "path": "", "created": ""}
        try:
            with open(cfg_file, encoding="utf-8") as f:
                cfg = json.load(f)
            info["name"] = cfg.get("name", fn)
            info["path"] = cfg.get("library_path", "")
            info["created"] = cfg.get("created", "")
        except Exception:
            pass
        result.append(info)
    return result


# ═══════════════════════════════════════ 内部路径 ═══

def _next_id() -> str:
    max_n = 0
    if os.path.isdir(DATA_DIR):
        for fn in os.listdir(DATA_DIR):
            if fn.startswith("db") and os.path.isdir(os.path.join(DATA_DIR, fn)):
                try: max_n = max(max_n, int(fn[2:]))
                except ValueError: pass
    return f"db{max_n + 1}"


def _lib_dir() -> str:
    return os.path.join(DATA_DIR, _current["id"])


def _db_path(lib_type: str = "") -> str:
    """返回 db 文件路径。video→video.db, image→image.db"""
    t = lib_type or _current["type"]
    # 兼容旧 data.db 文件名
    old = os.path.join(_lib_dir(), "data.db")
    new = os.path.join(_lib_dir(), f"{t}.db")
    if os.path.exists(old) and not os.path.exists(new):
        os.rename(old, new)
    return new


def _cfg_path() -> str:
    return os.path.join(_lib_dir(), "config.json")


def _ensure_db_files(lid: str):
    """确保指定库目录里 video.db 和 image.db 都存在。"""
    d = os.path.join(DATA_DIR, lid)
    for fn, schema in [("video.db", _VIDEO_SCHEMA), ("image.db", _IMAGE_SCHEMA)]:
        fp = os.path.join(d, fn)
        if not os.path.exists(fp):
            conn = sqlite3.connect(fp)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(schema)
            conn.commit()
            conn.close()


# ═══════════════════════════════════════ 公开 API ═══

def create(name: str, path: str) -> dict:
    """创建新存储位置(dbN)，含 video.db + image.db。"""
    lid = _next_id()
    norm = os.path.normpath(path)
    created = datetime.now().strftime("%Y-%m-%d %H:%M")

    os.makedirs(os.path.join(DATA_DIR, lid, "thumbs"), exist_ok=True)
    _ensure_db_files(lid)

    cfg_dst = os.path.join(DATA_DIR, lid, "config.json")
    cfg = {"name": name, "library_path": norm, "created": created}
    with open(cfg_dst, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

    _create_dirs(norm, lid)

    _current["id"] = lid
    _current["name"] = name
    _current["path"] = norm
    _current["type"] = "video"
    _log.info("库已创建: %s (%s) → %s", lid, name, norm)
    return {"id": lid, "name": name, "path": norm, "created": created}


def switch(lid: str):
    """切换到指定 dbN。"""
    cfg_file = os.path.join(DATA_DIR, lid, "config.json")
    if not os.path.exists(cfg_file):
        raise ValueError(f"库 '{lid}' 不存在")

    _ensure_db_files(lid)

    name, path = lid, ""
    try:
        with open(cfg_file, encoding="utf-8") as f:
            cfg = json.load(f)
        name = cfg.get("name", lid)
        path = cfg.get("library_path", "")
    except Exception:
        pass

    _current["id"] = lid
    _current["name"] = name
    _current["path"] = path
    _current["type"] = "video"
    _log.info("已切换: %s (%s)", lid, path)


def switch_type(lib_type: str):
    """在当前 dbN 内切换视频/图集。"""
    if lib_type not in ("video", "image"):
        raise ValueError(f"无效类型: {lib_type}")
    _current["type"] = lib_type
    _log.info("已切换类型: %s", lib_type)


def current() -> dict:
    return dict(_current)

def current_id() -> str:
    return _current["id"]

def current_name() -> str:
    return _current["name"]

def current_path() -> str:
    return _current["path"]

def current_type() -> str:
    return _current["type"]

def current_db() -> str:
    return _db_path()


# ═══════════════════════════════════════ 目录 ═══

def next_shard(base_dir: str) -> str:
    import string
    for letter in string.ascii_lowercase:
        shard = os.path.join(base_dir, letter)
        if not os.path.isdir(shard):
            os.makedirs(shard, exist_ok=True)
            return shard
        count = sum(1 for f in os.listdir(shard)
                    if os.path.isfile(os.path.join(shard, f)))
        if count < SHARD_SIZE:
            return shard
    fallback = os.path.join(base_dir, "z2")
    os.makedirs(fallback, exist_ok=True)
    return fallback


def _create_dirs(lib_path: str, lid: str):
    import json as _json
    from components.tagger import TAG_EN

    # 视频目录
    vtree = {}
    if os.path.exists(_VIDEO_TMPL):
        with open(_VIDEO_TMPL, encoding="utf-8") as f:
            vtree = _json.load(f).get("tag_tree", {})
    if lib_path:
        for lv1, types in vtree.items():
            for lv2, methods in types.items():
                for lv3 in methods:
                    for lv4 in ("短", "长"):
                        os.makedirs(os.path.join(lib_path, "视频", lv1, lv2, lv3, lv4, "a"),
                                    exist_ok=True)

    # 图集目录
    itree = {}
    if os.path.exists(_IMAGE_TMPL):
        with open(_IMAGE_TMPL, encoding="utf-8") as f:
            itree = _json.load(f).get("tag_tree", {})
    if lib_path:
        _create_tag_dirs(os.path.join(lib_path, "图集"), itree)

    # thumbs
    if lid:
        thumb = os.path.join(DATA_DIR, lid, "thumbs")
        for lv1, types in vtree.items():
            for lv2, methods in types.items():
                for lv3 in methods:
                    for lv4 in ("短", "长"):
                        en = "/".join(TAG_EN.get(t, t) for t in (lv1, lv2, lv3, lv4))
                        os.makedirs(os.path.join(thumb, "video", en, "a"), exist_ok=True)
        for lv1, lv2_dict in itree.items():
            for lv2, lv3_dict in lv2_dict.items():
                for lv3, lv4_val in lv3_dict.items():
                    if isinstance(lv4_val, dict) and lv4_val:
                        for lv4 in lv4_val:
                            en = "/".join(TAG_EN.get(t, t) for t in (lv1, lv2, lv3, lv4))
                            os.makedirs(os.path.join(thumb, "image", en, "a"), exist_ok=True)
                    else:
                        en = "/".join(TAG_EN.get(t, t) for t in (lv1, lv2, lv3))
                        os.makedirs(os.path.join(thumb, "image", en, "a"), exist_ok=True)


def _create_tag_dirs(base: str, tree: dict):
    for lv1, lv2_dict in tree.items():
        for lv2, lv3_dict in lv2_dict.items():
            for lv3, lv4_val in lv3_dict.items():
                if isinstance(lv4_val, dict) and lv4_val:
                    for lv4 in lv4_val:
                        os.makedirs(os.path.join(base, lv1, lv2, lv3, lv4, "a"), exist_ok=True)
                else:
                    os.makedirs(os.path.join(base, lv1, lv2, lv3, "a"), exist_ok=True)


# ═══════════════════════════════════════ 自动加载 ═══

def _ensure_loaded():
    if _current["id"]: return
    last_id = ""
    try:
        pf = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "prefs.json")
        if os.path.exists(pf):
            with open(pf, encoding="utf-8") as f:
                last_id = json.load(f).get("last_library_id", "")
    except Exception:
        pass
    libs = list_all()
    if not libs: return
    target = last_id if last_id and any(l["id"] == last_id for l in libs) else libs[0]["id"]
    try: switch(target)
    except Exception: pass

_ensure_loaded()
