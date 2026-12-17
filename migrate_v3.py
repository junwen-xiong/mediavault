"""
v2→v3 迁移脚本 — 文件移到顺序编号桶 + 标签转中间表

用法: python migrate_v3.py

操作:
  1. 扫描 videos 表所有记录
  2. 将文件移动到 {target}/1/, {target}/2/, ... 每目录最多1000个
  3. 更新 DB 中 path 列
  4. 旧 tags JSON 列 → video_tag / album_tag 中间表
  5. 导出 tag.json + video.json + image.json 备份
"""

import json
import os
import shutil
import sqlite3

# ═══ 配置 ═══
DATA_DIR = os.environ.get("MV_DATA_DIR", r"D:\ProgramData\MediaVault")
# 从库配置自动读取，无需手动改
def _get_targets():
    """从 config.json 读取库路径，拼接 video/ image/ 子目录"""
    cfg_path = os.path.join(DATA_DIR, DB_ID, "config.json")
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)
    root = cfg.get("library_path", "")
    return os.path.join(root, "video"), os.path.join(root, "image")
BUCKET_MAX = 1000                       # 每目录最大文件数
DB_ID = "db1"                           # 要迁移的库

# ═══ 工具 ═══

def _connect(db_name):
    fp = os.path.join(DATA_DIR, DB_ID, db_name)
    conn = sqlite3.connect(fp)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _next_bucket(base: str, current_bucket: int, current_count: int) -> tuple:
    """返回 (bucket_dir, bucket_num, count_in_bucket)"""
    if current_count >= BUCKET_MAX or current_bucket == 0:
        current_bucket += 1
        current_count = 0
    bucket_dir = os.path.join(base, str(current_bucket))
    os.makedirs(bucket_dir, exist_ok=True)
    # 实际计数
    real_count = sum(1 for f in os.listdir(bucket_dir)
                     if os.path.isfile(os.path.join(bucket_dir, f)))
    return bucket_dir, current_bucket, real_count


# ═══ 视频迁移 ═══

def migrate_videos(target_dir: str):
    conn = _connect("video.db")
    rows = conn.execute("SELECT id, path FROM videos ORDER BY id").fetchall()
    total = len(rows)
    print(f"\n📹 视频: {total} 条 → {target_dir}")

    bucket_num = 0
    count = BUCKET_MAX
    moved = 0
    errors = 0

    for vid, old_path in rows:
        if count >= BUCKET_MAX:
            bucket_dir, bucket_num, count = _next_bucket(target_dir, bucket_num, count)

        fn = os.path.basename(old_path)
        new_path = os.path.join(bucket_dir, fn)

        # 处理重名
        if os.path.exists(new_path) and os.path.normpath(old_path) != os.path.normpath(new_path):
            name, ext = os.path.splitext(fn)
            new_path = os.path.join(bucket_dir, f"{name}_副本{ext}")

        try:
            if os.path.exists(old_path) and os.path.normpath(old_path) != os.path.normpath(new_path):
                shutil.move(old_path, new_path)
            conn.execute("UPDATE videos SET path=? WHERE id=?", (new_path, vid))
            count += 1
            moved += 1
        except Exception as e:
            print(f"  ❌ {fn}: {e}")
            errors += 1

        if moved % 500 == 0:
            conn.commit()
            print(f"  ... {moved}/{total}")

    conn.commit()
    conn.close()
    print(f"  完成: 移动 {moved}, 错误 {errors}")


# ═══ 图集迁移 ═══

