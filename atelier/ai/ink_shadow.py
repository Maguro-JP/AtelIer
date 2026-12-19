"""線画の影: 色の土台の暗い面に、ペンの斜線（ハッチング）を線画の工程の中で描く。土台の形から、実際のペンのストロークを返す。

線画の影は線画と一緒に描く（線画のレイヤー、線画の工程の中。利用者の決まり）。頼みが影を断ったとき（declined）だけ描かない。
部位分け（labels）が無い絵では、色合いで面を分けて（hue_labels）同じ決まりで描く。
0.1.270 でこの部品を外したら、Pro の線画から影・明暗の線が消えた（実寸の剣士の絵で 78 本 5004 画素 → 0）ので戻した。
"""
from __future__ import annotations

import math
import re

from atelier.ai import stroke_shapes as sh

# 影・斜線の語のすぐ後（助詞を 1 つ挟んでよい）に否定が来たら、斜線を断ったと読む（#421。「影なし」だけを見ていたので、
# 「影を入れないで」「斜線なし」「陰影は描かない」で斜線が付いた）。「影がない所」のような形の説明は断りとしない
_NO_HATCH = re.compile(
    r"(?:ハッチング|斜線|影)(?:は|を|も)?\s*"
    r"(?:なし|無し|不要|いらない|要らない|禁止|(?:入れ|いれ|描か|書か|かか|付け|つけ)(?:ない|ず))"
    r"|\b(?:no|without)\s+(?:cross-?)?(?:hatch(?:ed|ing)?|shadows?|shading)\b")


def declined(text: str) -> bool:
    """頼みが線の影を断っているか（「影なし」「影を入れないで」「斜線なし」「no shadows」など）"""
    return bool(_NO_HATCH.search(text.casefold()))


HUE_BINS = 12   # hue_labels: 色合いを分ける数（私の推測）


