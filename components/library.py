r"""
库管理 — dbN=存储位置，每个位置内含 video.db + image.db

全局数据根（无用户头 / 本机直连调试）:
D:\ProgramData\MediaVault\
├── db1/                         ← F:\媒体管理库
│   ├── video.db                 ← videos / tag / video_tag / video_series
│   ├── image.db                 ← albums / tag / album_tag / image_series
│   ├── config.json              ← 共用配置
│   └── thumbs/
├── db2/                         ← 将来的另一个存储位置
└── logs/

按用户隔离（控制台网关带 X-Console-User 头时）:
<CONSOLE_USER_DIR>/<username>/mediavault/dbN/...
—— 媒体原文件仍在各库 config.json 的 library_path（HDD）里共享，不复制。

当前数据根由 components/userctx.py 的 contextvar 决定。本模块不再持有全局
「当前库」单例，而是按数据根（normcase 绝对路径）各存一份当前库状态，这样
两个用户并发请求不会串库。``library.DATA_DIR`` 仍可读（PEP 562 动态求值）。

表结构由 SQLModel models.py 定义，通过 metadata.create_all() 自动建表。
"""
import os, json, logging, shutil, threading
from datetime import datetime

_log = logging.getLogger("library")


def _user_config_dir() -> str:
    """获取用户配置目录（持久化，非临时目录）。

    - frozen 模式: EXE 所在目录（pyinstaller 解压在临时目录会丢失）
    - dev 模式: 项目根目录
    """
    import sys
    if getattr(sys, 'frozen', False):
        # EXE 模式：数据保存在 EXE 同目录下
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(__file__))


def _resolve_data_dir() -> str:
    """解析全局 DATA_DIR: 环境变量 > 持久化 prefs.json > 默认值。"""
    # 1. 环境变量（最高优先级）
    env = os.environ.get("MV_DATA_DIR", "")
    if env:
        return env

    # 2. 持久化 prefs.json 中保存的路径
    try:
        pf = os.path.join(_user_config_dir(), "data", "prefs.json")
        if os.path.exists(pf):
            with open(pf, "r", encoding="utf-8") as f:
                saved = json.load(f).get("data_dir", "")
            if saved and os.path.isdir(os.path.dirname(saved)):
                return saved
    except Exception:
        pass

    # 3. 默认
    return r"D:\ProgramData\MediaVault"


_GLOBAL_DATA_DIR = _resolve_data_dir()

# 每个数据根一份「当前库」状态，key = normcase(abspath(数据根))
_registry_lock = threading.RLock()
_states: dict[str, dict] = {}
# 本进程内已经完成「首次引导 / 存在性检查」的数据根，避免每请求重复初始化
_ready: set[str] = set()

SHARD_SIZE = 1000


def _userctx():
    try:
        from components.userctx import current as _cur
        return _cur()
    except Exception:
        return None


# ═══════════════════════════════════════ 数据根 ═══

def data_dir() -> str:
    """当前请求的数据根；无用户上下文时回退全局数据根。"""
    ctx = _userctx()
    if ctx and ctx.get("data_dir"):
        return ctx["data_dir"]
    return _GLOBAL_DATA_DIR


def global_data_dir() -> str:
    """全局（无用户头）数据根。"""
    return _GLOBAL_DATA_DIR


def set_global_data_dir(path: str) -> None:
    """修改全局数据根（测试 / 桌面端切换；不影响已激活的用户上下文）。"""
    global _GLOBAL_DATA_DIR
    _GLOBAL_DATA_DIR = os.path.normpath(path)
    _log.info("全局 DATA_DIR 已更新: %s", _GLOBAL_DATA_DIR)


def __getattr__(name):
    """PEP 562：``library.DATA_DIR`` 保持可读，但每次读取按当前上下文求值。"""
    if name == "DATA_DIR":
        return data_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _root_key(root: str | None = None) -> str:
    r = root or data_dir()
    return os.path.normcase(os.path.abspath(r))


