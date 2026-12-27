"""小さく写った手・足・顔の線の道を、引く前にそろえる。画面も模型も使わない。

全身の絵の手足と目は数十画素しか無く、元の大きさのままなぞると、草履の鼻緒と指が渦に、靴の甲の線が交差に、瞳が空の丸になった。
引いた後に直すのではなく、道を作る時に、手足は拡大してなぞり、目は左右の形を照らして欠けた線をそろえる。
値はどれも私の推測。
"""
from __future__ import annotations

import math

import numpy as np

ZOOM = 2              # 小さい手・足をなぞるときの拡大。3 倍以上は、布と髪の細かい切れ端が増えた
SMALL_SIDE = 200      # 囲みの短い辺がこれ（画素）より小さい手・足を拡大する。大きい手は元の大きさで形が取れる
LEAST = 7.0           # 拡大してなぞった線の、これより短い物（画素）は引かない
WINDOW = 320          # 拡大してなぞる切り出しの辺の下限（画素）
CRISP = 15.0          # 絵全体を拡大してなぞる、縁の鋭さの下限（Lab／画素。強い方から 5% の値）。生き物の写実の絵は 16〜21、堂と町は 9 まで
MORE_LINES = 1.1      # 絵全体を拡大してなぞった線の長さの合計が、元の大きさの線のこの倍を超えたら使わない
CRISP_LONGEST = 1024  # 絵全体を拡大してなぞる絵の長い辺の上限（画素。広さの分だけ時間が増える）
STEP = 25.0           # 物の境とみる、両脇の色の差（Lab）
SCRAP = 0.22          # 物の境でも暗い筋でもない線を切れ端とみる長さ（囲みの短い辺の倍）
JOIN = 0.16           # 肌の縁の上で切れた線をつなぐ距離の上限（囲みの短い辺の倍）
SNAP = 6.0            # 囲みの縁で切った線の端どうしをつなぐ距離（画素）
SAME = 3.0            # 元の道と拡大した道を、同じ線とみる距離（画素）
TOUCH = 1.5           # 端がほかの線に触れているとみる距離（画素）
BROKEN = 5            # 途中が抜けたとみる長さ（画素）
SEEN = 6.0            # 元の道が絵の境の上にあるとみる、両脇の色の差（Lab。床に落ちた影の縁は 8 ほど）
LID_SHARE = 0.8      # 上まぶたの幅が、もう片方の目のこの割合より短い目は、線の一部しか読めていない
LID_SEEN = 0.6        # もう片方から写したまぶたの下に、暗い線がこの割合より続いていれば採る
SHINE_REACH = 1.15    # 光の丸が読めない目で、光を探す瞳の輪の広さ（測った瞳の倍）
PUPIL = (0.25, 0.5)   # 瞳孔の半径の範囲（瞳の半径の倍）
THIN = 3.0            # 細い輪とみる、2 本の線の間の平均（画素）。線の太さと同じほどなので、輪のままでは黒い塊になる
NOSE = (0.15, 0.9, 0.35)   # 鼻を探す所（2 つの目の真ん中から下へ、始めと終わり。横の半分。目の間の倍）
NOSE_RING = (0.35, 0.6)    # 光の縁とみる、丸まった道の大きさの上限（目の間の倍）と、両端の間の長さの上限（道の長さの倍）。口は伸びているか、もっと広い
VALLEY = 2.5          # 描かれた線とみる、両脇より暗い差（Lab の明るさ）
BONE = 0.2            # 胴と手足の内側とみる幅（骨の両側。肩の幅の倍）
TORSO = 1.5           # 腰の点が無いときの、肩から腰まで（肩の幅の倍）
WEAR = 4.0            # 服とみて広げる距離の上限（BONE の幅の倍）
SAME_CLOTH = 0.45     # 同じ色の続きのうち、これより多くが骨の上に載れば同じ服とみる


def _length(path):
    return sum(math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:]))


