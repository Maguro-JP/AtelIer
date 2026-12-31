"""ストロークの並び（{"tool", "color", "width", "points": [(x, y, 筆圧)], "what"}）を、アプリの筆の部品で 1 本ずつ順に描く。

窓（キャンバス）が無くても動く: brush.stamp で QImage に点を並べ、点の間は人の筆と同じ曲線
（drawing_assist.curve_tangent・curve_points）でつなぎ、筆圧は前の点から次の点へなめらかに変える（Canvas.draw_stroke、
brush_reveal.Player.stamp_path と同じ手順）。1 本は線用の一時の絵に描いてからレイヤーへ重ねる（brush.py の不透明度の決まり）。
返すのは白い紙の上に描いた RGB の絵（窓の pro_layers.line_layer が紙を透明にし直す）。

道具の名前（tool）から筆を選ぶ。色鉛筆の筆は brush.PRESETS にあればそれを使い、無ければ同じ値の筆をここで作る
（別の作業で PRESETS に足す途中のため、同じ名前を両方に足してぶつけない）。
"""
from __future__ import annotations

import math

# 色鉛筆の筆の値（brush.PRESETS に「色鉛筆」が無いときだけ使う。値は私の推測）
COLOR_PENCIL = dict(hardness=0.75, flow=0.55, spacing=0.1, size_pressure=True, opacity_pressure=True, grain=0.7, min_size=0.6)
# 手本を描く筆は、窓の道具（tool_ops.BRUSH_OF）と同じ筆にする。pen は窓では細いペン（丸ペン）で、手本だけ「ペン」で描くと
# 筆圧での太さの変わり方が違い、窓で引いた線と手本の差を描き足しが短い切れ端で埋めた
BRUSH_OF = {"pencil": "鉛筆", "color_pencil": "色鉛筆", "pen": "細いペン", "gpen": "Gペン", "brush": "筆", "watercolor": "筆",
            "paint": "ペンキ", "spray": "スプレー", "marker": "マーカー", "dry_brush": "ドライブラシ",
            "hard_pencil": "鉛筆（H）", "charcoal": "木炭", "pastel": "パステル", "brush_pen": "筆ペン"}


def brush_for(tool: str):
    from atelier.paint import brush as br
    name = BRUSH_OF.get(tool)
    if name is None:
        from atelier.app import debug_log
        debug_log.log("筆", f"知らない道具の名前です: {tool}。鉛筆で描きます")
        name = "鉛筆"
    for b in br.PRESETS:
        if b.name == name:
            if tool == "watercolor":
                from dataclasses import replace
                return replace(b, name="水彩の筆", flow=0.35)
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


def _stamp_path(target, brush, dabs, ox, oy, points, size, color, *, step=None):
    """1 本の点の列を target に描く（ox, oy は target の左上の絵の上の位置）"""
    from PySide6.QtCore import QPointF
    from atelier.paint import drawing_assist as assist
    from atelier.paint.brush import pressure_width, stamp
    pts = [(float(x) - ox, float(y) - oy) for x, y, _p in points]
    prs = [float(p) for _x, _y, p in points]
    last, carry = prs[0], 0.0
    a = QPointF(*pts[0])
    _r, carry = stamp(target, brush, dabs, a, a, size, color, last, carry, pressure_from=last)
    yield (a.x() + ox, a.y() + oy, size * pressure_width(brush, last) / 2), 0.0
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
            yield (q.x() + ox, q.y() + oy, size * pressure_width(brush, last) / 2), 0.0
            continue
        mid, ks = assist.curve_points(a_, b_, tans[k - 1], tans[k])
        start, prev = last, QPointF(*a_)
        for q, t in zip(mid, ks):
            cur, now = QPointF(*q), start + (want - start) * t
            delta = cur - prev
            distance = math.hypot(delta.x(), delta.y())
            parts = max(1, math.ceil(distance / step)) if step else 1
            origin, pressure = prev, last
            for j in range(1, parts + 1):
                f = j / parts
                pos = cur if j == parts else origin + delta * f
                pr = now if j == parts else pressure + (now - pressure) * f
                _r, carry = stamp(target, brush, dabs, prev, pos, size, color, pr, carry, pressure_from=last)
                prev, last = pos, pr
                yield (pos.x() + ox, pos.y() + oy, size * pressure_width(brush, pr) / 2), distance / parts


CAREFUL = 0.5   # 線画・清書の筆の 1 コマの道のりを、ほかの線の工程の何倍にするか。線画は 1 本ずつ丁寧に引く工程で、ラフ画と同じ速さでは
                # 適当に速く描いているように見えた（2026-12-12。1 コマ 16 ミリ秒で長い辺の約 0.3%。私の推測）
