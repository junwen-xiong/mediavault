"""
Series database module — 视频/图集系列绑定。

v2: 两张表分别放在 video.db 和 image.db 中，通过 switch_type() 切换。
    video.db → video_series(series_name, video_id, sort_order)
    image.db → image_series(series_name, album_id, sort_order)
    跨类型操作（列表/重命名/删除）同时查询两个库。
"""

import sqlite3, logging

_log = logging.getLogger("series_db")


def _video_conn():
    """连接 video.db。"""
    from components.database.video import _connect
    return _connect()


def _image_conn():
    """连接 image.db。"""
    from components.database.image import _connect
    return _connect()


def _next_sort(series_name: str, table: str, conn) -> float:
    row = conn.execute(
        f"SELECT MAX(sort_order) FROM {table} WHERE series_name=?",
        (series_name,)).fetchone()
    return (row[0] or 0) + 1.0


# ═══════════════════════════════════════════════════════
# BIND
# ═══════════════════════════════════════════════════════

def add_video_to_series(series_name: str, video_id: str,
                        sort_order: float | None = None) -> bool:
    """绑定视频到系列。"""
    conn = _video_conn()
    if sort_order is None:
        sort_order = _next_sort(series_name, "video_series", conn)
    try:
        conn.execute(
            "INSERT INTO video_series(series_name, video_id, sort_order) "
            "VALUES(?,?,?)", (series_name, video_id, sort_order))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def add_album_to_series(series_name: str, album_id: str,
                        sort_order: float | None = None) -> bool:
    """绑定图集到系列。"""
    conn = _image_conn()
    if sort_order is None:
        sort_order = _next_sort(series_name, "image_series", conn)
    try:
        conn.execute(
            "INSERT INTO image_series(series_name, album_id, sort_order) "
            "VALUES(?,?,?)", (series_name, album_id, sort_order))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def add_batch_to_series(series_name: str,
                        items: list[tuple[str, str]]) -> int:
    """批量绑定。

    Args:
        series_name: 系列名
        items: [(id, 'video'|'image'), ...]

    Returns: 成功绑定数。
    """
    if not items:
        return 0

    video_items = [(iid, series_name) for iid, t in items if t == "video"]
    album_items = [(iid, series_name) for iid, t in items if t == "image"]

    # 统一编号：取两个表的最大 sort_order
    max_order = 0.0
    vconn = _video_conn()
    vr = vconn.execute(
        "SELECT MAX(sort_order) FROM video_series WHERE series_name=?",
        (series_name,)).fetchone()
    if vr[0] is not None: max_order = max(max_order, vr[0])
    vconn.close()

    iconn = _image_conn()
    ir = iconn.execute(
        "SELECT MAX(sort_order) FROM image_series WHERE series_name=?",
        (series_name,)).fetchone()
    if ir[0] is not None: max_order = max(max_order, ir[0])
    iconn.close()

    base = max_order
    ok = 0

    if video_items:
        conn = _video_conn()
        for i, (vid, sn) in enumerate(video_items):
            try:
                base += 1
                conn.execute(
                    "INSERT INTO video_series(series_name, video_id, sort_order) "
                    "VALUES(?,?,?)", (sn, vid, base))
                ok += 1
            except sqlite3.IntegrityError:
                base -= 1
        conn.commit()
        conn.close()

    if album_items:
        conn = _image_conn()
        for i, (aid, sn) in enumerate(album_items):
            try:
                base += 1
                conn.execute(
                    "INSERT INTO image_series(series_name, album_id, sort_order) "
                    "VALUES(?,?,?)", (sn, aid, base))
                ok += 1
            except sqlite3.IntegrityError:
                base -= 1
        conn.commit()
        conn.close()

    return ok


# ═══════════════════════════════════════════════════════
# READ
# ═══════════════════════════════════════════════════════

