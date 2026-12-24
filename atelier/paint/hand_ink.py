"""工程のレイヤーに、利用者が描き足した画素の覚え。

AI の筆の線と利用者の線を色で見分けると、筆と同じ色や近い色で描き足した物を筆の線とみて隠した。色の幅を狭めると、重なりや紙の目で
濃さの変わった筆の線を利用者の物とみて、前の線が残った。色では決まらないので、筆が置いた絵を控え、筆の外で変わった画素を覚える。

- 控えとの比べは、筆が重ねる前・元に戻すに積む前・覚えを読むときに行う（look）。どの道具・貼り付け・結合で変わっても、レイヤーの絵が
  変わったことで分かるので、道具ごとに覚える所を足さなくてよい
- 消しゴムは描き足しに数えない（薄くなっただけの線は、筆の線のまま）
- 覚えは書き換えずに作り直す。元に戻すの控えは同じ覚えを指すだけで済み、戻せば覚えも一緒に戻る
- 作業ファイルには書かない。読み直したレイヤーは、この回の工程のレイヤーとして使わない
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PySide6.QtGui import QImage


@dataclass(frozen=True, eq=False)
class HandInk:
    seen: QImage                      # 最後に確かめたときのレイヤーの絵（暗黙の共有。描くまでは写さない）
    own: np.ndarray | None = None     # 利用者が描いた画素（bool。None はまだ無い）


def _pixels(img: QImage) -> np.ndarray:
    """透明度を掛けて持つ 1 画素 32 ビットの配列（写さずに読む。一番上の 8 ビットが透明度）"""
    if img.format() != QImage.Format_ARGB32_Premultiplied:
        img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    return np.frombuffer(img.constBits(), np.uint32).reshape(img.height(), img.bytesPerLine() // 4)[:, :img.width()]


def start(layer):
    """今の絵を筆が置いた物とみて、覚え始める（立てたばかりの透明なレイヤーで呼ぶ）"""
    layer.hand = HandInk(QImage(layer.image))


def look(layer):
    """前に確かめたあとに変わった画素を、利用者が描いた物として覚えに足す。覚えないレイヤーでは何もしない"""
    kept = layer.hand
    if kept is None or kept.seen.cacheKey() == layer.image.cacheKey():
        return
    now = _pixels(layer.image)
    inked = now >> 24 > 0
    if kept.seen.size() != layer.image.size():
        own = inked   # 大きさが変わると画素の対応が分からない。分からない物は隠さない
    else:
        was = _pixels(kept.seen)
        own = (now != was) & (now >> 24 >= was >> 24) & inked
        if kept.own is not None:
            own |= kept.own & inked
    layer.hand = HandInk(QImage(layer.image), own if own.any() else None)


def brushed(layer):
    """AI の筆が layer に重ねた直後に呼ぶ。変わった画素は筆の物で、利用者の物に数えない（重ねる前に look を呼んでおく）"""
    if layer.hand is not None:
        layer.hand = HandInk(QImage(layer.image), layer.hand.own)


def add(layer, box, covered: np.ndarray):
    """利用者の線が通った画素を足す。box は (左, 上)、covered はその四角の bool。同じ濃さの線をなぞると画素が変わらず、比べても分からない"""
    if layer.hand is None or not covered.any():
        return
    look(layer)
    h, w = layer.image.height(), layer.image.width()
    own = np.zeros((h, w), bool) if layer.hand.own is None else layer.hand.own.copy()
    x, y = box
    own[y:y + covered.shape[0], x:x + covered.shape[1]] |= covered
    layer.hand = HandInk(layer.hand.seen, own)


def own(layer) -> np.ndarray:
    """利用者が描いた画素（bool）。覚えの無いレイヤーは筆が置いた証しが無いので、描いてある画素の全部"""
    look(layer)
    if layer.hand is None:
        return _pixels(layer.image) >> 24 > 0
    if layer.hand.own is None:
        return np.zeros((layer.image.height(), layer.image.width()), bool)
    return layer.hand.own


def merged(base, mine: np.ndarray):
    """直しのレイヤーを base に重ねたあとに呼ぶ。mine は、重ねる前に集めた、利用者が描いた画素（全部のレイヤーの own の和）"""
    base.hand = HandInk(QImage(base.image), mine if mine.any() else None)