CAREFUL_LIFT = (6, 12)   # 線画・清書で、1 本引いてから次の線に移るまでの間（コマ。約 0.1〜0.2 秒。線ごとに少し違う間にする。私の推測）
QUICK = 4.0   # ラフ画の筆の 1 コマの道のりを、ほかの線の工程の何倍にするか（1 コマ 16 ミリ秒で長い辺の約 2% 進む。私の推測）
QUICK_FRAMES = 600   # ラフ画を窓で描き終えるコマの数の目安（1 コマ 16 ミリ秒で 10 秒前後。私の推測）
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


# PySide6 が無い所（phase-bench など画面の部品を入れない実行）で描くときの筆の近似値。
# brush.PRESETS と同じ値を使う（鉛筆の粒・穂先の形までは再現しない。線の位置・太さ・濃さはそろえる）
_PIL_BRUSH = {
    "pencil": dict(flow=0.7, size_pressure=True, opacity_pressure=True, min_size=0.15),
    "color_pencil": dict(flow=0.55, size_pressure=True, opacity_pressure=True, min_size=0.6),
    "pen": dict(flow=1.0, size_pressure=True, opacity_pressure=False, min_size=0.2, size_curve=1.6),
    "gpen": dict(flow=1.0, size_pressure=True, opacity_pressure=False, min_size=0.05),
    "brush": dict(flow=0.5, size_pressure=True, opacity_pressure=True, min_size=0.12),
    "watercolor": dict(flow=0.35, size_pressure=True, opacity_pressure=True, min_size=0.15),
    "hard_pencil": dict(flow=0.6, size_pressure=True, opacity_pressure=True, min_size=0.15),
    "charcoal": dict(flow=0.85, size_pressure=True, opacity_pressure=True, min_size=0.4),
    "pastel": dict(flow=0.9, size_pressure=True, opacity_pressure=True, min_size=0.6),
    "brush_pen": dict(flow=1.0, size_pressure=True, opacity_pressure=False, min_size=0.05),
}


