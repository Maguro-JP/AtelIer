"""ストロークの並び（{"tool", "color", "width", "points": [(x, y, 筆圧)], "what"}）を、アプリの筆の部品で 1 本ずつ順に描く。

窓（キャンバス）が無くても動く: brush.stamp で QImage に点を並べ、点の間は人の筆と同じ曲線
（drawing_assist.curve_tangent・curve_points）でつなぎ、筆圧は前の点から次の点へなめらかに変える（Canvas.draw_stroke、
brush_reveal.Player.stamp_path と同じ手順）。1 本は線用の一時の絵に描いてからレイヤーへ重ねる（brush.py の不透明度の決まり）。
返すのは白い紙の上に描いた RGB の絵（窓の pro_layers.line_layer が紙を透明にし直す）。

道具の名前（tool）から筆を選ぶ。色鉛筆の筆は brush.PRESETS にあればそれを使い、無ければ同じ値の筆をここで作る
（別の作業で PRESETS に足す途中のため、同じ名前を両方に足してぶつけない）。
"""
from __future__ import annotations

# 色鉛筆の筆の値（brush.PRESETS に「色鉛筆」が無いときだけ使う。値は私の推測）
COLOR_PENCIL = dict(hardness=0.75, flow=0.55, spacing=0.1, size_pressure=True, opacity_pressure=True, grain=0.7, min_size=0.6)
BRUSH_OF = {"pencil": "鉛筆", "color_pencil": "色鉛筆"}   # ラフ画とアタリの道具。ほかの道具はまだ使わない


def brush_for(tool: str):
    from atelier.paint import brush as br
    name = BRUSH_OF.get(tool, "鉛筆")
    for b in br.PRESETS:
        if b.name == name:
            return b
    if name == "色鉛筆":
        return br.Brush("色鉛筆", **COLOR_PENCIL)
    return next(b for b in br.PRESETS if b.name == "鉛筆")


def _qimage_to_rgba(img):
    from PIL import Image
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGBA8888)
    return Image.frombuffer("RGBA", (img.width(), img.height()), bytes(img.constBits()), "raw", "RGBA",
                            img.bytesPerLine(), 1).copy()


def _stamp_path(target, brush, dabs, ox, oy, points, size, color):
    """1 本の点の列を target に描く（ox, oy は target の左上の絵の上の位置）"""
    from PySide6.QtCore import QPointF
    from atelier.paint import drawing_assist as assist
    from atelier.paint.brush import stamp
    pts = [(float(x) - ox, float(y) - oy) for x, y, _p in points]
    prs = [float(p) for _x, _y, p in points]
    last, carry = prs[0], 0.0
    a = QPointF(*pts[0])
    _r, carry = stamp(target, brush, dabs, a, a, size, color, last, carry, pressure_from=last)
    n = len(pts)
    tans = [None] * n
    for k in range(1, n - 1):
        if pts[k - 1] != pts[k] and pts[k] != pts[k + 1]:
            tans[k] = assist.curve_tangent(pts[k - 1], pts[k], pts[k + 1])
    for k in range(1, n):
        a_, b_, want = pts[k - 1], pts[k], prs[k]
        if a_ == b_:
            q = QPointF(*b_)
            _r, carry = stamp(target, brush, dabs, q, q, size, color, want, carry, pressure_from=last)
            last = want
            continue
        mid, ks = assist.curve_points(a_, b_, tans[k - 1], tans[k])
        start, prev = last, QPointF(*a_)
        for q, t in zip(mid, ks):
            cur, now = QPointF(*q), start + (want - start) * t
            _r, carry = stamp(target, brush, dabs, prev, cur, size, color, now, carry, pressure_from=last)
            prev, last = cur, now


STAGES_MOST = 6   # 窓で見せる区切りの数の上限（1 区切りごとに筆の移りが 1 つ。移りの長さには下限があるので、増やすと見せる時間が延びる。私の推測）


def stage_cuts(strokes, most: int = STAGES_MOST) -> list:
    """ストロークの並びを、描く順のまま何の線か（what）の変わり目で、most 個までの区切りに分けた、各区切りの終わりの番号（その番号の
    ストロークまでを描く）。最後の区切りの終わりは必ず最後のストローク。大きい形から細部への順を、窓の筆でも区切りごとに見せるため"""
    n = len(strokes)
    if n == 0:
        return []
    turns = [k for k in range(1, n) if strokes[k]["what"] != strokes[k - 1]["what"]]   # k の前で区切れる
    if len(turns) + 1 <= most:
        return [k - 1 for k in turns] + [n - 1]
    cuts = []
    for j in range(1, most):   # 本数がほぼ等しくなる所に一番近い変わり目
        want = n * j / most
        k = min(turns, key=lambda t: abs(t - want))
        if k - 1 not in cuts and (not cuts or k - 1 > cuts[-1]):
            cuts.append(k - 1)
    return cuts + [n - 1]


def stages(strokes, size, cuts, paper=(255, 255, 255)) -> list:
    """cuts（stage_cuts）の各番号までのストロークを描いた絵（RGB）の並び。1 回の描き通しで、区切りごとに写しを取る"""
    want = set(cuts)
    out = []
    holder = {}

    def snap(k, _st):
        if k in want:
            out.append(holder["sheet"]())
    render(strokes, size, on_stroke=snap, paper=paper, _sheet=holder)
    return out


def render(strokes, size, on_stroke=None, paper=(255, 255, 255), _sheet=None):
    """ストロークを描く順に 1 本ずつ描いた絵（RGB）。on_stroke(番号, ストローク) は 1 本描くたびに呼ぶ"""
    from PIL import Image
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QColor, QImage, QPainter
    from atelier.paint.brush import Dabs
    w, h = int(size[0]), int(size[1])
    layer = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    layer.fill(0)
    dabs = Dabs()

    def sheet_now():
        ink = _qimage_to_rgba(layer)
        sheet = Image.new("RGBA", (w, h), tuple(paper) + (255,))
        sheet.alpha_composite(ink)
        return sheet.convert("RGB")
    if _sheet is not None:
        _sheet["sheet"] = sheet_now
    for k, st in enumerate(strokes):
        pts = st.get("points") or []
        if not pts:
            if on_stroke is not None:
                on_stroke(k, st)
            continue
        width = float(st["width"])
        pad = int(width * 2 + 4)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ox, oy = int(max(0, min(xs) - pad)), int(max(0, min(ys) - pad))
        ex, ey = int(min(w, max(xs) + pad + 1)), int(min(h, max(ys) + pad + 1))
        if ex <= ox or ey <= oy:
            if on_stroke is not None:
                on_stroke(k, st)
            continue
        buf = QImage(ex - ox, ey - oy, QImage.Format_ARGB32_Premultiplied)
        buf.fill(0)
        _stamp_path(buf, brush_for(st["tool"]), dabs, ox, oy, pts, width, QColor(*[int(v) for v in st["color"]]))
        p = QPainter(layer)
        p.drawImage(QPoint(ox, oy), buf)
        p.end()
        if on_stroke is not None:
            on_stroke(k, st)
    return sheet_now()
