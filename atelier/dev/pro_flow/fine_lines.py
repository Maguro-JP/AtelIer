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
SNAP = 6.0            # 囲みの縁で切った線の端どうしをつなぐ距離（画素）
LID_SHARE = 0.75      # 上まぶたの幅が、もう片方の目のこの割合より短い目は、線の一部しか読めていない
LID_SEEN = 0.6        # もう片方から写したまぶたの下に、暗い線がこの割合より続いていれば採る
PUPIL = (0.25, 0.5)   # 瞳孔の半径の範囲（瞳の半径の倍）
NOSE = (0.15, 0.9, 0.35)   # 鼻を探す所（2 つの目の真ん中から下へ、始めと終わり。横の半分。目の間の倍）
NOSE_RING = (0.35, 0.6)    # 光の縁とみる、丸まった道の大きさの上限（目の間の倍）と、両端の間の長さの上限（道の長さの倍）。口は伸びているか、もっと広い
VALLEY = 2.5          # 描かれた線とみる、両脇より暗い差（Lab の明るさ）
BONE = 0.2            # 胴と手足の内側とみる幅（骨の両側。肩の幅の倍）


def _length(path):
    return sum(math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:]))


def limbs(paths, major, picture, boxes):
    """手・足の囲み boxes の中の道を、拡大した絵からなぞった道に替える。返すのは (道, 主の線の数)"""
    from PIL import Image
    from atelier.ai import stroke_shapes, trace_lines
    for x0, y0, x1, y1 in boxes or ():
        if min(x1 - x0, y1 - y0) >= SMALL_SIDE:
            continue
        r = round(0.25 * max(x1 - x0, y1 - y0))   # 縁の線の向きを、囲みの外まで見て決める
        ax, ay, bx, by = max(0, x0 - r), max(0, y0 - r), min(picture.width, x1 + r), min(picture.height, y1 + r)
        part = picture.crop((ax, ay, bx, by)).resize(((bx - ax) * ZOOM, (by - ay) * ZOOM), Image.BICUBIC)
        found, _n = trace_lines.paths(part, scale=1)
        found = [type(p)(((q[0] + 0.5) / ZOOM - 0.5 + ax, (q[1] + 0.5) / ZOOM - 0.5 + ay) for q in p) for p in found]
        box = [(x0, y0, x1, y1)]
        inner = [(type(p)(stroke_shapes.rdp(run, 0.3)), a, b) for p in found for run, a, b in trace_lines._split_at(p, box, True)
                 if _length(run) >= LEAST]
        if not inner:
            continue
        gates = [q for p, a, b in inner for q, cut in ((p[0], a), (p[-1], b)) if cut]
        long, short = [], []
        for i, p in enumerate(paths):
            for run, a, b in trace_lines._split_at(p, box, False):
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


def whole_eyes(eyes, picture):
    """測った 2 つの目の、読めなかったまぶたを、もう片方の目の形を裏返してそろえる。写した所に暗い線が無ければ使わない。
    光の縁は、画素の段を拾ったぎざぎざの輪なので、同じ広さの楕円にする"""
    from scipy import ndimage
    if not eyes:
        return eyes
    eyes = [dict(e, shines=[_round(s) for s in e.get("shines") or ()]) for e in eyes]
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


def _round(loop):
    q = np.asarray(loop, float)
    middle = q.mean(axis=0)
    size, turn = np.linalg.eigh(np.cov((q - middle).T))
    a = np.linspace(0, 2 * math.pi, 24, endpoint=False)
    ring = np.stack([np.cos(a), np.sin(a)], 1) * np.sqrt(2 * np.maximum(size, 0.1))
    return [tuple(v) for v in middle + ring @ turn.T]


def with_pupils(strokes, eyes, picture):
    """瞳の丸の中に、元の絵の瞳孔（一番暗い塊）の線を足す。瞳の線（eye_strokes）のすぐ後に引く。
    瞳孔が読めない目（瞳の中に、周りより暗い所が無い）には足さない"""
    from scipy import ndimage
    from atelier.ai import stroke_shapes
    light = ndimage.gaussian_filter(np.asarray(picture.convert("L"), np.float32), 0.8)
    left, out = list(eyes or ()), []
    for st in strokes:
        out.append(st)
        if st.get("what") != "目・瞳" or not left:
            continue
        middle = np.mean([p[:2] for p in st["points"]], axis=0)
        eye = min(left, key=lambda e: math.dist(e["iris"][:2], middle))
        left.remove(eye)
        cx, cy, rx, ry = eye["iris"]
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
        out[y0:y1, x0:x1] |= ndimage.binary_dilation(skin, iterations=3) & ~ndimage.binary_erosion(skin, iterations=3, border_value=1)
    return out


def clothed(picture, points):
    """部位分けの無い人物の絵で、影の斜線を引いてよい所（胴と手足の、肌でない所）だけを残し、ほかを白くした絵。
    体の点が足りなければ None（人物と壁を見分けられないので、斜線を引かない）"""
    from PIL import Image, ImageDraw
    from atelier.ai import subject_shape
    p = {k: tuple(map(float, v[:2])) for k, v in (points or {}).items()}
    trunk = [p.get(n) for n in ("left_shoulder", "right_shoulder", "right_hip", "left_hip")]
    if None in trunk:
        return None
    half = BONE * max(math.dist(trunk[0], trunk[1]), 0.4 * math.dist(trunk[0], trunk[3]))
    sheet = Image.new("L", picture.size, 0)
    pen = ImageDraw.Draw(sheet)
    pen.polygon(trunk, fill=255)
    for side in ("left", "right"):
        for chain in (("shoulder", "elbow", "wrist"), ("hip", "knee", "ankle")):
            for a, b in zip(chain, chain[1:]):
                a, b = p.get(f"{side}_{a}"), p.get(f"{side}_{b}")
                if a and b:
                    pen.line([a, b], fill=255, width=max(1, round(2 * half)))
    keep = (np.asarray(sheet) > 0) & ~subject_shape.skin(picture)
    return Image.fromarray(np.where(keep[..., None], np.asarray(picture), 255).astype(np.uint8))