def limbs(paths, major, picture, boxes):
    """手・足の囲み boxes の中の道を、拡大した絵からなぞった道に替える。返すのは (道, 主の線の数)。
    替えるのは、拡大した絵の方が続けて読めた線だけ。囲みには腕・袖・床と机の影の縁も入り、中を全部入れ替えると、
    元の大きさで 1 本に読めていたそれらの線が、点々に切れたり抜けたりした"""
    from atelier.ai import stroke_shapes, trace_lines
    boxes = [b for b in boxes or () if min(b[2] - b[0], b[3] - b[1]) < SMALL_SIDE]
    for group in _touching(boxes):
        found = _enlarged_paths(picture, group)
        box = [tuple(b) for b in group]
        inner = [(run, a, b) for p in found for run, a, b in trace_lines._split_at(p, box, True) if _length(run) >= LEAST]
        inner = _closed_skin(_without_shine(inner, picture, group), picture, group)
        if not inner:
            continue
        whole = _better_whole(paths, picture, box, inner)
        inner = _beside(inner, [run for runs in whole.values() for run in runs])
        inner = [(type(run)(stroke_shapes.rdp(run, 0.3)), a, b) for run, a, b in inner]
        gates = [q for p, a, b in inner for q, cut in ((p[0], a), (p[-1], b)) if cut]
        long, short = [], []
        for i, p in enumerate(paths):
            for run, a, b in _outside(p, box, whole.get(i, ())):
                if (a or b) and _length(run) < trace_lines.CORE_LEAST:
                    continue
                run = list(stroke_shapes.rdp(run, 0.3)) if a or b else p
                for cut, end in ((a, False), (b, True)):
                    if cut and gates:
                        tip = run[-1 if end else 0]
                        to = min(gates, key=lambda q: math.dist(q[:2], tip[:2]))
                        if math.dist(to[:2], tip[:2]) <= SNAP:
                            run = run + [tuple(to[:2])] if end else [tuple(to[:2])] + run
                (long if i < major else short).append(type(p)(run) if a or b else p)
        least = trace_lines.MAJOR * min(picture.size)
        for p, _a, _b in inner:
            (long if _length(p) >= least else short).append(p)
        paths, major = long + short, len(long)
    return paths, major


def _in(box, dense):
    return np.array([any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in box) for x, y in dense])


def _stretches(on):
    """真の続く所の (始め, 終わり)"""
    edge = np.flatnonzero(np.diff(np.r_[0, np.asarray(on, int), 0]))
    return list(zip(edge[::2], edge[1::2]))


def _breaks(at, near, owner, runs, trees):
    """道 at の上を、拡大した道 runs が切れずに続いているか。near は点ごとの、すぐ脇にある点の番号。
    次の線へ移る所では、その場で 2 本が触れ合っていなければ切れとみる（離れた所でつながっていても、見た目は切れている）"""
    on = None   # 道の始めから切れずにたどれる線
    for q, ids in zip(at, near):
        now = {int(owner[i]) for i in ids}
        if not now:
            continue
        if on is None:
            on = now
            continue
        on = (on & now) | {j for j in now - on if any(
            math.dist(end, q) <= 2 * SAME and trees[v].query(end)[0] <= TOUCH
            for i in on for u, v in ((i, j), (j, i)) for end in (runs[u][0], runs[u][-1]))}
        if not on:
            return True
    return False


def _better_whole(paths, picture, box, inner):
    """囲みの中の元の道のうち、そのまま残す所を {道の番号: [点の列]} で返す。残すのは、全部が絵の境か筋の上にあり、
    拡大した道では途中が切れるか抜ける所。拡大した道で端まで続く線、絵に根拠の無い線（指をまたいだ線）、
    拡大した道に無い肌の中の線（照りと影の縁）は残さない。囲みの外から続いて来る線は、肌の色の机の上でも残す"""
    from scipy import ndimage
    from scipy.spatial import cKDTree
    from skimage.color import rgb2lab
    from atelier.ai import subject_shape, trace_lines
    lab = ndimage.gaussian_filter(rgb2lab(np.asarray(picture)), (0.6, 0.6, 0)).astype(np.float32)
    in_skin = ndimage.binary_erosion(subject_shape.skin(picture), iterations=2)
    runs = [np.asarray([q[:2] for q in trace_lines._dense(run)], float) for run, _a, _b in inner]
    owner = np.repeat(np.arange(len(runs)), [len(run) for run in runs])
    tree, trees = cKDTree(np.concatenate(runs)), [cKDTree(run) for run in runs]
    out = {}
    for i, p in enumerate(paths):
        dense = [tuple(q[:2]) for q in trace_lines._dense(p)]
        for start, end in _stretches(_in(box, dense)):
            run = dense[start:end]
            if len(run) < LEAST:
                continue
            at = np.asarray(run, float)
            near = tree.query_ball_point(at, SAME)
            seen = np.array([len(n) > 0 for n in near])
            missing = [(a, b) for a, b in _stretches(~seen) if b - a >= BROKEN]
            through = start > 0 or end < len(dense)   # 囲みの外から続いて来る線
            if through and not missing and not _breaks(at, near, owner, runs, trees):
                continue   # 拡大した道でも 1 本に続いている
            if not through and sum(b - a for a, b in missing) < 0.5 * len(run):
                continue   # 囲みの中だけの線は、手と足の細かい形。拡大した道に無い物だけを残す
            dark, step = _sides(lab, run)
            if any(b - a > BROKEN + 1 for a, b in _stretches((dark < VALLEY) & (step < SEEN))):
                continue
            q = np.clip(np.rint(at).astype(int), 0, (picture.width - 1, picture.height - 1))
            flesh = in_skin[q[:, 1], q[:, 0]]
            if any(max((d - c for c, d in _stretches(flesh[a:b])), default=0) >= BROKEN for a, b in missing
                   if not (a == 0 and start > 0 or b == len(run) and end < len(dense))):
                continue
            out.setdefault(i, []).append(run)
    return out