def _render_pil(strokes, size, on_stroke=None, paper=(255, 255, 255), _sheet=None):
    """PySide6 が無い所で、同じストロークを PIL で描く。描く処理（phases）は画面の部品が
    無くても動く決まりで、ラフ画の成果もこの描画を通るので、Qt が無いと 1 枚も描けなかった。
    曲線のつなぎは Qt の経路と同じ drawing_assist の補間を使い、筆圧で太さと濃さを変える"""
    from PIL import Image, ImageDraw
    from atelier.paint import drawing_assist as assist
    size = tuple(map(int, size))
    ink = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(ink, "RGBA")

    def sheet_now():
        sheet = paper.convert("RGBA") if isinstance(paper, Image.Image) else Image.new("RGBA", size, tuple(paper) + (255,))
        sheet.alpha_composite(ink)
        return sheet.convert("RGB")

    if _sheet is not None:
        _sheet["sheet"] = sheet_now
    for k, st in enumerate(strokes):
        pts = st.get("points") or []
        clip = st.get("clip")
        if clip is not None:
            # clip のあるストロークは、別の下書きに描いてから clip の外を透明にして重ねる（Qt の経路の _clip_at と同じ）
            sheet = Image.new("RGBA", size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(sheet, "RGBA")
        if pts:
            prm = _PIL_BRUSH.get(st.get("tool"), _PIL_BRUSH["pencil"])
            width = float(st["width"])
            color = tuple(int(v) for v in st["color"])
            raw = [(float(x), float(y)) for x, y, _p in pts]
            prs = [float(p) for _x, _y, p in pts]
            n = len(raw)
            tans = [None] * n
            for j in range(1, n - 1):
                if raw[j - 1] != raw[j] and raw[j] != raw[j + 1]:
                    tans[j] = assist.curve_tangent(raw[j - 1], raw[j], raw[j + 1])
            seq = [(raw[0], prs[0])]
            for j in range(1, n):
                mid, ks = assist.curve_points(raw[j - 1], raw[j], tans[j - 1], tans[j])
                for q, t in zip(mid, ks):
                    seq.append((q, prs[j - 1] + (prs[j] - prs[j - 1]) * t))

            def dab(pos, pr):
                d = width * (max(prm["min_size"], max(0.0, pr) ** prm.get("size_curve", 1.0)) if prm["size_pressure"] else 1.0)
                a = prm["flow"] * (pr if prm["opacity_pressure"] else 1.0)
                return d, color + (max(0, min(255, int(255 * a))),)

            for (p0, r0), (p1, r1) in zip(seq, seq[1:]):
                d, fill = dab(p1, r1)
                wpx = max(1, int(round(d)))
                draw.line([p0, p1], fill=fill, width=wpx)
                draw.ellipse([p1[0] - wpx / 2, p1[1] - wpx / 2, p1[0] + wpx / 2, p1[1] + wpx / 2], fill=fill)
            d, fill = dab(seq[0][0], seq[0][1])
            wpx = max(1, int(round(d)))
            draw.ellipse([seq[0][0][0] - wpx / 2, seq[0][0][1] - wpx / 2,
                          seq[0][0][0] + wpx / 2, seq[0][0][1] + wpx / 2], fill=fill)
        if clip is not None:
            import numpy as np
            part = np.array(sheet)
            keep = np.zeros(part.shape[:2], bool)
            got = np.asarray(clip, bool)[:size[1], :size[0]]
            keep[:got.shape[0], :got.shape[1]] = got
            part[~keep] = 0
            ink.alpha_composite(Image.fromarray(part, "RGBA"))
            draw = ImageDraw.Draw(ink, "RGBA")
        if on_stroke is not None:
            on_stroke(k, st)
    return sheet_now()


def render(strokes, size, on_stroke=None, paper=(255, 255, 255), _sheet=None):
    """ストロークを描く順に 1 本ずつ描いた絵（RGB）。on_stroke(番号, ストローク) は 1 本描くたびに呼ぶ"""
    try:
        import PySide6  # noqa: F401
    except ImportError:
        return _render_pil(strokes, size, on_stroke=on_stroke, paper=paper, _sheet=_sheet)
    from PIL import Image
    size = tuple(map(int, size))
    ink = _Ink(size)

    def sheet_now():
        sheet = paper.convert("RGBA") if isinstance(paper, Image.Image) else Image.new("RGBA", size, tuple(paper) + (255,))
        sheet.alpha_composite(_qimage_to_rgba(ink.image))
        return sheet.convert("RGB")

    if _sheet is not None:
        _sheet["sheet"] = sheet_now
    for k, st in enumerate(strokes):
        for _ in ink.draw(st):
            pass
        if on_stroke is not None:
            on_stroke(k, st)
    return sheet_now()


class _Ink:
    def __init__(self, size):
        from PySide6.QtGui import QImage
        from atelier.paint.brush import Dabs
        self.image = QImage(*size, QImage.Format_ARGB32_Premultiplied)
        self.image.fill(0)
        self.dabs = Dabs()
        self.buffer = None
        self.clip = None

    def draw(self, st, *, step=None):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QColor, QImage, QPainter
        pts = st.get("points") or []
        if not pts:
            return
        width = float(st["width"])
        pad = int(width * 2 + 4)
        xs, ys, _ = zip(*pts)
        ox, oy = int(max(0, min(xs) - pad)), int(max(0, min(ys) - pad))
        ex, ey = int(min(self.image.width(), max(xs) + pad + 1)), int(min(self.image.height(), max(ys) + pad + 1))
        if ex <= ox or ey <= oy:
            return
        self.origin = QPoint(ox, oy)
        self.clip = st.get("clip")   # 描いている途中のコマ（Replay.frame）も、clip の外を見せない
        self.buffer = QImage(ex - ox, ey - oy, QImage.Format_ARGB32_Premultiplied)
        self.buffer.fill(0)
        brush = brush_for(st["tool"])
        yield from _stamp_path(self.buffer, brush, self.dabs, ox, oy, pts, width,
                               QColor(*[int(v) for v in st["color"]]), step=step)
        _clip_at(self.buffer, ox, oy, st.get("clip"))
        if brush.grain > 0 or brush.max_alpha < 1.0:
            # 窓のキャンバスと同じく、鉛筆の黒鉛は紙の凸にだけ付ける（canvas の apply_tooth）。ここで掛けないと、
            # 細い鉛筆の線（点の大きさ 2 画素以下は点の粒が付かない）が、なめらかなデジタルの灰色の線に見えた
            _tooth_at(self.buffer, ox, oy, brush.grain, brush.max_alpha)
        painter = QPainter(self.image)
        painter.drawImage(self.origin, self.buffer)
        painter.end()
        self.buffer = None
        self.clip = None


def _clip_at(buffer, ox: int, oy: int, clip):
    """下書き buffer（前乗算の ARGB32、絵の (ox, oy) に置く）の、clip（絵の大きさの bool の (h, w)）の外の画素を透明にする。
    ストロークの clip は、筆が色を置いてよい所（細部の筆が手本のなめらかな所へ伸びた部分を置かない。scene_strokes.detail_clip）。
    描いた工程の絵（render）と窓の再生（Replay）は同じ _Ink で描くので、どちらも同じ画素になる"""
    if clip is None:
        return
    import numpy as np
    clip = np.asarray(clip, bool)
    w, h = buffer.width(), buffer.height()
    if w <= 0 or h <= 0:
        return
    keep = np.zeros((h, w), bool)
    part = clip[oy:oy + h, ox:ox + w]
    keep[:part.shape[0], :part.shape[1]] = part
    bpl = buffer.bytesPerLine() // 4
    view = np.frombuffer(buffer.bits(), np.uint8).reshape(h, bpl, 4)[:, :w]
    view[~keep] = 0


TOOTH_SOFT = 0.15   # 紙の目の一番深い凹に残る濃さの割合の下限。0 なら凹は真っ白（私の推測）
TOOTH_BITE = 1.0    # 凹の深さ 1 で濃さを下げる割合（紙の目の強さ grain の倍。私の推測）


def _tooth_at(buffer, ox: int, oy: int, grain: float, ceiling: float):
    """下書き buffer（前乗算の ARGB32、絵の (ox, oy) に置く）の濃さを、絵の上の位置の紙の目で下げ、上限でも抑える。
    紙の目は brush と同じ模様を、下書きの左上でなく絵の上の位置で取る（線ごとに紙の目がずれると、重ねた線が凹を埋めた）"""
    import numpy as np
    from atelier.paint.brush import TOOTH_SIDE, paper_tooth, tooth_cap
    w, h = buffer.width(), buffer.height()
    if w <= 0 or h <= 0:
        return
    bpl = buffer.bytesPerLine() // 4
    view = np.frombuffer(buffer.bits(), np.uint8).reshape(h, bpl, 4)[:, :w]
    a = view[..., 3].astype(np.float32)
    tooth = tooth_cap(ox, oy, w, h, max(0.0, grain))
    t = paper_tooth()
    depth = np.clip((0.8 - t[(np.arange(oy, oy + h) % TOOTH_SIDE)[:, None], (np.arange(ox, ox + w) % TOOTH_SIDE)[None, :]]) / 0.6, 0.0, 1.0)
    # 鉛筆の芯は紙の凸にしか触れず、凹が白く残る。上限で抑えるだけでは、上限より薄い線と、点の重なりで真っ黒になった線の芯に
    # 紙の目が出ず、なめらかなデジタルの線に見えた。凹の深さに比例して濃さを下げ（筆圧によらず紙の目が出て、縁もかすれる）、上限でも抑える
    want = np.minimum(a * np.clip(1.0 - TOOTH_BITE * grain * depth, TOOTH_SOFT, 1.0), tooth * (255.0 * min(1.0, ceiling)))
    k = (want / np.maximum(a, 1.0))[..., None]
    view[...] = np.where((a > 0)[..., None], np.rint(view * k), view).astype(np.uint8)


class Replay:
    """実際に描いた点と筆圧を順に再生する。"""

    def __init__(self, strokes, size, paper, opacity, *, transparent=False, rapid=False, paced=False, quick=False, careful=False):
        from PySide6.QtCore import QRect
        self.paper = paper
        self.opacity = 1.0 if transparent else opacity
        self.transparent = transparent
        w, h = size
        scale = min(paper.width() / w, paper.height() / h)
        sw, sh = max(1, round(w * scale)), max(1, round(h * scale))
        self.rect = QRect((paper.width() - sw) // 2, (paper.height() - sh) // 2, sw, sh)
        self.scale = sw / w, sh / h
        self.ink = _Ink(size)
        # 長い直線も少しずつ進め、曲線と筆圧は render と同じ手順で描く。
        self.stride = max(3.0, max(w, h) / 180)
        self.visual_rate = 2 if paced else 1
        self.lift_frames = 1 if paced else 3
        if quick:
            # ラフ画は利用者が時間をかけて見たい工程ではない（見たいのは線画から先）。1 本ずつ筆で描くのは変えず、
            # 1 コマに進む道のりを QUICK 倍にし、筆を離す間を 1 コマにする
            self.stride *= QUICK
            self.lift_frames = 1
            # 鉛筆画のラフ画（斜線の調子まで描き込む）は線の長さが輪郭だけの版の 5〜20 倍あり、同じ速さでは窓で描き終えるのに
            # 数分かかった。中身は削らず、1 コマに進む道のりを延ばして QUICK_FRAMES コマ前後で描き終える。本数が多いときは
            # 筆を離す間のコマも入れない（1 本ごとに 1 コマ足すと、本数だけでコマの数が決まった）
            from math import hypot
            span = sum(hypot(b[0] - a[0], b[1] - a[1]) for line in strokes
                       for a, b in zip(line["points"], line["points"][1:]))
            self.stride = max(self.stride, span / QUICK_FRAMES)
            if len(strokes) > QUICK_FRAMES // 4:
                self.lift_frames = 0
        # 1 コマで進める刻みの数の上限。刻みは点の間（線の太さ前後）ごとなので、32 のままでは道のりを延ばしても 1 コマに
        # 太さの 32 倍しか進まず、鉛筆画のラフ画が 1,800〜3,400 コマかかった
        thin = min((float(line["width"]) for line in strokes if line.get("points")), default=1.0)
        self.steps_most = max(32, math.ceil(2 * self.stride / max(0.5, thin)) + 8) if quick else 32
        self.lifts = None
        if careful and not quick:
            # 線画・清書は 1 本ずつ時間をかけて引き、引き終えたら少し間を置いて次の線へ移る（間は線の番号で決め、毎回同じ再生にする）
            self.stride *= CAREFUL
            lo, hi = CAREFUL_LIFT
            self.lifts = [lo + (k * 7919) % (hi - lo + 1) for k in range(len(strokes))]
        if paced:
            # Follow the actual line, with a small finite preview budget. A
            # whole-stroke batch makes a long hair contour appear all at once.
            from math import hypot
            span = sum(hypot(b[0]-a[0],b[1]-a[1]) for line in strokes
                       for a,b in zip(line["points"],line["points"][1:]))
            self.stride=max(self.stride,span/58)
        self.rapid = rapid
        if rapid:
            from math import ceil
            self.batch_size = max(1, ceil(len(strokes) / 12))
            self.sheets = self._whole_strokes(strokes)
            self.deadline = None
        else:
            self.steps = self._steps(strokes)

    def _whole_strokes(self, strokes):
        for stroke in strokes:
            tip = None
            for tip, _distance in self.ink.draw(stroke):
                pass
            yield tip

    def _steps(self, strokes):
        for k, stroke in enumerate(strokes):
            drawn = False
            for tip, distance in self.ink.draw(stroke, step=self.stride):
                drawn = True
                yield tip, distance
            if drawn:
                for _ in range(self.lifts[k] if self.lifts else self.lift_frames):  # 筆を離す間を見せる
                    yield None, 0.0
        if not self.lift_frames:   # 最後の線の終わりまでを 1 コマに見せてから終える
            yield None, 0.0

    def frame(self):
        from PySide6.QtGui import QPainter
        if self.rapid:
            from time import monotonic
            now = monotonic()
            if self.deadline is None:
                self.deadline = now + .60
            elif now >= self.deadline:
                # Only for a preview overlay on an already committed image.
                # The real render is complete; don't postpone later work to
                # finish showing marks which are already on the layer.
                raise StopIteration
            tick_deadline = now + .010
            for j in range(self.batch_size):
                try:
                    tip = next(self.sheets)
                except StopIteration:
                    if j == 0:
                        raise
                    break
                if monotonic() >= tick_deadline:
                    break
        else:
            distance = 0.0
            for _ in range(self.steps_most):
                tip, length = next(self.steps)
                distance += length
                if tip is None or distance >= self.stride:
                    break
        # 途中の線は一時バッファのまま重ねる。確定済みの線に重ね塗りしない。
        ink = self.ink.image
        if self.ink.buffer is not None:
            ink = ink.copy()
            painter = QPainter(ink)
            buffer = self.ink.buffer
            if self.ink.clip is not None:
                # 途中の線も、描き終えた線と同じく clip の外を透明にして見せる（描いている間だけ外にはみ出して見えないように）
                buffer = buffer.copy()
                _clip_at(buffer, self.ink.origin.x(), self.ink.origin.y(), self.ink.clip)
            painter.drawImage(self.ink.origin, buffer)
            painter.end()
        if self.transparent:
            from PySide6.QtGui import QImage
            frame = QImage(self.paper.size(), QImage.Format_ARGB32_Premultiplied)
            frame.fill(0)
        else:
            frame = self.paper.copy()
        painter = QPainter(frame)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(self.opacity)
        painter.drawImage(self.rect, ink)
        painter.end()
        if tip is not None:
            x, y, r = tip
            sx, sy = self.scale
            tip = (self.rect.x() + x * sx, self.rect.y() + y * sy, r * sx)
            if not (0 <= x < ink.width() and 0 <= y < ink.height()):
                tip = None
        return frame, tip
