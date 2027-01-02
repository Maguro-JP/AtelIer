"""手元の絵を 1 枚選び、工程ごとの絵を描く順に並べて見る窓（AtelIer Dev）。「キャンバスに描く」を押すと、その工程を
窓の筆で最後まで描く（brush）。押すまではキャンバスに触らない。

作るのに数分かかるので裏のスレッドで作り、今作っている工程と経った秒を出す。窓を閉じるか「止める」を押すと、次の区切りで終わる。
"""
from __future__ import annotations

import logging
import threading
import time

from PIL import Image, ImageOps
from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout)

LONGEST = 1536        # これより長い辺の絵は、この長さに縮めてから作る（作る秒は画素の数に比べて延びる。私の推測）
THUMB = QSize(80, 116)  # 11 工程が初めの窓の幅に全部並ぶ大きさ


class _Stopped(Exception):
    pass


class _Bridge(QObject):
    step = Signal(int, str)            # 何回目か、作り始めた工程
    done = Signal(int, object, object)   # 何回目か、Stage の列（失敗は None）、欠けた物の列


class _View(QGraphicsView):
    """絵を窓に合わせて見せる。ホイールで拡大し、つかんで動かせる"""

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setToolTip("ホイールで拡大・縮小します。拡大したままほかの工程を選ぶと、同じ所を見比べられます")
        self.item = self.scene().addPixmap(QPixmap())
        self.fitted = True

    def put(self, pixmap, width=0):
        """width は元の絵の幅。線の工程の絵は元の絵より細かいので、拡大したまま工程を変えても同じ所が見えるように縮めて置く"""
        self.item.setPixmap(pixmap)
        self.item.setScale(width / pixmap.width() if width and pixmap.width() else 1.0)
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().setSceneRect(self.item.sceneBoundingRect())
        self.fit()

    def fit(self):
        if self.fitted:
            self.fitInView(self.item, Qt.KeepAspectRatio)

    def wheelEvent(self, event):
        self.fitted = False
        way = 1.25 if event.angleDelta().y() > 0 else 0.8
        self.scale(way, way)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


def _pixmap(image):
    image = image.convert("RGB")
    return QPixmap.fromImage(QImage(image.tobytes(), image.width, image.height, image.width * 3, QImage.Format_RGB888))


