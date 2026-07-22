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
    CREATE TABLE IF NOT EXISTS tag (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        slug TEXT NOT NULL,
        color TEXT DEFAULT '#636e72',
        icon TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );
    CREATE INDEX IF NOT EXISTS idx_tag_name ON tag(name);
    CREATE INDEX IF NOT EXISTS idx_tag_slug ON tag(slug);

    CREATE TABLE IF NOT EXISTS videos (
        id TEXT PRIMARY KEY,
        md5 TEXT NOT NULL UNIQUE,
        quick_hash TEXT DEFAULT '',
        path TEXT NOT NULL,
        file_size INTEGER,
        duration_min REAL,
        thumb TEXT DEFAULT '',
        added_at TEXT,
        notes TEXT DEFAULT '',
        favorite INTEGER DEFAULT 0,
        vcodec TEXT DEFAULT '',
        acodec TEXT DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_videos_md5 ON videos(md5);
    CREATE INDEX IF NOT EXISTS idx_videos_qhash ON videos(quick_hash);
    CREATE INDEX IF NOT EXISTS idx_videos_path ON videos(path);

    CREATE TABLE IF NOT EXISTS video_tag (
        video_md5 TEXT NOT NULL,
        tag_id INTEGER NOT NULL,
        PRIMARY KEY (video_md5, tag_id),
        FOREIGN KEY (video_md5) REFERENCES videos(md5) ON DELETE CASCADE,
        FOREIGN KEY (tag_id) REFERENCES tag(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_video_tag_tag ON video_tag(tag_id);

    CREATE TABLE IF NOT EXISTS video_series (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        series_name TEXT NOT NULL,
        video_id TEXT NOT NULL,
        sort_order REAL DEFAULT 0,
        UNIQUE(series_name, video_id),
        FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_vs_name ON video_series(series_name);
    CREATE INDEX IF NOT EXISTS idx_vs_video ON video_series(video_id);
"""

_IMAGE_SCHEMA = """
    CREATE TABLE IF NOT EXISTS tag (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        slug TEXT NOT NULL,
        color TEXT DEFAULT '#636e72',
        icon TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );
    CREATE INDEX IF NOT EXISTS idx_tag_name ON tag(name);
    CREATE INDEX IF NOT EXISTS idx_tag_slug ON tag(slug);

    CREATE TABLE IF NOT EXISTS albums (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        path TEXT NOT NULL,
        fingerprint TEXT NOT NULL UNIQUE,
        image_count INTEGER DEFAULT 0,
        file_size INTEGER DEFAULT 0,
        cover TEXT DEFAULT '',
        added_at TEXT,
        notes TEXT DEFAULT '',
        favorite INTEGER DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_albums_fp ON albums(fingerprint);
    CREATE INDEX IF NOT EXISTS idx_albums_path ON albums(path);

    CREATE TABLE IF NOT EXISTS album_tag (
        album_fingerprint TEXT NOT NULL,
        tag_id INTEGER NOT NULL,
        PRIMARY KEY (album_fingerprint, tag_id),
        FOREIGN KEY (album_fingerprint) REFERENCES albums(fingerprint) ON DELETE CASCADE,
        FOREIGN KEY (tag_id) REFERENCES tag(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_album_tag_tag ON album_tag(tag_id);

    CREATE TABLE IF NOT EXISTS image_series (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        series_name TEXT NOT NULL,
        album_id TEXT NOT NULL,
        sort_order REAL DEFAULT 0,
        UNIQUE(series_name, album_id),
        FOREIGN KEY (album_id) REFERENCES albums(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_is_name ON image_series(series_name);
    CREATE INDEX IF NOT EXISTS idx_is_album ON image_series(album_id);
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
    """确保指定库目录里所有表都存在（自动处理v2→v3迁移）。"""
    d = os.path.join(DATA_DIR, lid)
    schemas = [("video.db", _VIDEO_SCHEMA), ("image.db", _IMAGE_SCHEMA)]
    for db_name, schema in schemas:
        fp = os.path.join(d, db_name)
        conn = sqlite3.connect(fp)
        conn.execute("PRAGMA journal_mode=WAL")
        # 先补列再建表（避免 index 引用不存在的列）
        _migrate_columns(conn, db_name)
        conn.executescript(schema)
        _migrate_to_v3(conn, db_name)
        conn.commit()
        conn.close()

    # 清理旧 series.db（已迁移到 video.db + image.db 内）
    old_series = os.path.join(d, "series.db")
    if os.path.exists(old_series):
        try:
            os.remove(old_series)
        except OSError:
            pass

    if lid:
        _seed_tags(lid)


def _migrate_columns(conn, db_name: str):
    """补充旧表缺少的列（在 CREATE TABLE IF NOT EXISTS 之前执行）。"""
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
        if "hash" in cols and "md5" not in cols:
            conn.execute("ALTER TABLE videos RENAME COLUMN hash TO md5")
        if "quick_hash" not in cols:
            conn.execute("ALTER TABLE videos ADD COLUMN quick_hash TEXT DEFAULT ''")
        if "vcodec" not in cols:
            conn.execute("ALTER TABLE videos ADD COLUMN vcodec TEXT DEFAULT ''")
        if "acodec" not in cols:
            conn.execute("ALTER TABLE videos ADD COLUMN acodec TEXT DEFAULT ''")
    except Exception:
        pass


def _migrate_to_v3(conn, db_name: str):
    """将旧格式 DB 升级到 v3。"""
    # 1. 创建新表（IF NOT EXISTS 安全）
    conn.execute("""CREATE TABLE IF NOT EXISTS tag (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
        slug TEXT NOT NULL, color TEXT DEFAULT '#636e72', icon TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now')))""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tag_name ON tag(name)")

    # 3. 创建中间表（按库类型）
    if db_name == "video.db":
        conn.execute("""CREATE TABLE IF NOT EXISTS video_tag (
            video_md5 TEXT NOT NULL, tag_id INTEGER NOT NULL,
            PRIMARY KEY (video_md5, tag_id))""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_video_tag_tag ON video_tag(tag_id)")
    else:
        conn.execute("""CREATE TABLE IF NOT EXISTS album_tag (
            album_fingerprint TEXT NOT NULL, tag_id INTEGER NOT NULL,
            PRIMARY KEY (album_fingerprint, tag_id))""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_album_tag_tag ON album_tag(tag_id)")


# ═══════════════════════════════════════ 公开 API ═══

def create(name: str, path: str) -> dict:
    """创建新存储位置(dbN)，含所有DB + JSON + 目录结构。"""
    lid = _next_id()
    norm = os.path.normpath(path)
    created = datetime.now().strftime("%Y-%m-%d %H:%M")

    os.makedirs(os.path.join(DATA_DIR, lid, "thumbs"), exist_ok=True)
    _ensure_db_files(lid)

    # 拷贝默认 prefs 模板到库目录
    from components.config import init_library_prefs
    init_library_prefs(lid)

    cfg_dst = os.path.join(DATA_DIR, lid, "config.json")
    cfg = {"name": name, "library_path": norm, "created": created,
           "version": 3, "bucket_max": 1000}
    with open(cfg_dst, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

    _create_dirs(norm, lid)

    # 生成初始 JSON 备份文件
    from components.backup import dump_tags, dump_video, dump_image
    dump_tags(lid)
    dump_video(lid)
    dump_image(lid)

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

    # 如果该库还没有 prefs.json，从模板拷贝一份
    from components.config import init_library_prefs
    init_library_prefs(lid)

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
    """创建基础目录。桶目录懒创建（入库时 assign_bucket 自动建）。"""
    if lib_path:
        os.makedirs(os.path.join(lib_path, "video"), exist_ok=True)
        os.makedirs(os.path.join(lib_path, "image"), exist_ok=True)

    if lid:
        os.makedirs(os.path.join(DATA_DIR, lid, "thumbs", "video"), exist_ok=True)
        os.makedirs(os.path.join(DATA_DIR, lid, "thumbs", "image"), exist_ok=True)

    _seed_tags(lid)


def _seed_tags(lid: str):
    """在新库中写入预设标签（只执行一次）。"""
    import sqlite3
    fp = os.path.join(DATA_DIR, lid, "video.db")
    if not os.path.exists(fp):
        return
    conn = sqlite3.connect(fp)
    existing = conn.execute("SELECT COUNT(*) FROM tag").fetchone()[0]
    if existing > 0:
        conn.close()
        return

    # 预设标签: (name, slug, color, icon)
    seeds = [
        ("喜欢", "like", "#00b894", ""),
        ("无感", "neutral", "#c07d30", ""),
        ("不喜欢", "dislike", "#e17055", ""),
        ("垃圾", "trash", "#d63031", ""),
        ("真人", "real", "#60a5fa", ""),
        ("2D", "2d", "#a29bfe", ""),
        ("3D", "3d", "#fdcb6e", ""),
        ("AI制作", "ai", "#e17055", ""),
        ("传统CG", "cg", "#00b894", ""),
        ("实拍", "live", "#0984e3", ""),
        ("后期特效", "vfx", "#6c5ce7", ""),
        ("VAM", "vam", "#fd79a8", ""),
        ("漫画", "manga", "#e9a040", ""),
        ("写真", "photo", "#ff7675", ""),
        ("cosplay", "cosplay", "#a29bfe", ""),
    ]
    conn.executemany(
        "INSERT OR IGNORE INTO tag(name, slug, color, icon) VALUES(?,?,?,?)",
        seeds)
    conn.commit()

    # 同步到 image.db
    conn.close()
    img_fp = os.path.join(DATA_DIR, lid, "image.db")
    if os.path.exists(img_fp):
        conn2 = sqlite3.connect(img_fp)
        existing2 = conn2.execute("SELECT COUNT(*) FROM tag").fetchone()[0]
        if existing2 == 0:
            conn2.executemany(
                "INSERT OR IGNORE INTO tag(name, slug, color, icon) VALUES(?,?,?,?)",
                seeds)
            conn2.commit()
        conn2.close()

    _log.info("预设标签已写入")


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
