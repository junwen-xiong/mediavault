"""
标签管理模块 — 标签树、时长配置、标签路径映射的唯一入口

==== 标签树结构 ====
  {
    "喜欢": {
      "真人": {"AI制作": true, "传统CG": true, "实拍": true, "后期特效": true, "未知": true},
      "2D":   {"AI制作": true, "传统CG": true, "未知": true},
      "3D":   {"AI制作": true, "传统CG": true, "VAM": true, "未知": true},
    },
    "无感": { ... },
    "不喜欢": { ... },
  }

==== 英文路径映射 ====
  喜欢→like  无感→neutral  不喜欢→dislike
  真人→real  2D→2d  3D→3d  未知→unknown
  AI制作→ai  传统CG→cg  实拍→live  后期特效→vfx  VAM→vam
  短→short  长→long  其他→other

==== 时长判定 ====
  根据制作方式(tag3)查阈值，duration ≤ 阈值 → 短, > 阈值 → 长

==== API ====
  load_tree() → dict            # 加载标签树
  save_tree(tree)               # 保存标签树
  children(tree, *tags) → list  # 获取下级可用选项
  cascade(tree, tags, level, value) → list  # 选择某级后自动补全下级
  to_path(tags) → str           # 中文标签 → 英文路径
  duration_tag(minutes, production) → str  # 判定 短/长
  load_duration() → dict        # 加载时长配置
  save_duration(config)         # 保存时长配置
"""
import os, json, logging

_log = logging.getLogger("tagger")

# DATA_DIR 从 library 模块获取
def _data_dir() -> str:
    from components.library import DATA_DIR
    return DATA_DIR


def _current_id() -> str:
    from components.library import current_id
    return current_id()

# ══════════════════════════════════════════════════════════════
# 英文路径映射
# ══════════════════════════════════════════════════════════════

TAG_EN = {
    "喜欢":"like", "无感":"neutral", "不喜欢":"dislike", "垃圾":"trash",
    "真人":"real", "2D":"2d", "3D":"3d", "未知":"unknown",
    "AI制作":"ai", "传统CG":"cg", "实拍":"live", "后期特效":"vfx", "VAM":"vam", "其他":"other",
    "漫画":"manga", "写真":"photo", "通用":"general", "cosplay":"cosplay",
    "短":"short", "长":"long",
}

# 默认时长阈值
DEFAULT_DURATION = {
    "default": "3min", "AI制作": "2min",
    "传统CG": "30min", "实拍": "20min", "后期特效": "20min",
}


# ══════════════════════════════════════════════════════════════
# 配置读写
# ══════════════════════════════════════════════════════════════

def _config_path() -> str:
    n = _current_id()
    return os.path.join(_data_dir(), n, "config.json")