def _outside(path, box, whole):
    """道のうち、囲みの外と、そのまま残す所 whole を (点の列, 始めが切り口か, 終わりが切り口か) で返す"""
    from atelier.ai import trace_lines
    dense = [tuple(q[:2]) for q in trace_lines._dense(path)]
    stay = {q for run in whole for q in run}
    keep = ~_in(box, dense) | np.array([q in stay for q in dense])
    return [(dense[a:b], a > 0, b < len(dense)) for a, b in _stretches(keep) if b - a >= 2]


def _beside(inner, whole):
    """残した元の線 whole のすぐ脇を並んで走る所を、拡大した道から外す。切り口は、残した線の上まで延ばす"""
    from scipy.spatial import cKDTree
    from atelier.ai import trace_lines
    if not whole:
        return inner
    spots = np.concatenate([np.asarray(run, float) for run in whole])
    tree, out = cKDTree(spots), []
    for run, a, b in inner:
        dense = [tuple(q[:2]) for q in trace_lines._dense(run)]
        far, at = tree.query(np.asarray(dense, float))
        if far.max() <= 2 * SAME:
            continue   # 端から端まで脇を走る短い線は、同じ線の 2 本目
        double = np.zeros(len(dense), bool)
        for i, j in _stretches(far <= SAME):
            double[i:j] = j - i > 3 * SAME   # 交わる線は、短くしか近づかない
        if not double.any():
            out.append((run, a, b))
            continue
        for i, j in _stretches(~double):
            part = dense[i:j]
            if i:
                part = [tuple(spots[at[i]])] + part
            if j < len(dense):
                part = part + [tuple(spots[at[j - 1]])]
            if _length(part) >= LEAST + SAME:
                out.append((type(run)(part), a and i == 0, b and j == len(dense)))
    return out


def _touching(boxes):
    """重なる囲みを組にする（両足は重なることが多い。別々になぞると、片方の縁でもう片方の靴の線が切れた）"""
    groups = []
    for b in boxes:
        near = [g for g in groups if any(b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3] for o in g)]
        groups = [g for g in groups if g not in near] + [[o for g in near for o in g] + [b]]
    return groups


def _enlarged_paths(picture, group):
    """囲みの組の周りを ZOOM 倍にしてなぞった道（元の絵の座標）。
    なぞりには拡大した倍率を渡し、拡大も trace_lines と同じ、縁の脇に暗い筋の出ない方法で行う。どちらも欠くと、1 本の線の両脇の
    色の境まで別の線と読まれ、指の中と靴の縁が二重三重になった。切り出しが小さすぎると、切れた線をつなぐ距離（絵の辺の割合）が
    1 画素ほどになって指の股が切れるので、WINDOW までは周りも一緒に切り出す"""
    from atelier.ai import trace_lines
    x0, y0, x1, y1 = (f(b[k] for b in group) for k, f in enumerate((min, min, max, max)))
    r = 0.25 * max(x1 - x0, y1 - y0)   # 縁の線の向きを、囲みの外まで見て決める
    rx, ry = (round(max(r, (WINDOW - side) / 2)) for side in (x1 - x0, y1 - y0))
    ax, ay = max(0, x0 - rx), max(0, y0 - ry)
    part = trace_lines._enlarged(picture.crop((ax, ay, min(picture.width, x1 + rx), min(picture.height, y1 + ry))), ZOOM)
    return _back(trace_lines.paths(part, scale=ZOOM)[0], ax, ay)


def _back(paths, ax=0, ay=0):
    """拡大した絵の道を、元の絵の座標へ戻す"""
    return [type(p)(((q[0] + 0.5) / ZOOM - 0.5 + ax, (q[1] + 0.5) / ZOOM - 0.5 + ay) for q in p) for p in paths]


def crisp(picture):
    """縁のくっきりした、大きくない絵か。人物の写らない絵では手足の囲みが無いので、こういう絵は全体を拡大してなぞる
    （生き物の足の指と目の輪が、元の大きさでは地面の線とつながった）。縁のぼけた場面を拡大すると、薄い形が抜け、縁が何重にもなった"""
    from scipy import ndimage
    from skimage.color import rgb2lab
    if max(picture.size) > CRISP_LONGEST:
        return False
    lab = rgb2lab(np.asarray(picture))
    return float(np.percentile(np.sqrt(sum(ndimage.gaussian_gradient_magnitude(lab[..., c], 0.7) ** 2 for c in range(3))), 95)) >= CRISP


