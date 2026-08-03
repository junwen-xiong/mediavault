"""UI 工具 — Qt 相关的通用组件 + 从 components.utils 重导出纯逻辑。

纯逻辑（无 PySide6 依赖）已移至 components.utils，这里保留 Qt 相关工具并通过
重导出让调用方无需同时 import 两个模块。
"""

# 重导出 components.utils 中的纯逻辑，方便 ui/ 层一处 import
from components.utils import safe_startfile, hex_to_rgba, extract_episode, _cn_to_int, paginate
