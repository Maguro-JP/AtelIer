"""AI が描く様子の再生で、いま描いている所を見せる（筆の大きさの円はいつも、枠と小窓は細かい所だけ。Canvas.show_detail が使う）。

- 全体の絵の上: 筆が紙に付いている間はいつも、筆の大きさの円（外縁。太さの輪だけ。筆先の印や筆の絵は出さない）。
  円の輪と筆の中央の点は今のストロークの色で描き、外側に明暗の逆の細い縁を付ける（F143。消しゴムは白と濃い灰の輪のまま）。
  細かい所を描いている間は、いま描いている所を囲む枠も出す
- 画面の隅の小窓（ワイプ）: 枠の中を拡大した絵。小窓の中でも、筆の大きさの円を出す

細かい所の目や髪の先、縁の整えは、全体を見ている画面では数画素にしかならず、何を描いているのか分からなかった。
枠と小窓は、太い筆・広い塗りの間は出さない（邪魔しない）。円は出す。円を細かい所だけにしていた間（0.1.358 から）、
Pro の長い線・太い筆の間は筆の居場所を示す物が何も無く、どこを描いているか分からなかった（B-362）。

枠と円はキャンバスの drawForeground（画面にだけ描く前景）で描き、場面（QGraphicsScene）の項目にもレイヤーの画素にも入れない。
小窓は場面を描き写すだけなので、保存する絵・レイヤー・元に戻すの履歴には何も残らない。
"""
from __future__ import annotations

import time
from collections import deque

DETAIL_SCREEN_D = 6.0    # 画面での筆の直径がこの画素以下なら細かい（私の推測）
SMALL_AREA_PX = 64.0     # 直近の筆の動いた範囲が、画面でこの画素四方に収まれば細かい（私の推測）
WIDE_AREA_PX = 180.0     # 細い筆でも、直近に動いた範囲が画面でこれより広ければ出さない（広い塗り・長い線は全体で見える。私の推測）
THICK_SCREEN_D = 20.0    # 画面での筆の直径がこれより太ければ、範囲が小さくても出さない（太い筆。私の推測）
TRAIL_SECONDS = 1.0      # 動いた範囲を見る長さ（秒）
AREA_SECONDS = 0.3       # 範囲で決めるのは、この秒より長く見てから（太い筆の描き始めの 1 点だけを狭い範囲と見ないように）
HOLD_SECONDS = 0.6       # 細かくなくなってから消すまでの間（細かい筆と移りが交互のとき、枠が点滅しないように）
FRAME_IMAGE = 96.0       # 枠の一辺の絵の画素の目安（小窓で絵の画素を 2 倍ほどに見る。動いた範囲が広ければ広げる）
FRAME_SCREEN_MIN = 28.0  # 枠の一辺の画面の画素の下限と上限（拡大して見ているときに枠が大きすぎない、縮めて見ているときに小さすぎない）
FRAME_SCREEN_MAX = 80.0
INSET_PX = 200           # 小窓の一辺の上限（画面の画素）
INSET_SHARE = 0.4        # 小窓の一辺は、キャンバスの画面の短い辺のこの割合まで（小さい窓で絵を覆い隠さない）
INSET_MARGIN = 12        # 小窓と画面の端の間
DOT_SCREEN_R = 3.0       # 筆の中央の今の色の点の半径（画面の画素）。筆の大きさにかかわらず見える直径 6 画素の点にする（私の推測）
MIN_RING_SCREEN = 9.0    # 全体の絵の上の円の半径の下限（画面の画素）。細かい所を描く細い筆でも、どこを描いているかを見失わない大きさにする（2.5 では見失った）。小窓の中は実の大きさ