def get_series_items(series_name: str) -> list[dict]:
    """获取系列中所有项（视频+图集），按 sort_order 排序。"""
    result = []

    # 视频
    vconn = _video_conn()
    vrows = vconn.execute(
        "SELECT vs.sort_order, v.id, v.path, v.file_size, v.duration_min, v.thumb "
        "FROM video_series vs JOIN videos v ON vs.video_id = v.id "
        "WHERE vs.series_name=? ORDER BY vs.sort_order, vs.id",
        (series_name,)).fetchall()
    vconn.close()
    for r in vrows:
        d = dict(r)
        d["item_type"] = "video"
        d["item_id"] = d["id"]
        d["filename"] = d.get("path", "").replace("\\", "/").split("/")[-1] if d.get("path") else ""
        result.append(d)

    # 图集
    iconn = _image_conn()
    irows = iconn.execute(
        "SELECT is2.sort_order, a.id, a.name, a.image_count, a.file_size, a.cover "
        "FROM image_series is2 JOIN albums a ON is2.album_id = a.id "
        "WHERE is2.series_name=? ORDER BY is2.sort_order, a.id",
        (series_name,)).fetchall()
    iconn.close()
    for r in irows:
        d = dict(r)
        d["item_type"] = "image"
        d["item_id"] = d["id"]
        result.append(d)

    result.sort(key=lambda x: (x["sort_order"], x["item_id"]))
    return result


def list_all_series() -> list[dict]:
    """列出所有系列（跨 video + image），按名称排序。

    Returns: [{name, video_count, image_count, total}, ...]
    """
    groups: dict[str, dict] = {}

    vconn = _video_conn()
    for r in vconn.execute(
        "SELECT series_name, COUNT(*) AS cnt FROM video_series GROUP BY series_name"
    ).fetchall():
        name = r["series_name"]
        groups[name] = {"name": name, "video_count": r["cnt"], "image_count": 0, "total": r["cnt"]}
    vconn.close()

    iconn = _image_conn()
    for r in iconn.execute(
        "SELECT series_name, COUNT(*) AS cnt FROM image_series GROUP BY series_name"
    ).fetchall():
        name = r["series_name"]
        if name in groups:
            groups[name]["image_count"] = r["cnt"]
            groups[name]["total"] += r["cnt"]
        else:
            groups[name] = {"name": name, "video_count": 0, "image_count": r["cnt"], "total": r["cnt"]}
    iconn.close()

    return sorted(groups.values(), key=lambda g: g["name"])


def get_item_series(item_id: str, item_type: str = "video") -> list[str]:
    """查询某项所属的系列名列表。"""
    if item_type == "video":
        conn = _video_conn()
        rows = conn.execute(
            "SELECT series_name FROM video_series WHERE video_id=? ORDER BY series_name",
            (item_id,)).fetchall()
        conn.close()
    else:
        conn = _image_conn()
        rows = conn.execute(
            "SELECT series_name FROM image_series WHERE album_id=? ORDER BY series_name",
            (item_id,)).fetchall()
        conn.close()
    return [r["series_name"] for r in rows]


