"""4 倍に広げた絵の「両脇より暗い筋」を、順番に筆でなぞれるストロークにする。画面は使わない。

元の絵の明暗の差から計算で線を読むと、縁が 1 画素の段になり、前髪と輪郭が途切れ、塗りの境まで線になった。
線を読む専用の模型の図をそのままなぞると、図の線がにじんで太く、目・指・髪の形と太さが元の絵とずれた。
ここでは、線の位置と太さは広げた絵の筋から取り、模型の図は「どの筋が線か」を選ぶのに使う（`read_lines.py` が渡す）。
絵にも図にも無い所へは線を足さない。切れ目をつなぐのも、間に薄くても濃さがある所か、向きのそろった短い間だけ。
値はどれも私の推測で、制服の少女・手・動物・室内の 4 枚を見て決めた。座標と長さは、断りが無ければ 4 倍の絵の画素の半分。
"""
from __future__ import annotations

import math

import numpy as np

from atelier.dev.pro_flow import line_support
from atelier.dev.pro_flow.line_borders import at_size_lab, skin_share
from atelier.dev.pro_flow.line_paths import (SHORT, bridge, chains, crests, headings, is_mouth, length_of, no_rungs, no_spurs,
                                             pair_up, reach_out, resample, ruled, smooth, steady, straight_ends, tallest)
from atelier.dev.pro_flow.line_sort import no_crumbs, no_dashes, no_scraps, no_shades, no_shine, on_picture, thinned

SPUR = 7.0            # 線の途中から出る、これより短い枝は毛羽とみて外す
DOT = 3.0             # はっきり濃ければ残す点の長さ
FAINT_SHORT = 26.0    # 薄い線は、これより短ければ外す
LONG_FAINT = 34.0     # 薄くても、これより長く続いていれば線とみる（手のひらのしわ）
RUNG = 15.0           # 両端が別の線に突き当たる、これより短い線は、並んだ線の間に渡った屑とみて外す
GAP = 22.0            # 切れた線の端どうしをつなぐ距離の上限
GAP_SEEN = 0.35       # つなぐ間の濃さの下限（線とみる弱い方の境 weak の倍）
FURROW = (1.8, 2.8, 4.4)   # 描かれた線の筋を見る幅（4 倍に広げた絵の画素）
PLAIN = 2.6           # 線のふつうの深さがこれより浅い絵は、線を描かずに塗った絵とみる
MOUTH_SEEN = 0.12     # 口の続きとみる、筋の深さの下限（この絵の線のふつうの深さの倍）
FACE_FAINT = (2.0, 0.4)   # 鼻と口のある所の薄い筋を強める倍率と、網の図の濃さの下限（小さい口の真ん中と鼻は、網が線と読まない）
FULL = (2.2, 8.0)     # 一番濃い線とみる筋の深さの範囲（明るさ 0〜100 のうち）


def furrows(dark, scales=FURROW):
    """両脇より暗い筋の深さと、筋を横切る向き (ny, nx)。塗りの境は片側だけが暗いので弱く出る"""
    from scipy import ndimage as nd
    deep = ny = nx = None
    for s in scales:
        yy, xx, xy = (nd.gaussian_filter(dark, s, order=o, mode="nearest", truncate=3.5) for o in ((2, 0), (0, 2), (1, 1)))
        now = np.maximum(-((yy + xx) / 2 - np.hypot((xx - yy) / 2, xy)), 0) * np.float32(s * s)
        turn = 0.5 * np.arctan2(2 * xy, xx - yy) + np.float32(math.pi / 2)
        if deep is None:
            deep, ny, nx = now, np.sin(turn), np.cos(turn)
            continue
        more = now > deep
        deep[more], ny[more], nx[more] = now[more], np.sin(turn[more]), np.cos(turn[more])
    return deep, ny, nx


