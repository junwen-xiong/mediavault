"""修复选项弹窗 — 从 db_page.py 抽离。

视频和图集共用同一套 UI，通过 media_type 切换可选项。

用法:
    dlg = RepairOptionsDialog(parent, media_type="video", saved=prefs)
    if dlg.exec() == QDialog.Accepted:
        opts = dlg.options()  # {"path": True, "hash": True, ...}
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ui.styles import C


class RepairOptionsDialog(QDialog):
    """修复选项弹窗 — 勾选需要修复的项目。"""

    def __init__(self, parent, media_type: str, saved: dict = None):
        super().__init__(parent)
        self._media_type = media_type
        self._saved = saved or {}
        self._options = {}
        self._build()

    def options(self) -> dict:
        return dict(self._options)

    def _val(self, key: str, default: bool = True) -> bool:
        return self._saved.get(key, default)

    def _cb(self, text, key: str, default: bool = True):
        cb = QCheckBox(text)
        cb.setChecked(self._val(key, default))
        return cb

    def _hint(self, text):
        h = QLabel(text)
        h.setStyleSheet(f"color: {C['muted']}; font-size: 11px; padding: 0 0 0 26px;")
        return h

    def _sep(self, text):
        s = QLabel(f"─ {text} ─")
        s.setStyleSheet(f"color: {C['muted']}; font-size: 11px; padding: 6px 0 0 0;")
        s.setAlignment(Qt.AlignCenter)
        return s

    def _build(self):
        self.setWindowTitle("修复选项")
        self.setMinimumWidth(380)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {C['bg']}; }}
            QCheckBox {{ color: {C['text']}; font-size: 13px; spacing: 8px; }}
            QCheckBox::indicator {{ width: 18px; height: 18px; }}
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(24, 20, 24, 16)

        if self._media_type == "video":
            self._cb_path = self._cb("文件路径（移动后同步新路径）", "path")
            layout.addWidget(self._cb_path)
            self._cb_hash = self._cb("MD5 / 文件大小 / 时长", "hash")
            layout.addWidget(self._cb_hash)

            self._cb_codec = self._cb("编码信息（vcodec / acodec / 分辨率 / 码率）", "codec")
            layout.addWidget(self._cb_codec)
            self._cb_tags = self._cb("技术标签（h264 / 1080p / 横竖屏 / 无音频…）", "tags")
            layout.addWidget(self._cb_tags)
            layout.addWidget(self._hint("基于 probe 结果自动追加编码/分辨率/特征标签"))

            self._cb_thumb = self._cb("截图封面", "thumb")
            layout.addWidget(self._cb_thumb)

            layout.addWidget(self._sep("耗时"))
            self._cb_hls = self._cb("HLS切片 + GPU转码", "hls", default=False)
            layout.addWidget(self._cb_hls)
            layout.addWidget(self._hint("不兼容编码先GPU转码再切片，处理一个视频数秒~数分钟"))
        else:
            self._cb_album = self._cb("图集名称 / 张数 / 大小", "album_info")
            layout.addWidget(self._cb_album)
            self._cb_sync = self._cb("图片明细同步（新增 / 标记缺失）", "image_sync")
            layout.addWidget(self._cb_sync)
            self._cb_cover = self._cb("封面图", "cover")
            layout.addWidget(self._cb_cover)

            layout.addWidget(self._sep("耗时"))
            self._cb_thumb = self._cb("缩略图（WebP）", "thumb")
            layout.addWidget(self._cb_thumb)
            layout.addWidget(self._hint("逐张解码+编码 WebP，大图集耗时较长"))

        layout.addSpacing(8)

        # 按钮
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)
        start_btn = QPushButton("确定")
        start_btn.setStyleSheet(
            f"QPushButton {{ background-color: {C['accent']}; color: #fff; "
            f"border: none; border-radius: 6px; padding: 8px 20px; font-size: 13px; }}"
            f"QPushButton:hover {{ background-color: #7ab8fd; }}"
        )
        start_btn.clicked.connect(self._on_start)
        btn_layout.addWidget(start_btn)
        layout.addLayout(btn_layout)

    def _on_start(self):
        if self._media_type == "video":
            self._options = {
                "path": self._cb_path.isChecked(),
                "hash": self._cb_hash.isChecked(),
                "codec": self._cb_codec.isChecked(),
                "tags": self._cb_tags.isChecked(),
                "thumb": self._cb_thumb.isChecked(),
                "hls": self._cb_hls.isChecked(),
            }
        else:
            self._options = {
                "album_info": self._cb_album.isChecked(),
                "image_sync": self._cb_sync.isChecked(),
                "cover": self._cb_cover.isChecked(),
                "thumb": self._cb_thumb.isChecked(),
            }
        self.accept()