def migrate_albums(target_dir: str):
    conn = _connect("image.db")
    rows = conn.execute("SELECT id, path FROM albums ORDER BY id").fetchall()
    total = len(rows)
    print(f"\n🖼 图集: {total} 条 → {target_dir}")

    bucket_num = 0
    count = BUCKET_MAX
    moved = 0
    errors = 0

    for aid, old_path in rows:
        if count >= BUCKET_MAX:
            bucket_dir, bucket_num, count = _next_bucket(target_dir, bucket_num, count)

        folder_name = os.path.basename(old_path.rstrip("\\/"))
        new_path = os.path.join(bucket_dir, folder_name)
        if os.path.exists(new_path):
            new_path = os.path.join(bucket_dir, f"{folder_name}_副本")

        try:
            if os.path.exists(old_path) and os.path.normpath(old_path) != os.path.normpath(new_path):
                shutil.move(old_path, new_path)
            conn.execute("UPDATE albums SET path=? WHERE id=?", (new_path, aid))
            count += 1
            moved += 1
        except Exception as e:
            print(f"  ❌ {folder_name}: {e}")
            errors += 1

        if moved % 200 == 0:
            conn.commit()
            print(f"  ... {moved}/{total}")

    conn.commit()
    conn.close()
    print(f"  完成: 移动 {moved}, 错误 {errors}")


# ═══ 标签迁移 ═══

def migrate_tags():
    """将旧 tags JSON 列转为 video_tag / album_tag 中间表"""
    print("\n🏷 标签迁移...")

    # 确保标签存在
    from components import library
    library.switch(DB_ID)

    from components.tagger import tag_find_or_create

    # 视频标签
    conn = _connect("video.db")
    # 检查旧列
    cols = {r[1] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
    if "tags" not in cols:
        print("  无旧 tags 列，跳过")
        conn.close()
        return

    rows = conn.execute("SELECT md5, tags FROM videos WHERE tags IS NOT NULL AND tags != '' AND tags != '[]'").fetchall()
    tag_count = 0
    for md5_val, tags_json in rows:
        try:
            tags = json.loads(tags_json)
            for t in tags:
                tag_find_or_create(t)
            # 写入中间表
            for t in tags:
                tid_row = conn.execute("SELECT id FROM tag WHERE name=?", (t,)).fetchone()
                if tid_row:
                    conn.execute("INSERT OR IGNORE INTO video_tag(video_md5, tag_id) VALUES(?,?)",
                                 (md5_val, tid_row[0]))
                    tag_count += 1
        except Exception:
            pass
    conn.commit()
    conn.close()
    print(f"  视频标签: {tag_count} 条关联")

    # 图集标签
    conn = _connect("image.db")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(albums)").fetchall()}
    if "tags" not in cols:
        print("  无旧 album tags 列")
        conn.close()
        return

    rows = conn.execute("SELECT fingerprint, tags FROM albums WHERE tags IS NOT NULL AND tags != '' AND tags != '[]'").fetchall()
    tag_count = 0
    for fp, tags_json in rows:
        try:
            tags = json.loads(tags_json)
            for t in tags:
                tag_find_or_create(t)
            for t in tags:
                tid_row = conn.execute("SELECT id FROM tag WHERE name=?", (t,)).fetchone()
                if tid_row:
                    conn.execute("INSERT OR IGNORE INTO album_tag(album_fingerprint, tag_id) VALUES(?,?)",
                                 (fp, tid_row[0]))
                    tag_count += 1
        except Exception:
            pass
    conn.commit()
    conn.close()
    print(f"  图集标签: {tag_count} 条关联")


# ═══ 备份 ═══

def backup():
    print("\n📦 导出备份...")
    from components.backup import dump_all
    dump_all(DB_ID)
    print("  完成")


# ═══ 主流程 ═══

if __name__ == "__main__":
    print("=" * 50)
    print("MediaVault v2 → v3 迁移")
    print(f"数据目录: {DATA_DIR}")
    target_video, target_image = _get_targets()

    print(f"目标存储: {target_video} / {target_image}")
    print(f"库: {DB_ID}")
    print(f"每桶上限: {BUCKET_MAX}")
    print("=" * 50)

    for p in [target_video, target_image]:
        os.makedirs(p, exist_ok=True)

    # 1. 标签迁移（先做，确保 tag 表就绪）
    migrate_tags()

    # 2. 文件迁移
    migrate_videos(target_video)
    migrate_albums(target_image)

    # 3. 备份
    backup()

    print("\n✅ 迁移完成")