def _state(root: str | None = None) -> dict:
    """取某个数据根的当前库状态（首次访问自动创建空状态）。"""
    key = _root_key(root)
    with _registry_lock:
        st = _states.get(key)
        if st is None:
            st = {"id": "", "name": "", "path": "", "type": "video"}
            _states[key] = st
        return st


def save_data_dir(path: str):
    """持久化全局 DATA_DIR 到 prefs.json（frozen 模式写到 EXE 目录，不会丢失）。"""
    pf = os.path.join(_user_config_dir(), "data", "prefs.json")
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
    set_global_data_dir(path)


# ═══════════════════════════════════════ 列表 ═══

def list_all(root: str | None = None) -> list[dict]:
    """列出某个数据根下的 dbN 库。"""
    base = os.path.normpath(root or data_dir())
    os.makedirs(base, exist_ok=True)
    result = []
    for fn in sorted(os.listdir(base)):
        if not fn.startswith("db"):
            continue
        d = os.path.join(base, fn)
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

def _next_id(root: str | None = None) -> str:
    """分配下一个库目录编号（dbN），取现有最大编号 + 1。"""
    base = os.path.normpath(root or data_dir())
    max_n = 0
    if os.path.isdir(base):
        for fn in os.listdir(base):
            if fn.startswith("db") and os.path.isdir(os.path.join(base, fn)):
                try:
                    max_n = max(max_n, int(fn[2:]))
                except ValueError:
                    pass
    return f"db{max_n + 1}"


def _lib_dir(root: str | None = None) -> str:
    """返回当前库的 SSD 数据目录（数据根/dbN）。"""
    return os.path.join(os.path.normpath(root or data_dir()), _state(root)["id"])


def _db_path(lib_type: str = "", root: str | None = None) -> str:
    """返回 db 文件路径。video→video.db, image→image.db"""
    t = lib_type or _state(root)["type"]
    # 兼容旧 data.db 文件名
    old = os.path.join(_lib_dir(root), "data.db")
    new = os.path.join(_lib_dir(root), f"{t}.db")
    if os.path.exists(old) and not os.path.exists(new):
        os.rename(old, new)
    return new


def _cfg_path(root: str | None = None) -> str:
    """返回当前库 config.json 的路径（含库名/媒体目录/创建时间）。"""
    return os.path.join(_lib_dir(root), "config.json")


def _ensure_db_files(lid: str, root: str | None = None):
    """用 SQLModel metadata.create_all() 确保所有表存在。"""
    from components.database.session import get_engine
    from components.models import video_metadata, image_metadata

    d = os.path.join(os.path.normpath(root or data_dir()), lid)

    # 确保 engine 已创建（绑定到正确路径）
    for db_name in ("video.db", "image.db"):
        fp = os.path.join(d, db_name)
        get_engine(fp)  # 注册 engine

    # 先迁移缺失列（CREATE TABLE IF NOT EXISTS 不会加列）
    _migrate_new_columns(d)

    # 用显式路径建表（不依赖 contextvar 里的「当前库」，引导时状态可能还没设）
    for db_type, metadata in (("video", video_metadata), ("image", image_metadata)):
        metadata.create_all(get_engine(os.path.join(d, f"{db_type}.db")))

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
    """不预设标签，用户自行新建。"""
    pass


# ═══════════════════════════════════════ 公开 API ═══

