"""今のレイヤーの 1 色だけを別の色に置き換える窓（服の基本色の差し替えなど）。

置き換えるのは今のレイヤーの、元の色に近い画素だけ（Canvas.recolor_layer）。線・影・顔を別のレイヤーに分けて描いた絵では、
下塗りのレイヤーを選んで置き換えれば、ほかのレイヤーは 1 画素も変わらない。同じレイヤーでも、色の離れた画素は変えない。
選択範囲があれば、その中だけ。元に戻すで前の色に戻る。
"""
from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QDialog, QDialogButtonBox, QFormLayout, QPushButton, QSpinBox


def main_color(canvas) -> QColor | None:
    """今のレイヤーで（選択範囲があればその中で）いちばん多い不透明の色。下塗りのレイヤーなら、ふつうは基本色"""
    import numpy as np
    from atelier.paint.canvas import _rgba
    if not canvas.layers:
        return None
    img = canvas.layers[canvas.current].image
    w, h = img.width(), img.height()
    rgba = _rgba(img)
    ok = rgba[..., 3] == 255
    sel = canvas.selection_mask()
    if sel is not None:
        ok &= np.frombuffer(sel.constBits(), np.uint8).reshape(h, sel.bytesPerLine())[:, :w] > 127
    if not ok.any():
        return None
    px = rgba[ok][:, :3].astype(np.int64)
    keys = (px[:, 0] << 16) | (px[:, 1] << 8) | px[:, 2]
    vals, counts = np.unique(keys, return_counts=True)
    k = int(vals[counts.argmax()])
    return QColor((k >> 16) & 255, (k >> 8) & 255, k & 255)


class ColorButton(QPushButton):
    """押すと色を選ぶ窓が開くボタン。ボタンの地の色が今の色"""

    def __init__(self, color: QColor, title: str, tip: str):
        super().__init__()
        self.title = title
        self.setToolTip(tip)
        self.setMinimumWidth(96)
        self.clicked.connect(self.pick)
        self.set_color(color)

    def set_color(self, color: QColor):
        self.color = QColor(color)
        ink = "#000000" if self.color.lightnessF() > 0.5 else "#ffffff"
        self.setText(self.color.name())
        self.setStyleSheet(f"background:{self.color.name()}; color:{ink};")

    def pick(self):
        c = QColorDialog.getColor(self.color, self, self.title)
        if c.isValid():
            self.set_color(c)


class RecolorDialog(QDialog):
    def __init__(self, parent, canvas):
        super().__init__(parent)
        self.canvas = canvas
        self.setWindowTitle("色を置き換える")
        form = QFormLayout(self)
        start = main_color(canvas) or QColor("#ffffff")
        self.old = ColorButton(start, "置き換える色",
                               "置き換える色。初めは、今のレイヤー（選択範囲があればその中）でいちばん多い色です")
        self.new = ColorButton(canvas.opaque(), "新しい色", "新しい色。初めは、今の描く色です")
        self.tolerance = QSpinBox()
        self.tolerance.setRange(0, 128)
        self.tolerance.setValue(24)
        self.tolerance.setToolTip("元の色からどれだけ離れた色まで置き換えるか（0〜128）。大きいほど近い色も置き換えます")
        form.addRow("置き換える色", self.old)
        form.addRow("新しい色", self.new)
        form.addRow("近さ", self.tolerance)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("置き換える")
        buttons.button(QDialogButtonBox.Ok).setToolTip(
            "今のレイヤーの、置き換える色に近い画素だけを新しい色にします。ほかのレイヤーは変えません。元に戻すで戻ります")
        buttons.button(QDialogButtonBox.Cancel).setText("やめる")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def apply(self) -> int:
        return self.canvas.recolor_layer(self.old.color, self.new.color, self.tolerance.value())