def enlarged(picture, scene, paths, major):
    """絵全体を拡大してなぞった (道, 主の線の数)。元の大きさの道 paths より線がずっと増える絵では、paths のまま。
    長い髪と着物のひだのように細い筋の束がある絵では、拡大すると 1 本の筋の両脇が別の線に分かれ、全体が黒く込み合った"""
    from atelier.ai import trace_lines
    found, main = trace_lines.paths(trace_lines._enlarged(picture, ZOOM), figure=False, scale=ZOOM, scene=scene)
    found = _back(found)
    kept = [_length(p) >= LEAST for p in found]
    fine = [p for p, k in zip(found, kept) if k]
    if sum(map(_length, fine)) > MORE_LINES * sum(map(_length, paths)):
        return paths, major
    return fine, sum(kept[:main])


def _sides(lab, path):
    """道の点ごとの、(両脇より暗い差, 両脇の色の差)"""
    from scipy import ndimage
    q = np.asarray(path, float)[:, :2]
    t = np.gradient(ndimage.gaussian_filter1d(q, 2, axis=0, mode="nearest"), axis=0)
    n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.hypot(*t.T), 1e-6)[:, None]

    def at(r, channels=(0, 1, 2)):
        z = q + r * n
        return np.stack([ndimage.map_coordinates(lab[..., c], [z[:, 1], z[:, 0]], order=1, mode="nearest") for c in channels], 1)
    a, b = at(3.0), at(-3.0)
    middle = np.min([at(r, (0,))[:, 0] for r in (-1, -0.5, 0, 0.5, 1)], axis=0)
    dark, step = np.minimum(a[:, 0], b[:, 0]) - middle, np.linalg.norm(a - b, axis=1)
    return ndimage.median_filter(dark, 7, mode="nearest"), ndimage.median_filter(step, 7, mode="nearest")


def _without_shine(inner, picture, group):
    """光と照りの縁をなぞった道を外す。線は、両脇より暗い筋か、物の境。照りの縁はどちらでもなく、塗りの工程が描く。
    肌の中の弱い色の段はどの長さでも、ほかの物の中では短い切れ端だけを外す"""
    from scipy import ndimage
    from skimage.color import rgb2lab
    from atelier.ai import trace_lines
    lab = ndimage.gaussian_filter(rgb2lab(np.asarray(picture)), (0.6, 0.6, 0)).astype(np.float32)
    inside = ndimage.binary_erosion(skin_of(picture, group), iterations=3)
    scrap = SCRAP * min(min(b[2] - b[0], b[3] - b[1]) for b in group)
    out = []
    for run, a, b in inner:
        dense = [tuple(q[:2]) for q in trace_lines._dense(run)]
        if len(dense) < 3:
            continue
        dark, step = _sides(lab, dense)
        faint = (dark < VALLEY) & (step < STEP)
        at = np.clip(np.rint(np.asarray(dense)).astype(int), 0, (picture.width - 1, picture.height - 1))
        in_skin = inside[at[:, 1], at[:, 0]].mean() > 0.5
        if faint.mean() > 0.5 and (in_skin or _length(run) < scrap):
            continue
        out.append((run, a, b))
    return out


