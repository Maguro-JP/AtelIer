"""ライブラリーの絵を見るだけの別の窓。

前はライブラリーで絵を開くとキャンバスに出していたので、描いている途中に確かめるだけでも
描いている絵が入れ替わり、作業の邪魔になり、描いている物と混ざる不具合の元にもなった。
この窓はキャンバス・レイヤー・履歴・作業の保存に何も触らない（窓が持つのは絵の道と読んだ絵だけ）。
キャンバスに出したいときだけ「キャンバスに置く」を押す（押したときに、渡された関数を呼ぶ）。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QImage, QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

ZOOMS = (0.1, 0.125, 0.25, 0.33, 0.5, 0.67, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0)


def read_image(path: str) -> QImage:
    """見るための絵を読む。作業ファイルは見えているレイヤーを重ねた絵にする（どちらもファイルは書き換えない）"""
    from atelier.files import project_file as project
    if str(path).lower().endswith(project.READABLE):
        return project.preview(str(path))
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)   # 拡張子の無い・違う絵も中身で読む（フォルダのタブの絵）
    reader.setAutoTransform(True)
    return reader.read()


class ImageViewer(QWidget):
    """見るだけの窓。拡大・縮小、前と次の絵、キャンバスに置く、閉じる"""

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window)
        self.setObjectName("library_viewer")
        self.setAttribute(Qt.WA_DeleteOnClose, False)   # 閉じても作り直さずに使い回す
        self.paths: list[str] = []
        self.index = 0
        self.place = None   # キャンバスに置く関数（道を 1 つ受ける）
        self.image = QImage()
        self.zoom = 1.0
        self.fit = True   # 窓に合わせて縮める（利用者が倍率を選んだら外す）
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        bar = QHBoxLayout()
        bar.setSpacing(2)

        def button(text, tip, slot, key=None):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip + (f"（{QKeySequence(key).toString(QKeySequence.NativeText)}）" if key else ""))
            b.setAccessibleName(tip)
            b.setAutoRaise(True)
            b.clicked.connect(slot)
            bar.addWidget(b)
            if key:
                QShortcut(QKeySequence(key), self, slot)
            return b
        self.prev_button = button("◀", "前の絵", self.prev, Qt.Key_Left)
        self.next_button = button("▶", "次の絵", self.next, Qt.Key_Right)
        bar.addSpacing(8)
        self.out_button = button("－", "縮小", self.zoom_out, Qt.Key_Minus)
        self.in_button = button("＋", "拡大", self.zoom_in, Qt.Key_Plus)
        QShortcut(QKeySequence(Qt.Key_Equal), self, self.zoom_in)
        self.fit_button = button("全体", "窓に合わせて全体を見る", self.fit_window, Qt.Key_0)
        self.actual_button = button("1:1", "元の大きさ（100%）で見る", self.actual, Qt.Key_1)
        self.zoom_label = QLabel()
        self.zoom_label.setToolTip("今の倍率")
        bar.addWidget(self.zoom_label)
        bar.addStretch(1)
        self.place_button = button("キャンバスに置く", "この絵をキャンバスに開きます。今の絵は元に戻すで戻せます", self.place_current)
        self.close_button = button("閉じる", "見る窓を閉じます", self.close, Qt.Key_Escape)
        lay.addLayout(bar)
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setWidgetResizable(False)
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.scroll.setWidget(self.view)
        self.scroll.viewport().installEventFilter(self)
        lay.addWidget(self.scroll, 1)
        self.status = QLabel()
        self.status.setStyleSheet("color: palette(mid);")
        lay.addWidget(self.status)
        self.resize(720, 820)

    # ---- 開く ----
    def show_paths(self, paths, index: int = 0, place=None):
        """paths の index 番目を見せる。前と次はこの並びで動く"""
        self.paths = [str(p) for p in paths]
        self.place = place
        self.index = max(0, min(index, len(self.paths) - 1)) if self.paths else 0
        self.fit = True
        self._load()
        self.show()
        self.raise_()
        self.activateWindow()

    def current(self) -> str:
        return self.paths[self.index] if self.paths else ""

    def _load(self):
        path = self.current()
        self.image = read_image(path) if path else QImage()
        name = Path(path).name if path else ""
        if self.image.isNull():
            self.view.setPixmap(QPixmap())
            self.view.setText("この絵を読み込めません" if path else "")
            self.view.resize(self.scroll.viewport().size())
            self.status.setText(name)
        else:
            self.view.setText("")
            self.status.setText(f"{name}　{self.image.width()}×{self.image.height()}　"
                                f"{self.index + 1}/{len(self.paths)}")
        self.setWindowTitle(f"{name} - 見る" if name else "見る")
        many = len(self.paths) > 1
        self.prev_button.setEnabled(many)
        self.next_button.setEnabled(many)
        self.place_button.setEnabled(self.place is not None and not self.image.isNull())
        self._render()

    # ---- 倍率 ----
    def _fit_zoom(self) -> float:
        if self.image.isNull():
            return 1.0
        area = self.scroll.viewport().size()
        return max(0.02, min(area.width() / self.image.width(), area.height() / self.image.height(), 1.0))

    def _render(self):
        if self.image.isNull():
            self.zoom_label.setText("")
            return
        if self.fit:
            self.zoom = self._fit_zoom()
        w = max(1, round(self.image.width() * self.zoom))
        h = max(1, round(self.image.height() * self.zoom))
        mode = Qt.SmoothTransformation if self.zoom < 1 else Qt.FastTransformation   # 拡大は画素が見えるように
        pm = QPixmap.fromImage(self.image.scaled(w, h, Qt.IgnoreAspectRatio, mode))
        self.view.setPixmap(pm)
        self.view.resize(pm.size())
        self.zoom_label.setText(f"{round(self.zoom * 100)}%")

    def set_zoom(self, zoom: float):
        self.fit = False
        self.zoom = max(ZOOMS[0], min(ZOOMS[-1], zoom))
        self._render()

    def zoom_in(self):
        self.set_zoom(next((z for z in ZOOMS if z > self.zoom + 1e-6), ZOOMS[-1]))

    def zoom_out(self):
        self.set_zoom(next((z for z in reversed(ZOOMS) if z < self.zoom - 1e-6), ZOOMS[0]))

    def fit_window(self):
        self.fit = True
        self._render()

    def actual(self):
        self.set_zoom(1.0)

    # ---- 前と次 ----
    def next(self):
        if len(self.paths) > 1:
            self.index = (self.index + 1) % len(self.paths)
            self._load()

    def prev(self):
        if len(self.paths) > 1:
            self.index = (self.index - 1) % len(self.paths)
            self._load()

    def place_current(self):
        """利用者が選んだときだけ、キャンバスに置く"""
        if self.place is not None and self.current():
            self.place(self.current())

    # ---- 窓の出来事 ----
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fit:
            self._render()

    def eventFilter(self, obj, event):
        # Ctrl とホイールで拡大・縮小（ホイールだけは絵を流す）。絵の上のホイールはスクロールの欄が先に受けるので、ここで先に見る
        if obj is self.scroll.viewport() and event.type() == QEvent.Wheel and event.modifiers() & Qt.ControlModifier:
            (self.zoom_in if event.angleDelta().y() > 0 else self.zoom_out)()
            return True
        return super().eventFilter(obj, event)


def viewer_of(window) -> ImageViewer:
    """窓に 1 つだけの見る窓（作品・資料・フォルダのタブで使い回す。閉じても作り直さない）"""
    v = getattr(window, "library_viewer", None)
    if v is None:
        v = ImageViewer(window)
        window.library_viewer = v
    return v
