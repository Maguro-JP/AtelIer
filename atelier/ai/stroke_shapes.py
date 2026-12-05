"""ラフ画とアタリのストローク（1 本 = つながった点の列と筆圧）の形を作る部品。

ストロークは辞書 {"tool", "color", "width", "points": [(x, y, 筆圧), ...], "what"} で持つ。
筆の部品（atelier/paint/tool_ops.Op の tool・color・size・points・pressures）へ 1 対 1 で写せる形にそろえる。
点の間は太さより狭くし、点々の線にしない（つながった線で描く決まり）。
"""
from __future__ import annotations

import math


def pressure_at(u: float, low: float = 0.3, high: float = 0.8) -> float:
    """線の始めと終わりで弱く、中ほどで強い筆圧（0.3〜0.8 は私の推測）"""
    u = min(1.0, max(0.0, u))
    return round(low + (high - low) * math.sin(math.pi * u) ** 0.7, 3)


def densify(pts, step: float):
    """点の列を、隣り合う点の間が step 以下になるよう直線で補う"""
    out = []
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(math.ceil(d / step)))
        for k in range(n):
            t = k / n
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    if pts:
        out.append(tuple(pts[-1][:2]))
    return out


def spline(pts, closed: bool = False, per: int = 12):
    """点を通るなめらかな曲線（Catmull-Rom）。closed なら最後の点から最初の点へもつなぐ"""
    pts = [tuple(p[:2]) for p in pts]
    if len(pts) < 3:
        return pts
    ring = ([pts[-1]] + pts + pts[:2]) if closed else ([pts[0]] + pts + [pts[-1]])
    out = []
    n = len(pts) if closed else len(pts) - 1
    for i in range(n):
        p0, p1, p2, p3 = ring[i], ring[i + 1], ring[i + 2], ring[i + 3]
        for k in range(per):
            t = k / per
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    out.append(ring[n + 1] if not closed else pts[0])
    return out


def ellipse(cx, cy, rx, ry, turns: float = 1.0, start: float = -math.pi / 2, wobble: float = 0.0, rng=None, n: int = 48):
    """楕円を turns 周なぞる点の列。wobble（半径に対する割合）で手描きの揺れを付ける（rng は種を固定した乱数）"""
    k_all = max(8, int(n * turns))
    phase = rng.uniform(0, 2 * math.pi) if (rng is not None and wobble) else 0.0
    out = []
    for k in range(k_all + 1):
        a = start + 2 * math.pi * turns * k / k_all
        f = 1.0 + (wobble * math.sin(a * 2 + phase) if wobble else 0.0)
        out.append((cx + rx * f * math.cos(a), cy + ry * f * math.sin(a)))
    return out


def clip_to(pts, w, h):
    """絵の外の点を縁へ寄せる（窓は絵の大きさの外を描けない）"""
    return [(min(w - 1.0, max(0.0, x)), min(h - 1.0, max(0.0, y))) for x, y in pts]


def stroke(tool, color, width, pts, what, w, h, step=None, low=0.3, high=0.8, flat=None):
    """点の列からストロークの辞書を作る。点は step（既定は太さ）以下の間に補い、絵の中に収める。
    flat に筆圧を渡せば一定の筆圧、渡さなければ始めと終わりで弱い筆圧にする"""
    pts = clip_to(densify([tuple(p[:2]) for p in pts], step or max(0.5, width)), w, h)
    n = len(pts)
    out = []
    for k, (x, y) in enumerate(pts):
        p = flat if flat is not None else pressure_at(k / max(1, n - 1), low, high)
        out.append((round(x, 2), round(y, 2), p))
    return {"tool": tool, "color": tuple(int(v) for v in color), "width": round(float(width), 2), "points": out, "what": what}


def length(st) -> float:
    pts = st["points"]
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