def _closed_skin(inner, picture, group):
    """肌の縁の上で切れている線の端どうしをつなぐ。壁と肌の明るさが近い指の股で、輪郭が切れた。
    つなぐのは、間がずっと肌の縁の上にある組だけ"""
    from skimage.graph import route_through_array
    from scipy import ndimage
    from scipy.spatial import cKDTree
    from atelier.ai import trace_lines
    if not inner:
        return inner
    # 節の線と爪で割れた肌を埋め、外の輪郭だけを見る（節の線の端どうしをつなぐと、手の甲に稲妻の形が出た）
    skin = ndimage.binary_fill_holes(ndimage.binary_closing(skin_of(picture, group), iterations=3))
    edge = ndimage.binary_dilation(skin) & ~ndimage.binary_erosion(skin)
    away = ndimage.distance_transform_edt(~edge) if edge.any() else None
    if away is None:
        return inner
    reach = JOIN * min(min(b[2] - b[0], b[3] - b[1]) for b in group)
    inner = [[run, a, b] for run, a, b in inner]
    w, h = picture.size

    def cell(q):
        return min(h - 1, max(0, round(q[1]))), min(w - 1, max(0, round(q[0])))
    ends = [(i, e) for i, (_r, a, b) in enumerate(inner) for e, cut in ((0, a), (-1, b)) if not cut and away[cell(inner[i][0][e])] <= 3]
    pairs = sorted((math.dist(inner[i][0][e][:2], inner[j][0][f][:2]), i, e, j, f) for n, (i, e) in enumerate(ends) for j, f in ends[n + 1:] if i != j)
    used, extra = set(), []
    lines = cKDTree(np.concatenate([np.asarray([q[:2] for q in trace_lines._dense(run)], float) for run, _a, _b in inner]))
    for far, i, e, j, f in pairs:
        if far > reach:
            break
        if (i, e) in used or (j, f) in used or far < 1:
            continue
        p, q = cell(inner[i][0][e]), cell(inner[j][0][f])
        y0, x0 = max(0, min(p[0], q[0]) - 12), max(0, min(p[1], q[1]) - 12)
        near = away[y0:max(p[0], q[0]) + 13, x0:max(p[1], q[1]) + 13]
        route, _cost = route_through_array(0.1 + near ** 2, (p[0] - y0, p[1] - x0), (q[0] - y0, q[1] - x0), geometric=True)
        route = np.asarray(route)
        if near[route[:, 0], route[:, 1]].max() > 3 or len(route) > 1.6 * far + 4:
            continue
        way = ndimage.gaussian_filter1d(route[:, ::-1].astype(float) + (x0, y0), 1.5, axis=0, mode="nearest")
        if lines.query(way)[0].max() < SAME:
            continue   # 間には、もう線がある。脇に並べて引くと、手首に小さな輪が残った
        way = [tuple(inner[i][0][e][:2])] + [tuple(v) for v in way[1:-1]] + [tuple(inner[j][0][f][:2])]
        used |= {(i, e), (j, f)}
        extra.append([type(inner[i][0])(way), False, False])
    return inner + extra


def fit_limbs(strokes, boxes, tool=None):
    """小さい手・足の線を、囲みの大きさに合う細さにする（顔の fit_close と同じ決まり）。体と同じ太さでは、指と靴の線がくっついて黒い塊になった"""
    from atelier.ai import scene_strokes
    for x0, y0, x1, y1 in boxes or ():
        side = min(x1 - x0, y1 - y0)
        if side < SMALL_SIDE:
            around = max(x1 - x0, y1 - y0) / 2 / scene_strokes.CLOSE_REACH[0]
            strokes = scene_strokes.fit_close(strokes, ((x0 + x1) / 2, (y0 + y1) / 2, around, side / SMALL_SIDE), tool)
    return strokes


def _nose(points):
    a, b = (points or {}).get("left_eye"), (points or {}).get("right_eye")
    if a is None or b is None:
        return None
    a, b = sorted((tuple(map(float, a[:2])), tuple(map(float, b[:2]))))
    gap = math.dist(a, b)
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (b[0] - a[0]) / gap, (b[1] - a[1]) / gap, gap) if gap > 4 else None


def thin_rings(paths, box):
    """囲み box（口）の中の細い輪を、2 本の線の真ん中を通る 1 本に替える。閉じた口の線は暗い筋で、大きくしてなぞると
    筋の上の縁と下の縁が輪になる。小さい顔では間が線の太さより狭く、口が黒い塊になった"""
    from atelier.ai import trace_lines
    out = []
    for p in paths:
        q = np.asarray([v[:2] for v in trace_lines._dense(p)], float)
        if (len(q) < 6 or math.dist(q[0], q[-1]) > TOUCH or (q < box[:2]).any() or (q > box[2:]).any()
                or 0.5 * abs(np.dot(q[:-1, 0], q[1:, 1]) - np.dot(q[1:, 0], q[:-1, 1])) > THIN * _length(q) / 2):
            out.append(p)
            continue
        far = np.linalg.norm(q[:, None] - q[None], axis=-1)
        i, j = sorted(np.unravel_index(far.argmax(), far.shape))
        halves = [q[i:j + 1], np.concatenate([q[j:], q[1:i + 1]])[::-1]]

        def even(half):
            at = np.r_[0, np.cumsum(np.linalg.norm(np.diff(half, axis=0), axis=1))]
            return np.stack([np.interp(np.linspace(0, at[-1], 12), at, half[:, k]) for k in (0, 1)], 1)
        out.append(type(p)(tuple(v) for v in (even(halves[0]) + even(halves[1])) / 2))
    return out