def create(name: str, path: str) -> dict:
    """创建新存储位置(dbN)。"""
    base = data_dir()
    lid = _next_id()
    norm = os.path.normpath(path)
    created = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 必须提前设置状态，_ensure_db_files → ensure_tables → _db_path 依赖它
    st = _state()
    st["id"] = lid
    st["name"] = name
    st["path"] = norm
    st["type"] = "video"

    os.makedirs(os.path.join(base, lid, "thumbs"), exist_ok=True)
    _ensure_db_files(lid)

    from components.config import init_library_prefs
    init_library_prefs(lid)

    cfg_dst = os.path.join(base, lid, "config.json")
    cfg = {"name": name, "library_path": norm, "created": created,
           "version": 3, "bucket_max": 1000}
    with open(cfg_dst, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

    _create_dirs(norm, lid)
    _save_last_id(base, lid)

    # 生成初始 JSON 备份
    from components.backup import dump_tags, dump_video, dump_image
    dump_tags(lid)
    dump_video(lid)
    dump_image(lid)

    _log.info("库已创建: %s (%s) → %s", lid, name, norm)
    return {"id": lid, "name": name, "path": norm, "created": created}


def switch(lid: str, root: str | None = None):
    """切换到指定 dbN（默认当前请求的数据根）。"""
    base = os.path.normpath(root or data_dir())
    cfg_file = os.path.join(base, lid, "config.json")
    if not os.path.exists(cfg_file):
        raise ValueError(f"库 '{lid}' 不存在")

    st = _state(base)
    prev_id = st["id"]

    name, path = lid, ""
    try:
        with open(cfg_file, encoding="utf-8") as f:
            cfg = json.load(f)
        name = cfg.get("name", lid)
        path = cfg.get("library_path", "")
    except Exception:
        pass

    # 必须在 _ensure_db_files 之前写入状态
    st["id"] = lid
    st["name"] = name
    st["path"] = path
    st["type"] = "video"

    _ensure_db_files(lid, base)

    from components.config import init_library_prefs
    init_library_prefs(lid, base)

    # 释放上一个库的 engine —— 否则连接池会一直持有旧 video.db/image.db 的
    # WAL 句柄：Windows 上旧库文件删不掉，长会话句柄只增不减
    if prev_id and prev_id != lid:
        try:
            from components.database.session import dispose_engines
            n = dispose_engines(os.path.join(base, prev_id))
            if n:
                _log.info("已释放旧库 engine: %s (%d)", prev_id, n)
        except Exception as e:
            _log.warning("释放旧库 engine 失败 %s: %s", prev_id, e)

    _save_last_id(base, lid)
    _log.info("已切换: %s (%s) 数据根=%s", lid, path, base)


def switch_type(lib_type: str):
    """在当前 dbN 内切换视频/图集。"""
    if lib_type not in ("video", "image"):
        raise ValueError(f"无效类型: {lib_type}")
    _state()["type"] = lib_type
    _log.info("已切换类型: %s", lib_type)


def current() -> dict:
    """返回当前库信息副本 {id, name, path, type}。"""
    return dict(_state())


def current_id() -> str:
    return _state()["id"]


def current_name() -> str:
    return _state()["name"]


def current_path() -> str:
    return _state()["path"]


def current_type() -> str:
    return _state()["type"]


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
        base = data_dir()
        os.makedirs(os.path.join(base, lid, "thumbs", "video"), exist_ok=True)
        os.makedirs(os.path.join(base, lid, "thumbs", "image"), exist_ok=True)


def recycling_dir(lib_path: str = "") -> str:
    """获取回收站根目录路径。不传参则用当前库路径。"""
    p = lib_path or current_path()
    return os.path.join(p, "recycling_station") if p else ""


# ═══════════════════════════════════════ 用户数据根 ═══

def _is_global_root(base: str) -> bool:
    return _root_key(base) == _root_key(_GLOBAL_DATA_DIR)


def _read_last_id(base: str) -> str:
    """读「上次打开的库」：全局根沿用仓库 data/prefs.json，用户根用自己的文件。"""
    try:
        if _is_global_root(base):
            pf = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                              "data", "prefs.json")
            fp = pf
        else:
            fp = os.path.join(base, "last_library.json")
        if os.path.exists(fp):
            with open(fp, encoding="utf-8") as f:
                return json.load(f).get("last_library_id", "")
    except Exception:
        pass
    return ""