def _load_config() -> dict:
    fp = _config_path()
    if os.path.exists(fp):
        with open(fp, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_config(config: dict):
    fp = _config_path()
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


# ══════════════════════════════════════════════════════════════
# 标签树
# ══════════════════════════════════════════════════════════════

def load_tree() -> dict:
    """加载标签树。返回嵌套 dict: {lv1: {lv2: {lv3: true}}}。"""
    return _load_config().get("tag_tree", {})


def save_tree(tree: dict):
    """保存标签树到配置文件。"""
    cfg = _load_config()
    cfg["tag_tree"] = tree
    _save_config(cfg)
    _log.info("标签树已保存")


def children(tree: dict, *tags: str) -> list[str]:
    """获取指定标签路径下的下级可选值。

    Args:
        tree: 标签树
        *tags: 已选标签，如 ("喜欢", "3D") 返回制作方式列表

    Returns:
        下级标签名列表；无下级返回空列表
    """
    node = tree
    for t in tags:
        if isinstance(node, dict) and t in node:
            node = node[t]
        else:
            return []
    if isinstance(node, dict):
        return list(node.keys())
    return []


def cascade(tree: dict, tags: list[str], level: int, value: str) -> list[str]:
    """在指定层级设值，自动补全下级为第一个可用选项。

    Args:
        tree:  标签树
        tags:  当前标签列表 ["喜欢", "3D", "AI制作"]
        level: 要修改的层级 (0=喜好, 1=类型, 2=制作)
        value: 新值

    Returns:
        补全后的完整标签列表（长度至少 level+1，最多 3）
    """
    result = list(tags)
    while len(result) <= level:
        result.append("")
    result[level] = value
    result = result[:level + 1]

    # 自动补全下级
    for lv in range(level + 1, 3):
        opts = children(tree, *result[:lv])
        if opts:
            if len(result) <= lv:
                result.append(opts[0])
            else:
                result[lv] = opts[0]
        else:
            break
    return result


def all_options(tree: dict, level: int) -> list[str]:
    """收集某一层级的所有可选值（跨上级去重）。

    Args:
        tree:  标签树
        level: 0=喜好, 1=类型, 2=制作

    Returns:
        排序后的去重列表
    """
    opts = set()
    if level == 0:
        return list(tree.keys())
    for lv1, types in tree.items():
        for lv2, methods in types.items():
            if level == 1:
                opts.add(lv2)
            elif level == 2:
                for m in methods:
                    opts.add(m)
    return sorted(opts)


# ══════════════════════════════════════════════════════════════
# 路径映射
# ══════════════════════════════════════════════════════════════

def to_path(tags: list[str]) -> str:
    """中文标签列表 → 英文路径段（用 / 分隔）。

    示例:
        ["喜欢","3D","AI制作","短"] → "like/3d/ai/short"
        不在映射中的标签原样保留
    """
    return "/".join(TAG_EN.get(t, t) for t in tags)


# ══════════════════════════════════════════════════════════════
# 时长判定
# ══════════════════════════════════════════════════════════════

def load_duration() -> dict:
    """加载时长配置。返回 {"AI制作":"3min", "default":"3min", ...}。"""
    cfg = _load_config().get("duration_config", {})
    return cfg if cfg else dict(DEFAULT_DURATION)


def save_duration(config: dict):
    """保存时长配置。"""
    cfg = _load_config()
    cfg["duration_config"] = config
    _save_config(cfg)
    _log.info("时长配置已保存")


def duration_tag(minutes: float, production: str = "default") -> str:
    """根据时长和制作方式判定标签。

    Args:
        minutes:    视频时长（分钟）
        production: 制作方式（tag3），如 "AI制作"

    Returns:
        "短" 或 "长"
    """
    dur = load_duration()
    threshold_str = dur.get(production, dur.get("default", "3min"))
    try:
        threshold = float(str(threshold_str).replace("min", ""))
    except (ValueError, AttributeError):
        threshold = 3
    return "短" if minutes <= threshold else "长"


# ══════════════════════════════════════════════════════════════
# 图集张数阈值（判定短/长，与视频时长阈值对应）
# ══════════════════════════════════════════════════════════════

IMAGE_SCALE_DEFAULT = {"default": "50", "漫画": "50", "写真": "80", "cosplay": "30"}


def load_image_scale() -> dict:
    """加载图集张数阈值配置（从当前库的 config.json）。"""
    cfg = _load_config().get("image_scale_config", {})
    return cfg if cfg else dict(IMAGE_SCALE_DEFAULT)


def save_image_scale(config: dict):
    """保存图集张数阈值配置到当前库的 config.json。"""
    cfg = _load_config()
    cfg["image_scale_config"] = config
    _save_config(cfg)
    _log.info("图集张数配置已保存")


def image_scale_tag(image_count: int, category: str = "default") -> str:
    """根据图片张数和子类判定标签。

    Args:
        image_count: 图集图片数量
        category:    子类（tag3），如 "漫画"、"写真"

    Returns:
        "短" 或 "长"
    """
    config = load_image_scale()
    threshold_str = config.get(category, config.get("default", "50"))
    try:
        threshold = int(threshold_str)
    except (ValueError, AttributeError):
        threshold = 50
    return "短" if image_count <= threshold else "长"


# ══════════════════════════════════════════════════════════════
# 标签树编辑（供设置页 TagTreeEditor 调用）
# ══════════════════════════════════════════════════════════════

def add_tag(tree: dict, parent_path: tuple, name: str) -> dict:
    """在标签树的指定路径下添加新标签。

    Args:
        tree: 标签树 {"喜欢": {"3D": {"漫画": true}, ...}, ...}
        parent_path: 父路径，空元组()=添加一级标签，(lv1,)=添加二级，(lv1,lv2)=添加三级
        name: 新标签名

    Returns:
        修改后的标签树（原地修改，同时返回）

    Example:
        tree = {"喜欢": {"3D": {"漫画": true}}}
        add_tag(tree, ("喜欢", "3D"), "写真")  # → {"喜欢": {"3D": {"漫画":true, "写真":true}}}
        add_tag(tree, ("喜欢",), "2D")          # → {"喜欢": {"3D":{...}, "2D":{}}}
        add_tag(tree, (), "无感")               # → {"喜欢":{...}, "无感":{}}
    """
    node = tree
    for k in parent_path:
        if k not in node:
            node[k] = {}
        node = node[k]

    if name not in node:
        depth = len(parent_path)
        if depth <= 1:
            node[name] = {}   # level 1 or 2 → dict
        else:
            node[name] = True  # level 3 → leaf

    return tree


def delete_tag(tree: dict, path: tuple) -> dict:
    """从标签树中删除指定路径的标签（含其所有子标签）。

    Args:
        tree: 标签树
        path: 要删除的路径，如 ("喜欢",) 删除整个一级标签，
              ("喜欢", "3D") 删除二级，"喜欢", "3D", "漫画") 删除三级

    Returns:
        修改后的标签树
    """
    if not path:
        return tree

    node = tree
    *parents, target = path
    for k in parents:
        if k not in node:
            return tree
        node = node[k]

    if target in node:
        del node[target]

    return tree


def rename_tag(tree: dict, path: tuple, new_name: str) -> dict:
    """重命名标签树中的某个标签。

    Args:
        tree: 标签树
        path: 标签路径
        new_name: 新名称

    Returns:
        修改后的标签树
    """
    if not path:
        return tree

    node = tree
    *parents, target = path
    for k in parents:
        if k not in node:
            return tree
        node = node[k]

    if target in node and new_name not in node:
        node[new_name] = node.pop(target)

    return tree
