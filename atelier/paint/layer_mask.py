"""レイヤーマスクの画素の計算（隠す量の絵を作る・掛ける・焼き込む・保存の形にする）。

マスクは「隠す量」を透明度に持つ絵（ARGB32 の前掛け）で持つ。透明な所は見せ、濃い所ほど隠す。
こうすると、ブラシ（色を重ねて濃くする）で描けば隠れ、消しゴム（濃さを削る）で消せば見え、ブラシの濃さで半分だけ隠せる。
キャンバスの筆の仕組みを、絵に描くときと同じ経路のまま使えるようにするため（マスク専用の筆を作ると、描き味が絵とずれる）。

保存（作業ファイル・絵ごとの作業）では、ほかの作画ソフトと同じ白黒の濃淡（白が見せる・黒が隠す）の PNG にする。
"""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath

FORMAT = QImage.Format_ARGB32_Premultiplied


def reveal_all(w: int, h: int) -> QImage:
    """全部見せるマスク（隠す量が 0）"""
    img = QImage(w, h, FORMAT)
    img.fill(Qt.transparent)
    return img


def hide_outside(w: int, h: int, inside: QPainterPath) -> QImage:
    """inside（選択範囲）の外を隠すマスク"""
    img = QImage(w, h, FORMAT)
    img.fill(Qt.black)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setCompositionMode(QPainter.CompositionMode_Clear)
    p.fillPath(inside, Qt.transparent)
    p.end()
    return img


def active(layer) -> QImage | None:
    """効いているマスク。無い・一時的に無効にしているときは None"""
    mask = getattr(layer, "mask", None)
    if mask is None or not getattr(layer, "mask_on", True):
        return None
    return mask


def cut(image: QImage, hide: QImage) -> QImage:
    """image（写し）から hide の濃さだけ透明度を削った絵。image と hide は同じ大きさ"""
    out = image.convertToFormat(FORMAT) if image.format() != FORMAT else QImage(image)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
    p.drawImage(0, 0, hide)
    p.end()
    return out


def baked(layer) -> QImage:
    """マスクを掛けた見え方の絵（全体の大きさ）。効いているマスクが無ければ絵そのもの"""
    hide = active(layer)
    return layer.image if hide is None else cut(layer.image.copy(), hide)


def compose(layer, r: QRect, buffer: QImage | None = None, opacity: float = 1.0, blend: str = "normal",
            on_mask: bool = False) -> QImage | None:
    """四角 r の見え方（r の大きさ）。描いている途中の線 buffer があれば、on_mask ならマスクへ、ほかは絵へ重ねて見せる。
    描いている間だけの薄め（layer.veil。atelier/paint/under_fade.py）も、マスクのあとに削る。
    どちらも無ければ None（呼び手は今までの描き方のまま描く。マスクの無いレイヤーの見え方を 1 画素も変えないため）"""
    hide, veil = active(layer), getattr(layer, "veil", None)
    if hide is None and veil is None:
        return None
    from atelier.paint.canvas import with_buffer
    if buffer is not None and on_mask:
        hide_part = with_buffer(hide, buffer, r, opacity, "normal") if hide is not None else None
        img_part = layer.image.copy(r)
    else:
        hide_part = hide.copy(r) if hide is not None else None
        img_part = with_buffer(layer.image, buffer, r, opacity, blend) if buffer is not None else layer.image.copy(r)
    for part in (hide_part, None if veil is None else veil.copy(r)):
        if part is not None:
            img_part = cut(img_part, part)
    return img_part


def to_gray(hide: QImage) -> QImage:
    """保存する形。白が見せる・黒が隠す（作画ソフトのマスクと同じ向き）の 8 ビットの濃淡"""
    import numpy as np
    a = hide.convertToFormat(QImage.Format_Alpha8)
    w, h = a.width(), a.height()
    alpha = np.frombuffer(a.constBits(), np.uint8, a.bytesPerLine() * h).reshape(h, a.bytesPerLine())[:, :w]
    gray = np.ascontiguousarray(255 - alpha)
    return QImage(gray.data, w, h, w, QImage.Format_Grayscale8).copy()


def from_gray(gray: QImage) -> QImage:
    """to_gray の逆。読めない絵は ValueError（黙って全部見せるにすると、保存し直したときに隠していた所が出てしまう）"""
    import numpy as np
    if gray is None or gray.isNull():
        raise ValueError("マスクの絵を読めません（壊れています）")
    g = gray.convertToFormat(QImage.Format_Grayscale8)
    w, h = g.width(), g.height()
    value = np.frombuffer(g.constBits(), np.uint8, g.bytesPerLine() * h).reshape(h, g.bytesPerLine())[:, :w]
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., 3] = 255 - value
    return QImage(np.ascontiguousarray(rgba).data, w, h, w * 4, QImage.Format_RGBA8888).convertToFormat(FORMAT)