def search_items(item_type: str, search: str = "",
                 page: int = 1, limit: int = 200) -> tuple[list[dict], int]:
    """搜索可用于绑定的视频或图集（支持按名称搜索）。

    Args:
        item_type: 'video' | 'image'
        search: 按文件名/名称模糊搜索
        page: 页码
        limit: 每页条数

    Returns: (items, total)
    """
    if item_type == "video":
        conn = _video_conn()
        where = "WHERE 1=1"
        params: list = []
        if search:
            where += " AND v.path LIKE ?"
            params.append(f"%{search}%")
        total = conn.execute(
            f"SELECT COUNT(*) FROM videos v {where}", params).fetchone()[0]
        offset = (page - 1) * limit
        rows = conn.execute(
            f"SELECT v.id, v.path, v.duration_min, v.file_size, v.thumb "
            f"FROM videos v {where} ORDER BY v.id DESC LIMIT ? OFFSET ?",
            params + [limit, offset]).fetchall()
        conn.close()
        result = []
        for r in rows:
            d = dict(r)
            d["item_type"] = "video"
            d["name"] = d.get("path", "").replace("\\", "/").split("/")[-1] if d.get("path") else ""
            d["filename"] = d["name"]
            result.append(d)
        return result, total
    else:
        conn = _image_conn()
        where = "WHERE 1=1"
        params = []
        if search:
            where += " AND a.name LIKE ?"
            params.append(f"%{search}%")
        total = conn.execute(
            f"SELECT COUNT(*) FROM albums a {where}", params).fetchone()[0]
        offset = (page - 1) * limit
        rows = conn.execute(
            f"SELECT a.id, a.name, a.image_count, a.file_size, a.cover "
            f"FROM albums a {where} ORDER BY a.id DESC LIMIT ? OFFSET ?",
            params + [limit, offset]).fetchall()
        conn.close()
        result = []
        for r in rows:
            d = dict(r)
            d["item_type"] = "image"
            result.append(d)
        return result, total


# ═══════════════════════════════════════════════════════
# UPDATE
# ═══════════════════════════════════════════════════════

def update_sort(series_name: str, item_id: str, new_order: float,
                item_type: str = "video"):
    """更新某项的排序。"""
    if item_type == "video":
        conn = _video_conn()
        conn.execute(
            "UPDATE video_series SET sort_order=? WHERE series_name=? AND video_id=?",
            (new_order, series_name, item_id))
    else:
        conn = _image_conn()
        conn.execute(
            "UPDATE image_series SET sort_order=? WHERE series_name=? AND album_id=?",
            (new_order, series_name, item_id))
    conn.commit()
    conn.close()


def reorder_series(series_name: str, ordered_items: list[tuple[str, str]]):
    """批量重排。

    Args:
        series_name: 系列名
        ordered_items: [(item_id, item_type), ...] 新顺序
    """
    for i, (item_id, item_type) in enumerate(ordered_items):
        update_sort(series_name, item_id, i + 1, item_type)


def rename_series(old_name: str, new_name: str) -> bool:
    """重命名系列（同时更新两个库）。"""
    vconn = _video_conn()
    vconn.execute("UPDATE video_series SET series_name=? WHERE series_name=?",
                  (new_name, old_name))
    vconn.commit()
    vconn.close()

    iconn = _image_conn()
    iconn.execute("UPDATE image_series SET series_name=? WHERE series_name=?",
                  (new_name, old_name))
    iconn.commit()
    iconn.close()
    return True


# ═══════════════════════════════════════════════════════
# DELETE
# ═══════════════════════════════════════════════════════

def remove_from_series(item_id: str, series_name: str, item_type: str = "video"):
    """解绑单项。"""
    if item_type == "video":
        conn = _video_conn()
        conn.execute("DELETE FROM video_series WHERE video_id=? AND series_name=?",
                     (item_id, series_name))
    else:
        conn = _image_conn()
        conn.execute("DELETE FROM image_series WHERE album_id=? AND series_name=?",
                     (item_id, series_name))
    conn.commit()
    conn.close()


def delete_series(series_name: str) -> int:
    """删除系列（从两个库）。返回移除的总项数。"""
    count = 0
    vconn = _video_conn()
    count += vconn.execute(
        "SELECT COUNT(*) FROM video_series WHERE series_name=?",
        (series_name,)).fetchone()[0]
    vconn.execute("DELETE FROM video_series WHERE series_name=?", (series_name,))
    vconn.commit()
    vconn.close()

    iconn = _image_conn()
    count += iconn.execute(
        "SELECT COUNT(*) FROM image_series WHERE series_name=?",
        (series_name,)).fetchone()[0]
    iconn.execute("DELETE FROM image_series WHERE series_name=?", (series_name,))
    iconn.commit()
    iconn.close()

    return count