def _save_last_id(base: str, lid: str):
    """持久化「上次打开的库」（仅用户数据根）。

    全局根的 last_library_id 一直由桌面端（main.py / ui）写仓库 data/prefs.json，
    这里不碰，避免服务启动就改仓库文件、保持旧行为不变。
    """
    if _is_global_root(base):
        return
    try:
        fp = os.path.join(base, "last_library.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump({"last_library_id": lid}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        _log.debug("保存最后打开的库失败 (%s): %s", base, e)


def _copy_sqlite(src: str, dst: str) -> None:
    """用 sqlite3 backup API 复制小库，避免拷到写入中的半截文件。"""
    import sqlite3
    try:
        s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=5)
        try:
            d = sqlite3.connect(dst, timeout=5)
            try:
                s.backup(d)
            finally:
                d.close()
        finally:
            s.close()
    except Exception:
        shutil.copy2(src, dst)


#: 首次引导时从全局数据根复制的轻量文件（不复制 *.db 整库 / *.json 备份 / 缩略图 / 缓存）
_BOOTSTRAP_FILES = ("config.json", "prefs.json", "favorites.db", "passwords.json")


def _init_data_root(root: str) -> None:
    """首次为某用户建立数据根：只复制轻量配置，库指向原 HDD 媒体路径。

    不复制 video.db/image.db（image.db 可达 100MB+）：用 SQLModel 建空表，
    媒体元数据由用户在 Web/桌面端重新入库或跑「修复扫描」重建；媒体原文件
    完全不动。这样每个用户的缩略图/HLS/收藏/偏好真正独立，也避免复制出的库
    引用全局 thumbs 路径导致跨用户误删。
    """
    os.makedirs(root, exist_ok=True)
    libs = list_all(root)
    if libs:
        # 已引导过：顺手补建缺失的库文件（用户可能删了 dbN 里的 *.db；config.json 还在）
        broken = [
            lib for lib in libs
            if not (
                os.path.exists(os.path.join(root, lib["id"], "video.db"))
                and os.path.exists(os.path.join(root, lib["id"], "image.db"))
            )
        ]
        if not broken:
            _log.info("用户数据根已存在，跳过引导: %s", root)
            return
        for lib in broken:
            _log.warning("补建缺失的库文件: %s/%s", root, lib["id"])
            try:
                os.makedirs(os.path.join(root, lib["id"], "thumbs"), exist_ok=True)
                _ensure_db_files(lib["id"], root)
            except Exception:
                _log.warning("补建库文件失败: %s/%s", root, lib["id"], exc_info=True)
        return

    created = datetime.now().strftime("%Y-%m-%d %H:%M")
    src_root = _GLOBAL_DATA_DIR
    src_libs = list_all(src_root) if os.path.isdir(src_root) else []
    meta = {
        "source": "", "created_at": created, "copied": [], "skipped": [],
        "db_policy": "schema-only", "media_paths": {},
        "note": "媒体原文件不复制，库 config.json 的 library_path 指向原 HDD 目录",
    }

    if src_libs:
        meta["source"] = src_root
        for lib in src_libs:
            lid = lib["id"]
            sd = os.path.join(src_root, lid)
            dd = os.path.join(root, lid)
            os.makedirs(dd, exist_ok=True)
            for fn in _BOOTSTRAP_FILES:
                sp = os.path.join(sd, fn)
                if not os.path.exists(sp):
                    continue
                dp = os.path.join(dd, fn)
                if os.path.exists(dp):
                    continue
                try:
                    if fn.endswith(".db"):
                        _copy_sqlite(sp, dp)
                    else:
                        shutil.copy2(sp, dp)
                    meta["copied"].append(f"{lid}/{fn}")
                except Exception as e:
                    meta["skipped"].append(f"{lid}/{fn}: {e}")
            meta["media_paths"][lid] = lib["path"]
            # 只建空表（不复制大库）
            _ensure_db_files(lid, root)
            try:
                from components.config import init_library_prefs
                init_library_prefs(lid, root)
            except Exception as e:
                meta["skipped"].append(f"{lid}/prefs.json: {e}")
    else:
        # 全局没有任何库：建一个空库，等用户自己入库
        meta["db_policy"] = "empty-db1"
        lid = "db1"
        os.makedirs(os.path.join(root, lid, "thumbs"), exist_ok=True)
        _ensure_db_files(lid, root)
        try:
            from components.config import init_library_prefs
            init_library_prefs(lid, root)
        except Exception as e:
            meta["skipped"].append(f"{lid}/prefs.json: {e}")
        cfg = {"name": "MediaLibrary", "library_path": "", "created": created,
               "version": 3, "bucket_max": 1000}
        with open(os.path.join(root, lid, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        meta["media_paths"][lid] = ""

    try:
        with open(os.path.join(root, "bootstrap.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    except Exception as e:
        _log.debug("写 bootstrap.json 失败 (%s): %s", root, e)

    _log.info("已引导用户数据根: %s（来源=%s，复制 %d 项，建库 %d 个）",
              root, src_root or "(无)", len(meta["copied"]), len(meta["media_paths"]))


def root_needs_bootstrap(root: str) -> bool:
    """廉价检查：这个数据根是否缺库/缺库文件（只 listdir + stat，不建表）。

    命中条件（任一）：
      - 目录不存在（junction 断链也算）
      - 一个 dbN 库都没有（根目录没有带 config.json 的 dbN 目录）
      - 某个库缺 video.db / image.db（用户删库文件但 config.json 还在）
    文件系统抖动/权限异常由调用方兜住，这里不吞异常。
    """
    if not os.path.isdir(root):
        return True
    libs = list_all(root)
    if not libs:
        return True
    for lib in libs:
        d = os.path.join(root, lib["id"])
        if not os.path.exists(os.path.join(d, "video.db")):
            return True
        if not os.path.exists(os.path.join(d, "image.db")):
            return True
    return False


def ensure_user_library(ctx: dict) -> None:
    """为已激活的用户上下文准备数据根（幂等、线程安全、可自愈）。

    目录骨架由控制台统一创建（console/server/userdata.py 的 APP_DIRS），这里
    只在目录不存在/为空时兜底 makedirs 并做首次引导，不删任何目录。

    _ready 只是「本进程引导过」的加速标记，不是真相：命中时仍做一次廉价检查，
    数据根被清空（junction 被替换/目录被删）时重新引导并刷新 _ready，否则后续
    请求会撞 sqlite3 "unable to open database file"。检查或引导失败只 warning，
    不把异常抛给请求（下次请求会自然重试）。
    """
    root = os.path.normpath(ctx["data_dir"])
    key = _root_key(root)
    with _registry_lock:
        if key in _ready:
            try:
                stale = root_needs_bootstrap(root)
            except Exception:
                _log.warning("检查用户数据根失败（按就绪处理）: %s", root, exc_info=True)
                stale = False
            if stale:
                _log.warning("用户数据根缺失/被清空，重新引导: %s", root)
                _ready.discard(key)
                # 清掉内存里的「当前库」，否则 _ensure_loaded 会直接返回旧 dbN 路径
                _state(root).update({"id": "", "name": "", "path": "", "type": "video"})
                # 同一路径可能已被换成另一个物理目录（junction 被替换）：缓存的
                # engine 仍连着旧文件，不释放的话 create_all 会误判「表已存在」而
                # 不建新库文件。这里只释放该数据根下的 engine。
                try:
                    from components.database.session import dispose_engines
                    dispose_engines(os.path.join(root, ""))
                except Exception:
                    _log.warning("释放旧 engine 失败: %s", root, exc_info=True)
        if key not in _ready:
            try:
                _init_data_root(root)
            except Exception:
                _log.warning("引导用户数据根失败（下次请求重试）: %s", root, exc_info=True)
            else:
                _ready.add(key)
        _ensure_loaded(root)


# ═══════════════════════════════════════ 自动加载 ═══

def _ensure_loaded(root: str | None = None):
    """恢复某个数据根上次打开的库；失败时静默回退到第一个库。"""
    base = os.path.normpath(root or data_dir())
    if _state(base)["id"]:
        return
    last_id = _read_last_id(base)
    libs = list_all(base)
    if not libs:
        return
    target = last_id if last_id and any(l["id"] == last_id for l in libs) else libs[0]["id"]
    try:
        switch(target, base)
    except Exception as e:
        _log.warning("自动恢复上次打开的库失败 (%s): %s", base, e)


_ensure_loaded()