def without_nose_light(paths, major, picture, points):
    """鼻先の光の縁を引いた道を外す。光の縁は塗りの境で、線ではない（丸い輪の鼻になった）。暗い線（鼻の穴、鼻筋）は残す"""
    from scipy import ndimage
    from skimage.color import rgb2lab
    from atelier.ai import stroke_shapes, trace_lines
    face = _nose(points)
    if face is None:
        return paths, major
    mx, my, tx, ty, gap = face
    light = ndimage.gaussian_filter(rgb2lab(np.asarray(picture))[..., 0], 0.6)
    out, count = [], 0
    for i, p in enumerate(paths):
        q = np.asarray(trace_lines._dense(p), float)[:, :2]
        d = q - (mx, my)
        along, down = (d @ (tx, ty)) / gap, (d @ (-ty, tx)) / gap
        near = (np.abs(along) < NOSE[2]) & (down > NOSE[0]) & (down < NOSE[1])
        ring = (len(q) >= 3 and near.all() and max(np.ptp(along), np.ptp(down)) < NOSE_RING[0]
                and math.dist(q[0], q[-1]) < NOSE_RING[1] * _length(q))
        if not ring:   # 鼻の外へ出る線（輪郭、髪）と口は触らない
            out.append(p)
            count += i < major
            continue
        t = np.gradient(ndimage.gaussian_filter1d(q, 1.5, axis=0, mode="nearest"), axis=0)
        n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.hypot(*t.T), 1e-6)[:, None]

        def at(r):
            z = q + r * n
            return ndimage.map_coordinates(light, [z[:, 1], z[:, 0]], order=1, mode="nearest")
        dark = np.minimum(at(3.0), at(-3.0)) - np.minimum(np.minimum(at(0.0), at(1.0)), at(-1.0)) > VALLEY
        dark = ndimage.median_filter(dark, 5, mode="nearest")
        for run in np.split(np.arange(len(q)), np.flatnonzero(np.diff(dark.astype(int))) + 1):
            if dark[run[0]] and len(run) >= 3:
                out.append(type(p)(stroke_shapes.rdp([tuple(v) for v in q[run]], 0.3)))
                count += i < major
    return out, count


def eye_boxes(boxes, eyes):
    """目を大きくしてなぞる囲み boxes（左の目、右の目、口）の横を、測れた目の幅に縮める。
    囲みは目の間の割合で決まるので、顔の端に近い目では横の耳まで入り、耳が黒い切れ端になった"""
    if len(boxes) != 3 or not eyes or len(eyes) != 2:
        return boxes
    out = []
    for box, eye in zip(boxes, sorted(eyes, key=lambda e: e["iris"][0])):
        x0, _y0, x1, _y1 = eye["box"]
        more = 0.1 * (x1 - x0)
        out.append((max(box[0], x0 - more), box[1], min(box[2], x1 + more), box[3]) if x0 < box[2] and box[0] < x1 else box)
    return out + [boxes[2]]


def whole_eyes(eyes, picture):
    """測った 2 つの目の、読めなかったまぶたを、もう片方の目の形を裏返してそろえる。写した所に暗い線が無ければ使わない。
    光の縁は、画素の段を拾ったぎざぎざの輪なので、同じ広さの楕円にする"""
    from scipy import ndimage
    if not eyes:
        return eyes
    eyes = [dict(e, shines=[_round(s) for s in e.get("shines") or _wider_shines(e, picture)]) for e in eyes]
    if len(eyes) != 2:
        return eyes
    light = ndimage.gaussian_filter(np.asarray(picture.convert("L"), np.float32), 0.7)
    left, right = (np.array(e["iris"][:2], float) for e in eyes)
    way = (right - left) / max(np.linalg.norm(right - left), 1e-6)
    down = np.array([-way[1], way[0]])
    for k, (e, other) in enumerate((eyes, eyes[::-1])):
        if _length(e["upper"]) >= LID_SHARE * _length(other["upper"]):
            continue
        here, there = (left, right) if k == 0 else (right, left)

        def turned(line):
            d = np.asarray(line, float).reshape(-1, 2) - there
            return here - (d @ way)[:, None] * way + (d @ down)[:, None] * down
        lid, low = turned(other["upper"]), turned(other["lower"])

        def dark(z):
            return ndimage.map_coordinates(light, [z[:, 1], z[:, 0]], order=1, mode="nearest")
        gap = 0.25 * e["iris"][3]
        steps = np.linspace(-gap, gap, 5)
        seen = dark(lid - 2 * gap * down) - np.min([dark(lid + s * down) for s in steps], axis=0) > 20
        if seen.mean() < LID_SEEN:
            continue
        every = np.concatenate([lid, low, [here - e["iris"][2:], here + e["iris"][2:]]])
        x0, y0 = np.floor(every.min(axis=0)).astype(int)
        x1, y1 = np.ceil(every.max(axis=0)).astype(int) + 1
        inner = 0.15 * (x1 - x0)   # 目の線の部品は囲みをこの幅だけ広げて前の線を消す。目頭と下の側は、広げると鼻の線に掛かるので先に縮める
        x0, x1, y1 = x0 + inner * (here @ way > there @ way), x1 - inner * (here @ way < there @ way), y1 - inner
        x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(picture.width, int(x1)), min(picture.height, int(y1))
        eyes[k] = dict(e, upper=[tuple(q) for q in lid], lower=[tuple(q) for q in low] or e["lower"], box=(x0, y0, x1, y1),
                       mask=np.ones((y1 - y0, x1 - x0), bool), width=float(x1 - x0), height=float(y1 - y0))
        break
    return eyes


