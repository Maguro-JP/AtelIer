"""描いた案（A 案、B 案…）を並べて、採用する 1 枚を選ぶ窓。

AI モードで 2 枚以上を頼んだときと、赤ペンの直しを 2 枚以上で頼んだときに出す。前は 1 枚目だけをキャンバスに置き、
ほかの枚は履歴から探して押す形で、比べて選びにくかった。出来たかどうかを決めるのは利用者なので、
採用する・やり直す・どれも採用しないの 3 つを同じ窓で選べるようにする。
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

ADOPT, REDO, NONE = "adopt", "redo", "none"
THUMB = 260   # 案の絵の長い辺（画素）。4 枚を横に並べて窓に収まる大きさ（私の推測）


def label(i: int) -> str:
    """案の呼び名。A 案、B 案…。26 枚を超えたら番号"""
    return f"{chr(65 + i)} 案" if i < 26 else f"{i + 1} 番の案"


class ProposalDialog(QDialog):
    """案を並べて 1 枚選ぶ。choice は (ADOPT, 番号)・(REDO, None)・(NONE, None)"""

    def __init__(self, images, fix: bool = False, parent=None, on_preview=None):
        super().__init__(parent)
        self.setWindowTitle("案を選ぶ")
        self.choice = (NONE, None)
        self.images = [im if isinstance(im, QImage) else QImage(str(im)) for im in images]
        self.on_preview = on_preview
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("直した案から採用する 1 枚を選びます" if fix else "描いた案から採用する 1 枚を選びます"))
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setSpacing(8)
        self.list.setAccessibleName("案の一覧")
        self.list.setToolTip("押すとキャンバスに大きく出ます。2 回押すと採用します")
        wide = 1
        for i, im in enumerate(self.images):
            pix = QPixmap.fromImage(im).scaled(THUMB, THUMB, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            wide = max(wide, pix.width())
            self.list.addItem(QListWidgetItem(QIcon(pix), label(i)))
        self.list.currentRowChanged.connect(self._picked)
        self.list.itemDoubleClicked.connect(lambda _it: self._close(ADOPT))
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.adopt = QPushButton("採用する")
        self.adopt.setToolTip("選んだ案を採用します。直したい所があれば、続けて赤ペンで囲んで指示を書けます")
        self.adopt.setEnabled(False)
        self.adopt.setDefault(True)
        self.adopt.clicked.connect(lambda: self._close(ADOPT))
        self.redo = QPushButton("やり直す")
        self.redo.setToolTip("どの案も採用せず、同じ頼みで新しい案を描きます")
        self.redo.clicked.connect(lambda: self._close(REDO))
        self.none = QPushButton("どれも採用しない")
        self.none.setToolTip("どの案も採用せずに閉じます。絵は元のままです")
        self.none.clicked.connect(lambda: self._close(NONE))
        row.addWidget(self.adopt)
        row.addWidget(self.redo)
        row.addStretch(1)
        row.addWidget(self.none)
        lay.addLayout(row)
        cols = min(4, max(1, len(self.images)))
        self.resize(max(420, cols * (wide + 28) + 40), min(2, (len(self.images) + cols - 1) // cols) * (THUMB + 48) + 120)

    def _picked(self, row: int):
        self.adopt.setEnabled(row >= 0)
        if row >= 0 and self.on_preview:
            self.on_preview(self.images[row])

    def _close(self, how: str):
        row = self.list.currentRow()
        if how == ADOPT and row < 0:
            return
        self.choice = (how, row if how == ADOPT else None)
        self.accept()