def trace_furrows(picture, gate, read=None, strong=0.38, weak=0.13, calm=5.0, face=None, person=False, body=None):
    """はっきり 4 倍に広げた絵の、両脇より暗い筋（描かれた線）を道にする。gate は線の模型が線と読んだ度合い（同じ大きさ、0〜1）。
    線の位置と太さは絵の筋そのものから取り、影の境や布の織り目のように、模型が線と読まなかった筋を gate で落とす。
    read は模型の線の図（同じ大きさ）。光る物の縁のように、暗い筋は無いが模型が線と読んだ所だけは、これで引く。
    face は鼻と口のある所（真ん中の y, x と半径）。ここの短い線は切れ端とみず、薄い筋も拾う。person は人物の絵か、body は人物の画素（元の絵の大きさ。分けられなければ None）"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    lab = rgb2lab(np.asarray(picture.convert("RGB"))).astype(np.float32)
    deep, ny, nx = furrows(100 - lab[..., 0])
    check = line_support.same_line(line_support.softened(at_size_lab(picture)), 4)
    small = nd.gaussian_filter(deep[::4, ::4] ** 2, 20, mode="nearest")   # まわりの筋の深さ。暗い絵の浅い筋も拾う
    drawn = deep[::4, ::4][gate[::4, ::4] > 0.6]
    usual = float(np.percentile(drawn, 60)) if drawn.size else FULL[1]   # この絵の線の、ふつうの深さ
    if read is not None and usual < PLAIN:
        paths = on_picture(_from_map(read, strong, weak, calm, face, check), lab, 2.0, face)
        return _finished(paths, picture, read, face, person, body)
    full = np.clip(2.6 * np.sqrt(np.repeat(np.repeat(small, 4, 0), 4, 1)[:deep.shape[0], :deep.shape[1]]),
                   np.clip(usual, *FULL), FULL[1])
    bare = np.minimum(deep / full, 1.6)
    deep = nd.gaussian_filter(bare * gate, 1.0)
    if face is not None:
        _faint_nose(deep, bare, gate, ny, nx, strong, weak, face)
    on, dy, dx = crests(deep, ny, nx, weak)
    if read is not None:
        marks, n = nd.label(on, np.ones((3, 3), int))
        line = (tallest(deep, marks) > strong) & (np.bincount(marks.ravel(), minlength=n + 1) > 24)
        line[0] = False
        rows, cols = np.nonzero(line[marks])
        near = np.zeros((deep.shape[0] // 4 + 1, deep.shape[1] // 4 + 1), bool)
        near[rows // 4, cols // 4] = True
        near = nd.binary_dilation(near, np.ones((3, 3), bool), iterations=2)   # 線になる筋から 8〜12 画素より近い所は補わない
        near[:6] = near[-7:] = near[:, :6] = near[:, -7:] = True   # 模型は絵の縁そのものも線と読むので、縁も補わない
        rest = np.where(np.repeat(np.repeat(near, 4, 0), 4, 1)[:deep.shape[0], :deep.shape[1]], 0, 1.6 * read).astype(np.float32)
        _r, my, mx = furrows(read, (2.5,))
        _no_frame(rest, my, mx)
        more = rest > np.maximum(deep, weak)
        deep[more], ny[more], nx[more] = rest[more], my[more], mx[more]
        on, dy, dx = crests(deep, ny, nx, weak)
    paths = no_shades(_follow(deep, dy, dx, on, deep, deep, strong, weak, calm, 2.0, face, check), lab, 2.0, float(np.clip(usual / FULL[1], 0.3, 1)), face,
                       skin_share(picture) if person else None)
    paths = on_picture(paths, lab, 2.0, face)
    if face is not None:
        paths = _whole_mouth(paths, bare, face)
        paths = no_shine(paths, picture, face, 2.0, body)
    return _finished(paths, picture, read, face, person, body)


def _finished(paths, picture, read, face, person, body):
    """選んだ道に、ぼけた物の境を足し、まっすぐな物は 1 本に引き直し、切れた端を跡をたどってつなぐ。最後に、残った切れ端を外す"""
    from atelier.dev.pro_flow import figure_edge, line_borders, line_join, line_rule
    lab = line_borders.at_size_lab(picture)
    if body is not None:   # 物の境より先に足す。後にすると、足した台の縁に片端が触れただけで、台の上を通る線を輪郭の抜けとみる
        paths = figure_edge.with_rim(paths, body, lab, 4.0, skin_share(picture))
    paths = line_borders.with_borders(paths, picture, person, face)
    paths = line_rule.rule(paths, lab, 4.0, body)
    paths = line_join.join(paths, line_join.traces(picture, read), 4.0, face, line_support.same_line(line_support.softened(lab), 4))
    paths = no_crumbs(paths, 2.0, face)
    return no_dashes(paths, 4 * min(lab.shape[:2]), face, 2.0)


def _faint_nose(deep, bare, gate, ny, nx, strong, weak, face):
    """線の無い所にぽつんとある、薄い鼻と口の筋を、鼻と口のある所（face）だけ強めて deep に足す。
    もう線のある所のそばは強めない（鼻筋の影が箱の形の線に、鼻先の光の縁が丸い線になった）"""
    from scipy import ndimage as nd
    (y, x), r = face
    top, left = max(0, int(y - r)), max(0, int(x - r))
    here = np.s_[top:int(y + r) + 1, left:int(x + r) + 1]
    rows, cols = np.ogrid[here]
    own = deep[here]
    if min(own.shape) < 9:
        return
    more = nd.gaussian_filter(np.minimum(bare[here] * np.maximum(gate[here], FACE_FAINT[1]) * FACE_FAINT[0], 1.6), 1.0)
    more[np.hypot(rows - y, cols - x) > r] = 0
    marks, _n = nd.label(more > weak, np.ones((3, 3), int))
    now, _n = nd.label(own > weak, np.ones((3, 3), int))
    line = tallest(own, now) > strong
    line[0] = False
    clear = nd.distance_transform_edt(~line[now]) if line.any() else np.full(own.shape, r)
    for i, where in enumerate(nd.find_objects(marks), 1):
        one = marks[where] == i
        if more[where][one].max() > strong and clear[where][one].min() > 0.4 * r and max(one.shape) < 0.6 * r:
            own[where][one] = more[where][one]


def _no_frame(deep, ny, nx):
    """絵の縁のすぐ内側で縁と平行に走る線は、模型が読んだ絵の縁そのものなので消す"""
    for part, across in ((np.s_[:36], ny), (np.s_[-36:], ny), (np.s_[:, :36], nx), (np.s_[:, -36:], nx)):
        deep[part][np.abs(across[part]) > 0.95] = 0


def _from_map(read, strong, weak, calm, face=None, check=None):
    """線を描いていない絵（明暗だけで塗った室内や風景）の道。物の縁に暗い筋が無いので、模型の線の図の尾根をそのままなぞる。
    暗い筋を拾うと、縁ではなく影の溝が線になり、燭台と階段の形が崩れた"""
    from scipy import ndimage as nd
    deep, ny, nx = furrows(read, (2.5,))
    rows = np.sqrt(nd.gaussian_filter(deep[::4, ::4] ** 2, 24, mode="nearest"))   # まわりの線の濃さ。光のまわりの薄い線も拾う
    usual = float(np.percentile(deep[deep > 0.02], 85)) if (deep > 0.02).any() else 1.0
    full = np.clip(np.repeat(np.repeat(3.2 * rows, 4, 0), 4, 1)[:deep.shape[0], :deep.shape[1]], 0.45 * usual, 1.2 * usual)
    deep = nd.gaussian_filter(np.minimum(deep / full, 1.6), 1.0)
    deep[:6] = deep[-6:] = 0
    deep[:, :6] = deep[:, -6:] = 0
    _no_frame(deep, ny, nx)
    on, dy, dx = crests(deep, ny, nx, weak)
    return thinned(no_scraps(_follow(deep, dy, dx, on, deep, deep, strong, weak, calm, 2.0, face, check), 2.0, face), 2.0)


def _follow(power, dy, dx, on, level, dark, strong, weak, calm, unit, face=None, check=None):
    """尾根の画素をつなぎ、切れ目と屑を直し、ならした道にする。check は、切れ目の間に元の絵の同じ線が続いているか"""
    from scipy import ndimage as nd
    from skimage.morphology import skeletonize
    keep = on & (power > weak)
    marks, _n = nd.label(keep, np.ones((3, 3), int))
    seen = np.minimum(power, level) if level is not power else power
    top = tallest(seen, marks)
    many = np.bincount(marks.ravel(), minlength=marks.max() + 1)
    mean = nd.sum(seen, marks, np.arange(marks.max() + 1)) / np.maximum(many, 1)
    good = ((top > strong) & (many >= 4)) | ((many >= LONG_FAINT * unit) & (mean > 1.4 * weak))
    good[0] = False
    bone = skeletonize(nd.binary_closing(good[marks], np.ones((2, 2), bool)))
    lines = [np.array([(y + np.clip(dy[y, x], -0.75, 0.75) * on[y, x], x + np.clip(dx[y, x], -0.75, 0.75) * on[y, x]) for y, x in c])
             for c in chains(bone)]
    lines = no_spurs(lines, SPUR * unit)
    lines = [straight_ends(q, 3.0 * unit) for q in lines]
    lines = pair_up(lines, 3.0 * unit)
    lines = no_rungs(lines, RUNG * unit)
    lines = _no_ghosts(lines, level, 5.0 * unit)
    mouth = [q for q in lines if len(q) > 1 and is_mouth(q, face)]
    lines = [q for q in lines if not (len(q) > 1 and is_mouth(q, face))]   # 鼻と口は、頬に垂れた髪の筋とはつながない
    for gap, seen in ((GAP * unit, GAP_SEEN * weak), (0.5 * GAP * unit, 0.0)):
        lines, mouth = bridge(lines, level, gap, seen, check=check), bridge(mouth, level, gap, seen)
    flat = [abs(q[-1] - q[0])[1] > abs(q[-1] - q[0])[0] for q in mouth]   # 両端だけが濃い、閉じた口は、薄い真ん中をつなぐ。立った線は鼻筋なのでつながない
    lines += [q for q, m in zip(mouth, flat) if not m]
    if any(flat):
        lines += bridge([q for q, m in zip(mouth, flat) if m], level, 0.8 * face[1], 0.0, True)
    lines = reach_out(lines, level.shape, 7.0 * unit)
    out = []
    for q in lines:
        size = length_of(q)
        seen = nd.map_coordinates(level, resample(q).T, order=1, mode="nearest")
        mouth = is_mouth(q, face)
        if size < SHORT * unit and (size < DOT * unit or seen.max() < (1 if mouth else 2) * strong):   # はっきり濃い点（鼻先）は残す
            continue
        clear = mouth and seen.max() > 2 * strong   # 点のような鼻は、端が薄いので真ん中の濃さで見る
        if size < FAINT_SHORT * unit and np.median(seen) < strong and not clear:
            continue
        p = ruled(smooth(q, calm * unit), unit)
        out.append((p, np.stack([nd.map_coordinates(level, p.T, order=1, mode="nearest"), _broad(dark, p, unit)], 1)))
    return out


def _no_ghosts(lines, level, near):
    """太い線のすぐ脇に並んで走る、薄い線（同じ線の光の縁や、にじみの縁）を外す。二重線にしない"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    lines = [q for q in lines if len(q) > 1]
    if len(lines) < 2:
        return lines
    whole = [resample(q) for q in lines]
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(whole)])
    every, way = np.concatenate(whole), np.concatenate([headings(p) if len(p) > 2 else np.zeros((len(p), 2)) for p in whole])
    power = nd.map_coordinates(level, every.T, order=1, mode="nearest")
    far, at = cKDTree(every).query(every, k=40, distance_upper_bound=near)
    here = np.minimum(at, len(every) - 1)
    same = np.abs((way[here] * way[:, None]).sum(-1)) > 0.9
    beside = (np.isfinite(far) & same & (owner[here] != owner[:, None]) & (far > 1.5) & (power[here] > 1.35 * power[:, None])).any(1)
    share = np.bincount(owner, beside, len(whole)) / np.maximum(np.bincount(owner, minlength=len(whole)), 1)
    return [q for q, v in zip(lines, share) if v < 0.6]


