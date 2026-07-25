r"""
库管理 — dbN=存储位置，每个位置内含 video.db + image.db

D:\ProgramData\MediaVault\
├── db1/                         ← F:\媒体管理库
│   ├── video.db                 ← videos / tag / video_tag / video_series
│   ├── image.db                 ← albums / tag / album_tag / image_series
│   ├── config.json              ← 共用配置
│   └── thumbs/
├── db2/                         ← 将来的另一个存储位置
└── logs/

表结构由 SQLModel models.py 定义，通过 metadata.create_all() 自动建表。
"""
import os, json, logging
from datetime import datetime

_log = logging.getLogger("library")


def _resolve_data_dir() -> str:
    """解析 DATA_DIR: 环境变量 > prefs.json > 默认值。"""
    # 1. 环境变量（最高优先级）
    env = os.environ.get("MV_DATA_DIR", "")
    if env:
        return env

    # 2. data/prefs.json 中保存的路径
    try:
        pf = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                          "data", "prefs.json")
        if os.path.exists(pf):
            with open(pf, "r", encoding="utf-8") as f:
                saved = json.load(f).get("data_dir", "")
            if saved and os.path.isdir(os.path.dirname(saved)):
                return saved
    except Exception:
        pass

    # 3. 默认
    return r"D:\ProgramData\MediaVault"


DATA_DIR = _resolve_data_dir()


def save_data_dir(path: str):
    """持久化 DATA_DIR 到 data/prefs.json。"""
    pf = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                      "data", "prefs.json")
    prefs = {}
    if os.path.exists(pf):
        try:
            with open(pf, "r", encoding="utf-8") as f:
                prefs = json.load(f)
        except Exception:
            pass
    prefs["data_dir"] = os.path.normpath(path)
    os.makedirs(os.path.dirname(pf), exist_ok=True)
    with open(pf, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)
    global DATA_DIR
    DATA_DIR = os.path.normpath(path)
    _log.info("DATA_DIR 已更新: %s", DATA_DIR)

_current: dict = {"id": "", "name": "", "path": "", "type": "video"}
SHARD_SIZE = 1000


# ═══════════════════════════════════════ 列表 ═══

def list_all() -> list[dict]:
    os.makedirs(DATA_DIR, exist_ok=True)
    result = []
    for fn in sorted(os.listdir(DATA_DIR)):
        if not fn.startswith("db"):
            continue
        d = os.path.join(DATA_DIR, fn)
        if not os.path.isdir(d):
            continue
        cfg_file = os.path.join(d, "config.json")
        if not os.path.exists(cfg_file):
            continue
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
                try:
                    max_n = max(max_n, int(fn[2:]))
                except ValueError:
                    pass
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
    """用 SQLModel metadata.create_all() 确保所有表存在。"""
    from components.database.session import ensure_tables, get_engine
    from components.models import video_metadata, image_metadata

    d = os.path.join(DATA_DIR, lid)

    # 确保 engine 已创建（绑定到正确路径）
    for db_name in ("video.db", "image.db"):
        fp = os.path.join(d, db_name)
        get_engine(fp)  # 注册 engine

    # 先迁移缺失列（CREATE TABLE IF NOT EXISTS 不会加列）
    _migrate_new_columns(d)

    # 用已注册的 engine 建表
    ensure_tables()

    # 迁移旧 series 到新表（video_series/image_series → series/series_item）
    _migrate_series(d)

    # 清理旧 series.db（已迁移到 video.db + image.db 内）
    old_series = os.path.join(d, "series.db")
    if os.path.exists(old_series):
        try:
            os.remove(old_series)
        except OSError:
            pass

    if lid:
        _seed_tags(lid)


