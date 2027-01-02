"""Read actual images from linked folders, without importing or moving files."""
from __future__ import annotations

import os
from pathlib import Path
from threading import Event

from PySide6.QtCore import QSize, QSortFilterProxyModel, QStringListModel, Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit,
                               QListView, QPushButton, QVBoxLayout, QWidget)

_SETTING = "library_linked_image_folders"


def linked_folders(store) -> list[str]:
    """登録したフォルダ。設定の窓の「保存」で足し外しする（欄には設定を並べない）"""
    value = store.value(_SETTING, [])
    if isinstance(value, str):
        value = [value]
    return [x for x in value if isinstance(x, str) and x] if isinstance(value, (list, tuple)) else []


def save_linked(store, folders) -> None:
    keep, seen = [], set()
    for f in folders:
        k = os.path.normcase(os.path.abspath(f))
        if f and k not in seen:
            seen.add(k)
            keep.append(f)
    store.setValue(_SETTING, keep)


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
        self.folders.setToolTip("見るフォルダー。フォルダーの足し外しは、欄の見出しの歯車（設定の「保存」）で行います")
        refresh = QPushButton("更新")
        refresh.setToolTip("フォルダーの中の画像を読み直します")
        refresh.clicked.connect(self.scan)
        line.addWidget(refresh)
        lay.addLayout(line)
        search = QLineEdit()
        search.setPlaceholderText("ファイル名・フォルダー名で絞り込む")
        lay.addWidget(search)
        self.model = QStringListModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        search.textChanged.connect(self.proxy.setFilterFixedString)
        self.images = QListView()
        self.images.setUniformItemSizes(True)
        self.images.setModel(self.proxy)
        # ダブルクリックは見る窓で見るだけ（キャンバスに出すと描いている途中の絵が入れ替わった）。置くのは右クリックから
        self.images.doubleClicked.connect(self.open_image)
        self.images.setContextMenuPolicy(Qt.CustomContextMenu)
        self.images.customContextMenuRequested.connect(self.image_menu)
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
        self.status = QLabel("フォルダー内の画像をコピーせず表示します。")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        open_btn = QPushButton("見る")
        open_btn.setToolTip("選んだ画像を別の窓で見ます。キャンバスには触りません。キャンバスに出すときは右クリックの「キャンバスに置く」です")
        open_btn.clicked.connect(lambda: self.open_image(self.images.currentIndex()))
        lay.addWidget(open_btn)
        self.folders.currentIndexChanged.connect(self.scan)
        self.rebuild()

    def linked(self):
        return linked_folders(self.w.settings.store)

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

    def activate(self):
        self.rebuild()
        self.scan()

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

    def scan(self, *_):
        cur = self.folders.currentData()
        if self.stop_scan is not None:
            self.stop_scan.set()
        ticket = self.stop_scan = Event()
        self.loaded_root = None
        self.preview_changed()
        self.model.setStringList([])
        if not cur:
            self.status.setText("欄の見出しの歯車（設定の「保存」）で、画像が入っているフォルダーを追加できます。")
            return
        root = Path(os.path.abspath(cur))
        self.status.setText("画像を探しています…")

        def done(got):
            if ticket.is_set():
                return
            if isinstance(got, BaseException):
                self.status.setText("フォルダーを読み込めません。")
                return
            paths, errors = got
            self.loaded_root = root
            self.model.setStringList(paths)
            message = f"{len(paths)} 枚"
            if errors:
                message += f"。開けないフォルダー: {len(errors)} 件"
            self.status.setText(message)
        self.w.in_background(lambda: scan_images(root, ticket), done, "ライブラリーのフォルダーを読む")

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
        """見る窓で見る（キャンバス・レイヤー・履歴には触らない）。前と次は、絞り込んだ今の並びで動く"""
        if not (idx.isValid() and self.loaded_root is not None):
            return None
        paths = [str(self.loaded_root / self.proxy.data(self.proxy.index(r, 0))) for r in range(self.proxy.rowCount())]
        from atelier.panels.image_viewer import viewer_of
        v = viewer_of(self.w)
        v.show_paths(paths, idx.row(), self.w.open_path)
        return v

    def place_image(self, idx):
        """キャンバスに置く（利用者が選んだときだけ）"""
        if idx.isValid() and self.loaded_root is not None:
            self.w.open_path(str(self.loaded_root / self.proxy.data(idx)))

    def image_menu(self, pos, run: bool = True):
        idx = self.images.indexAt(pos)
        if not idx.isValid():
            return None
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.setToolTipsVisible(True)
        m.addAction("見る", lambda: self.open_image(idx)).setToolTip("別の窓で見ます。キャンバスには触りません")
        m.addAction("キャンバスに置く", lambda: self.place_image(idx)).setToolTip(
            "この画像をキャンバスに開きます。今の絵は元に戻すで戻せます")
        if not run:
            return m
        from atelier.app.main_window import exec_once
        exec_once(m, self.images.viewport().mapToGlobal(pos))
        return None
