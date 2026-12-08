"""描いた案（A 案、B 案…）を並べて、採用する 1 枚を選ぶ窓。

Select モードで描くときと、Select モードで赤ペンの直しを頼んだときに出す。描き始めたらすぐに出し、案が 1 枚描けるたびに
その場に足す（全部描き終わるのを待たせない）。まだ描いていない案の場所には空の枠を置く。ほかの操作を止めない窓にして、
描いている途中でも、もう出ている案を採用できる。出来たかどうかを決めるのは利用者なので、
採用する・やり直す・どれも採用しないの 3 つを同じ窓で選べるようにする。
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout

ADOPT, CONTINUE, REDO, NONE = "adopt", "continue", "redo", "none"
MIN_TILE = 96      # 並べる絵の長い辺の下限（画素）。これより小さくなるときは巻いて見る（私の推測）
MAX_ICON = 640     # 並べる絵の元にする絵の長い辺。案は小さく描くので、これで足りる（私の推測）
LABEL_H = 26       # 絵の下の呼び名の高さ


def label(i: int) -> str:
    """案の呼び名。A 案、B 案…。26 枚を超えたら番号"""
    return f"{chr(65 + i)} 案" if i < 26 else f"{i + 1} 番の案"


class BigView(QLabel):
    """選んだ案を、窓の大きさに合わせて大きく見せる"""

    def __init__(self):
        super().__init__()
        self.image = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(200, 200)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)   # 絵の大きさで窓を押し広げない
        self.setAccessibleName("選んだ案")

    def show_image(self, image):
        self.image = image
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        if self.image is None or self.width() < 2 or self.height() < 2:
            return
        self.setPixmap(QPixmap.fromImage(self.image).scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))


class ProposalDialog(QDialog):
    """案を並べて 1 枚選ぶ。total は描く案の数。案は add で 1 枚ずつ足し、描き終えたら settle を呼ぶ。
    選ぶと chosen(どれ, 番号) を出して閉じる。choice は (ADOPT, 番号)・(REDO, None)・(NONE, None)"""
    chosen = Signal(str, object)

    def __init__(self, total: int, fix: bool = False, parent=None, on_preview=None):
        super().__init__(parent)
        self.setWindowTitle("案を選ぶ")
        self.setModal(False)   # 描いている間もキャンバスやほかの欄を触れるように、操作を止めない
        self.choice = (NONE, None)
        self.total, self.fix = max(1, int(total)), fix
        self.images: list[QImage] = []
        self.on_preview = on_preview
        self.settled = False
        self._closed = False
        self.ratio = 1.5   # 案の縦÷横。初めの案が届いたら、その絵に合わせる
        lay = QVBoxLayout(self)
        self.head = QLabel()
        lay.addWidget(self.head)
        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setSpacing(4)
        self.list.setMinimumWidth(MIN_TILE * 2 + 40)
        self.list.setAccessibleName("案の一覧")
        self.list.setToolTip("押すと右に大きく出ます（キャンバスにも出ます）。2 回押すと採用します")
        self.list.currentRowChanged.connect(self._picked)
        self.list.itemDoubleClicked.connect(lambda _it: self._close(ADOPT))
        body.addWidget(self.list, 2)
        side = QVBoxLayout()
        self.caption = QLabel()
        self.caption.setAlignment(Qt.AlignCenter)
        self.view = BigView()
        side.addWidget(self.caption)
        side.addWidget(self.view, 1)
        body.addLayout(side, 3)
        lay.addLayout(body, 1)
        row = QHBoxLayout()
        self.adopt = QPushButton("採用する")
        self.adopt.setToolTip("選んだ案を採用します。描いている途中でも採用でき、残りの案は描きません。"
                              "直したい所があれば、続けて赤ペンで囲んで指示を書けます")
        self.adopt.setEnabled(False)
        self.adopt.clicked.connect(lambda: self._close(ADOPT))
        self.continue_round = QPushButton("採用して次の案へ")
        self.continue_round.setToolTip("選んだ案を土台にして、同じ頼みの次の案を作ります")
        self.continue_round.setEnabled(False)
        self.continue_round.setVisible(not fix)
        self.continue_round.clicked.connect(lambda: self._close(CONTINUE))
        self.redo = QPushButton("やり直す")
        self.redo.setToolTip("どの案も採用せず、同じ頼みで新しい案を描きます（描いている途中なら、残りを止めて描き直します）")
        self.redo.clicked.connect(lambda: self._close(REDO))
        self.none = QPushButton("どれも採用しない")
        self.none.setToolTip("どの案も採用せずに閉じます。絵は元のままです（描いている途中なら、残りの案は描きません）")
        self.none.clicked.connect(lambda: self._close(NONE))
        for b in (self.adopt, self.continue_round, self.redo, self.none):
            b.setAutoDefault(False)   # Enter の押し間違いで採用しない（採用は、押すか案を 2 回押す）
        row.addWidget(self.adopt)
        row.addWidget(self.continue_round)
        row.addWidget(self.redo)
        row.addStretch(1)
        row.addWidget(self.none)
        lay.addLayout(row)
        for i in range(self.total):
            self.list.addItem(self._waiting(i))
        self._texts()
        pw, ph = (parent.width(), parent.height()) if parent is not None else (1200, 800)
        self.resize(max(640, min(1100, int(pw * 0.8))), max(440, min(760, int(ph * 0.8))))

    # ---- 案を足す ----
    def ready(self) -> int:
        """もう出ている案の数"""
        return len(self.images)

    def add(self, image) -> int:
        """描けた案を 1 枚足す。空の枠が絵に替わる。返すのは案の番号"""
        im = image if isinstance(image, QImage) else QImage(str(image))
        i = len(self.images)
        self.images.append(im)
        if i == 0 and im.width() > 0:
            self.ratio = im.height() / im.width()
        if i >= self.list.count():
            self.list.addItem(QListWidgetItem())
        it = self.list.item(i)
        pix = QPixmap.fromImage(im)
        if max(pix.width(), pix.height()) > MAX_ICON:
            pix = pix.scaled(MAX_ICON, MAX_ICON, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        it.setIcon(QIcon(pix))
        it.setText(label(i))
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._texts()
        self._fit()
        if self.list.currentRow() < 0:
            self.list.setCurrentRow(i)   # 初めの案はすぐ大きく見せる（押すまで何も出ない窓にしない）
        return i

    def settle(self):
        """描き終えた（止めた・落ちた回も）。まだ描いていない案の空の枠を外す"""
        self.settled = True
        while self.list.count() > len(self.images):
            self.list.takeItem(self.list.count() - 1)
        self._texts()
        self._fit()

    def _waiting(self, i: int) -> QListWidgetItem:
        it = QListWidgetItem()
        it.setFlags(Qt.NoItemFlags)   # まだ絵が無い枠は選べない
        return it

    def _frame(self, w: int, h: int) -> QPixmap:
        """まだ描いていない案の空の枠（点線）"""
        pix = QPixmap(max(8, w), max(8, h))
        pix.fill(Qt.transparent)
        q = QPainter(pix)
        c = QColor(self.palette().color(self.foregroundRole()))
        c.setAlpha(110)
        q.setPen(QPen(c, 2, Qt.DashLine))
        q.drawRoundedRect(3, 3, pix.width() - 6, pix.height() - 6, 6, 6)
        q.end()
        return pix

    def _texts(self):
        n, total = len(self.images), self.total
        for i in range(n, self.list.count()):
            # 次に描ける枠と、そのあとの枠を言い分ける（全部に「描いています」と出すと、どれが今の案か分からない）
            self.list.item(i).setText(f"描いています（{i + 1}/{total}）" if i == n else f"このあと描きます（{i + 1}/{total}）")
        what = "直した案" if self.fix else "描いた案"
        if self.settled or n >= total:
            self.head.setText(f"{what}から採用する 1 枚を選びます（{n} 案）")
        elif n:
            self.head.setText(f"案を描いています（{n + 1}/{total}）。もう出ている案は、待たずに採用できます")
        else:
            self.head.setText(f"案を描いています（1/{total}）。描けた案から順にここへ出ます")
        row = self.list.currentRow()
        if not 0 <= row < n:
            self.caption.setText("")
            if n == 0:
                self.view.setText(f"描いています（1/{total}）")

    # ---- 見せ方 ----
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    def _fit(self):
        """並べる絵を、一覧の広さに全部が収まるいちばん大きい大きさにする（窓を広げると絵も大きくなる）"""
        n = self.list.count()
        vp = self.list.viewport().size()
        if n == 0 or vp.width() < 20 or vp.height() < 20:
            return
        best = (0, 1)
        for cols in range(1, n + 1):
            rows = (n + cols - 1) // cols
            w = (vp.width() - 8) // cols - 12
            h = (vp.height() - 8) // rows - LABEL_H - 12
            tw = int(min(w, h / self.ratio))
            if tw > best[0]:
                best = (tw, cols)
        tw = max(int(MIN_TILE / max(1.0, self.ratio)), best[0])
        th = int(tw * self.ratio)
        self.list.setIconSize(QSize(tw, th))
        self.list.setGridSize(QSize(tw + 12, th + LABEL_H + 12))
        frame = None
        for i in range(len(self.images), n):
            frame = frame or QIcon(self._frame(tw, th))
            self.list.item(i).setIcon(frame)

    def _picked(self, row: int):
        ok = 0 <= row < len(self.images)
        self.adopt.setEnabled(ok)
        self.continue_round.setEnabled(ok)
        self.adopt.setText(f"{label(row)}を採用する" if ok else "採用する")
        if not ok:
            return
        self.caption.setText(label(row))
        self.view.show_image(self.images[row])
        if self.on_preview:
            self.on_preview(self.images[row])

    # ---- 選ぶ ----
    def _close(self, how: str):
        row = self.list.currentRow()
        adopting = how in (ADOPT, CONTINUE)
        if self._closed or (adopting and not 0 <= row < len(self.images)) or (self.fix and how == CONTINUE):
            return
        self._closed = True
        self.choice = (how, row if adopting else None)
        self.hide()
        self.chosen.emit(*self.choice)

    def dismiss(self):
        """何も選ばずに片付ける（窓の側が、次の絵を描き始めるときなどに呼ぶ）。chosen は出さない"""
        self._closed = True
        self.hide()
        self.deleteLater()

    def reject(self):
        """× や Esc で閉じたときは「どれも採用しない」と同じ"""
        self._close(NONE)

    def closeEvent(self, e):
        self._close(NONE)
        e.accept()