class DetailInset:
    """キャンバスの上の枠・円と、隅の小窓。feed(x, y, r) を再生のコマごとに呼び、hide() で消す。x, y, r は絵の画素"""

    def __init__(self, canvas, clock=time.monotonic):
        self.canvas = canvas
        self.clock = clock
        self.trail: deque = deque()
        self.tip = None        # (x, y, r) 絵の画素
        self.frame = None      # (x0, y0, side) 絵の画素。None なら出していない
        self.last_detail = None
        self.ring_only = False  # 細かくない所でも、筆の大きさの円だけを出している（feed の ring。枠と小窓は出さない）
        self.color = None      # 今のストロークの色 (r, g, b)。None は消しゴムなど色の無い道具で、円は前と同じ白と濃い灰の 2 重
        self.widget = None
        self._dirty = None     # 今の前景の四角（画面）。小窓を置く隅を選ぶときに、描いている所を避けるのに使う
        self._drawn = None     # 前に描いた前景の四角（場面の座標）。動いたら前と今の両方を描き直す

    # ---- 判定 ----
    def scale(self) -> float:
        """絵の 1 画素が画面の何画素か"""
        z = self.canvas.zoom() if hasattr(self.canvas, "zoom") else 1.0
        return max(1e-6, float(z))

    def is_detail(self) -> bool:
        if self.tip is None:
            return False
        s = self.scale()
        d = 2.0 * self.tip[2] * s
        if d > THICK_SCREEN_D:
            return False
        if d <= DETAIL_SCREEN_D:
            # 細い筆は、1 本ずつの長さで決める（長い線の間は出さない）。直近の全部の範囲で決めると、細い筆の短いストロークを離れた所へ
            # 次々と置く間（ハイライトや影の細かい所）が「広い所」に数えられ、枠と小窓が出なかった（B-591）
            return self.stroke_extent() * s <= WIDE_AREA_PX
        if len(self.trail) < 2 or self.trail[-1][0] - self.trail[0][0] < AREA_SECONDS:
            return False
        return self.extent() * s <= SMALL_AREA_PX

    def extent(self) -> float:
        """直近の筆の動いた範囲の長い辺（絵の画素。筆の太さを含む。紙から上げて移った道は数えない）"""
        if not self.trail:
            return 2.0 * self.tip[2] if self.tip is not None else 0.0
        return _spread(self.trail)

    def stroke_extent(self) -> float:
        """直近に引いたストロークを 1 本ずつ測った範囲の、一番長い辺（絵の画素）。ストロークの間の離れは数えない"""
        strokes: dict = {}
        for p in self.trail:
            strokes.setdefault(p[4], []).append(p)
        return max((_spread(v) for v in strokes.values()), default=self.extent())

    # ---- 動かす ----
    def feed(self, x: float, y: float, r: float, drawing: bool = True, ring: bool = True, color=None, stroke=None):
        """drawing は筆が紙に付いているか。上げて移る間は円だけを動かし、動いた範囲には数えない
        （細かい所から次の細かい所へ移るたびに、範囲が広いと見て消さないように）。
        ring は、細かくない所（太い筆・広い塗り・長い線）でも描いている間は筆の大きさの円だけを出すか（既定で出す。Pro・Plus とも。
        枠と小窓は細かい所だけ）。False は円も細かい所だけにする前の形（B-362 で既定から外した）。
        color は今のストロークの色 (r, g, b)。円の輪と筆の中央の点をこの色で描く（F143）。None（消しゴム）は前と同じ見え方。
        stroke はストロークの番号。細い筆の細かさを 1 本ずつ測るのに使う（stroke_extent）。渡さなければ、全部を続きの 1 本とみる"""
        now = self.clock()
        new = None if color is None else tuple(max(0, min(255, int(v))) for v in tuple(color)[:3])
        if new != self.color:
            self.color = new
            if self.widget is not None and self.widget.isVisible():
                self.widget.update()
        self.tip = (float(x), float(y), max(0.0, float(r)))
        if drawing:
            self.trail.append((now, *self.tip, stroke))
        while self.trail and now - self.trail[0][0] > TRAIL_SECONDS:
            self.trail.popleft()
        if self.is_detail():
            self.last_detail = now
        elif self.last_detail is None or now - self.last_detail > HOLD_SECONDS:
            self._off()
            if ring and drawing:
                self.ring_only = True
                self._repaint()
            elif self.ring_only:
                self.ring_only = False
                self._repaint()
            return
        self.ring_only = False
        self._place_frame()
        self._repaint()

    def hide(self):
        if self.ring_only:
            self.ring_only = False
            self._repaint()
        self.tip = None
        self.trail.clear()
        self.last_detail = None
        self._off()

    def visible(self) -> bool:
        return self.frame is not None

    def ring_visible(self) -> bool:
        """筆の大きさの円を出しているか（枠と一緒でも、円だけでも）"""
        return self.tip is not None and (self.frame is not None or self.ring_only)

    def _off(self):
        if self.frame is None and (self.widget is None or not self.widget.isVisible()):
            return
        self.frame = None
        if self.widget is not None:
            self.widget.hide()
        self._repaint()

    def _place_frame(self):
        """枠は筆が中にある間は動かさない（毎コマ動くと見づらい）。筆が枠の縁に近づいたら、筆を真ん中にして置き直す"""
        s = self.scale()
        x, y, r = self.tip
        want = max(FRAME_IMAGE, (self.stroke_extent() if 2.0 * r * s <= DETAIL_SCREEN_D else self.extent()) + 16.0 / s)
        want = min(FRAME_SCREEN_MAX, max(FRAME_SCREEN_MIN, want * s)) / s
        w, h = self.canvas.size_px()
        want = max(4.0, min(want, float(max(w, h))))
        if self.frame is not None:
            fx, fy, side = self.frame
            pad = min(side * 0.15, side / 2 - 0.5)
            inside = fx + pad + r <= x <= fx + side - pad - r and fy + pad + r <= y <= fy + side - pad - r
            if inside and abs(side - want) < want * 0.35:
                return
        fx = min(max(0.0, x - want / 2), max(0.0, w - want))
        fy = min(max(0.0, y - want / 2), max(0.0, h - want))
        self.frame = (fx, fy, want)

    # ---- 描く ----
    def _repaint(self):
        """前景の枠と円の所だけを描き直し、小窓を描き直す。前に描いた所は場面の座標で覚えておき、いまの表示の向きで画面に直す。
        画面の座標で覚えると、描く様子を拡大して見ながら絵を動かしたとき（Qt はスクロールで画面の画素をずらして使い回す）、
        ずれた所に動いた前の円を消せず、塗りの上に白い弧が残った"""
        vp = self.canvas.viewport()
        drawn = self._scene_box()
        now = self._to_screen(drawn)
        for box in (self._to_screen(self._drawn), now):
            if box is not None:
                vp.update(box)
        self._drawn = drawn
        self._dirty = now
        if self.frame is None:
            return
        wid = self._inset()
        wid.place()
        if not wid.isVisible():
            wid.show()
            wid.raise_()
        wid.update()

    def _scene_box(self):
        """いまの枠と円を囲む四角（場面の座標）。出していなければ None"""
        if (self.frame is None and not self.ring_only) or self.tip is None:
            return None
        from PySide6.QtCore import QRectF
        x, y, r = self.tip
        rr = max(r, MIN_RING_SCREEN / self.scale())
        box = QRectF(x - rr, y - rr, 2 * rr, 2 * rr)
        if self.frame is not None:
            fx, fy, side = self.frame
            box = QRectF(fx, fy, side, side).united(box)
        return box

    def _to_screen(self, box):
        """場面の座標の四角を、いまの表示の向きで画面の四角にする（線の太さの分だけ広げる）"""
        if box is None:
            return None
        return self.canvas.mapFromScene(box).boundingRect().adjusted(-5, -5, 5, 5)

    def paint_overlay(self, painter):
        """Canvas.drawForeground から呼ぶ（場面の座標）。白い縁と濃い線の 2 重で、白い紙でも濃い色の上でも見える"""
        if (self.frame is None and not self.ring_only) or self.tip is None:
            return
        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtGui import QColor, QPen
        x, y, r = self.tip
        rr = max(r, MIN_RING_SCREEN / self.scale())
        painter.save()
        painter.setBrush(Qt.NoBrush)
        if self.frame is not None:
            fx, fy, side = self.frame
            rect = QRectF(fx, fy, side, side)
            halo = QPen(QColor(255, 255, 255, 220), 3)
            halo.setCosmetic(True)
            line = QPen(QColor(30, 110, 255, 235), 1.5)
            line.setCosmetic(True)
            line.setStyle(Qt.DashLine)
            for pen in (halo, line):
                painter.setPen(pen)
                painter.drawRect(rect)
        draw_ring(painter, QPointF(x, y), rr, self.color, DOT_SCREEN_R / self.scale(), cosmetic=True)
        painter.restore()

    def _inset(self):
        if self.widget is None:
            self.widget = _InsetView(self)
        return self.widget


