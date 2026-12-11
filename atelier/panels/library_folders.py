"""Read actual images from linked folders, without importing or moving files."""
from __future__ import annotations

import os
from pathlib import Path
from threading import Event

from PySide6.QtCore import QSize, QSortFilterProxyModel, QStringListModel, Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListView, QPushButton, QVBoxLayout, QWidget)

_SETTING = "library_linked_image_folders"


def scan_images(folder: Path, stop: Event) -> tuple[list[str], list[str]]:
    from PySide6.QtGui import QImageReader

    def warn(exc):
        errors.append(str(exc.filename or folder))
    rows, errors = [], []
    for base, dirs, names in os.walk(folder, onerror=warn, followlinks=False):
        if stop.is_set():
            return [], []
        area = Path(base)
        dirs[:] = [d for d in dirs if d.casefold() != ".stages"
                   and not (area / d).is_symlink()
                   and not getattr(os.path, "isjunction", lambda _path: False)(area / d)]
        relative = area.relative_to(folder)
        for i, name in enumerate(names):
            if i % 128 == 0 and stop.is_set():
                return [], []
            path = area / name
            if path.is_symlink() or not path.is_file():
                continue
            # Use image data, not a file-extension list. This includes
            # extensionless images and rejects a JSON renamed to .png.
            reader = QImageReader(str(path))
            reader.setDecideFormatFromContent(True)
            if reader.canRead():
                rows.append(str(relative / name))
    return sorted(rows, key=lambda x: (x.casefold(), x)), errors


class LibraryFolders(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.stop_scan: Event | None = None
        self.loaded_root: Path | None = None
        self.preview_token = object()
        lay = QVBoxLayout(self)
        line = QHBoxLayout()
        self.folders = QComboBox()
        line.addWidget(self.folders, 1)
        add = QPushButton("フォルダを追加…")
        add.clicked.connect(self.choose_folder)
        line.addWidget(add)
        self.unlink = QPushButton("一覧から外す")
        self.unlink.setToolTip("フォルダの登録だけを外します。画像やフォルダは消しません")
        self.unlink.clicked.connect(self.unlink_folder)
        line.addWidget(self.unlink)
        refresh = QPushButton("更新")
        refresh.clicked.connect(self.scan)
        line.addWidget(refresh)
        lay.addLayout(line)
        search = QLineEdit()
        search.setPlaceholderText("ファイル名・フォルダ名で絞り込む")
        lay.addWidget(search)
        self.model = QStringListModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        search.textChanged.connect(self.proxy.setFilterFixedString)
        self.images = QListView()
        self.images.setUniformItemSizes(True)
        self.images.setModel(self.proxy)
        self.images.doubleClicked.connect(self.open_image)
        lay.addWidget(self.images, 1)
        self.preview = QLabel("画像のプレビュー")
        self.preview.setAlignment(Qt.AlignCenter)
        from PySide6.QtWidgets import QSizePolicy
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.preview.setFixedHeight(140)
        lay.addWidget(self.preview)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.timeout.connect(self.load_preview)
        self.images.selectionModel().currentChanged.connect(self.preview_changed)
        self.status = QLabel("フォルダ内の画像をコピーせず表示します。")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        open_btn = QPushButton("選んだ画像を開く")
        open_btn.clicked.connect(lambda: self.open_image(self.images.currentIndex()))
        lay.addWidget(open_btn)
        self.folders.currentIndexChanged.connect(self.scan)
        self.rebuild()

    def linked(self):
        value = self.w.settings.store.value(_SETTING, [])
        if isinstance(value, str):
            value = [value]
        return [x for x in value if isinstance(x, str) and x] if isinstance(value, (list, tuple)) else []

    @staticmethod
    def key(path):
        return os.path.normcase(os.path.abspath(path))

    def rebuild(self, wanted=None):
        previous = wanted or self.folders.currentData()
        self.folders.blockSignals(True)
        try:
            self.folders.clear()
            output = self.w.settings.get("output_dir")
            if output:
                self.folders.addItem("描いた絵の保存先", str(output))
            seen = {self.key(output)} if output else set()
            for folder in self.linked():
                k = self.key(folder)
                if k not in seen:
                    self.folders.addItem(folder, folder)
                    seen.add(k)
            selected = self.folders.findData(previous)
            if selected >= 0:
                self.folders.setCurrentIndex(selected)
        finally:
            self.folders.blockSignals(False)
        self.unlink.setEnabled(bool(self.folders.currentData()) and self.folders.currentData() != output)

    def activate(self):
        self.rebuild()
        self.scan()

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "画像が入っているフォルダを選ぶ", self.folders.currentData() or "")
        if folder:
            self.link_folder(folder)

    def link_folder(self, folder):
        folder = os.path.abspath(folder)
        linked = self.linked()
        output = self.w.settings.get("output_dir")
        if output and self.key(output) == self.key(folder):
            folder = output
        elif all(self.key(old) != self.key(folder) for old in linked):
            self.w.settings.store.setValue(_SETTING, [*linked, folder])
        else:
            folder = next(old for old in linked if self.key(old) == self.key(folder))
        self.rebuild(folder)
        self.scan()

    def unlink_folder(self):
        cur = self.folders.currentData()
        if not cur or not self.unlink.isEnabled():
            return
        self.w.settings.store.setValue(_SETTING, [x for x in self.linked() if self.key(x) != self.key(cur)])
        self.activate()

    def scan(self, *_):
        cur = self.folders.currentData()
        self.unlink.setEnabled(bool(cur) and cur != self.w.settings.get("output_dir"))
        if self.stop_scan is not None:
            self.stop_scan.set()
        ticket = self.stop_scan = Event()
        self.loaded_root = None
        self.preview_changed()
        self.model.setStringList([])
        if not cur:
            self.status.setText("画像が入っているフォルダを追加できます。")
            return
        root = Path(os.path.abspath(cur))
        self.status.setText("画像を探しています…")

        def done(got):
            if ticket.is_set():
                return
            if isinstance(got, BaseException):
                self.status.setText("フォルダを読み込めません。")
                return
            paths, errors = got
            self.loaded_root = root
            self.model.setStringList(paths)
            message = f"{len(paths)} 枚"
            if errors:
                message += f"。開けないフォルダ: {len(errors)} 件"
            self.status.setText(message)
        self.w.in_background(lambda: scan_images(root, ticket), done, "ライブラリーのフォルダを読む")

    def preview_changed(self, *_):
        self.preview_token = object()
        self.preview.setText("画像のプレビュー")
        self.preview_timer.stop()
        if self.loaded_root is not None and self.images.currentIndex().isValid():
            self.preview_timer.start(100)

    def load_preview(self):
        from PySide6.QtGui import QImageReader, QPixmap
        idx = self.images.currentIndex()
        if self.loaded_root is None or not idx.isValid():
            return
        path = self.loaded_root / self.proxy.data(idx)
        token = self.preview_token

        def work():
            reader = QImageReader(str(path))
            reader.setDecideFormatFromContent(True)
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(QSize(220, 140), Qt.KeepAspectRatio))
            return reader.read()

        def done(image):
            if token is not self.preview_token:
                return
            if isinstance(image, BaseException) or image.isNull():
                self.preview.setText("この画像を読み込めません")
            else:
                self.preview.setPixmap(QPixmap.fromImage(image).scaled(
                    self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.w.in_background(work, done, "ライブラリーの画像をプレビュー")

    def open_image(self, idx):
        if idx.isValid() and self.loaded_root is not None:
            relative = self.proxy.data(idx)
            self.w.open_path(str(self.loaded_root / relative))
