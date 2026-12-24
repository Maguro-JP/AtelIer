"""ラフ画とアタリのストローク（1 本 = つながった点の列と筆圧）の形を作る部品。

ストロークは辞書 {"tool", "color", "width", "points": [(x, y, 筆圧), ...], "what"} で持つ。
筆の部品（atelier/paint/tool_ops.Op の tool・color・size・points・pressures）へ 1 対 1 で写せる形にそろえる。
点の間は太さより狭くし、点々の線にしない（つながった線で描く決まり）。
"""
from __future__ import annotations

import math


def pressure_at(u: float, low: float = 0.3, high: float = 0.8, length: float | None = None, size: float | None = None,
                seed: int = 0) -> float:
    """人の手の形の筆圧: 始めは短く上がり（入り）、途中にゆるい強弱があり、終わりは長く下がる（抜き）。
    端が low、一番強い所が high（0.3〜0.8 は私の推測）。形は atelier/paint/stroke_pressure.human"""
    from atelier.paint.stroke_pressure import human
    return round(float(human(u, low, high, length, size, seed=seed)), 3)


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
    flat に筆圧を渡せば途中は一定で入りと抜きだけ弱い筆圧、渡さなければ人の手の形の筆圧（入り・強弱・抜き）にする"""
    from atelier.paint import stroke_pressure
    pts = clip_to(densify([tuple(p[:2]) for p in pts], step or max(0.5, width)), w, h)
    u, total = stroke_pressure.along(pts)
    seed = int(abs(pts[0][0]) * 7 + abs(pts[0][1]) * 13) if pts else 0
    if flat is not None:
        # 一定の筆圧の線（目安の真っ直ぐな線・ペンの影の線）も、入りと抜きは付ける。途中は一定のまま（途中で太さを変えると、
        # 縮めて見たとき線が段になって切れて見えた）
        prs = stroke_pressure.ends(u, flat, length=total, size=width) if len(pts) > 1 else [flat] * len(pts)
    else:
        prs = stroke_pressure.human(u, low, high, total, width, seed=seed) if len(pts) > 1 else [low] * len(pts)
    out = []
    for (x, y), p in zip(pts, prs):
        out.append((round(x, 2), round(y, 2), round(float(p), 3)))
    return {"tool": tool, "color": tuple(int(v) for v in color), "width": round(float(width), 2), "points": out, "what": what}


def length(st) -> float:
    pts = st["points"]
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def trace(mask):
    """真偽の升目の一番大きな塊の外周を、升目の中心の点の列（閉じた輪、時計回り）で返す（Moore の近傍の追跡）。点が無ければ []"""
    import numpy as np
    m = np.pad(np.asarray(mask, bool), 1)
    ys, xs = np.nonzero(m)
    if len(ys) == 0:
        return []
    k = int(np.lexsort((xs, ys))[0])   # 一番上の行の一番左
    start = (int(ys[k]), int(xs[k]))
    ring = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]   # 上から時計回り
    out = [start]
    cur, back = start, 6   # 左から入ってきたとみる
    for _ in range(4 * m.size):
        for i in range(8):
            d = (back + 1 + i) % 8
            ny, nx = cur[0] + ring[d][0], cur[1] + ring[d][1]
            if m[ny, nx]:
                back = (d + 4) % 8
                cur = (ny, nx)
                break
        else:
            break   # 1 升だけの塊
        if cur == start:
            break
        out.append(cur)
    return [(x - 1 + 0.5, y - 1 + 0.5) for y, x in out]


def rdp(pts, eps):
    """Ramer-Douglas-Peucker で、eps より小さい凹凸を落とした点の列"""
    if len(pts) < 3:
        return list(pts)
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    best, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        p = pts[i]
        d = abs(dy * (p[0] - a[0]) - dx * (p[1] - a[1])) / n if n else math.hypot(p[0] - a[0], p[1] - a[1])
        if d > best:
            best, idx = d, i
    if best <= eps:
        return [a, b]
    return rdp(pts[:idx + 1], eps)[:-1] + rdp(pts[idx:], eps)


def chaikin(pts, closed=True, times=2, keep=None):
    """角を落とす（Chaikin）。閉じた輪なら最後と最初の間も落とす。
    keep（画素）を渡すと、落とした角が元の角から keep より離れないようにする。辺の長さの 1/4 で落とすだけだと、長い辺どうしの
    角（家具・壁・窓）ほど大きく切れ、元の絵に無い斜めの線になる"""
    if keep is not None:
        for _ in range(times):
            if len(pts) < 3:
                return pts
            pts = _clip_corners(pts, closed, keep)
        return pts
    for _ in range(times):
        if len(pts) < 3:
            return pts
        src = pts + [pts[0]] if closed else pts
        out = [] if closed else [pts[0]]
        for a, b in zip(src, src[1:]):
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25))
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
        if not closed:
            out.append(pts[-1])
        pts = out
    return pts


def _clip_corners(pts, closed, keep):
    """chaikin の 1 回分。角ごとに、切る長さを辺の 1/4 と、切り口が角から keep 画素になる長さの短い方にする。
    ゆるい曲がりは切っても角から離れないので、今までどおり辺の 1/4 で丸まる"""
    n = len(pts)
    out = [] if closed else [pts[0]]
    if not closed:
        out.append((pts[0][0] * 0.75 + pts[1][0] * 0.25, pts[0][1] * 0.75 + pts[1][1] * 0.25))
    for i in range(0 if closed else 1, n if closed else n - 1):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        la, lc = math.dist(a[:2], b[:2]), math.dist(b[:2], c[:2])
        if not la or not lc:
            out.extend([(b[0], b[1])] * 2)
            continue
        ua, uc = ((a[0] - b[0]) / la, (a[1] - b[1]) / la), ((c[0] - b[0]) / lc, (c[1] - b[1]) / lc)
        half = math.hypot(ua[0] + uc[0], ua[1] + uc[1]) / 2   # 角の開きの半分の cos。両側を同じ長さ切った切り口は、角からその長さ × これだけ離れる
        most = keep / half if half > 1e-9 else math.inf
        ka, kc = min(la / 4, most), min(lc / 4, most)
        out.append((b[0] + ua[0] * ka, b[1] + ua[1] * ka))
        out.append((b[0] + uc[0] * kc, b[1] + uc[1] * kc))
    if not closed:
        out.append((pts[-2][0] * 0.25 + pts[-1][0] * 0.75, pts[-2][1] * 0.25 + pts[-1][1] * 0.75))
        out.append(pts[-1])
    return out


def outline(mask, scale, eps, longest):
    """升目の塊の大きな外形を、角を落とした長い線の並びにする。scale は升目 1 つの画素、eps は落とす凹凸の大きさ（画素）、
    longest は 1 本の長さの上限の目安（画素）。輪を大きく曲がる角で切り、長すぎる所は分け、隣の線と少し重ねて描く（ゆるい重ね）"""
    ring = trace(mask)
    if len(ring) < 4:
        return []
    ring = [(x * scale, y * scale) for x, y in ring]
    # 輪を一番上の点から始め、rdp は開いた列で掛ける（最初の点に戻る）
    simple = rdp(ring + [ring[0]], eps)[:-1]
    if len(simple) < 3:
        return []
    soft = chaikin(simple, closed=True, times=3)
    # 輪は縁の升目の中心を通るので、塊の本当の縁より升目半分だけ内側にある。外向きの法線へ升目半分押し出す
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(soft, soft[1:] + soft[:1]))
    side = 1.0 if area > 0 else -1.0
    pushed = []
    for i, b in enumerate(soft):
        a, c = soft[i - 1], soft[(i + 1) % len(soft)]
        tx, ty = c[0] - a[0], c[1] - a[1]
        tl = math.hypot(tx, ty) or 1.0
        pushed.append((b[0] + side * ty / tl * scale * 0.5, b[1] - side * tx / tl * scale * 0.5))
    soft = pushed
    # 大きく曲がる角（60 度より鋭い）の位置で切る
    n = len(soft)
    cuts = []
    for i in range(n):
        a, b, c = soft[i - 1], soft[i], soft[(i + 1) % n]
        v1 = (b[0] - a[0], b[1] - a[1])
        v2 = (c[0] - b[0], c[1] - b[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        if l1 and l2:
            cos = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
            if cos < 0.5:
                cuts.append(i)
    if not cuts:
        cuts = [0]
    pieces = []
    for j, c in enumerate(cuts):
        e = cuts[(j + 1) % len(cuts)]
        idx = list(range(c, e + 1)) if e > c else list(range(c, n)) + list(range(0, e + 1))
        pieces.append([soft[i % n] for i in idx])
    # 長すぎる線は分ける。短すぎる線は次の線へつなぐ
    out = []
    for p in pieces:
        total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(p, p[1:]))
        k = max(1, int(round(total / max(1.0, longest))))
        size = max(2, int(math.ceil(len(p) / k)))
        for s in range(0, len(p) - 1, size):
            out.append(p[s:s + size + 1])
    merged = []
    for p in out:
        L = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(p, p[1:]))
        if merged and L < longest * 0.25:
            merged[-1] = merged[-1] + p[1:]
        else:
            merged.append(p)
    # 線の両端を少し伸ばし、隣と重ねる（人がラフを描くときの線の重なり）
    res = []
    for p in merged:
        if len(p) >= 2:
            a, b = p[0], p[1]
            y, z = p[-2], p[-1]
            ext = eps * 0.5
            la, lz = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0, math.hypot(z[0] - y[0], z[1] - y[1]) or 1.0
            p = [(a[0] - (b[0] - a[0]) / la * ext, a[1] - (b[1] - a[1]) / la * ext)] + p + \
                [(z[0] + (z[0] - y[0]) / lz * ext, z[1] + (z[1] - y[1]) / lz * ext)]
        res.append(p)
    return res


# 描くための目安だけの線（中心の線、軸、印、肩と腰の線、目の高さ、パースの線）。ラフ画とアタリのレイヤーの中にだけ置き、
# あとの工程（線画の下敷き、模型の描き重ね、塗り）へ渡す絵には入れない。入れると、線画や塗りがその線を
# 形の線としてなぞり、仕上がりの真ん中にゴミの縦線が残った（利用者の指摘、2026-12-12）
GUIDE_NAMES = frozenset(("動きの線", "中心の軸", "中心線", "中心の印", "十字・横", "十字・縦", "頭身の区切り",
                         "消失点への線", "目の高さ", "地面", "塊の中心", "地平線", "斜面の向き", "目の位置",
                         # 肩と腰の線は体の傾きを測る横の目安で、輪郭ではない。前は形の線として線画の下敷きへ渡り、
                         # 線画が肩と腰の高さの横線をなぞる道が残っていた
                         "肩の線", "腰の線",
                         # 物の当たり（人物のほかの物の形をならした外形）は、形と大きさを測る目安で、線画がなぞる輪郭ではない
                         "物の当たり"))


def is_guide(what) -> bool:
    """ストロークの名前が、目安だけの線か（形の線ではない）"""
    what = str(what or "")
    return what in GUIDE_NAMES or what.endswith(("の印", "の軸", "の向き", "の骨", "の肉付き"))


def shape_only(strokes):
    """目安だけの線を除いたストロークの並び"""
    return [s for s in strokes or () if not is_guide(s.get("what"))]
