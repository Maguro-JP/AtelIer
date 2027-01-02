"""ライブラリーの絵を見るだけの別の窓。

前はライブラリーで絵を開くとキャンバスに出していたので、描いている途中に確かめるだけでも
描いている絵が入れ替わり、作業の邪魔になり、描いている物と混ざる不具合の元にもなった。
この窓はキャンバス・レイヤー・履歴・作業の保存に何も触らない（窓が持つのは絵の道と読んだ絵だけ）。
キャンバスに出したいときだけ「キャンバスに置く」を押す（押したときに、渡された関数を呼ぶ）。
"""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QImage, QImageReader, QKeySequence, QNativeGestureEvent, QPainter, QPixmap,
                           QShortcut)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget
from atelier.ui.i18n import t as tr

ZOOMS = (0.1, 0.125, 0.25, 0.33, 0.5, 0.67, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0)
ZOOM_MIN = 0.02
ZOOM_MAX = 32.0
WHEEL_STEP = 1.2   # ホイール 1 目盛り（120）で掛ける倍率。タッチパッドの細かい量はその割合だけ掛ける
KEEP_VISIBLE = 48  # 動かしても、絵がこの画素だけは窓に残る（絵を見失わない）


def read_image(path: str) -> QImage:
    """見るための絵を読む。作業ファイルは見えているレイヤーを重ねた絵にする（どちらもファイルは書き換えない）"""
    from atelier.files import project_file as project
    if str(path).lower().endswith(project.READABLE):
        return project.preview(str(path))
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)   # 拡張子の無い・違う絵も中身で読む（フォルダのタブの絵）
    reader.setAutoTransform(True)
    return reader.read()




