"""工程のレイヤーに、利用者が描き足した画素の覚え。

AI の筆の線と利用者の線を色で見分けると、筆と同じ色や近い色で描き足した物を筆の線とみて隠した。色の幅を狭めると、重なりや紙の目で
濃さの変わった筆の線を利用者の物とみて、前の線が残った。色では決まらないので、筆が置いた絵を控え、筆の外で変わった画素を覚える。

- 控えとの比べは、筆が重ねる前・元に戻すに積む前・覚えを読むときに行う（look）。どの道具・貼り付け・結合で変わっても、レイヤーの絵が
  変わったことで分かるので、道具ごとに覚える所を足さなくてよい
- 消しゴムは描き足しに数えない（薄くなっただけの線は、筆の線のまま）
- 描き始めに、前からあるレイヤーも覚え始める（start の keep_base）。描き終わりに前の絵を外すとき、描き足した分だけを取り出して残す（only_own）
- 画素ごとに、あるか無いかだけでなく濃さ（0〜255）で覚える。線の縁では利用者の色と下の絵の色が混ざるので、濃さが無いと、あとから
  周りの色で推し量ることになり、実寸の絵で画面が 2 秒止まった
- 前からあるレイヤーを丸ごと動かす・反転する・色を替えるのは、描いた物に数えない。描き始めの絵と覚えも同じ形に変える（moved、recolored）
- 覚えは書き換えずに作り直す。元に戻すの控えは同じ覚えを指すだけで済み、戻せば覚えも一緒に戻る
- 作業ファイルには書かない。読み直したレイヤーは、この回の工程のレイヤーとして使わない
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QPainter


@dataclass(frozen=True, eq=False)
class HandInk:
    seen: QImage                      # 最後に確かめたときのレイヤーの絵（暗黙の共有。描くまでは写さない）
    cover: np.ndarray | None = None   # 利用者が描いた物の、画素ごとの濃さ（uint8。0 は描いていない。None はどこにもまだ無い）
    key: int = 0                      # 確かめたときのレイヤーの絵の cacheKey。変わっていなければ、画素を比べない
    base: QImage | None = None        # 描き始めの絵（描く前からあったレイヤーだけ）。描き足した分を取り出すときに、下にあった色を除く
    run: object = None                # base を覚えた回の印。元に戻すで、この回より前の覚えに戻ったことを見分ける（put_back）


STRIP = 256   # 絵の全部を比べるときに、一度に見る行の数（絵の全部の配列を何枚も作らない）
FINE = 32     # 描いた分を取り出すときに、一度に計算する行の数（途中の配列が小さいほど速い）


def _pixels(img: QImage) -> np.ndarray:
    """透明度を掛けて持つ 1 画素 32 ビットの配列（一番上の 8 ビットが透明度）。写さずに読むので、使い終えるまで img を持っておく"""
    if img.format() != QImage.Format_ARGB32_Premultiplied:
        img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        return np.frombuffer(img.constBits(), np.uint32).reshape(img.height(), img.bytesPerLine() // 4)[:, :img.width()].copy()
    return np.frombuffer(img.constBits(), np.uint32).reshape(img.height(), img.bytesPerLine() // 4)[:, :img.width()]


def alpha(img: QImage) -> np.ndarray:
    """絵の透明度（uint8）"""
    return (_pixels(img) >> 24).astype(np.uint8)


def start(layer, keep_base: bool = False, run: object = None):
    """今の絵を利用者の描き足しでない物とみて、覚え始める（工程のレイヤーは立てたばかりの透明な所で、keep_base を付けて
    前からあるレイヤーは描き始めに呼ぶ）"""
    layer.hand = HandInk(QImage(layer.image), None, layer.image.cacheKey(), QImage(layer.image) if keep_base else None,
                         (run or object()) if keep_base else None)


def _hand(layer, cover=None) -> HandInk:
    """layer の今の絵まで確かめた覚え"""
    kept = layer.hand
    return HandInk(QImage(layer.image), cover, layer.image.cacheKey(), *((kept.base, kept.run) if kept is not None else ()))


def look(layer):
    """前に確かめたあとに変わった画素を、利用者が描いた物として覚えに足す。覚えないレイヤーでは何もしない"""
    kept = layer.hand
    if kept is None or kept.key == layer.image.cacheKey():
        return
    if kept.seen.size() != layer.image.size():
        # 大きさが変わると画素の対応が分からない。分からない物は隠さない
        layer.hand = _hand(layer, np.where(alpha(layer.image) > 0, np.uint8(255), np.uint8(0)))
        return
    w, h = layer.image.width(), layer.image.height()
    drew(layer, [QRect(0, y, w, min(STRIP, h - y)) for y in range(0, h, STRIP)])


def brushed(layer, area=None):
    """AI の筆が layer に重ねた直後に呼ぶ。変わった画素は筆の物で、利用者の物に数えない（重ねる前に look を呼んでおく）。
    area（QRect）は変わった四角。控えの絵のそこだけを写す。絵を丸ごと共有で持つと、次の 1 本のたびに Qt が絵の全部を写し直し、
    実寸では 1 本の終わりごとに 20 ミリ秒ほど止まった"""
    kept = layer.hand
    if kept is None:
        return
    if area is None or kept.seen.size() != layer.image.size():
        layer.hand = _hand(layer, kept.cover)
        return
    seen, cover, base, run = QImage(kept.seen), kept.cover, kept.base, kept.run
    layer.hand = kept = None   # 控えの持ち主を 1 つにして、写さずに書けるようにする（元に戻すの手も持っていれば、Qt が 1 度だけ写す）
    p = QPainter(seen)
    p.setCompositionMode(QPainter.CompositionMode_Source)
    p.drawImage(area.topLeft(), layer.image, area)
    p.end()
    layer.hand = HandInk(seen, cover, layer.image.cacheKey(), base, run)


def drew(layer, areas, laid=None):
    """利用者が描いた直後に呼ぶ。areas（重ならない QRect の並び）の中だけを比べて、そこまで確かめたことにする。None なら絵の全部を比べる。
    次に押したときに絵の全部を比べると、実寸では線の描き始めが 50 ミリ秒ほど遅れ、消しゴムは離すたびに同じだけ止まった。
    laid は areas と同じ並びの、置いた線の濃さ（uint8）。同じ色をなぞると画素が変わらず、比べても分からないので、通った所を渡す"""
    kept = layer.hand
    if kept is None:
        return
    if areas is None or kept.seen.size() != layer.image.size():
        look(layer)
        return
    now_all, was_all, cover = _pixels(layer.image), _pixels(kept.seen), kept.cover
    fresh = False
    for k, area in enumerate(areas):
        part = np.s_[area.y():area.y() + area.height(), area.x():area.x() + area.width()]
        now, was, put = now_all[part], was_all[part], None if laid is None else laid[k]
        had = None if cover is None else cover[part]
        changed = now != was
        if put is None and not changed.any():
            continue
        dense, before = now >> 24, was >> 24
        thinner = dense < before
        found = np.zeros(now.shape, np.uint8) if had is None else had.copy()
        if put is not None:   # 前に描いた物の上に重ねた濃さ
            np.copyto(found, (put + (found.astype(np.uint16) * (255 - put.astype(np.uint16)) + 127) // 255).astype(np.uint8), where=put > 0)
        if had is not None:   # 消しゴムで薄くなった画素は、描いた物も同じ割合で薄くなる
            less = thinner & (found > 0) & (dense > 0)
            if put is not None:
                less &= put == 0
            found[less] = np.maximum(1, (found[less] * dense[less] + before[less] // 2) // before[less])
        grown = changed & ~thinner
        if put is not None:
            grown &= found == 0
        found[grown] = 255   # どれだけの濃さで変えたか分からない画素（指先、塗りつぶしなど）は、見えている色のまま描いた物とみる
        found[dense == 0] = 0
        if had is None and not found.any() or had is not None and np.array_equal(found, had):
            continue
        if not fresh:   # 覚えは元に戻すの控えと分け合うので、書き換えずに作り直す
            cover = np.zeros(now_all.shape, np.uint8) if cover is None else cover.copy()
            fresh = True
        cover[part] = found
    layer.hand = _hand(layer, cover)


def own(layer) -> np.ndarray:
    """利用者が描いた画素（bool）。覚えの無いレイヤーは筆が置いた証しが無いので、描いてある画素の全部"""
    look(layer)
    if layer.hand is None:
        return _pixels(layer.image) >> 24 > 0
    if layer.hand.cover is None:
        return np.zeros((layer.image.height(), layer.image.width()), bool)
    return layer.hand.cover > 0


def merged(base, mine: np.ndarray):
    """直しのレイヤーを base に重ねたあとに呼ぶ。mine は、重ねる前に集めた、利用者が描いた画素（全部のレイヤーの own の和）"""
    base.hand = _hand(base, np.where(mine, np.uint8(255), np.uint8(0)) if mine.any() else None)


def _mark(cover: np.ndarray) -> QImage:
    """濃さの配列を、同じ濃さの透明度を持つ絵にする"""
    h, w = cover.shape
    bits = np.ascontiguousarray(cover.astype(np.uint32) * np.uint32(0x01010101))
    return QImage(bits.data, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()


def reshape(layer, change):
    """レイヤーの絵の形を change（絵 → 絵。広げる、余白を足す、動かすなど）で変え、覚えも同じ形に変える。
    絵だけを変えると画素の対応が分からなくなり、前の絵の全部を利用者の物と数える"""
    look(layer)
    kept = layer.hand
    layer.image = change(layer.image)
    if kept is None:
        return
    cover = kept.cover
    if cover is not None:
        marks = _mark(cover)
        filled = marks.copy()
        filled.fill(0)
        cover = alpha(change(marks))
        cover[(alpha(change(filled)) > 0) | (alpha(layer.image) == 0)] = 0   # change が埋めた所（余白の紙の色）は、描き足しに数えない
    layer.hand = HandInk(QImage(layer.image), cover, layer.image.cacheKey(), None if kept.base is None else change(kept.base), kept.run)


def moved(layer, change):
    """利用者がレイヤーの絵を丸ごと動かした・反転した。前からあるレイヤーでは、動かしただけの前の絵を描き足しに数えない。
    工程のレイヤー（base の無い物）は、利用者が手を入れた物とみて全部を残すので、絵だけを変える"""
    if layer.hand is not None and layer.hand.base is not None:
        reshape(layer, change)
    else:
        layer.image = change(layer.image)


def recolored(layer, hit: np.ndarray, color):
    """利用者が前からあるレイヤーの hit（bool）の画素の色を color（赤, 緑, 青）に替えた直後に呼ぶ。描き始めの絵も同じ所を替え、
    色を替えただけの前の絵を描き足しに数えない"""
    kept = layer.hand
    if kept is None or kept.base is None or (kept.base.width(), kept.base.height()) != hit.shape[::-1]:
        return
    base = kept.base.copy()
    px = np.frombuffer(base.bits(), np.uint32).reshape(base.height(), base.bytesPerLine() // 4)[:, :base.width()]
    a = px[hit] >> 24
    red, green, blue = ((a * int(v) + 127) // 255 for v in color)
    px[hit] = a << 24 | red << 16 | green << 8 | blue
    del px
    layer.hand = HandInk(QImage(layer.image), kept.cover, layer.image.cacheKey(), base, kept.run)


def joined(lower, upper, image: QImage, lay):
    """upper を lower に結合した絵 image を lower に置き、覚えも結合する。lay（下の絵か None, 上の絵か None → 絵）は、image を作った重ね方。
    結合しただけの前の絵を描き足しに数えない。lower が前からあるレイヤーでなければ、絵だけを置く"""
    low, up = lower.hand, upper.hand
    if low is None or low.base is None:
        lower.image = image
        return
    h, w = image.height(), image.width()
    nothing = np.zeros((h, w), np.uint8)
    top = alpha(lay(None, upper.image)).astype(np.uint16)
    mine = nothing if low.cover is None else alpha(lay(_mark(low.cover), None))
    cover = (mine * (255 - top) + 127) // 255
    if up is None or up.base is None:   # 描いている間に足したレイヤー。全部が利用者の物
        cover, under = cover + top, None
    else:
        cover, under = cover + (0 if up.cover is None else alpha(lay(None, _mark(up.cover)))), up.base
    cover = np.minimum(cover, 255).astype(np.uint8)
    lower.image = image
    lower.hand = HandInk(QImage(image), cover if cover.any() else None, image.cacheKey(), lay(low.base, under), low.run)


def put_back(layer, before: HandInk | None):
    """元に戻す・やり直すで layer を戻した直後に呼ぶ。before は戻す前の覚え。描き始めより前の絵に戻ると、控えはこの回の覚えを
    持っていないので、戻った絵を描き始めの絵として覚え直す（覚えが外れたままだと、そのあとに描いた線が描き終わりに消えた）"""
    if before is not None and before.base is not None and (layer.hand is None or layer.hand.run is not before.run):
        start(layer, keep_base=True, run=before.run)


def drew_on(layer) -> bool:
    """描く前からあったレイヤー（start の keep_base）に、描き始めてから利用者が描いた物があるか"""
    if layer.hand is None or layer.hand.base is None:
        return False
    look(layer)
    return layer.hand.cover is not None and bool(layer.hand.cover.any())


def beyond(image: QImage, layer) -> bool:
    """image に、利用者が layer に描いていない所の画素があるか"""
    look(layer)
    cover = layer.hand.cover if layer.hand is not None else None
    drawn = _pixels(image) > 0x00FFFFFF
    return bool((drawn if cover is None else drawn & (cover == 0)).any())


def only_own(layer) -> QImage:
    """描き始めの絵を除いた、利用者が描いた物だけの絵（ほかは透明）。
    描いた画素をそのまま取り出すと、線の縁のぼけに紙の白や前の絵の色が混ざって残るので、覚えた濃さを使って下の色を引く。
    同じ下地に重ねると、描いたときの見え方に戻る"""
    look(layer)
    w, h = layer.image.width(), layer.image.height()
    out = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    out.fill(0)
    cover = layer.hand.cover if layer.hand is not None else None
    if cover is None:
        return out
    rows = np.flatnonzero(cover.any(1))
    if not len(rows):
        return out
    base = layer.hand.base
    now_all, was_all = _pixels(layer.image), _pixels(base) if base is not None and base.size() == layer.image.size() else None
    px = np.frombuffer(out.bits(), np.uint32).reshape(h, out.bytesPerLine() // 4)[:, :w]
    for y in range(int(rows[0]), int(rows[-1]) + 1, FINE):
        part = slice(y, min(y + FINE, int(rows[-1]) + 1))
        mine = cover[part].reshape(-1)
        at = slice(None)                               # 広く塗った帯は、画素を拾わずに帯ごと計算する
        if 8 * np.count_nonzero(mine) < mine.size:     # ほかは、描いた画素だけを計算する
            at = np.flatnonzero(mine)
            if not len(at):
                continue
        mine, now = mine[at].astype(np.uint32), now_all[part].reshape(-1)[at]
        was = np.zeros_like(now) if was_all is None else was_all[part].reshape(-1)[at]
        px[part].reshape(-1)[at] = _without(now, was, mine)
    del px
    return out


def _without(now: np.ndarray, was: np.ndarray, mine: np.ndarray) -> np.ndarray:
    """下の絵の色 was が残っている分を now から引き、濃さ mine の画素にする（mine が 0 なら透明）。残っている割合は、描いた物の濃さを
    除いた透明度で分かる（消しゴムで薄くなった画素も合う）。全面を塗った実寸の絵でも画面が止まらないよう、4 つの値をまとめて 8 ビットで計算する"""
    dense, under = now >> 24, was >> 24
    left = np.maximum(dense, mine) - mine
    if under.min(initial=255) < 255:
        left = np.where(under > 0, np.minimum((left * 255 + under // 2) // np.maximum(under, 1), 255), 0)
        mine = np.where((under == 0) & (mine > 0), dense, mine)   # 下に何も無かった所は、見えている画素のまま

    def bytes_of(px):
        return np.ascontiguousarray(px).view(np.uint8)
    spread = np.uint32(0x01010101)
    rest = bytes_of(was).astype(np.uint16) * bytes_of(left.astype(np.uint32) * spread) + np.uint16(128)
    rest = (rest + (rest >> 8) >> 8).astype(np.uint8)
    got = bytes_of(now)
    got = np.minimum(np.maximum(got, rest) - rest, bytes_of(mine.astype(np.uint32) * spread)).view(np.uint32)
    return got & np.uint32(0xFFFFFF) | np.minimum(dense, mine) << 24