def _migrate_new_columns(lib_dir: str):
    """为新版 SQLModel 字段补充缺失的数据库列（ALTER TABLE IF NOT EXISTS）。"""
    import sqlite3

    new_cols = [
        "vcodec TEXT DEFAULT ''",
        "acodec TEXT DEFAULT ''",
        "width INTEGER DEFAULT 0",
        "height INTEGER DEFAULT 0",
        "bitrate INTEGER DEFAULT 0",
        "has_audio INTEGER DEFAULT 1",
        "has_subtitle INTEGER DEFAULT 0",
        "rotate INTEGER DEFAULT 0",
        "video_stream_count INTEGER DEFAULT 1",
        "audio_stream_count INTEGER DEFAULT 1",
        "subtitle_stream_count INTEGER DEFAULT 0",
        "cache_path TEXT DEFAULT ''",
        "hls_path TEXT DEFAULT ''",
    ]

    # tag 表新列（video.db + image.db）
    for db_name in ("video.db", "image.db"):
        fp = os.path.join(lib_dir, db_name)
        if os.path.exists(fp):
            import sqlite3
            conn = sqlite3.connect(fp)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(tag)").fetchall()}
            if "tag_type" not in cols:
                try:
                    conn.execute("ALTER TABLE tag ADD COLUMN tag_type TEXT DEFAULT 'user'")
                except Exception:
                    pass
            # 存量标签修正 (NULL 或旧默认值 content → user)
            conn.execute("UPDATE tag SET tag_type='user' WHERE tag_type IS NULL OR tag_type='content'")
            # 已知技术标签 → technical
            conn.execute("""UPDATE tag SET tag_type='technical' WHERE
                name IN ('h264','hevc','aac','mp3','ac3','mpeg4','av1','vc1',
                         'rv40','mjpeg','cook','wmapro','wmav2','wmv3',
                         '4K','2K','1080p','720p','SD',
                         '横屏','竖屏','无音频','多音轨','内嵌字幕',
                         '旋转90度','旋转270度','旋转180度')
                OR name LIKE 'h26%' OR name LIKE '旋转%'""")
            conn.commit()
            conn.close()

    # 视频表列迁移
    for db_name, table in [("video.db", "videos")]:
        fp = os.path.join(lib_dir, db_name)
        if not os.path.exists(fp):
            continue
        conn = sqlite3.connect(fp)
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col_def in new_cols:
            col_name = col_def.split()[0]
            if col_name not in existing:
                try:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
                except Exception:
                    pass
        conn.commit()
        conn.close()

    # image.db 新表/新列
    _ensure_image_migration(lib_dir)