def _spread(points) -> float:
    """点 (時刻, x, y, 半径, ストローク) の並びを囲む四角の長い辺（筆の太さを含む）"""
    xs, ys = [p[1] for p in points], [p[2] for p in points]
    return max(max(xs) - min(xs), max(ys) - min(ys)) + 2.0 * max(p[3] for p in points)


def edge_rgb(color):
    """色の輪と点の外側の縁の色。明るい色には暗い縁、暗い色には明るい縁（白い紙の上でも黒い線の上でも見えるように）"""
    r, g, b = color
    return (25, 25, 25) if 0.299 * r + 0.587 * g + 0.114 * b >= 128 else (245, 245, 245)


def draw_ring(painter, center, rr, color, dot_r, cosmetic=False):
    """筆の大きさの円と、筆の中央の今の色の点を描く。color が None（消しゴム）なら前と同じ白と濃い灰の 2 重の輪だけ"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QBrush, QColor, QPen

    def pen(rgb, a, w):
        p = QPen(QColor(*rgb, a), w)
        p.setCosmetic(cosmetic)
        return p

    painter.setBrush(Qt.NoBrush)
    if color is None:
        for p in (pen((255, 255, 255), 220, 2.5), pen((20, 20, 20), 235, 1.0)):
            painter.setPen(p)
            painter.drawEllipse(center, rr, rr)
        return
    edge = edge_rgb(color)
    for p in (pen(edge, 230, 4.0), pen(color, 255, 2.0)):   # 縁の上に今の色の輪（幅 2 の色の両側に 1 画素ずつ縁が出る）
        painter.setPen(p)
        painter.drawEllipse(center, rr, rr)
    painter.setPen(pen(edge, 230, 1.0))
    painter.setBrush(QBrush(QColor(*color)))
    painter.drawEllipse(center, dot_r, dot_r)
    painter.setBrush(Qt.NoBrush)


def _inset_class():
    from PySide6.QtCore import QPointF, QRect, QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen
    from PySide6.QtWidgets import QWidget

    class InsetView(QWidget):
        """枠の中を拡大して見せる小窓。キャンバスの画面の子で、押しても何もしない（下のキャンバスの操作を邪魔しない）"""

        def __init__(self, owner):
            super().__init__(owner.canvas.viewport())
            self.owner = owner
            self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            self.setToolTip("細かい所を拡大して見せています")

        def place(self):
            """右下・左下・右上・左上の順に、描いている所（枠と円）にも進みのポップアップにもかからない隅へ置く。
            ポップアップも絵の欄の右下に出るため、右下と左下だけで選ぶと、筆が右下にないときに小窓がポップアップの下に重なった。
            どの隅も両方にかかるときは、ポップアップにかからない隅を先に選ぶ（ポップアップは小窓より上に出るので、重なると小窓が欠ける）"""
            vp = self.parentWidget().rect()
            n = int(max(80, min(INSET_PX, INSET_SHARE * min(vp.width(), vp.height()))))
            if self.width() != n:
                self.setFixedSize(n, n)
            left, right = vp.left() + INSET_MARGIN, vp.right() - INSET_MARGIN - n + 1
            top, bottom = vp.top() + INSET_MARGIN, vp.bottom() - INSET_MARGIN - n + 1
            corners = [QRect(x, y, n, n) for x, y in ((right, bottom), (left, bottom), (right, top), (left, top))]
            box, pop = self.owner._dirty, self._popup_rect()
            free = lambda r, b: b is None or not b.intersects(r)   # noqa: E731
            spot = next((r for r in corners if free(r, box) and free(r, pop)), None) \
                or next((r for r in corners if free(r, pop)), None) \
                or next((r for r in corners if free(r, box)), corners[0])
            self.move(spot.topLeft())

        def _popup_rect(self):
            """進みのポップアップの、止まる所の矩形（小窓の親の座標）。出ていなければ None"""
            win = self.window()
            popup = getattr(win, "progress_popup", None)
            if popup is None:
                return None
            r = popup.resting_rect() if hasattr(popup, "resting_rect") else None
            if r is None:
                return None
            vp = self.parentWidget()
            return QRect(vp.mapFromGlobal(popup.parentWidget().mapToGlobal(r.topLeft())), r.size())

        def paintEvent(self, _e):
            o = self.owner
            if o.frame is None or o.tip is None:
                return
            fx, fy, side = o.frame
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setRenderHint(QPainter.SmoothPixmapTransform, False)   # 拡大した画素の縁をぼかさない（細部の線を見る小窓）
            inner = QRectF(self.rect()).adjusted(2, 2, -2, -2)
            p.fillRect(self.rect(), QColor(255, 255, 255))
            o.canvas.scene().render(p, inner, QRectF(fx, fy, side, side), Qt.IgnoreAspectRatio)
            k = inner.width() / side
            x, y, r = o.tip
            c = QPointF(inner.left() + (x - fx) * k, inner.top() + (y - fy) * k)
            rr = max(1.5, r * k)
            draw_ring(p, c, rr, o.color, DOT_SCREEN_R)
            p.setPen(QPen(QColor(30, 110, 255), 2))
            p.drawRect(QRectF(self.rect()).adjusted(1, 1, -1, -1))
            p.end()

    return InsetView


_INSET_CLASS = []   # PySide6 を読むのは初めて小窓を出すときだけにする（判定だけの試験で窓の部品を読まない）


def _InsetView(owner):
    if not _INSET_CLASS:
        _INSET_CLASS.append(_inset_class())
    return _INSET_CLASS[0](owner)
