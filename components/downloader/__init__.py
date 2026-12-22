"""MediaVault 远程视频下载（yt-dlp 探测 + 下载 + 自动入库）。

内核是纯逻辑的 :mod:`components.downloader.selector` 与 :mod:`components.downloader.cli`，
Web 服务通过 :mod:`components.server.routes_download` 使用 :mod:`components.downloader.service`。
"""

__version__ = "1.0.0"
VERSION = __version__
