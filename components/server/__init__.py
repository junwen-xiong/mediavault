"""MediaVault Web 服务 — FastAPI + Jinja2"""
import sys
from pathlib import Path

# 共享后端组件（web-server/components/platform/backend）：按相对位置入 sys.path，
# 不依赖 site-packages 里的绝对路径安装（工作区整体搬走也能用）
_BACKEND = Path(__file__).resolve().parents[4] / "components" / "platform" / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

# 共享数据库组件（web-server/components/sqlite-store）：同样按相对位置注入
_SQLITE_STORE = Path(__file__).resolve().parents[4] / "components" / "sqlite-store"
if str(_SQLITE_STORE) not in sys.path:
    sys.path.insert(0, str(_SQLITE_STORE))

from components.server.app import app, main  # noqa: E402  # 依赖上方 sys.path 注入共享后端

__all__ = ["app", "main"]
