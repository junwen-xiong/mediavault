"""CLI 入口：``python -m components.downloader [urls ...]``。"""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