class StagesWindow(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("新しい Pro（Dev）")
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.stages: list = []
        self._turn = 0                 # 止めたあとに届いた古い結果を捨てるための番号
        self._stop = threading.Event()
        self._worker = None
        self._last = None              # 最後に始めたスレッド。止めた後も、次の区切りまで動いている
        self._doing, self._since = "", 0.0   # 今している事と、始めた時刻
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self._tell)
        self.bridge = _Bridge(self)
        self.bridge.step.connect(self._on_step)
        self.bridge.done.connect(self._on_done)

        self.pick = QPushButton("絵を選ぶ…")
        self.pick.setToolTip(f"手元の絵を 1 枚選びます。選ぶとすぐに工程の絵を作り始めます（数分かかります。今の工程と経った秒は下に出ます）。長い辺が {LONGEST} を超える絵は縮めて作ります")
        self.pick.clicked.connect(self.choose)
        self.halt = QPushButton("止める")
        self.halt.setToolTip("作るのを止めます")
        self.halt.clicked.connect(self.stop)
        self.paint = QPushButton("キャンバスに描く")
        self.paint.setToolTip("今の絵の作業を残してから新しいキャンバスを開き、構図ラフから仕上げまでを筆で描きます。"
                              "描いている間はこの窓を閉じてもかまいません。止めるときは本体の「止める」を押します。元に戻す 1 回で前の絵に戻ります")
        self.paint.clicked.connect(self.draw)
        self.more = QPushButton("続きを描く")
        self.more.setToolTip("止めた工程と、描ききれなかった工程を描きます。描いた所は消しません。"
                             "ロックしたり隠したりしたレイヤーは、先に外すか出してください")
        self.more.clicked.connect(self.go_on)
        self.whole = QPushButton("全体を見る")
        self.whole.setToolTip("拡大をやめて、絵の全体を窓に合わせます")
        self.whole.clicked.connect(self._whole)
        self.state = QLabel("絵を 1 枚選ぶと、構図ラフから仕上げまでが順に並びます")
        self.state.setWordWrap(True)
        self.view = _View()
        self.strip = QListWidget()
        self.strip.setViewMode(QListWidget.IconMode)
        self.strip.setFlow(QListWidget.LeftToRight)
        self.strip.setWrapping(False)
        self.strip.setMovement(QListWidget.Static)
        self.strip.setIconSize(THUMB)
        self.strip.setFixedHeight(THUMB.height() + 62)
        self.strip.setToolTip("描く順の工程です。押すと上に大きく出ます（左右の矢印のキーでも進みます）")
        self.strip.currentRowChanged.connect(self._show)

        top = QHBoxLayout()
        top.addWidget(self.pick)
        top.addWidget(self.halt)
        top.addWidget(self.paint)
        top.addWidget(self.more)
        top.addStretch(1)
        top.addWidget(self.whole)
        box = QVBoxLayout(self)
        box.addLayout(top)
        box.addWidget(self.state)   # 文が 2 行になっても切れないよう、ボタンとは別の行に置く
        box.addWidget(self.view, 1)
        box.addWidget(self.strip)
        self.resize(1000, 860)
        self._buttons()

    def _buttons(self):
        busy = self._worker is not None
        self.pick.setEnabled(not busy)
        self.halt.setVisible(busy)
        self.whole.setEnabled(bool(self.stages))
        self.paint.setEnabled(bool(self.stages) and not busy)
        run = getattr(self.parent(), "_dev_pro_run", None)
        self.more.setVisible(run is not None and run.can_go_on())

    def choose(self):
        path, _kind = QFileDialog.getOpenFileName(self, "絵を選ぶ", "", "絵 (*.png *.jpg *.jpeg *.webp *.bmp)")
        if path:
            self.start(path)

    def start(self, path):
        """path の絵から作り始める。読めない絵なら、訳を出して前の絵を残す"""
        try:
            with Image.open(path) as f:
                picture = ImageOps.exif_transpose(f).convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError) as e:
            self.state.setText(f"この絵は開けませんでした（{e}）")
            return
        paper = Image.new("RGBA", picture.size, "white")   # 透明な所は白い紙
        paper.alpha_composite(picture)
        picture = paper.convert("RGB")
        picture.thumbnail((LONGEST, LONGEST), Image.LANCZOS)
        self._turn += 1
        self._stop = threading.Event()
        self._worker = self._last = threading.Thread(target=self._make, args=(self._turn, picture, self._stop, self._last), daemon=True)
        self._clear()   # 前の絵の工程を、今の絵の物と読み違えないように片づける
        self._doing, self._since = "絵の中の人物と手足を読んでいます", time.monotonic()
        self._tell()
        self.tick.start()
        self._worker.start()
        self._buttons()

    def _make(self, turn, picture, stopped, before):
        def stop():
            if stopped.is_set():
                raise _Stopped
        try:
            from atelier.dev.pro_flow import read_parts, stages
            if before is not None:   # 止めた絵の計算と並べて回すと、どちらも遅くなる
                before.join()
            stop()
            parts = read_parts.read(picture, stop, lambda what: self.bridge.step.emit(turn, f"絵の中の{what}を読んでいます"))
            stop()
            got = stages.build(picture, points=parts.points, labels=parts.labels, boxes=parts.boxes,
                               person=bool(parts.person), stop=stop, lacking=parts.lacking,
                               say=lambda name: self.bridge.step.emit(turn, name))
            self.bridge.done.emit(turn, got, parts.lacking)
        except _Stopped:
            pass
        except Exception:   # noqa: BLE001  裏のスレッドの失敗は、記録に残して画面に出す
            logging.getLogger(__name__).exception("工程の絵を作れませんでした")
            self.bridge.done.emit(turn, None, None)

    def _on_step(self, turn, name):
        if turn == self._turn:
            from atelier.ai import pro_design
            names = [p.name for p in pro_design.PHASES]
            self._doing = f"{name}を作っています（{names.index(name) + 1}／{len(names)}）" if name in names else name
            self._tell()

    def _tell(self):
        self.state.setText(f"{self._doing}  {int(time.monotonic() - self._since)} 秒")

    def _clear(self):
        self.stages = []
        self.strip.clear()
        self.view.put(QPixmap())

    def _on_done(self, turn, stages, note):
        if turn != self._turn:
            return
        self._worker = None
        self.tick.stop()
        if stages is None:
            self.state.setText("この絵からは工程の絵を作れませんでした。ほかの絵を選んでください（訳は記録に残しました）")
            self._buttons()
            return
        self.stages = stages
        self.strip.clear()
        for k, stage in enumerate(stages, 1):
            pixmap = _pixmap(stage.seen)
            empty = stage.image.getextrema()[3][1] == 0
            item = QListWidgetItem(QIcon(pixmap.scaled(THUMB, Qt.KeepAspectRatio, Qt.SmoothTransformation)),
                                   f"{k}. {stage.name}" + ("\n（描く所なし）" if empty else ""))
            self.strip.addItem(item)
        self.view.fitted = True
        self.strip.setCurrentRow(len(stages) - 1)
        self.state.setText(f"{len(stages)} 工程ができました" + (f"（読めない所があり、{'・'.join(note)}はありません）" if note else ""))
        self._buttons()

    def draw(self):
        """並べた工程を、本体のキャンバスに筆で描き始める"""
        from atelier.dev.pro_flow import brush
        if brush.busy(self.parent()):
            self.state.setText("本体で絵を描いている途中です。描き終わるか止めてから、もう一度押してください")
            return
        if brush.draw(self.parent(), self.stages, self._drawn) is not None:
            self.state.setText("本体のキャンバスに描いています")
        self._buttons()

    def go_on(self):
        """止めた工程と、描ききれなかった工程を描く"""
        from atelier.dev.pro_flow import brush
        if brush.go_on(self.parent()) is None:
            self.state.setText("続きを描けません。描いたレイヤーがキャンバスに無いか、本体で絵を描いている途中です")
        else:
            self.state.setText("本体のキャンバスに続きを描いています")
        self._buttons()

    def _drawn(self, run, stopped):
        """描き終えた・止めた。元の絵と違いの残った所があれば数を出し、工程ごとの数はツールチップに出す"""
        if stopped:
            text = "描くのを止めました。描いた所まではキャンバスに残っています"
        else:
            # 終わりの工程の行き先が、元の絵そのもの（続きで下描きだけを描いたときは、終わりの工程が記録の最後に無い）
            end = next((r.get("spots") for r in run.report if r["name"] == run.stages[-1].name), None)
            text = "最後まで描きました" + (f"。元の絵と色の違う所が {len(end)} か所残っています" if end else "")
        short = run.unfinished()
        if short:
            text = text.replace("最後まで描きました", "描き終わりました") + f"。描ききれなかった工程: {'・'.join(short)}"
        self.state.setText(text)
        self.state.setToolTip("\n".join([f"{name}: {why}" for name, why in short.items()]
                                        + [f"{name}: 違いの残った所 {spots} か所（{px} 画素）" for name, spots, px in run.left()]))
        self.parent().statusBar().showMessage(text, 10000)
        self._buttons()

    def _show(self, row):
        if 0 <= row < len(self.stages):
            self.view.put(_pixmap(self.stages[row].seen), self.stages[row].image.width)

    def _whole(self):
        self.view.fitted = True
        self.view.fit()

    def stop(self):
        self._stop.set()
        self._turn += 1
        self.tick.stop()
        if self._worker is not None:
            self._worker = None
            self.state.setText("止めました")
        self._buttons()

    def shut(self):
        self.stop()
        self.hide()

    def reject(self):   # Esc
        self.shut()

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)