class ImageCanvas(QWidget):
    """絵を倍率と位置で描く面。一般の画像ビューアーと同じ操作にする。

    ホイールとピンチはカーソルの下の画素を動かさずに拡大・縮小し、ドラッグ（左・中ボタン、スペースを
    押しながら）で動かし、ダブルクリックで窓に合わせる表示と 100% を切り替える。
    前は QLabel に倍率ぶんの絵を作って貼っていたので、4096 角の絵を 8 倍にすると 3 万画素角の絵を
    毎回作って固まり、ホイールは Ctrl を押したときしか効かず、倍率の中心も左上に飛んでいた。
    ここでは見えている所だけを描く。拡大は画素が見えるように補間せず、縮小は半分ずつ滑らかに縮めた
    絵を先に作っておき（mip）、一番近い大きさから滑らかに描くので、大きな絵でも毎回の縮小をしない。
    """

    def __init__(self, viewer):
        super().__init__()
        self.viewer = viewer
        self.image = QImage()
        self.levels: list[QPixmap] = []   # levels[n] は 1/2^n の大きさ（必要になったときに作る）
        self.zoom = 1.0
        self.origin = QPointF(0, 0)   # 絵の左上が面のどこにあるか
        self.fit = True
        self.space = False
        self._drag = None   # (押した所, その時の origin)
        self.paint_count = 0
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WA_AcceptTouchEvents)
        self.grabGesture(Qt.PinchGesture)
        self.setCursor(Qt.OpenHandCursor)
        self.message = ""

    # ---- 絵 ----
    def set_image(self, image: QImage, message: str = ""):
        self.image = image
        self.levels = [QPixmap.fromImage(image)] if not image.isNull() else []
        self.message = message
        self.fit = True
        self.layout_fit()

    def level_for(self, zoom: float) -> tuple[QPixmap, float]:
        """zoom で描くのに使う絵とその縮尺。zoom 以上で一番小さい半分ずつの絵を選ぶ"""
        n = 0
        while zoom * 2 ** (n + 1) <= 1.0 + 1e-9 and min(self.image.width(), self.image.height()) >> (n + 1) >= 8:
            n += 1
        while len(self.levels) <= n:
            prev = self.levels[-1]
            self.levels.append(prev.scaled(max(1, prev.width() // 2), max(1, prev.height() // 2),
                                           Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        pm = self.levels[n]
        return pm, pm.width() / self.image.width()

    # ---- 倍率と位置 ----
    def fit_zoom(self) -> float:
        if self.image.isNull() or self.width() <= 0 or self.height() <= 0:
            return 1.0
        return max(ZOOM_MIN, min(self.width() / self.image.width(), self.height() / self.image.height(), 1.0))

    def center_image(self):
        # 画素の境目にそろえる（半画素ずれると 100% でも画素の幅がそろわない）
        self.origin = QPointF(round((self.width() - self.image.width() * self.zoom) / 2),
                              round((self.height() - self.image.height() * self.zoom) / 2))

    def layout_fit(self):
        if self.fit:
            self.zoom = self.fit_zoom()
            self.center_image()
        self.changed()

    def to_image(self, p: QPointF) -> QPointF:
        """面の点を絵の画素の座標にする"""
        return QPointF((p.x() - self.origin.x()) / self.zoom, (p.y() - self.origin.y()) / self.zoom)

    def zoom_at(self, zoom: float, at: QPointF | None = None):
        """at（面の点。無ければ真ん中）の下の画素を動かさずに倍率を変える"""
        if self.image.isNull():
            return
        at = QPointF(self.width() / 2, self.height() / 2) if at is None else QPointF(at)
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        ip = self.to_image(at)
        self.fit = False
        self.zoom = zoom
        self.origin = QPointF(at.x() - ip.x() * zoom, at.y() - ip.y() * zoom)
        self.clamp()
        self.changed()

    def clamp(self):
        """絵を窓の外へ見失わないよう、少しだけ残して止める（倍率の中心はずらさない）"""
        w, h = self.image.width() * self.zoom, self.image.height() * self.zoom
        kx, ky = min(KEEP_VISIBLE, w), min(KEEP_VISIBLE, h)
        x = min(max(self.origin.x(), kx - w), self.width() - kx)
        y = min(max(self.origin.y(), ky - h), self.height() - ky)
        self.origin = QPointF(x, y)

    def pan(self, dx: float, dy: float):
        self.fit = False
        self.origin += QPointF(dx, dy)
        self.clamp()
        self.changed()

    def changed(self):
        self.update()
        self.viewer.zoom_changed()

    # ---- 描く ----
    def paintEvent(self, event):
        self.paint_count += 1
        p = QPainter(self)
        p.fillRect(self.rect(), self.palette().color(self.backgroundRole()).darker(115))
        if self.image.isNull():
            if self.message:
                p.setPen(self.palette().color(self.foregroundRole()))
                p.drawText(self.rect(), Qt.AlignCenter, tr(self.message))
            return
        pm, scale = self.level_for(self.zoom)
        target = QRectF(self.origin.x(), self.origin.y(), self.image.width() * self.zoom,
                        self.image.height() * self.zoom)
        visible = target.intersected(QRectF(event.rect()))
        if not visible.isEmpty():
            # 見えている所だけを、画素の境目にそろえて絵から切り出し、倍率の変換を掛けて描く。
            # 4096 角の 8 倍でも描く量は窓の大きさだけで、画素の位置は to_image と 1 対 1 に合う
            k = scale / self.zoom
            x0 = max(0, math.floor((visible.left() - target.x()) * k))
            y0 = max(0, math.floor((visible.top() - target.y()) * k))
            x1 = min(pm.width(), math.ceil((visible.right() - target.x()) * k))
            y1 = min(pm.height(), math.ceil((visible.bottom() - target.y()) * k))
            p.save()
            p.setClipRect(visible)
            p.translate(self.origin)
            p.scale(1 / k, 1 / k)
            p.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom < 1.0 - 1e-9)
            p.drawPixmap(QPointF(x0, y0), pm, QRectF(x0, y0, x1 - x0, y1 - y0))
            p.restore()
        # 今の倍率を窓の右下の隅に出す
        text = f"{round(self.zoom * 100)}%"
        fm = p.fontMetrics()
        box = QRectF(0, 0, fm.horizontalAdvance(text) + 12, fm.height() + 6)
        box.moveBottomRight(QPointF(self.width() - 6, self.height() - 6))
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 140))
        p.drawRoundedRect(box, 4, 4)
        p.setPen(QColor(255, 255, 255))
        p.drawText(box, Qt.AlignCenter, text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fit:
            self.layout_fit()
        elif not self.image.isNull():
            # 合わせる表示でないときは、窓の真ん中にあった画素を真ん中に保つ
            old = event.oldSize()
            if old.width() > 0 and old.height() > 0:
                self.origin += QPointF((self.width() - old.width()) / 2, (self.height() - old.height()) / 2)
            self.clamp()
            self.changed()

    # ---- マウス・ホイール・ピンチ ----
    def wheelEvent(self, event):
        d = event.angleDelta().y() or event.angleDelta().x()
        if not d:
            d = event.pixelDelta().y()
        if d and not self.image.isNull():
            self.zoom_at(self.zoom * WHEEL_STEP ** (d / 120), event.position())
        event.accept()

    def mousePressEvent(self, event):
        if event.button() in (Qt.LeftButton, Qt.MiddleButton):
            self._drag = (event.position(), QPointF(self.origin))
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            start, origin = self._drag
            self.fit = False
            self.origin = origin + (event.position() - start)
            self.clamp()
            self.changed()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag is not None and event.button() in (Qt.LeftButton, Qt.MiddleButton):
            self._drag = None
            self.setCursor(Qt.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and not self.image.isNull():
            self.toggle_at(event.position())
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space:
            self.space = True   # スペースを押しながらのドラッグで動かす（手のひら）
            if self._drag is None:
                self.setCursor(Qt.OpenHandCursor)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self.space = False
            event.accept()
            return
        super().keyReleaseEvent(event)

    def event(self, event):
        t = event.type()
        if t == QEvent.NativeGesture and isinstance(event, QNativeGestureEvent):
            # タッチパッドやペンタブのピンチ（macOS・Windows の精密タッチパッド）。value は前からの増え分
            if event.gestureType() == Qt.ZoomNativeGesture:
                self.zoom_at(self.zoom * (1.0 + event.value()), event.position())
                return True
            if event.gestureType() == Qt.SmartZoomNativeGesture:
                self.toggle_at(event.position())
                return True
        if t == QEvent.Gesture:
            pinch = event.gesture(Qt.PinchGesture)
            if pinch is not None:
                factor = pinch.scaleFactor()
                if factor > 0 and abs(factor - 1.0) > 1e-6:
                    at = self.mapFromGlobal(pinch.centerPoint().toPoint())
                    self.zoom_at(self.zoom * factor, QPointF(at))
                event.accept(pinch)
                return True
        return super().event(event)

    def toggle_at(self, at: QPointF):
        """窓に合わせる表示と 100% を切り替える。100% は押した所の下の画素を動かさない"""
        if self.image.isNull():
            return
        if self.fit or abs(self.zoom - 1.0) > 1e-6:
            self.zoom_at(1.0, at)
        else:
            self.fit = True
            self.layout_fit()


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
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        bar = QHBoxLayout()
        bar.setSpacing(2)

        def button(text, tip, slot, *keys):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip + (f"（{QKeySequence(keys[0]).toString(QKeySequence.NativeText)}）" if keys else ""))
            b.setAccessibleName(tip)
            b.setAutoRaise(True)
            b.clicked.connect(slot)
            bar.addWidget(b)
            for key in keys:
                QShortcut(QKeySequence(key), self, slot)
            return b
        self.prev_button = button("◀", "前の絵", self.prev, Qt.Key_Left)
        self.next_button = button("▶", "次の絵", self.next, Qt.Key_Right)
        bar.addSpacing(8)
        # テンキーの + - 0 1 でも効くように、同じ働きのキーを並べて登録する
        self.out_button = button("－", "縮小", self.zoom_out, Qt.Key_Minus, Qt.KeypadModifier | Qt.Key_Minus)
        self.in_button = button("＋", "拡大", self.zoom_in, Qt.Key_Plus, Qt.Key_Equal,
                                Qt.KeypadModifier | Qt.Key_Plus)
        self.fit_button = button("全体", "窓に合わせて全体を見る", self.fit_window, Qt.Key_0,
                                 Qt.KeypadModifier | Qt.Key_0)
        self.actual_button = button("1:1", "元の大きさ（100%）で見る", self.actual, Qt.Key_1,
                                    Qt.KeypadModifier | Qt.Key_1)
        self.zoom_label = QLabel()
        self.zoom_label.setToolTip("今の倍率。ホイールかピンチでカーソルの所を拡大・縮小、ドラッグで動かす、"
                                   "ダブルクリックで全体と 100% を切り替え")
        bar.addWidget(self.zoom_label)
        bar.addStretch(1)
        self.place_button = button("キャンバスに置く", "この絵をキャンバスに開きます。今の絵は元に戻すで戻せます", self.place_current)
        self.close_button = button("閉じる", "見る窓を閉じます", self.close, Qt.Key_Escape)
        lay.addLayout(bar)
        self.canvas = ImageCanvas(self)
        lay.addWidget(self.canvas, 1)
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
        self.show()
        self._load()
        self.raise_()
        self.activateWindow()
        self.canvas.setFocus()

    def current(self) -> str:
        return self.paths[self.index] if self.paths else ""

    def _load(self):
        path = self.current()
        self.image = read_image(path) if path else QImage()
        name = Path(path).name if path else ""
        if self.image.isNull():
            self.status.setText(name)
        else:
            self.status.setText(f"{name}　{self.image.width()}×{self.image.height()}　"
                                f"{self.index + 1}/{len(self.paths)}")
        self.setWindowTitle(f"{name} - 見る" if name else "見る")
        many = len(self.paths) > 1
        self.prev_button.setEnabled(many)
        self.next_button.setEnabled(many)
        self.place_button.setEnabled(self.place is not None and not self.image.isNull())
        self.canvas.set_image(self.image, "この絵を読み込めません" if path and self.image.isNull() else "")

    # ---- 倍率 ----
    @property
    def zoom(self) -> float:
        return self.canvas.zoom

    @property
    def fit(self) -> bool:
        return self.canvas.fit

    def zoom_changed(self):
        self.zoom_label.setText("" if self.image.isNull() else f"{round(self.zoom * 100)}%")

    def set_zoom(self, zoom: float):
        self.canvas.zoom_at(zoom)

    def zoom_in(self):
        self.set_zoom(next((z for z in ZOOMS if z > self.zoom + 1e-6), max(self.zoom, ZOOMS[-1])))

    def zoom_out(self):
        self.set_zoom(next((z for z in reversed(ZOOMS) if z < self.zoom - 1e-6), min(self.zoom, ZOOMS[0])))

    def fit_window(self):
        self.canvas.fit = True
        self.canvas.layout_fit()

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


def viewer_of(window) -> ImageViewer:
    """窓に 1 つだけの見る窓（作品・資料・フォルダのタブで使い回す。閉じても作り直さない）"""
    v = getattr(window, "library_viewer", None)
    if v is None:
        v = ImageViewer(window)
        window.library_viewer = v
    return v