def _wider_shines(eye, picture):
    """瞳の縁に掛かる光。瞳の輪は 1〜2 画素の測りの揺れで小さく出ることがあり、その輪の内だけを探すと、片目だけ光の丸が抜けた"""
    from atelier.person import eye_strokes
    x0, y0, x1, y1 = eye["box"]
    cx, cy, rx, ry = eye["iris"]
    lum, sat = eye_strokes._lum_sat(np.asarray(picture)[y0:y1, x0:x1])
    found = eye_strokes._shines(lum, sat, eye["mask"], (x0, y0), (cx, cy, SHINE_REACH * rx, SHINE_REACH * ry))
    return [loop for loop in found if np.mean([q[1] for q in loop]) <= cy]   # 中心より下の白い所は、瞳の下の反射


def _round(loop):
    q = np.asarray(loop, float)
    middle = q.mean(axis=0)
    size, turn = np.linalg.eigh(np.cov((q - middle).T))
    a = np.linspace(0, 2 * math.pi, 24, endpoint=False)
    ring = np.stack([np.cos(a), np.sin(a)], 1) * np.sqrt(2 * np.maximum(size, 0.1))
    return [tuple(v) for v in middle + ring @ turn.T]


def with_pupils(strokes, eyes, picture):
    """瞳の丸の中に、元の絵の瞳孔（一番暗い塊）の線を足す。瞳の線（eye_strokes）のすぐ後に引く。
    瞳孔が読めない目（瞳の中に、周りより暗い所が無い）には足さない。上まぶたに掛からない瞳は輪が最後の 1 こま手前で終わるので、閉じる"""
    from scipy import ndimage
    from atelier.ai import stroke_shapes
    light = ndimage.gaussian_filter(np.asarray(picture.convert("L"), np.float32), 0.8)
    left, out = list(eyes or ()), []
    for st in strokes:
        if st.get("what") != "目・瞳" or not left:
            out.append(st)
            continue
        middle = np.mean([p[:2] for p in st["points"]], axis=0)
        eye = min(left, key=lambda e: math.dist(e["iris"][:2], middle))
        left.remove(eye)
        cx, cy, rx, ry = eye["iris"]
        ends = st["points"][0], st["points"][-1]
        if math.dist(ends[0][:2], ends[1][:2]) < 0.2 * rx:   # 両端が細いままだと、つないだ所だけ線が切れて見える
            even = np.median([p[2] for p in st["points"]])
            st = dict(st, points=[(x, y, max(p, float(even))) for x, y, p in (*st["points"], ends[0])])
        out.append(st)
        yy, xx = np.mgrid[max(0, int(cy - ry)):int(cy + ry) + 1, max(0, int(cx - rx)):int(cx + rx) + 1]
        yy, xx = yy[(yy[:, 0] < light.shape[0])], xx[(yy[:, 0] < light.shape[0])]
        away = np.hypot((xx - cx) / rx, (yy - cy) / ry)
        part = light[yy, np.minimum(xx, light.shape[1] - 1)]
        inside = away < 0.7
        rim = part[(away > 0.55) & (away < 0.95) & (yy > cy)]
        if inside.sum() < 6 or not rim.size:
            continue
        floor = np.percentile(part[inside], 10)
        if np.median(rim) - floor < 12:
            continue
        core = inside & (part < floor + 0.35 * (np.median(rim) - floor))
        px, py = xx[core].mean(), yy[core].mean()
        size = float(np.clip(math.sqrt(core.sum() / (math.pi * rx * ry)), *PUPIL))
        px, py = cx + np.clip(px - cx, -0.25 * rx, 0.25 * rx), cy + np.clip(py - cy, -0.25 * ry, 0.25 * ry)
        a = np.linspace(-math.pi / 2, 1.5 * math.pi, 28)
        ring = [(px + size * rx * math.cos(t), py + size * ry * math.sin(t)) for t in a]
        out.append(stroke_shapes.stroke(st["tool"], st["color"], st["width"], ring, "目・瞳孔", *picture.size,
                                        step=max(0.4, st["width"] * 0.3), flat=0.8))
    return out


