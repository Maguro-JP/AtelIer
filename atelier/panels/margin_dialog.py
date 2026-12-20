"""絵の周りに余白を足す窓。

上下左右に足す画素の数を選ぶ（Canvas.add_margin）。元の絵の画素は 1 つも変えずに、足した分だけずらして写す。
足した所は、いちばん下の紙が 1 色ならその色で、そうでなければ透明で埋める。元に戻すで前の大きさに戻る。
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QSpinBox

MARGIN_MAX = 4000   # 1 辺に足せる上限（画素）。大きな絵のメモリが膨らみすぎないように（私の推測）


class MarginDialog(QDialog):
    def __init__(self, parent, canvas):
        super().__init__(parent)
        self.canvas = canvas
        self.setWindowTitle("余白を足す")
        form = QFormLayout(self)
        self.boxes = {}
        for key, label in (("top", "上"), ("bottom", "下"), ("left", "左"), ("right", "右")):
            box = QSpinBox()
            box.setRange(0, MARGIN_MAX)
            box.setSuffix(" px")
            box.setValue(100)
            box.setToolTip(f"{label}に足す余白の幅（画素）")
            box.valueChanged.connect(self._show_size)
            if key == "top":
                box.valueChanged.connect(self._follow)
            self.boxes[key] = box
            form.addRow(label, box)
        self.same = QCheckBox("上下左右を同じ幅にする")
        self.same.setChecked(True)
        self.same.setToolTip("上の幅を変えると、下・左・右も同じ幅になります")
        self.same.toggled.connect(self._follow)
        form.addRow(self.same)
        self.size = QLabel()
        form.addRow("できる大きさ", self.size)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("足す")
        buttons.button(QDialogButtonBox.Ok).setToolTip("全部のレイヤーの周りに余白を足します。元の絵の画素は変えません。元に戻すで戻ります")
        buttons.button(QDialogButtonBox.Cancel).setText("やめる")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self._show_size()

    def _follow(self, *_a):
        if self.same.isChecked():
            v = self.boxes["top"].value()
            for key in ("bottom", "left", "right"):
                self.boxes[key].setValue(v)

    def _show_size(self, *_a):
        w, h = self.canvas.size_px()
        b = self.boxes
        self.size.setText(f"{w + b['left'].value() + b['right'].value()} × {h + b['top'].value() + b['bottom'].value()}")

    def values(self) -> tuple[int, int, int, int]:
        b = self.boxes
        return b["left"].value(), b["top"].value(), b["right"].value(), b["bottom"].value()

    def apply(self) -> bool:
        return self.canvas.add_margin(*self.values())