def hue_labels(ref):
    """部位分けの無い絵の面の分け方。影の側と光の側で色合いは変わりにくいので、色合いの段ごとに 1 つの面とする。
    色の薄い所（灰色の服・髪）は 1 つの面にまとめ、紙は 0（描かない）にする。返すのは (番号の配列, 面の番号の並び)"""
    import numpy as np
    a = np.asarray(ref.convert("RGB"), dtype=np.float32)
    h, w = a.shape[:2]
    k = max(2, min(w, h) // 20)
    corners = np.concatenate([a[:k, :k].reshape(-1, 3), a[:k, -k:].reshape(-1, 3),
                              a[-k:, :k].reshape(-1, 3), a[-k:, -k:].reshape(-1, 3)])
    paper = np.median(corners, axis=0)
    drawn = np.abs(a - paper).max(axis=2) > 24
    hsv = np.asarray(ref.convert("RGB").convert("HSV"), dtype=np.int32)
    labels = np.zeros((h, w), np.uint8)
    colored = drawn & (hsv[..., 1] >= 40)
    labels[colored] = 1 + (hsv[..., 0][colored] * HUE_BINS // 256).astype(np.uint8)
    labels[drawn & ~colored] = HUE_BINS + 1
    return labels, tuple(range(1, HUE_BINS + 2))


def plan_any(ref, ink, labels):
    """部位分けがあれば plan、無いか描く所が無ければ、色合いで分けた面（hue_labels）で plan する"""
    marks = plan(ref, ink, labels) if labels is not None else []
    if marks:
        return marks
    if ref.size != ink.size:
        ref = ref.resize(ink.size)
    plain, keys = hue_labels(ref)
    # 面を 1 つずつ、plan が描く面の番号（2）にして渡す（plan の決まりと呼び方は部位分けの絵と同じまま）
    marks = []
    for key in keys:
        one = (plain == key).astype(plain.dtype) * 2
        if one.any():
            marks += plan(ref, ink, one)[:256 - len(marks)]
        if len(marks) >= 256:
            break
    return marks


def plan(ref, ink, labels):
    """Draw selected dark planes in a material, not all dark pigment as shadow."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as ndi

    if labels is None:
        return []
    labels = np.asarray(labels)
    if labels.ndim != 2:
        return []
    if labels.shape != (ink.height, ink.width):
        labels = np.asarray(Image.fromarray(labels.astype("uint8")).resize(ink.size, Image.Resampling.NEAREST))
    if ref.size != ink.size:
        ref = ref.resize(ink.size, Image.Resampling.LANCZOS)
    w, h = ref.size
    unit = min(w, h)
    gray = ndi.gaussian_filter(np.asarray(ref.convert("L"), dtype=float), max(1.8, unit * .005))
    white = np.asarray(ink.convert("L")) >= 200
    dist = ndi.distance_transform_edt(white)
    native = []
    # Match luminance within its material, not relative to the full paper:
    # a dark coat is not itself a shadow. Skin/hands and backgrounds untouched.
    for key in (2, 4, 5, 6, 7, 17):
        material = labels == key
        if material.sum() < w * h * .001:
            continue
        low, mid, light = np.percentile(gray[material], [12, 42, 75])
        if light - low < 16:
            continue
        shade = material & (gray < mid) & (gray > max(4, low - 28))
        shade = ndi.binary_opening(shade,iterations=max(1, round(unit * .004)))
        safe = shade & (dist > max(2, unit * .004))
        parts, _ = ndi.label(safe)
        for k, box in enumerate(ndi.find_objects(parts), 1):
            if box is None:
                continue
            y, x = np.nonzero(parts[box] == k)
            y += box[0].start
            x += box[1].start
            if len(x) < unit * unit * .0018:
                continue
            xy=np.column_stack((x, y)).astype(float)
            c=xy.mean(0)
            vals, vec=np.linalg.eigh(np.cov(xy.T))
            u=vec[:, -1]
            # Slight diagonal relative to the long axis; long narrow folds
            # keep a shallow angle rather than cutting across their edge.
            angle=math.atan2(u[1], u[0]) + math.radians(17 if vals[1] > vals[0] * 2.5 else 31)
            u=np.array([math.cos(angle),math.sin(angle)])
            v=np.array([-u[1], u[0]])
            ac, bc = (xy - c) @ u, (xy - c) @ v
            spacing = max(5., unit * (.012 if light - low > 40 else .016))
            sample = np.arange(ac.min(), ac.max() + 1, .5)[:, None] * u
            rows = []   # 平行線ごとの (その線の暗さの平均, その線のストローク)。引く順は下の _core_out で決める
            for b in np.arange(bc.min() + spacing / 2, bc.max(), spacing):
                row, dark = [], []
                rows.append((dark, row))
                pos = c + sample + b * v
                px, py = pos.round().astype(int).T
                inside = (px >= 0) & (py >= 0) & (px < w) & (py < h)
                hit = (parts[py.clip(0, h - 1), px.clip(0, w - 1)] == k) & inside
                transitions = np.diff(np.r_[False, hit, False].astype(int))
                starts = np.flatnonzero(transitions == 1)
                ends = np.flatnonzero(transitions == -1)
                for a,e in zip(starts, ends):
                    if e - a < max(18, unit * .043):
                        continue
                    end = min(e - 3, a + round(unit * .16))
                    start = a + 3
                    if end - start < 10:
                        continue
                    shade_at = np.mean(gray[py[start:end], px[start:end]])
                    press = float(np.clip(.64 + (mid - shade_at) / 170, .64, .94))
                    points = [tuple(pos[i]) for i in (start, (start + end) // 2, end)]
                    row.append(sh.stroke("pen", (48, 47, 52), max(1.5, unit * .0026), points,
                                         "線で入れる影", w, h, low=.48, high=press))
                    dark.append(shade_at)
            # 上限（256 本）で切るのは前と同じ順（平行線の端から）で数え、引く本数と線は変えない。引く順だけを _core_out にする
            room = 256 - len(native)
            kept = []
            for dark, row in rows:
                take = row[:max(0, room)]
                room -= len(take)
                kept.append((float(np.mean(dark[:len(take)])) if take else None, take))
            native += _core_out(kept)
            if room <= 0:
                return native
    return native


def _core_out(rows):
    """面の平行線（端から順の [(暗さの平均, その線のストローク)]）を引く順。影の一番暗い線から始め、次は引いた線から一番離れた
    線（同じ離れ方なら暗い線）を選ぶ。粗い間隔で面全体に斜線を置いてから、間を埋めて細かくしていく（描き重ねて影を作る順）。
    前は平行線を面の端から端へ順に引き、斜線が 1 行ずつ上から（端から）現れてプリンターの印字のように見えた
    （2026-12-15、0.1.352 で斜線を戻した版から）。暗い線から両隣へ 1 本ずつ広げる順も、暗い線が面の端にあると
    残りの半分が端から順になった"""
    have = [i for i, (d, row) in enumerate(rows) if row]
    if not have:
        return []
    order = [min(have, key=lambda i: rows[i][0])]
    left = [i for i in have if i != order[0]]
    while left:
        nxt = max(left, key=lambda i: (min(abs(i - j) for j in order), -rows[i][0]))
        order.append(nxt)
        left.remove(nxt)
    return [s for i in order for s in rows[i][1]]
