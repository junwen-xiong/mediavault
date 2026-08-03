"""UI 工具 — Qt 相关的通用组件 + 从 components.utils 重导出纯逻辑。

纯逻辑（无 PySide6 依赖）已移至 components.utils，这里保留 Qt 相关工具并通过
重导出让调用方无需同时 import 两个模块。
"""

from PySide6.QtCore import QObject, QTimer

# 重导出 components.utils 中的纯逻辑，方便 ui/ 层一处 import
from components.utils import safe_startfile, hex_to_rgba, extract_episode, _cn_to_int, paginate


class SearchDebouncer(QObject):
    """搜索防抖 — 输入停止 delay_ms 后才触发回调。

    替代 media_page.py 和 db_page.py 中 2 处重复的:
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(self._do_search)

    用法:
        self._debouncer = SearchDebouncer(self._do_search, delay=200, parent=self)
        search_field.textChanged.connect(lambda: self._debouncer.trigger())
    """

    def __init__(self, callback, delay: int = 200, parent=None):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay)
        self._timer.timeout.connect(callback)

    def trigger(self):
        self._timer.start()

    def cancel(self):
        self._timer.stop()
