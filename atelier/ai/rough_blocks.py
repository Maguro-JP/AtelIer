"""土台の絵から、ラフ画に描く大きな塊（髪・上着・マフラー・スカート・脚・靴など）と背景の一番大きな線を読む。

ラフ画は絵全体を鉛筆で大づかみにした下書きで、土台に何が描いてあるか（どんな服の人物が、どんな所に立っているか）が
ラフ画から読めなければならない。頭の丸・胸の卵形・手足の筒だけの「人形」は、アタリの骨組みを鉛筆でもう一度描いた物で、
ラフ画にならなかった（docs/knowledge/tech/rough-and-atari.md）。

塊は、部位分け（pt.parts の番号）があればそこから取り、無ければ色の塊から取る。どちらで読んだかを source に残す。
色の塊の道は、絵を長い辺 GRID_LONG 画素の升目に縮めてから読む。縮めると、まつ毛・ひだ・模様の細い線は升目の中に
溶けて塊の縁を動かさない（細部を拾わない）。塊の縁は、隣の升目との色の差が LOCAL_STEP を越える所（アニメの絵の
主線）で止まる。脚は肌と壁の色が近い絵で縁が切れないので、腰・膝・足首の点を結ぶ軸から左右へ縁を探して取る（leg_sides）。

人物の外形（figure）は、絵の縁から背景を同じ決まりで流して、流れ着かなかった所とする（edge_stop_figure）。
紙が無地でなくても（室内の壁と窓）、主線で囲まれた人物は背景から分かれる。

背景の線は、人物の外で、絵の幅（高さ）の BG_LINE_LEAST 以上続く横（縦）の縁だけを取る（床と壁の境、窓の枠）。
無地の背景では何も取らず、取らなかった訳を返す（当て推量で部屋を描かない）。
"""
from __future__ import annotations

import math
from collections import deque

GRID_LONG = 256        # 色の塊を読む升目の長い辺（細部を溶かす粗さ。私の推測）
LOCAL_STEP = 34        # 隣の升目とこれより色が違えば縁（主線）とみる（0〜255 の最大の差。私の推測）
REF_DIST = 70          # 塊の種の色からこれより離れた升目は、同じ塊に入れない（陰の幅を見込んだ値。私の推測）
BG_STEP = 8            # 背景を流すときの隣の升目との差（背景のなだらかな明暗は越え、主線は越えない。本物の土台 2 枚で決めた）
FINE_STEP = 4          # 細かく流すときの差（肌と壁の色が近い脚の薄い主線でも止まる。本物の土台 2 枚で決めた）
BLOCK_LEAST = 0.004    # 体の点が無いとき、絵の面積に対するこの割合より小さい塊は描かない（細部。私の推測）
SHARD_LEAST = 0.008    # 主役の形の欠片を残す広さ（主役の一番大きな塊に対する割合）。2% では白い靴下で切れた靴が落ち、靴が外形の外に出た（私の推測）
HEAD_LEAST = 0.05      # 体の点があるとき、頭の高さの 2 乗に対するこの割合より小さい塊は描かない（靴は 0.2 倍ほど。私の推測）
BG_LINE_LEAST = 0.4    # 背景の線とみる、続く長さの絵の幅（高さ）に対する割合（私の推測）
BG_EDGE = 18           # 背景の線とみる明るさの段差（私の推測）

# 部位分けの番号（tools/gen/edit.py の LABELS）からラフ画の塊の名前へ
LABEL_TO_BLOCK = {2: "髪", 1: "帽子", 4: "上着", 5: "スカート", 6: "ズボン", 7: "ワンピース", 17: "マフラー", 16: "鞄",
                  9: "右靴", 10: "左靴", 11: "顔"}