def _broad(dark, p, unit):
    """道の点ごとの、線の太さ（図の画素）。横切る向きに見て、真ん中の濃さの半分に落ちる所までの幅。
    交わりの所だけ太く測れるので、短い方の側を使い、線に沿って長くならす"""
    from scipy import ndimage as nd
    head = headings(p)
    side = np.stack([-head[:, 1], head[:, 0]], 1)
    r = np.arange(0, 5 * unit + 0.01, 0.5)
    half = []
    for sign in (1, -1):
        q = p[:, None] + sign * r[None, :, None] * side[:, None]
        seen = nd.map_coordinates(dark, q.reshape(-1, 2).T, order=1, mode="nearest").reshape(len(p), -1)
        off = seen < 0.5 * np.maximum(seen[:, :3].max(1), 1e-3)[:, None]
        half.append(np.where(off.any(1), r[off.argmax(1)], r[-1]))
    wide = 2 * np.minimum(*half)
    return nd.gaussian_filter1d(nd.median_filter(wide, int(20 * unit) | 1, mode="nearest"), 12 * unit, mode="nearest")


def _whole_mouth(paths, bare, face):
    """片側だけが読めた口を、もう片方の端まで追う。笑った口の線は途中が消えかけるほど薄く、端の点だけが残る。
    bare は網の図を掛ける前の筋の深さ。線の先に、向きのそろった筋がまた見える所までを 1 本で引く"""
    from scipy import ndimage as nd
    from scipy.spatial import cKDTree
    out, r = [], face[1]
    for i, (p, band) in enumerate(paths):
        rest = [q for j, (q, _b) in enumerate(paths) if j != i]
        rest = cKDTree(np.concatenate(rest)) if rest else None
        way = np.abs(p[-1] - p[0])
        if not is_mouth(p, face) or way[1] < 1.5 * way[0] or length_of(p) < 0.15 * r or p[:, 0].mean() < face[0][0] - 0.3 * r:
            out.append((p, band))
            continue
        for end in (0, 1):
            q = p if end else p[::-1]
            d = q[-1] - q[max(0, len(q) // 2 - 1)]
            d = d / max(float(np.hypot(*d)), 1e-6)
            side = np.array([-d[1], d[0]])
            t = np.arange(4.0, 0.9 * r)
            reach = np.linspace(-1, 1, 21)
            at = q[-1] + t[:, None, None] * d + (reach[None, :] * (3 + 0.22 * t[:, None]))[..., None] * side
            seen = nd.gaussian_filter1d(nd.map_coordinates(bare, at.reshape(-1, 2).T, order=1, mode="constant").reshape(len(t), -1), 1.5, axis=0)
            inside = np.hypot(*(q[-1] + t[:, None] * d - face[0]).T) < r
            on = np.flatnonzero(steady((seen.max(1) > MOUTH_SEEN) & inside, 1.5))
            if len(on) < 6:
                continue
            last = on[0]
            for k in on:   # 1 つ目に見つかった筋の終わりまで
                if k - last > 0.12 * r:
                    break
                last = k
            on = on[on <= last]
            if len(on) < 6:
                continue
            marks = at[on, seen[on].argmax(1)]
            if rest is not None and rest.query(marks)[0].min() < 0.12 * r:   # 頬に垂れた髪の線の写り
                continue
            some = np.concatenate([q[:-1:3], q[-1:], marks[::4], marks[-1:]])
            size = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(some, axis=0).T))])
            u = np.linspace(0, size[-1], max(8, int(size[-1])))
            q = np.stack([np.interp(u, size, some[:, c]) for c in (0, 1)], 1)
            q = smooth(nd.gaussian_filter1d(q, 6, axis=0, mode="nearest"), 10)
            p = q if end else q[::-1]
            band = np.tile(np.median(band, 0), (len(p), 1))
        out.append((p, band))
    return _shut_corners(out, face)


def _shut_corners(paths, face):
    """開いた口の上と下の線が、端で少しだけ離れて終わる所を閉じる。口の端は色が薄れて、筋が先に切れる"""
    (y, x), r = face
    mouth = [i for i, (p, _b) in enumerate(paths) if length_of(p) > 0.3 * r and np.hypot(*(p - (y, x)).T).max() < r]
    ends = [(i, k) for i in mouth for k in (0, -1)]
    tip = {e: paths[e[0]][0][e[1]].copy() for e in ends}
    used = set()
    for gap, a, b in sorted((float(np.hypot(*(tip[a] - tip[b]))), a, b) for n, a in enumerate(ends) for b in ends[n + 1:]):
        if gap > 0.16 * r or used & {a, b}:
            continue
        used |= {a, b}
        if gap > 1:
            p, band = paths[a[0]]
            way = resample(np.stack([tip[a], tip[b]]))[1:]
            more = np.repeat(band[a[1]][None], len(way), 0)
            paths[a[0]] = (np.concatenate([p, way]), np.concatenate([band, more])) if a[1] else (np.concatenate([way[::-1], p]), np.concatenate([more, band]))
    return paths