def _ensure_image_migration(lib_dir: str):
    """image.db 新增 image_file 表 + albums.cover_image_id 列。"""
    import sqlite3

    fp = os.path.join(lib_dir, "image.db")
    if not os.path.exists(fp):
        return
    conn = sqlite3.connect(fp)

    # albums.cover_image_id
    cols = {r[1] for r in conn.execute("PRAGMA table_info(albums)").fetchall()}
    if "cover_image_id" not in cols:
        try:
            conn.execute("ALTER TABLE albums ADD COLUMN cover_image_id INTEGER")
        except Exception:
            pass

    # image_file 表
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "image_file" not in tables:
        conn.execute("""
            CREATE TABLE image_file (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                album_id TEXT NOT NULL,
                filename TEXT DEFAULT '',
                file_hash TEXT DEFAULT '',
                file_size INTEGER DEFAULT 0,
                width INTEGER DEFAULT 0,
                height INTEGER DEFAULT 0,
                orientation INTEGER DEFAULT 0,
                format TEXT DEFAULT '',
                thumb_path TEXT DEFAULT '',
                thumb_status INTEGER DEFAULT 0,
                image_status INTEGER DEFAULT 0,
                sort_order INTEGER DEFAULT 0,
                FOREIGN KEY (album_id) REFERENCES albums(id)
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_if_album ON image_file(album_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_if_hash ON image_file(file_hash)")

    conn.commit()
    conn.close()


def _migrate_series(lib_dir: str):
    """迁移旧 video_series/image_series → 新 series/series_item 表。

    旧表: video_series(series_name, video_id, sort_order)
          image_series(series_name, album_id, sort_order)
    新表: series(id, name UNIQUE) + series_item(series_id FK, video_id/album_id, sort_order)
    """
    import sqlite3

    for db_name, old_table, id_col in [
        ("video.db", "video_series", "video_id"),
        ("image.db", "image_series", "album_id"),
    ]:
        fp = os.path.join(lib_dir, db_name)
        if not os.path.exists(fp):
            continue
        conn = sqlite3.connect(fp)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        # 只有旧表存在且新表也存在时才迁移
        if old_table not in tables:
            conn.close()
            continue
        if "series" not in tables or "series_item" not in tables:
            conn.close()
            continue

        try:
            # 1. 从旧表提取唯一 series_name → 写入新 series 表
            names = conn.execute(
                f"SELECT DISTINCT series_name FROM {old_table} ORDER BY series_name"
            ).fetchall()
            for (name,) in names:
                try:
                    conn.execute(
                        "INSERT INTO series (name, created_at) VALUES (?, '')",
                        (name,)
                    )
                except sqlite3.IntegrityError:
                    pass  # 同名已存在

            # 2. 构建 name→id 映射
            name_to_id = {}
            for (sid, name) in conn.execute("SELECT id, name FROM series").fetchall():
                name_to_id[name] = sid

            # 3. 逐条迁移 series_item
            rows = conn.execute(
                f"SELECT series_name, {id_col}, sort_order FROM {old_table}"
            ).fetchall()
            migrated = 0
            for series_name, item_id, sort_order in rows:
                sid = name_to_id.get(series_name)
                if sid is None:
                    continue
                try:
                    conn.execute(
                        f"INSERT INTO series_item (series_id, {id_col}, sort_order) "
                        "VALUES (?, ?, ?)",
                        (sid, item_id, sort_order or 0.0)
                    )
                    migrated += 1
                except sqlite3.IntegrityError:
                    pass  # 重复绑定跳过

            # 4. 删旧表
            conn.execute(f"DROP TABLE IF EXISTS {old_table}")
            conn.commit()
            _log.info("series 迁移完成: %s → %d 条", db_name, migrated)
        except Exception as e:
            _log.warning("series 迁移失败 (%s): %s", db_name, e)
        finally:
            conn.close()


def _seed_tags(lid: str):
    """在新库中写入预设标签（只执行一次）。"""
    from components.models import VideoTag, ImageTag
    from components.database.session import get_session

    # video.db
    with get_session("video") as session:
        from sqlmodel import select, func
        cnt = session.exec(select(func.count()).select_from(VideoTag)).one()
        if cnt > 0:
            return  # 已有标签，跳过

    # 预设标签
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
        ("VR", "vr", "#c084fc", ""),
        ("360°", "360", "#818cf8", ""),
        ("3D-SBS", "3d-sbs", "#22d3ee", ""),
        ("3D-OU", "3d-ou", "#2dd4bf", ""),
        ("空间视频", "spatial", "#f472b6", ""),
    ]

    for db_type, TagCls in [("video", VideoTag), ("image", ImageTag)]:
        with get_session(db_type) as session:
            for name, slug, color, icon in seeds:
                session.add(TagCls(name=name, slug=slug, color=color, icon=icon,
                                   tag_type="user"))
            session.commit()

    _log.info("预设标签已写入")


# ═══════════════════════════════════════ 公开 API ═══

def create(name: str, path: str) -> dict:
    """创建新存储位置(dbN)。"""
    lid = _next_id()
    norm = os.path.normpath(path)
    created = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 必须提前设置 _current，_ensure_db_files → ensure_tables → _db_path 依赖它
    _current["id"] = lid
    _current["name"] = name
    _current["path"] = norm
    _current["type"] = "video"

    os.makedirs(os.path.join(DATA_DIR, lid, "thumbs"), exist_ok=True)
    _ensure_db_files(lid)

    from components.config import init_library_prefs
    init_library_prefs(lid)

    cfg_dst = os.path.join(DATA_DIR, lid, "config.json")
    cfg = {"name": name, "library_path": norm, "created": created,
           "version": 3, "bucket_max": 1000}
    with open(cfg_dst, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

    _create_dirs(norm, lid)

    # 生成初始 JSON 备份
    from components.backup import dump_tags, dump_video, dump_image
    dump_tags(lid)
    dump_video(lid)
    dump_image(lid)

    _log.info("库已创建: %s (%s) → %s", lid, name, norm)
    return {"id": lid, "name": name, "path": norm, "created": created}


def switch(lid: str):
    """切换到指定 dbN。"""
    cfg_file = os.path.join(DATA_DIR, lid, "config.json")
    if not os.path.exists(cfg_file):
        raise ValueError(f"库 '{lid}' 不存在")

    name, path = lid, ""
    try:
        with open(cfg_file, encoding="utf-8") as f:
            cfg = json.load(f)
        name = cfg.get("name", lid)
        path = cfg.get("library_path", "")
    except Exception:
        pass

    # 必须在 _ensure_db_files 之前设置 _current
    _current["id"] = lid
    _current["name"] = name
    _current["path"] = path
    _current["type"] = "video"

    _ensure_db_files(lid)

    from components.config import init_library_prefs
    init_library_prefs(lid)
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
    if lib_path:
        os.makedirs(os.path.join(lib_path, "video"), exist_ok=True)
        os.makedirs(os.path.join(lib_path, "image"), exist_ok=True)
        # 回收站目录 — 删库不删文件，原文件移到此保留
        os.makedirs(os.path.join(lib_path, "recycling_station", "video"), exist_ok=True)
        os.makedirs(os.path.join(lib_path, "recycling_station", "image"), exist_ok=True)

    if lid:
        os.makedirs(os.path.join(DATA_DIR, lid, "thumbs", "video"), exist_ok=True)
        os.makedirs(os.path.join(DATA_DIR, lid, "thumbs", "image"), exist_ok=True)


def recycling_dir(lib_path: str = "") -> str:
    """获取回收站根目录路径。不传参则用当前库路径。"""
    p = lib_path or current_path()
    return os.path.join(p, "recycling_station") if p else ""


# ═══════════════════════════════════════ 自动加载 ═══

def _ensure_loaded():
    if _current["id"]:
        return
    last_id = ""
    try:
        pf = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                          "data", "prefs.json")
        if os.path.exists(pf):
            with open(pf, encoding="utf-8") as f:
                last_id = json.load(f).get("last_library_id", "")
    except Exception:
        pass
    libs = list_all()
    if not libs:
        return
    target = last_id if last_id and any(l["id"] == last_id for l in libs) else libs[0]["id"]
    try:
        switch(target)
    except Exception:
        pass


_ensure_loaded()