def limb_edges(picture, boxes):
    """手・足の肌と、すぐ外の物の境の画素（真偽の配列）。壁と肌の色が近いと、指の輪郭を色の境と読んで薄い灰色で引いた。
    部位分けがあれば border_lines が自分で見分けるので、これは部位分けの読めない絵だけに渡す"""
    from scipy import ndimage
    out = np.zeros((picture.height, picture.width), bool)
    for box in boxes or ():
        x0, y0, x1, y1 = box
        skin = skin_of(picture, [box])[y0:y1, x0:x1]
        out[y0:y1, x0:x1] |= ndimage.binary_dilation(skin, iterations=3) & ~ndimage.binary_erosion(skin, iterations=3, border_value=1)
    return out


def skin_of(picture, boxes):
    """囲みごとの、真ん中に多く縁に少ない色の塊（手・足の肌。靴なら靴）の画素（真偽の配列）"""
    from scipy import ndimage
    from scipy.cluster.vq import kmeans2
    from skimage.color import rgb2lab
    out = np.zeros((picture.height, picture.width), bool)
    lab = rgb2lab(np.asarray(picture)).astype(np.float32) * np.array([0.6, 1.0, 1.0], np.float32)
    for x0, y0, x1, y1 in boxes or ():
        a = ndimage.gaussian_filter(lab[y0:y1, x0:x1], (0.8, 0.8, 0))
        h, w = a.shape[:2]
        yy, xx = np.mgrid[:h, :w]
        away = np.hypot((xx - w / 2) / w, (yy - h / 2) / h)
        step = max(1, int(math.sqrt(h * w / 12000)))
        colors = a[::step, ::step].reshape(-1, 3)
        n = min(14, len(np.unique(colors.round(1), axis=0)))
        if n < 2:
            continue
        middle, which = kmeans2(colors, n, seed=0, minit="++")
        at = away[::step, ::step].ravel()
        inside = np.bincount(which[at < 0.22], minlength=n) / max(1, (at < 0.22).sum())
        ring = np.bincount(which[at > 0.42], minlength=n) / max(1, (at > 0.42).sum())
        own = (inside > 0) & (inside > 2 * ring) & (np.linalg.norm(middle - middle[inside.argmax()], axis=1) < 16)
        skin = own[np.stack([np.linalg.norm(a - m, axis=-1) for m in middle], -1).argmin(-1)]
        skin = ndimage.binary_opening(ndimage.binary_closing(skin, iterations=1), iterations=1)
        parts, _n = ndimage.label(skin)
        ids = np.unique(parts[away < 0.22])
        skin = np.isin(parts, ids[ids > 0])
        out[y0:y1, x0:x1] |= skin
    return out


def clothed(picture, points):
    """部位分けの無い人物の絵で、影の斜線を引いてよい所（服）（真偽の配列）。胴と手足の骨の上の、肌でない所から、同じ色の続く所へ広げる
    （骨の太さだけでは、袴と広い袖の影が全部外れた）。腰の点が無い上半身の絵は、肩からまっすぐ下を胴とみる。
    肩の点が無ければ None（人物と壁を見分けられないので、斜線を引かない）"""
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from skimage.color import rgb2lab
    from atelier.ai import ink_shadow, subject_shape
    from atelier.dev.pro_flow import line_borders
    p = {k: tuple(map(float, v[:2])) for k, v in (points or {}).items()}
    one, two = p.get("left_shoulder"), p.get("right_shoulder")
    if one is None or two is None:
        return None
    down = TORSO * math.dist(one, two)
    low = [p.get(f"{side}_hip") or (q[0], q[1] + down) for side, q in (("right", two), ("left", one))]
    trunk = [one, two, *low]
    half = BONE * max(math.dist(one, two), 0.4 * math.dist(one, low[1]))
    sheet = Image.new("L", picture.size, 0)
    pen = ImageDraw.Draw(sheet)
    pen.polygon(trunk, fill=255)
    for side in ("left", "right"):
        for chain in (("shoulder", "elbow", "wrist"), ("hip", "knee", "ankle")):
            for a, b in zip(chain, chain[1:]):
                a, b = p.get(f"{side}_{a}"), p.get(f"{side}_{b}")
                if a and b:
                    pen.line([a, b], fill=255, width=max(1, round(2 * half)))
    body = np.asarray(sheet) > 0
    bare = subject_shape.skin(picture) | line_borders.broad_plain(rgb2lab(np.asarray(picture.convert("RGB"))), body)   # 肌と、脚の間や腕の外に見える壁
    out = body & ~bare
    near = ndimage.distance_transform_edt(~out) < WEAR * half
    plain, keys = ink_shadow.hue_labels(picture)
    for key in keys:
        marks, n = ndimage.label((plain == key) & near & ~bare)
        size = np.bincount(marks.ravel(), minlength=n + 1)
        grown = np.bincount(marks[out], minlength=n + 1) > SAME_CLOTH * size   # 骨の上に多くが載る色の続きは、同じ服
        grown[0] = False
        out |= grown[marks]
    return out