def grid_of(base):
    """升目に縮めた絵（int16 の RGB）と縮めた倍率"""
    import numpy as np
    from PIL import Image
    w, h = base.size
    f = max(1, int(round(max(w, h) / GRID_LONG)))
    g = np.asarray(base.convert("RGB").resize((max(1, w // f), max(1, h // f)), Image.BOX), dtype=np.int16)
    return g, f


def _neighbors(y, x, gh, gw):
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        ny, nx = y + dy, x + dx
        if 0 <= ny < gh and 0 <= nx < gw:
            yield ny, nx


def _flood_background(g, step, cut_bottom=False):
    """絵の縁から、隣との差が step 未満の所だけを流した背景。cut_bottom（人物が絵の下の縁で切れている）なら、
    下の縁からは流さない（胸から上の絵で、下の縁に付いた服から背景が流れ込み、胴が背景になった）"""
    import numpy as np
    gh, gw = g.shape[:2]
    seen = np.zeros((gh, gw), bool)
    q = deque()
    for y in range(gh - (gh // 4 if cut_bottom else 0)):   # 切れた絵の左右の縁の下の 4 分の 1 は、服や腕が付くので流さない
        for x in (0, gw - 1):
            if not seen[y, x]:
                seen[y, x] = True
                q.append((y, x))
    for x in range(gw):
        for y in ((0,) if cut_bottom else (0, gh - 1)):
            if not seen[y, x]:
                seen[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        c = g[y, x]
        for ny, nx in _neighbors(y, x, gh, gw):
            if not seen[ny, nx] and int(np.abs(g[ny, nx] - c).max()) < step:
                seen[ny, nx] = True
                q.append((ny, nx))
    return seen


def _sane(m):
    """人物の外形として形が通っているか: 絵の左右の縁に付かず、下の 4 割のどの行も上の 6 割の幅の中央値の 1.6 倍より
    広がっていない（床の縁や家具ごと拾っていない）"""
    import numpy as np
    if not m.any() or m[:, :2].any() or m[:, -2:].any():
        return False
    widths = m.sum(axis=1)
    rows = np.nonzero(widths)[0]
    cut = rows[0] + int((rows[-1] - rows[0]) * 0.6)
    upper = widths[rows[0]:cut + 1]
    upper = upper[upper > 0]
    lower = widths[cut + 1:rows[-1] + 1]
    if len(upper) == 0 or len(lower) == 0:
        return True
    return float(lower.max()) <= 1.6 * float(np.median(upper))


def edge_stop_figure(g, keep_at=None, allowed=None, cut_bottom=False):
    """絵の縁から背景を流し、流れ着かなかった所を人物の外形とする。
    まず細かい差（FINE_STEP）で流す。肌と壁の色が近い脚も、薄い主線で背景から分かれる。
    keep_at（升目の (行, 列) の並び。体の点）があれば、allowed（足元の周りなど、人物がいてよい所）に限ってから、
    体の点のどれかを含む塊を全部（脚の所で切れた靴も）返す。腕のような細い所も落とさない。
    体の点が無ければ、床の縁や家具が人物につながったときに細い所を落とす幅を上げて切り離し、一番大きな塊を返す。
    どちらでも形が通らなければ（絵の縁に付く、足元が床ごと広がる）、粗い差（BG_STEP）で流した形を使う（脚が背景に溶ける）"""
    import numpy as np
    fine = ~_flood_background(g, FINE_STEP, cut_bottom)
    if keep_at:
        m = opened(fine, 1)
        if allowed is not None:
            m &= allowed
        out = np.zeros_like(m)
        for c, n in components(m):
            if n >= 4 and any(c[max(0, y - 1):y + 2, max(0, x - 1):x + 2].any() for y, x in keep_at):
                out |= c
        if out.any() and (cut_bottom or (not out[:, :2].any() and not out[:, -2:].any())):
            return out   # 下で切れた絵は、腕や服が左右の縁にも付く
    else:
        for r in (2, 3, 4):
            cand = largest(opened(fine, r))
            if _sane(cand):
                return cand
    fig = opened(~_flood_background(g, BG_STEP, cut_bottom), 1)
    if allowed is not None:
        fig &= allowed
    if not keep_at:
        return largest(fig)
    out = np.zeros_like(fig)
    for c, n in components(fig):
        if n >= 4 and any(c[max(0, y - 1):y + 2, max(0, x - 1):x + 2].any() for y, x in keep_at):
            out |= c
    return out if out.any() else largest(fig)


def shift_or(m, r):
    import numpy as np
    out = m.copy()
    for _ in range(r):
        n = out.copy()
        n[1:] |= out[:-1]
        n[:-1] |= out[1:]
        n[:, 1:] |= out[:, :-1]
        n[:, :-1] |= out[:, 1:]
        out = n
    return out if out is not m else np.array(m)


def shift_and(m, r):
    out = m.copy()
    for _ in range(r):
        n = out.copy()
        n[1:] &= out[:-1]
        n[:-1] &= out[1:]
        n[:, 1:] &= out[:, :-1]
        n[:, :-1] &= out[:, 1:]
        n[0, :] = n[-1, :] = False
        n[:, 0] = n[:, -1] = False
        out = n
    return out


def opened(m, r):
    """細い所（指、髪の毛先、窓の枠の線）を落とす"""
    return shift_or(shift_and(m, r), r) & m


def closed(m, r):
    """細いすき間（ひだの線、主線の切れ目）を埋める"""
    return shift_and(shift_or(m, r), r) | m


def components(m):
    """真偽の升目の塊（4 近傍）を、大きい順に真偽の升目の並びで返す"""
    import numpy as np
    gh, gw = m.shape
    lab = np.zeros((gh, gw), np.int32)
    sizes = []
    k = 0
    for y0, x0 in zip(*np.nonzero(m)):
        if lab[y0, x0]:
            continue
        k += 1
        lab[y0, x0] = k
        q = deque([(y0, x0)])
        n = 0
        while q:
            y, x = q.popleft()
            n += 1
            for ny, nx in _neighbors(y, x, gh, gw):
                if m[ny, nx] and not lab[ny, nx]:
                    lab[ny, nx] = k
                    q.append((ny, nx))
        sizes.append(n)
    order = sorted(range(k), key=lambda i: -sizes[i])
    return [(lab == (i + 1), sizes[i]) for i in order]


def largest(m):
    import numpy as np
    comps = components(m)
    return comps[0][0] if comps else np.zeros_like(m)


def fill_holes(m):
    """塊の中の穴（模様、ボタン）を埋める。縁から流れ着かない偽の所を真にする"""
    import numpy as np
    gh, gw = m.shape
    outside = np.zeros((gh, gw), bool)
    q = deque()
    for y in range(gh):
        for x in (0, gw - 1):
            if not m[y, x] and not outside[y, x]:
                outside[y, x] = True
                q.append((y, x))
    for x in range(gw):
        for y in (0, gh - 1):
            if not m[y, x] and not outside[y, x]:
                outside[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for ny, nx in _neighbors(y, x, gh, gw):
            if not m[ny, nx] and not outside[ny, nx]:
                outside[ny, nx] = True
                q.append((ny, nx))
    return ~outside


def median3(g):
    """升目の色の 3x3 の中央値（色ごと）。升目 1〜2 つの細い線と点を消し、広い塊の色は変えない"""
    import numpy as np
    p = np.pad(g, ((1, 1), (1, 1), (0, 0)), mode="edge")
    gh, gw = g.shape[:2]
    stack = np.stack([p[dy:dy + gh, dx:dx + gw] for dy in range(3) for dx in range(3)])
    return np.median(stack, axis=0).astype(g.dtype)


def grow(g, seed, allowed, ref_dist=REF_DIST, step=LOCAL_STEP, ref=None):
    """種の升目から、隣との差が step 未満で、種の色（ref を渡せばその色）から ref_dist 以内の升目へ広げた塊。allowed の外へは出ない"""
    import numpy as np
    gh, gw = g.shape[:2]
    out = np.zeros((gh, gw), bool)
    sy, sx = seed
    if not (0 <= sy < gh and 0 <= sx < gw) or not allowed[sy, sx]:
        return out
    y0, y1, x0, x1 = max(0, sy - 1), min(gh, sy + 2), max(0, sx - 1), min(gw, sx + 2)
    if ref is None:
        ref = np.median(g[y0:y1, x0:x1].reshape(-1, 3), axis=0)
    out[sy, sx] = True
    q = deque([(sy, sx)])
    while q:
        y, x = q.popleft()
        c = g[y, x]
        for ny, nx in _neighbors(y, x, gh, gw):
            if out[ny, nx] or not allowed[ny, nx]:
                continue
            n = g[ny, nx]
            if int(np.abs(n - c).max()) < step and float(np.abs(n - ref).max()) < ref_dist:
                out[ny, nx] = True
                q.append((ny, nx))
    return out


SKIN_DIST = 42         # 顔の肌の色からこれより近い升目を肌とみる（私の推測）


def grow_from(g, f, seed, cands, allowed, ref_dist=REF_DIST):
    """種から広げ、主線で切れた同じ色の所（袖、髪の左右の房）も、候補の点（絵の座標）のうち種と近い色の所から広げてつなぐ"""
    import numpy as np
    gh, gw = g.shape[:2]
    m = grow(g, seed, allowed, ref_dist)
    ref = g[seed]
    for x, y in cands:
        c = _cell(f, x, y, gh, gw)
        if allowed[c] and not m[c] and float(np.abs(g[c] - ref).max()) < ref_dist:
            m |= grow(g, c, allowed, ref_dist, ref=ref)   # 色の比べは最初の種の色で（別の候補の色から顔などへ広がらない）
    return m


def skin_of(g, ref=None):
    """肌の色の升目。ref（顔で測った肌の色）があればそれに近い所、無ければ赤みがあって明るく、緑と青の差が赤と緑の差より
    小さい所（茶色の服や温かい色の壁は、緑と青の差が大きい）"""
    import numpy as np
    if ref is not None:
        return np.abs(g - np.asarray(ref, dtype=np.int16)).max(axis=2) < SKIN_DIST
    r, gg, b = g[..., 0], g[..., 1], g[..., 2]
    return (r > 150) & (r >= gg) & (gg >= b - 5) & (r - b > 20) & (r - b < 120) & ((gg - b) < 0.75 * (r - gg) + 8)


def face_skin(g, f, frame):
    """顔の肌の色（鼻の点と頬の所の升目の中央値）。肌らしくなければ None"""
    import numpy as np
    gh, gw = g.shape[:2]
    H = frame["head_h"]
    xs = [frame["nose_x"], frame["nose_x"] - 0.15 * H, frame["nose_x"] + 0.15 * H]
    cells = [g[_cell(f, x, frame["eye_y"] + 0.18 * H, gh, gw)] for x in xs]
    ref = np.median(np.array(cells), axis=0)
    one = ref[None, None, :]
    return [int(v) for v in ref] if skin_of(one)[0, 0] else None


def saturated_of(g):
    mx = g.max(axis=2).astype(float)
    mn = g.min(axis=2).astype(float)
    return (mx > 80) & ((mx - mn) / (mx + 1e-6) > 0.5)


def _cell(f, x, y, gh, gw):
    return (int(min(gh - 1, max(0, y // f))), int(min(gw - 1, max(0, x // f))))


def _pick_seed(g, f, cands, ok):
    """候補の点（絵の座標）のうち、升目が ok な最初の物"""
    gh, gw = g.shape[:2]
    for x, y in cands:
        c = _cell(f, x, y, gh, gw)
        if ok[c]:
            return c
    return None


def figure_blocks(base, frame, labels=None):
    """人物の大きな塊を、大きい順に返す。返すのは (塊の並び, 内訳)。
    塊: {"what", "mask"（升目の真偽）, "area"（升目の数）}。内訳: {"source": "parts"|"color", "grid": 倍率, "figure": 升目の外形,
    "unread": {塊: 訳}, "taken": 塊の和（脚の縁を探すとき避ける所）}"""
    import numpy as np
    from PIL import Image
    g, f = grid_of(base)
    gh, gw = g.shape[:2]
    keep_at = []
    for key in ("shoulders", "hips", "elbows", "wrists", "knees", "ankles"):
        for q in (frame.get(key) or {}).values():
            if q is not None:
                keep_at.append(_cell(f, q[0], q[1], gh, gw))
    for b in (frame.get("feet") or {}).values():
        if b is not None:
            keep_at.append(_cell(f, (b[0] + b[2]) / 2, b[1] + (b[3] - b[1]) * 0.6, gh, gw))
    lows = [q for q in list(frame["ankles"].values()) + list(frame["knees"].values()) if q is not None]
    allowed = None
    if lows:   # 膝より下は、足の周りだけ（足元の床の縁が靴につながって外形に入らない）
        H_ = frame["head_h"]
        xs_ = [q[0] for q in lows] + [v for b in (frame.get("feet") or {}).values() if b is not None for v in (b[0], b[2])]
        kn = [q[1] for q in frame["knees"].values() if q is not None]
        knee_y = max(kn) if kn else max(q[1] for q in lows)
        rr = np.arange(gh)[:, None] * f + f / 2
        cc = np.arange(gw)[None, :] * f + f / 2
        allowed = (rr < knee_y) | ((cc > min(xs_) - 0.08 * H_) & (cc < max(xs_) + 0.08 * H_))
        if frame.get("feet_y") is not None:   # 足の裏より下（明るい床、影）は外形に入れない（床が靴の下の板として外形に入った）
            allowed &= rr < frame["feet_y"] + 0.03 * H_
    pm_ = frame.get("mask")
    # 人物が絵の下の縁で切れている（胸から上の絵）: 足も足首も無く、主役の形が下の縁に付いている
    cut = frame.get("feet_y") is None and not any(q is not None for q in (frame.get("ankles") or {}).values()) and \
        (pm_ is None or bool(np.asarray(pm_)[-1].any()))
    fig = edge_stop_figure(g, keep_at, allowed, cut_bottom=cut)
    pm = frame.get("mask")
    if pm is not None and (frame.get("measured") or {}).get("mask") == "paper":
        # 紙が無地の土台は、紙との差の形のほうが確か（主線の切れ目から背景が流れ込まない）
        fig = fig | (np.asarray(Image.fromarray(pm.astype(np.uint8) * 255).resize((gw, gh), Image.BOX)) > 127)
    unread = {}
    blocks = []
    if labels is not None:
        lab = np.asarray(Image.fromarray(np.asarray(labels, dtype=np.uint8)).resize((gw, gh), Image.NEAREST))
        for num, name in LABEL_TO_BLOCK.items():
            m = closed(lab == num, 1)
            if m.sum() >= BLOCK_LEAST * gh * gw:
                blocks.append({"what": name, "mask": largest(m), "area": int(m.sum())})
        fig = closed((lab > 0) | fig, 1) if (lab > 0).any() else fig
        taken = np.zeros((gh, gw), bool)
        for b in blocks:
            taken |= b["mask"]
        legs = (lab == 12) | (lab == 13)
        return _finish(blocks, {"source": "parts", "grid": f, "figure": fig, "unread": unread, "taken": taken & ~legs,
                                "g": g})
    H = frame["head_h"]
    raw_g, g = g, median3(g)   # 升目 1〜2 つの細かい描き込み（模様の点、まつ毛、ひだの線）で塊を切らない
    x0, top, x1, chin = frame["head_box"]
    hcx = (x0 + x1) / 2
    shs, hps = frame["shoulders"], frame["hips"]
    sh_y = (shs["右"][1] + shs["左"][1]) / 2
    hip_y = (hps["右"][1] + hps["左"][1]) / 2
    cr = frame["crotch"]
    skin_ref = face_skin(g, f, frame)
    skin = skin_of(g, skin_ref)
    sat = saturated_of(g) & ~skin
    rows = np.arange(gh)[:, None] * f + f / 2
    cols = np.arange(gw)[None, :] * f + f / 2
    taken = np.zeros((gh, gw), bool)
    least = max(4.0, HEAD_LEAST * (H / f) ** 2)

    def keep(name, m, share=1.0, within=None):
        m = fill_holes(closed(m, 1)) & ~taken
        if within is not None:   # 穴埋めで、囲まれた別の物（髪に囲まれた顔など）を取り込まない
            m &= within
        if m.any():   # 主線で切れた袖などの大きな欠片は残し、細かい欠片は落とす
            parts = components(opened(m, 1))
            m = np.zeros_like(m)
            for c, n in parts:
                if n >= max(least * 0.3, 0.15 * parts[0][1]):
                    m |= c
        if m.sum() >= least * share:
            blocks.append({"what": name, "mask": m, "area": int(m.sum())})
            taken[m] = True
            return m
        unread[name] = "色の塊が小さく、読めませんでした"
        return None

    # 髪: 頭のてっぺんの色から。肩より上、頭の幅の 1.6 倍の内側だけ
    hair_lim = (chin + sh_y) / 2
    zone = fig & ~skin & (rows < hair_lim) & (np.abs(cols - hcx) < (x1 - x0) * 0.8)
    hw = x1 - x0
    cands = [(hcx, top + H * t) for t in (0.08, 0.15, 0.25)] + [(hcx + hw * s, top + H * 0.35) for s in (-0.35, 0.35)] + \
        [(hcx + hw * s, frame["eye_y"] + H * t) for s in (-0.45, 0.45) for t in (0.0, 0.25)]
    seed = _pick_seed(g, f, cands, zone)
    if seed is not None:
        # 髪は光の当たる側が明るく、暗い側と色が大きく違う（本物の土台で 100 を越えた）。頭の周りの肌でない所に限って広く取る
        keep("髪", grow_from(g, f, seed, cands, zone, ref_dist=REF_DIST * 1.7), within=zone)
    else:
        unread["髪"] = "頭の上の色を読めませんでした"
    # 上着: 肩と腰の間の脇の色から。袖は上着の続きとして入る
    head_area = (rows < chin) & (np.abs(cols - hcx) < (x1 - x0) * 0.7)   # 上げた腕の袖は顎より上へも出る。頭の所だけ除く
    torso_zone = fig & ~skin & ~taken & ~head_area
    cands = []
    for t in (0.35, 0.6, 0.2, 0.8):
        for s in ("右", "左"):
            a, b = shs[s], hps[s]
            px, py = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            cands.append((px + (cr[0] - px) * 0.25, py))
    for s in ("右", "左"):   # 袖は上着の続き: 肩と肘の真ん中
        e = frame["elbows"].get(s)
        if e is not None:
            cands.append(((shs[s][0] + e[0]) / 2, (shs[s][1] + e[1]) / 2))
    # 脇の候補で塊が小さいとき（袖の白やベルトの色を拾った）は、胸の真ん中からも読む（胸から上の絵で、胴の服が読めなかった）
    chest = [(frame["neck"][0], sh_y + H * t) for t in (0.6, 0.9, 1.3)]
    coat = None
    tried = set()
    for c in cands + chest:
        seed = _pick_seed(g, f, [c], torso_zone)
        if seed is None or seed in tried:
            continue
        tried.add(seed)
        coat = keep("上着", grow_from(g, f, seed, cands, torso_zone & (rows < frame["bottom"])), within=fig & ~skin)
        if coat is not None:
            unread.pop("上着", None)
            break
    if not tried:
        unread["上着"] = "胴の色を読めませんでした"
    # マフラー: 首の周りの彩度の高い塊（首より上から胸へ）。上着の後に読み、上着の色の所は取らない
    sh_w = abs(shs["左"][0] - shs["右"][0])
    neck_zone = fig & sat & ~taken & (rows > chin - 0.4 * H) & (rows < hip_y) & (np.abs(cols - frame["neck"][0]) < max(sh_w * 0.75, H * 0.6))
    nb = neck_zone & (rows < sh_y + 0.15 * H)
    if nb.sum() >= 4:
        ys, xs = np.nonzero(nb)
        k = int(np.argmin(np.abs(xs * f - frame["neck"][0]) + np.abs(ys * f - sh_y)))
        m = grow(g, (int(ys[k]), int(xs[k])), neck_zone | (fig & sat & ~taken & (rows < hip_y + 0.3 * H)))
        keep("マフラー", m)
    # スカート（ズボン）: 股の上の色から。上着と同じ色なら上着の続き（長い上着）
    low_zone = fig & ~skin & ~taken & (rows > hip_y - 0.8 * H)
    seed = _pick_seed(g, f, [(cr[0], (hip_y + cr[1]) / 2), (cr[0], cr[1]), (cr[0], cr[1] + 0.3 * H)], low_zone)
    if seed is not None:
        m = grow(g, seed, low_zone)
        ys = np.nonzero(m.any(axis=1))[0]
        knees = [k for k in frame["knees"].values() if k is not None]
        long_ = len(ys) and knees and ys.max() * f > max(k[1] for k in knees) + 0.5 * H
        keep("ズボン" if long_ else "スカート", m)
    elif coat is None:
        unread["スカート"] = "腰の下の色を読めませんでした"
    # 靴: 足首より下の、肌でない塊
    for s in ("右", "左"):
        a = frame["ankles"].get(s)
        if a is None:
            unread[f"{s}靴"] = "足首の点が読めません"
            continue
        other = frame["ankles"].get("左" if s == "右" else "右")
        reach = 0.5 * H if other is None else min(0.5 * H, max(0.15 * H, abs(other[0] - a[0]) / 2))   # もう片方の靴へ入らない
        zone = fig & ~skin & ~taken & (rows > a[1] + 0.05 * H) & (rows < a[1] + 0.9 * H) & (np.abs(cols - a[0]) < reach)
        cand = [(a[0], a[1] + H * t) for t in (0.3, 0.2, 0.4, 0.15)]
        both = [b for b in blocks if b["what"] == "右靴" and any(b["mask"][_cell(f, x, y, gh, gw)] for x, y in cand)]
        if both:   # 両足の靴が 1 つの塊に読めた（くっついて立っている）
            both[0]["what"] = "靴"
            continue
        seed = _pick_seed(g, f, cand, zone)
        if seed is None:
            unread[f"{s}靴"] = "足首の下の色を読めませんでした"
            continue
        keep(f"{s}靴", grow(g, seed, zone, ref_dist=REF_DIST * 1.3))
    # 顔: 頭の中の肌（顎と頬の大きな形。目や口は描かない）
    face_zone = fig & skin & ~taken & (rows > top) & (rows < chin + 0.15 * H) & (np.abs(cols - hcx) < (x1 - x0) * 0.6)
    seed = _pick_seed(g, f, [(frame["nose_x"], frame["eye_y"] + 0.2 * H), (hcx, frame["eye_y"] + 0.15 * H)], face_zone)
    if seed is not None:
        keep("顔", grow(g, seed, face_zone, ref_dist=REF_DIST * 0.8), share=0.5)   # 顔は目と前髪で欠けるので、半分の広さから描く
    if cut:
        # 絵の下の縁で切れた細い塊（胸から上の絵の、縁にわずかに入ったズボンやスカートの帯）は、形が読めないので描かない。
        # 描くと、下の縁に小さな潰れた輪が残った
        for b in list(blocks):
            ys_ = np.nonzero(b["mask"].any(axis=1))[0]
            if len(ys_) and (gh - 1 - ys_[-1]) * f <= 0.3 * H and (ys_[-1] - ys_[0] + 1) * f < 0.6 * H:
                blocks.remove(b)
                taken &= ~b["mask"]
                unread[b["what"]] = "絵の下の縁で切れていて、形が読めません"
    return _finish(blocks, {"source": "color", "grid": f, "figure": fig, "unread": unread, "taken": taken.copy(),
                            "g": raw_g})


def _finish(blocks, info):
    blocks.sort(key=lambda b: -b["area"])
    return blocks, info


def mass_blocks(base, subject=None, least_share=0.04, most=8):
    """体の点が無いときの塊: 人物（主役）の外形と、その中の大きな色の塊。名前は付けない（何かを当て推量しない）。
    subject は目印（subject_shape.mass_frame）が取った主役の形（画素の真偽）。あればそれを外形にする: 縁で止める流し込みは、
    脚の間のように主役に囲まれた背景と、足元の明るい床を主役に入れた（両脚が 1 本の筒になり、床が外形に入った）"""
    import numpy as np
    from PIL import Image
    g, f = grid_of(base)
    gh, gw = g.shape[:2]
    if subject is not None and np.asarray(subject).any():
        small = np.asarray(Image.fromarray(np.asarray(subject, np.uint8) * 255).resize((gw, gh), Image.BOX)) > 100
        # 主役の中の小さな穴を埋め、主役の面積の 0.8% より小さい欠片（髪の毛先、指の先）を落とす。靴や手のように主線や白い靴下で切れた
        # 大きな欠片は残す（外形は欠片ごとに描く）
        fig = fill_holes(closed(small, 1))
        parts = components(fig)
        if parts:
            fig = np.zeros_like(fig)
            for c, n in parts:
                if n >= SHARD_LEAST * parts[0][1]:
                    fig |= c
    else:
        fig = edge_stop_figure(g)
    blocks = []
    if fig.sum() < BLOCK_LEAST * gh * gw:
        return blocks, {"source": "color", "grid": f, "figure": fig, "unread": {"主役の塊": "主役の形を背景と分けられません"},
                        "taken": np.zeros((gh, gw), bool), "g": g}
    left = fig.copy()
    least = max(BLOCK_LEAST * gh * gw, least_share * fig.sum())   # least_share と most は、読む塊の小ささと数（靴まで読むときは小さく多く）
    for _ in range(most):
        ys, xs = np.nonzero(opened(left, 2))
        if len(ys) == 0:
            break
        # 残りの一番広い所の真ん中を種にする（縁から一番遠い升目）
        core = left.copy()
        depth = np.zeros(left.shape, np.int32)
        while core.any():
            depth[core] += 1
            core = shift_and(core, 1)
        sy, sx = np.unravel_index(int(np.argmax(depth)), depth.shape)
        m = fill_holes(closed(grow(g, (int(sy), int(sx)), left), 1)) & left
        left[m] = False
        left[sy, sx] = False
        if m.sum() >= least:
            blocks.append({"what": "大きな色の塊", "mask": largest(opened(m, 1)), "area": int(m.sum())})
    return _finish(blocks, {"source": "color", "grid": f, "figure": fig, "unread": {}, "taken": np.zeros((gh, gw), bool), "g": g})


def leg_sides(base, frame, start_y, avoid=None, grid=None):
    """左右の脚を 1 本ずつの筒として、外側と内側の縁の線を返す。{"右": (外側の点の列, 内側の点の列) か None}。
    腰（start_y[s] がその脚の描き始めの高さ）から膝、足首までの軸に沿って、軸から横へ一番強い明るさの段差（主線）を探す。
    内側はもう片方の脚の軸との真ん中まで。段差が弱い所は、前後の幅でならす（縁の点をそのまま写さない）"""
    import numpy as np
    H = frame["head_h"]
    a = np.asarray(base.convert("L"), dtype=float)
    try:
        from scipy import ndimage
        a = ndimage.gaussian_filter(a, 1.5)
    except Exception:   # noqa: BLE001  scipy が無ければぼかさずに探す
        pass
    h, w = a.shape
    hips, knees, ankles = frame["hips"], frame["knees"], frame["ankles"]
    axes = {}
    for s in ("右", "左"):
        if knees.get(s) is None or ankles.get(s) is None:
            continue
        axes[s] = [hips[s], knees[s], ankles[s]]
    out = {}
    for s, axis in axes.items():
        other = axes.get("左" if s == "右" else "右")
        # 軸の上の点を、描き始めの高さから足首まで等間隔に取る
        seg = []
        for p, q in zip(axis, axis[1:]):
            n = max(2, int(math.hypot(q[0] - p[0], q[1] - p[1]) / max(2.0, H * 0.08)))
            for k in range(n):
                t = k / n
                seg.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
        seg.append(axis[-1])
        seg = [pt for pt in seg if pt[1] >= start_y.get(s, 0)]
        if len(seg) < 3:
            continue
        # 外側の向き: 胴の真ん中から離れる向き
        mid_x = frame["crotch"][0]
        widths = {"out": [], "in": []}
        dirs = []
        for k, (x, y) in enumerate(seg):
            p0 = seg[max(0, k - 1)]
            p1 = seg[min(len(seg) - 1, k + 1)]
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            n = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / n, dx / n
            if (x + nx - mid_x) * (x - mid_x) < 0 or abs(x + nx - mid_x) < abs(x - mid_x):
                nx, ny = -nx, -ny   # (nx, ny) を外側へ
            dirs.append((nx, ny))
            u = (y - seg[0][1]) / max(1.0, seg[-1][1] - seg[0][1])
            default = H * (0.24 - 0.12 * u)   # 太ももは頭の 0.24 倍、足首は 0.12 倍の半分の太さ（私の推測）
            for side, sgn in (("out", 1), ("in", -1)):
                most = H * 0.42
                if side == "in" and other is not None:
                    oy = min(other, key=lambda q: abs(q[1] - y))
                    most = min(most, max(H * 0.06, abs(oy[0] - x) / 2 + H * 0.02))
                best, best_r = 0.0, default
                for r in np.arange(H * 0.05, most, 1.0):
                    xa, ya = x + sgn * nx * r, y + sgn * ny * r
                    xb, yb = x + sgn * nx * (r + 2), y + sgn * ny * (r + 2)
                    if not (0 <= xb < w - 1 and 0 <= yb < h - 1 and 0 <= xa < w - 1 and 0 <= ya < h - 1):
                        break
                    if avoid is not None and grid is not None:
                        gy_, gx_ = int(yb // grid), int(xb // grid)
                        if 0 <= gy_ < avoid.shape[0] and 0 <= gx_ < avoid.shape[1] and avoid[gy_, gx_]:
                            break
                    d = abs(a[int(yb), int(xb)] - a[int(ya), int(xa)])
                    if d > best:
                        best, best_r = d, r + 1
                widths[side].append(best_r if best >= 6 else default)
        lines = []
        for side, sgn in (("out", 1), ("in", -1)):
            r = np.array(widths[side], float)
            if len(r) >= 5:   # 外れた幅を中央値でならし、さらに前後でならす（長い 1 本のなめらかな線にする）
                r = np.array([np.median(r[max(0, i - 2):i + 3]) for i in range(len(r))])
                r = np.convolve(np.r_[r[0], r[0], r, r[-1], r[-1]], np.ones(5) / 5, mode="valid")
            pts = [(x + sgn * nx * rr, y + sgn * ny * rr) for (x, y), (nx, ny), rr in zip(seg, dirs, r)]
            lines.append(pts)
        out[s] = (lines[0], lines[1])
    return out


def full_mask(grid_mask, size, f):
    """升目の人物の外形を絵の大きさに戻し、升目 2 つ分ふくらませる（人物の縁の段差を背景の線と取り違えない）"""
    import numpy as np
    from PIL import Image
    m = shift_or(grid_mask, 2)
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize(tuple(size), Image.NEAREST)) > 127


def background_lines(base, figure_full=None):
    """背景の一番大きな線（床と壁の境の横の線、窓や扉の枠の縦の線）。返すのは ([(名前, 点の列)], 取らなかった訳か None)。
    人物の上（figure_full、絵の大きさの真偽）の縁は数えない"""
    import numpy as np
    a = np.asarray(base.convert("L"), dtype=float)
    h, w = a.shape
    bg = np.ones((h, w), bool) if figure_full is None else ~figure_full
    # 横の線: 行ごとに、上下 3 画素の明るさの差が BG_EDGE を越える背景の画素の続く長さ
    gy = np.zeros_like(a)
    gy[3:-3] = np.abs(a[6:] - a[:-6])
    gx = np.zeros_like(a)
    gx[:, 3:-3] = np.abs(a[:, 6:] - a[:, :-6])
    found = []
    for kind, gmap, length, across in (("横", gy, w, h), ("縦", gx, h, w)):
        e = (gmap > BG_EDGE) & bg
        if kind == "縦":
            e = e.T
        counts = e.sum(axis=1).astype(float)
        cand = []
        for i in range(4, across - 4):
            if counts[i] < BG_LINE_LEAST * length or counts[i] < counts[max(0, i - 3):i + 4].max():
                continue
            row = e[i]
            xs = np.nonzero(row)[0]
            # 縁の続く区間（すき間は長さの 3% まで許す）
            runs, s0, prev = [], xs[0], xs[0]
            for x in xs[1:]:
                if x - prev > 0.03 * length:
                    runs.append((s0, prev))
                    s0 = x
                prev = x
            runs.append((s0, prev))
            long_ = [r for r in runs if r[1] - r[0] >= 0.12 * length]
            if long_ and sum(r[1] - r[0] for r in long_) >= BG_LINE_LEAST * length:
                cand.append((counts[i], i, long_))
        cand.sort(key=lambda c: -c[0])
        picked = []
        for c, i, long_ in cand:
            if all(abs(i - j) > 0.08 * across for _c, j, _r in picked):
                picked.append((c, i, long_))
            if len(picked) >= 2:
                break
        # 縁の続く区間だけを描く（人物の上や、人物に隠れた所には縁が無いので、線は自然に切れる）
        for _c, i, long_ in picked:
            for p0, p1 in long_:
                pts = [(float(p0), float(i)), (float(p1), float(i))] if kind == "横" else [(float(i), float(p0)), (float(i), float(p1))]
                found.append(("背景の横の線" if kind == "横" else "背景の縦の線", pts))
    return found, (None if found else "背景に、大きく続く直線（床と壁の境、窓の枠）がありません")
