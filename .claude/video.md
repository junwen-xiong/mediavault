# MediaVault 图集功能 — 完整设计与实现文档

## 一、项目概述

从纯视频管理扩展为视频+图集双线管理。同一存储位置（dbN）下，视频和图集用独立的 .db 文件和目录结构。

## 二、最终代码架构

```
components/                    ← 全局组件（core/ 已删除）
├── library.py                ← 库管理
├── config.py                 ← 常量 + pick_dir/pick_files
├── tagger.py                 ← 标签树/时长判定/张数阈值/路径映射
├── hashing.py                ← file_hash, quick_hash, album_fingerprint
├── fileops/
│   ├── __init__.py           ← safe_move, safe_move_folder, safe_delete, open_file
│   └── rename.py             ← compute_name, rename_file, batch_rename
├── database/
│   ├── video.py              ← videos CRUD
│   └── image.py              ← albums CRUD
├── video/                    ← 视频组件
│   ├── scanner.py            ← scan_videos, capture_thumb, get_video_duration
│   ├── ingest.py             ← 视频入库
│   └── repair.py             ← 视频修复
└── image/                    ← 图集组件
    ├── scanner.py            ← scan_album_folders, generate_album_thumb
    ├── ingest.py             ← 图集入库
    └── repair.py             ← 图集修复

ui_qt/
├── import_page.py            ← 入库页 (🎬视频 + 🖼图片 双标签)
├── manage_page.py            ← 视频管理
├── album_manage_page.py      ← 图集管理
└── widgets/                  ← 共享控件（TagPicker, PageNav, CollapsibleGroup等）
```

## 三、数据库

```
db1/
├── video.db   ← videos 表
├── image.db   ← albums 表
├── config.json
└── thumbs/
    ├── video/  ← 视频封面
    └── image/  ← 图集封面
```

### albums 表
`id | name | path | fingerprint | image_count | file_size | tags | tag1~4 | cover | added_at | notes`

与 videos 关键区别：去重用 fingerprint（文件名+大小+数量 MD5）、image_count 替代 duration_min、cover 存缩略图而非截图。

## 四、图集标签体系

```
喜欢/无感/垃圾          ← tag1
├── 3D → 漫画/写真      ← tag2→tag3
├── 2D → 漫画/写真
└── 真人 → 写真/cosplay
              ↓
        短/长            ← tag4 自动判定（张数阈值）
```

- 用户选前3级，tag4 由 `image_scale_tag()` 按张数自动判定
- 阈值可配（设置页），存 config.json → `image_scale_config`
- 模板 `image_library.json` 只存标签树

## 五、图集入库流程

`components/image/ingest.py::ingest_albums()` — 9步：

```
① 文件夹名校验 → ② 扫描统计 → ③ 展平子目录 → ④ 展平后重新统计
→ ⑤ 库内查重 → ⑥ 判定 tag4 → ⑦ 移动到分片目录
→ ⑧ 生成缩略图 → ⑨ 写入 albums 表
```

关键顺序：展平 → 再统计 → 再去重 → 算长短 → 移动

## 六、图集指纹

`components/hashing.py::album_fingerprint()`：
```
fingerprint = MD5(image_count | "relpath:size" | ...)
```
- 文件名+大小+数量 → MD5
- 外层文件夹名不参与（改名导入 → 指纹相同）
- 增删图片 → 指纹不同

## 七、图集管理页

`ui_qt/album_manage_page.py` — 对标视频管理页：
搜索(名称/标签)/筛选/全选/批量改标签/单条改标签/删除选中/修复库/预览/分页

## 八、线程安全

`LongWorker` 必须存实例变量 + `parent=self` + `Qt.QueuedConnection`，否则局部变量被GC → 线程崩溃。

## 九、架构演进

| 阶段 | 结构 | 问题 |
|------|------|------|
| 1 | `core/` 混用视频+图集 | 标签冲突 |
| 2 | `core/video/` + `core/image/` | 文件操作散落 |
| 3 | `components/` 替代 `core/` | 最终形态 |

## 十、待完成

1. `manage_page.py` `_apply_single_tag` 自写 move+UPDATE → 应改用 `retag_one()`
2. 6处 `os.rename`/`os.remove`/`send2trash` → 应改用 `fileops`
3. 标签树编辑器已写未接入设置页
4. `manage_page` + `album_manage_page` ~600行重复可抽基类
5. Web端图集浏览未实现
