"""目の形を読む。黒く塗る所（まつ毛とまぶたの線）と、瞳のおおよその形を、色の境から決める。画面も模型も使わない。

細い筋をつないで目を引くと、瞳の輪郭が破線になり、中の色むらが小さな輪と枝になった。明るさの 1 つの境で黒を決めると、
境がなだらかな濃さの途中を通り、縁が波打った。ここでは、はっきり黒い所と明るい所から両側へ広げ、色が一番急に変わる所を縁にする。
瞳は、肌とも白目とも違う色のひとまとまりとして読み、縁と光を線にする（`eye_lines.py`）。読めない目は、これまでどおり筋の線で引く。
値はどれも私の推測。長さの割合は 2 つの目の間の倍。
"""
from __future__ import annotations

import math

import numpy as np

EYE = (0.36, 0.29)    # 目のまわりとみる楕円の半径（横、縦）
AROUND = 0.09         # 黒かどうかを比べる、まわりの広さ
HALF, STAND = (0.5, 0.36), 10.0   # まわりの明るい所までのこの割合（目より上、下）より暗く、明るさの差がこれより大きい所を黒とする
VIVID = (0.5, 20.0)   # 黒から離れているとみる、色の鮮やかさの重さと、数えない鮮やかさ。暗い赤の下まつ毛と瞳は、墨で塗る黒ではない
BLACK = 0.13          # まわりによらず黒とみる暗さ（一番暗い所から肌までの割合）
BOTH = 12.0           # 両目で同じ境を使ってよい、まわりの肌の明るさの違い（片目だけが影の中にある絵では分ける）
APART = (9, 12, 15, 18, 22, 27, 33)   # 瞳とみる、肌と白目からの色の離れ（この中から、縁がはっきりし、両目の大きさがそろう物を選ぶ）
OWN_TONE = (8, 12, 17, 23)   # 瞳とみる、瞳そのものの色からの離れ
SURE_RIM = 1.3        # 瞳の下の縁がはっきりしているとみる、色の変わり方（目のまわりの急な所の倍）
OTHER = (35.0, 0.1)   # 瞳とは別の物の色とみる離れと、瞳の形に入ってよい割合
GLINT = ((3, 6, 10), 8.0, 1.7, 0.12, 30.0)   # 縁にかかった光とみる、一番明るい所からの差、縁の幅をみる差、その差だけ下げたときの広がり、瞳からはみ出してよい広さ（瞳の倍）、まわりの暗さ
TONE_AT = 0.07        # 瞳そのものの色を取る、目の点からの広さ
SHINE = ((0.025, 0.004, 0.0), (0.05, 0.02, 0.0), (0.16, 0.05, 0.3))   # 瞳の中の光とみる、穴の半分の幅の上限、縁に食い込んだ光を埋める幅、その良さの引き。
                      # 小さい方は、白目を瞳に入れない。大きい方は白目まで埋めることもあるので、もう片方の目と大きさがそろうときに採る
LOWER = ((1.15, 1.9, 2.2), (1.7, 2.9, 3.0))   # 中に入る丸の下へ足す、角ばった瞳や長い瞳の残りの広さ（横、縦。丸の半径の倍）と、瞳の画素の数の上限（丸の倍）
WHITE = (0.7, 18.0, 0.12)   # 白目の色とみる、まわりに対する明るさの下限と、鮮やかさの上限。瞳の形に入ってよい割合
IRIS = (0.05, 0.19)   # 瞳の半径の範囲
FINE = 260            # 瞳を探すときの、2 つの目の間の画素の数
BEAST = 0.17          # 体の点の無い絵で、瞳の半径から目のまわりの広さを決める割合（2 つの目の間の倍）
FUR = 18.0            # 毛のある目の、縁取りとみる明るさの上限
HAIR = (0.65, 0.04)   # つながった黒を髪とみて切る所。目までの道のりの、目のまわりの外までの道のりに対する倍と、それを 1 増やす、まぶたの線の上への高さ
SWELL = 2.5           # 首の先でまた太くなったとみる、首の太さに対する倍
SPECK = 7.0           # 飛び地とみる大きさの下限（4 倍の絵の画素）
EVEN = 0.004          # 黒く塗る形の縁をならす幅
LID_ROOM = 0.1        # 瞳のまわりで、まぶたの線とまつ毛があるとみる幅
REACH = 0.36          # 目の物とみる、瞳から黒い所をたどった長さの上限
DOT_SHINE = 45.0      # 黒い目の中の光とみる明るさの下限
DOT_DARK = (13.0, 24.0)   # 黒い目とみる明るさの上限（0〜100）


def eyes_of(points):
    """2 つの目の点 [(x, y)]。そろっていなければ空"""
    eyes = [np.array((points or {})[n][:2], float) for n in ("left_eye", "right_eye") if n in (points or {})]
    return eyes if len(eyes) == 2 else []


def read(big, z, points):
    """(黒く塗る形（真偽の配列、big の大きさ）, [瞳の形 (左上の (y, x), 真偽の配列)], [瞳の線の道と太さ (道 (y, x), 太さ)])。
    big は元の絵を z 倍にはっきり広げた絵"""
    shape = np.zeros((big.height, big.width), bool)
    eyes = eyes_of(points)
    gap = math.dist(*eyes) * z if eyes else 0.0
    if gap < 40:
        return shape, [], []
    along = (eyes[1] - eyes[0]) / (gap / z)
    down = np.array([-along[1], along[0]])
    down = down if down[1] > 0 else -down
    views = [v for v in (_view(big, (e + 0.5) * z, along, down, gap) for e in eyes) if v]
    if len(views) == 2 and abs(views[0]["skin"][0] - views[1]["skin"][0]) < BOTH:   # 片目ずつの境では、似た目でも片方だけが塗れた
        views[0]["floor"] = views[1]["floor"] = (views[0]["floor"] + views[1]["floor"]) / 2
    for v in views:
        v["ink"] = _black(v, gap)
    return (shape, *_paint(shape, [(v, iris, gap) for v, iris in zip(views, _irises(views, gap))]))


def _paint(shape, eyes, least=None):
    """目 [(見た所, 瞳の形, 2 つの目の間)] の黒く塗る所を shape へ足し、瞳の形の列と、引く道の列を返す。
    least を渡すと、その明るさより暗い所だけを黒とみる（毛の縞を縁取りに数えないため）"""
    from atelier.dev.pro_flow import eye_lines
    inked = [(v, *_ink(v, iris, gap, least), gap) for v, iris, gap in eyes]
    share = [eye_lines.is_black(v, ink, eye) for v, ink, eye, _gap in inked if eye]
    black = bool(share) and float(np.mean(share)) > eye_lines.BLACK_EYE   # 片方ずつ決めると、左右で違う描き方になる
    blobs, rings, reads = [], [], []
    for v, ink, eye, gap in inked:
        y0, x0 = v["at"]
        here = shape[y0:y0 + ink.shape[0], x0:x0 + ink.shape[1]]
        here |= ink
        if eye:
            ways, pupil, body = eye_lines.lines(v, ink, eye, gap, black)
            here |= body
            blobs.append(((y0, x0), eye[0]))
            rings.append(ways)
            reads.append(pupil)
    return blobs, [(q + at, wide) for (at, _iris), ways, more in zip(blobs, rings, eye_lines.pupil_ways(reads)) for q, wide in ways + more]


def _ink(view, iris, gap, least):
    """1 つの目の、黒く塗るまつ毛とまぶたの線（真偽の配列）と、瞳の読み（`eye_lines.trim`。読めなければ None）"""
    from scipy import ndimage as nd
    from atelier.dev.pro_flow import eye_lines
    ink, seeds, eye = view["dark"], np.hypot(view["u"], view["v"]) < 0.12, None
    if least is not None:
        ink = ink & (view["lab"][..., 0] < least)
    if iris is not None and least is not None:
        iris = eye_lines.inside_shell(iris, view["lab"], gap)
    if iris is not None:   # 大きい目では、まぶたの線が目のまわりの広さからはみ出し、途中で切れた
        view["away"] = np.where(nd.distance_transform_edt(~iris) < LID_ROOM * gap, np.minimum(view["away"], 0.8), view["away"])
        view["inside"] = view["away"] < 1
        ink, seeds, eye = eye_lines.trim(view, ink, iris, gap)   # 瞳の黒を先に外す。残したままでは、髪との境を瞳の太さで決めてしまう
    high = np.zeros(ink.shape)
    if eye and eye[-1].any():   # まぶたの線より、どれだけ上か。瞳の外の列では、端の高さと比べる
        cols = np.flatnonzero(eye[-1])
        high = np.maximum(np.interp(np.arange(ink.shape[1]), cols, eye[-2][cols])[None] - np.arange(len(ink))[:, None], 0) / gap
    ink = _of_eye(ink, seeds, HAIR[0] + high / HAIR[1], view, gap, least is None)
    return _no_specks(nd.gaussian_filter(ink.astype(np.float32), EVEN * gap) > 0.5, gap), eye


def read_beasts(big, z):
    """体の点の無い絵の目。`read` と同じ形で返す。色の付いた瞳は人物の瞳と同じに、黒い目は形のまま塗る"""
    from atelier.dev.pro_flow import coloured_eyes
    shape, eyes = np.zeros((big.height, big.width), bool), []
    for (y, x), iris in coloured_eyes.find(big):
        rows, cols = np.nonzero(iris)
        gap = math.sqrt(len(rows) / math.pi) / BEAST
        v = _view(big, (x + cols.mean(), y + rows.mean()), np.array([1.0, 0.0]), np.array([0.0, 1.0]), gap)
        if v is None:
            continue
        y0, x0 = v["at"]
        whole = np.zeros(v["inside"].shape, bool)
        inside = (rows + y - y0 >= 0) & (rows + y - y0 < whole.shape[0]) & (cols + x - x0 >= 0) & (cols + x - x0 < whole.shape[1])
        whole[rows[inside] + y - y0, cols[inside] + x - x0] = True
        v["ink"] = _black(v, gap)
        eyes.append((v, whole, gap))
    blobs, rings = _paint(shape, eyes, FUR)
    return shape if eyes else black_dots(big, z), blobs, rings


def _view(big, middle, along, down, gap):
    """片目のまわりを切り出し、色と、目からの位置（2 つの目の間の倍）と、肌の色を測る"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    cx, cy = middle
    x0, y0 = max(0, int(cx - 0.45 * gap)), max(0, int(cy - 0.4 * gap))
    x1, y1 = min(big.width, int(cx + 0.45 * gap)), min(big.height, int(cy + 0.4 * gap))
    if x1 - x0 < 9 or y1 - y0 < 9:
        return None
    lab = nd.gaussian_filter(rgb2lab(np.asarray(big.crop((x0, y0, x1, y1)).convert("RGB"))).astype(np.float32), (max(0.5, 0.005 * gap),) * 2 + (0,))
    yy, xx = np.mgrid[y0:y1, x0:x1]
    u, v = (((xx - cx) * d[0] + (yy - cy) * d[1]) / gap for d in (along, down))
    away = np.hypot(u / EYE[0], v / EYE[1])
    inside = away < 1
    cheek = lab[(v > 0.2) & (v < 0.33) & (np.abs(u) < 0.15)]
    if not inside.any() or not len(cheek):
        return None
    skin = np.median(cheek[cheek[:, 0] >= np.percentile(cheek[:, 0], 40)], 0)
    steep = np.sqrt(sum(nd.gaussian_gradient_magnitude(lab[..., c], max(0.7, 0.005 * gap)) ** 2 for c in range(3)))
    return {"at": (y0, x0), "lab": lab, "u": u, "v": v, "away": away, "inside": inside, "skin": skin, "steep": steep,
            "floor": float(np.percentile(lab[..., 0][inside], 2))}


def _black(view, gap):
    """まつ毛とまぶたの線。人が目を墨で描くときのように、どこでも暗ければ黒ではなく、まわりの明るい所と比べて暗い所を黒とする。
    鮮やかな色は、暗くても黒とみない（赤い下まつ毛）。
    絵の全体で 1 つの境にすると、まつ毛と濃い瞳が 1 つの塊になり、薄いまぶたの線と下まつ毛が消えた"""
    from scipy import ndimage as nd
    light, floor = view["lab"][..., 0], view["floor"]
    vivid = VIVID[0] * np.maximum(np.hypot(view["lab"][..., 1], view["lab"][..., 2]) - VIVID[1], 0)
    light = light + vivid
    k = max(1, int(gap / 100))
    near = nd.percentile_filter(light[::k, ::k], 80, size=2 * int(AROUND * gap / k) + 1, mode="nearest")
    near = nd.zoom(nd.gaussian_filter(near, 0.5 * AROUND * gap / k), [a / b for a, b in zip(light.shape, near.shape)], order=1)
    view["rel"] = (light - floor) / np.maximum(near - floor, 1e-6)
    half = np.where(view["v"] < 0.02, *HALF)   # 下まつ毛は、墨で塗らずに細い線で描く物。はっきり黒い所だけを塗る
    view["dark"] = (light < floor + half * (near - floor)) & (near - light > STAND) | (light < floor + BLACK * max(float(view["skin"][0]) - floor, 1.0))
    return view["dark"] & view["inside"]


def _of_eye(dark, seeds, pull, view, gap, lone=True):
    """黒い所のうち目の物だけを残す。目のまわりに収まる線（まぶたの線、下まつ毛）と、確かに目の物とみる黒（seeds）から黒い所をたどって届く所。
    つながった髪と眉は、目のまわりの外から黒い所をたどった方が近い所を外す。pull は点ごとの、外す側への引き。
    まぶたの線の上へ立つ黒は、横へ続く黒より髪とみやすくする（前髪が触れた所に切り株が残った）。
    lone が偽なら、瞳から離れた黒を残さない（獣では毛の縞）"""
    from scipy import ndimage as nd
    from skimage.graph import MCP_Geometric
    marks, n = nd.label(dark)
    share = nd.mean(view["inside"], marks, np.arange(n + 1))
    away = nd.mean(view["away"], marks, np.arange(n + 1))
    own = lone & (share > 0.9) & (away < 0.85) & (nd.mean(pull, marks, np.arange(n + 1)) < HAIR[0] + 1)   # まぶたの線より上に離れた黒は、前髪の先
    own[0] = False
    light, pale = view["lab"][..., 0], view["floor"] + 0.7 * (float(view["skin"][0]) - view["floor"])
    for i in np.flatnonzero(own):   # 髪の束の間に残った黒は、目の線ではない。目の線は、まわりが肌か白目
        one = marks == i
        own[i] = np.percentile(light[nd.binary_dilation(one, iterations=max(2, int(0.02 * gap))) & ~one], 40) > pale
    alone = own[marks]
    k = max(1, int(gap / FINE))
    coarse = nd.maximum_filter(dark, k)[::k, ::k] if k > 1 else dark

    def far(begin):   # begin から黒い所をたどった長さ
        at = np.argwhere(begin & coarse)
        return MCP_Geometric(np.where(coarse, 1.0, -1.0)).find_costs(at)[0] if len(at) else np.full(coarse.shape, np.inf)
    from_eye = far(seeds[::k, ::k])
    got = np.isfinite(from_eye) & (from_eye < REACH * gap / k) & (pull[::k, ::k] * from_eye <= far(~view["inside"][::k, ::k]))
    if lone:
        got = _tapered(got, seeds[::k, ::k])
    marks, _n = nd.label(got, np.ones((3, 3)))
    got &= np.isin(marks, np.unique(marks[seeds[::k, ::k] & got]))   # 切り離したあとの離れ島を残さない
    return np.repeat(np.repeat(got, k, 0), k, 1)[:dark.shape[0], :dark.shape[1]] & dark | alone


def _tapered(shape, seeds):
    """まつ毛は先へ行くほど細くなる。細い首の先でまた太くなる黒は、目尻に触れた髪や影なので、首から先を外す"""
    from scipy import ndimage as nd
    deep = nd.distance_transform_edt(shape)
    for neck in np.arange(1.0, deep.max() / SWELL, 0.5):
        marks, n = nd.label(deep > neck)
        most = nd.maximum(deep, marks, np.arange(n + 1))
        most[np.unique(marks[seeds])] = 0
        lump = most[marks] > SWELL * neck
        if lump.any():
            near = nd.distance_transform_edt(~lump) - neck < nd.distance_transform_edt(~((marks > 0) & ~lump))
            shape = shape & ~(near & (nd.distance_transform_edt(~lump) < 2 * neck + 2))
            deep = np.where(shape, deep, 0)
    return shape


def _no_specks(ink, gap):
    """小さな飛び地と、小さな穴（光ではなく色むら）を消す。小さい目では、ペンの太さより小さい物を消す"""
    from scipy import ndimage as nd
    for value, least in ((True, 0.022), (False, 0.018)):
        marks, n = nd.label(ink == value)
        small = np.bincount(marks.ravel(), minlength=n + 1) < max(SPECK, least * gap) ** 2
        small[0] = False
        ink = ink ^ small[marks]
    return ink


def _irises(views, gap):
    """目ごとの瞳の形（真偽の配列。読めなければ None）"""
    got = _pick([_iris_shapes(v, gap) for v in views])
    got = [m if m is None else _with_shine(v, m, gap) for v, m in zip(views, got)]
    return [None] * len(got) if got and all(m is not None and _cut_short(v, m, gap) for v, m in zip(views, got)) else got


def _with_shine(view, iris, gap):
    """縁にかかった光を瞳に足す。光の所で縁が内へえぐれ、瞳が欠けて見えた。光は、まわりのどこからも急に明るくなる小さな島で、
    白目は、陰へなだらかに続くか、瞳の外へ大きく出る"""
    from scipy import ndimage as nd
    from skimage.morphology import convex_hull_image
    light = nd.gaussian_filter(view["lab"][..., 0], 0.004 * gap)
    hull, whole = convex_hull_image(iris), float(iris.sum())
    near = nd.binary_dilation(iris, iterations=max(1, int(0.03 * gap)))
    top = float(light[near].max())
    for drop in GLINT[0]:
        marks, _n = nd.label(light > top - drop)
        wide, _n = nd.label(light > top - drop - GLINT[1])
        for i in np.unique(marks[near & (marks > 0)]):
            one = marks == i
            size = float(one.sum())
            if not 0.01 * whole < size < 0.3 * whole or (one & ~iris).sum() < 0.1 * size:
                continue
            if (wide == wide[one][0]).sum() > GLINT[2] * size or (one & ~hull).sum() > GLINT[3] * whole:
                continue
            away = nd.distance_transform_edt(~one)
            ring = light[(away > 0.02 * gap) & (away < 0.03 * gap)]
            if np.percentile(ring, 75) > np.median(light[one]) - GLINT[4]:
                continue
            more = convex_hull_image(iris | nd.binary_dilation(one, iterations=max(1, int(0.012 * gap))))
            if more.sum() < (1 + 2 * GLINT[3]) * max(whole, float(hull.sum())):
                return nd.gaussian_filter(more.astype(np.float32), 0.014 * gap) > 0.5
    return iris


def _cut_short(view, iris, gap):
    """瞳の形が、途中で切れているか。青や灰の薄い瞳は、下の明るい側が肌や白目と近い色になり、縁を読み違える。
    そのときは形を使わず、読んだ筋の線で引く"""
    from scipy import ndimage as nd
    u, v, lab = view["u"], view["v"], view["lab"]
    r = math.sqrt(iris.sum() / math.pi) / gap
    under = (np.abs(u - u[iris].mean()) < 0.5 * r) & (v > v[iris].max() + 0.1 * r) & (v < v[iris].max() + 0.5 * r)
    clear = iris & ~view["dark"]
    if not under.any() or clear.sum() < 0.3 * iris.sum():
        return False
    rim = nd.binary_dilation(iris & ~nd.binary_erosion(iris, iterations=3), iterations=max(1, int(0.01 * gap)))
    rim &= (v > v[iris].mean() + 0.5 * r) & (np.abs(u - u[iris].mean()) < 0.7 * r)
    steep = nd.maximum_filter(view["steep"], max(3, int(0.03 * gap)))
    if rim.any() and np.percentile(steep[rim], 25) > SURE_RIM * np.percentile(view["steep"][view["inside"]], 90):
        return False   # 下の縁がはっきりしていれば、下にあるのは陰になった白目
    pale = (float(np.median(lab[..., 0][clear])) - view["floor"]) / max(float(view["skin"][0]) - view["floor"], 1e-6)
    return pale > 0.45 and float(np.median(_apart(lab, view["skin"])[under])) > 4


def _apart(lab, skin):
    """肌から白までを結ぶ線からの、色の離れ。白目はこの線の上にある"""
    white = np.array([max(97.0, float(skin[0])), 0, 0]) - skin
    t = np.clip((lab - skin) @ white / max(float(white @ white), 1e-6), 0, 1)
    return np.linalg.norm((lab - skin - t[..., None] * white) * (0.6, 1, 1), axis=2)


def _pick(every):
    """目ごとの候補から、両目の大きさがそろう組を選ぶ"""
    if len(every) == 2 and all(every):
        pairs = [(a[0] + b[0] - 2.5 * abs(math.log(a[1] / b[1])), i, j) for i, a in enumerate(every[0]) for j, b in enumerate(every[1])]
        score, i, j = max(pairs)
        if abs(math.log(every[0][i][1] / every[1][j][1])) < 0.6:
            return [every[0][i][2], every[1][j][2]]
    return [max(c, key=lambda s: s[0])[2] if c else None for c in every]


def _iris_shapes(view, gap):
    """瞳の形の候補 [(良さ, 半径（2 つの目の間の倍）, 真偽の配列)]。良さは、縁の色の変わり方の急さ。同じなら、中の色むらではなく外の縁を採るように、大きい方。
    横に広い形（白目ごとの目の全体）と、くびれた形（上のまぶたや髪とつながった物）は引く"""
    from scipy import ndimage as nd
    from skimage.morphology import convex_hull_image
    k = min(1.0, FINE / gap)
    g = gap * k

    def small(a):
        return nd.zoom(a.astype(np.float32), k, order=1) if k < 1 else a.astype(np.float32)
    lab = np.stack([small(view["lab"][..., c]) for c in range(3)], -1)
    ink, inside, steep, u, v = (small(view[n]) for n in ("ink", "inside", "steep", "u", "v"))
    white = (small(view["rel"]) > WHITE[0]) & (np.hypot(lab[..., 1], lab[..., 2]) < WHITE[1])
    ink, inside = ink > 0.5, inside > 0.5
    apart = _apart(lab, view["skin"])
    under = _under_lid(ink, g)
    out = []
    pad = max(2, int(0.06 * g))
    rows, cols = np.ogrid[:ink.shape[0], :ink.shape[1]]
    clear = nd.distance_transform_edt(~ink)
    ways = [(*b, LOWER[0]) for b in SHINE] + [(*SHINE[1], LOWER[1])]
    reads = [apart > least for least in APART]
    own = _own_tone(lab, ink, np.hypot(u, v), float(view["skin"][0]))
    if own is not None:
        reads += [own < most for most in OWN_TONE]
    for eye, (light, notch, less, lower) in ((a, b) for a in reads for b in ways):
        full = np.pad((eye & inside | ink) & under, pad)
        full = nd.distance_transform_edt(nd.distance_transform_edt(~full) < max(1.0, notch * g)) >= max(1.0, notch * g)   # 丸い筆で閉じる
        full = full[pad:-pad, pad:-pad]
        holes, n = nd.label(~full)   # 瞳の光は埋める。まつ毛と下まぶたに囲まれた白目は埋めない
        fits = np.zeros(n + 1, np.float32)
        np.maximum.at(fits, holes.ravel(), nd.distance_transform_edt(~full).ravel())
        full |= (fits < light * g)[holes]
        deep = nd.distance_transform_edt(np.pad(full, 1))[1:-1, 1:-1]
        at = np.unravel_index((deep - 0.5 * np.hypot(u, v) * g).argmax(), deep.shape)
        r = float(deep[at])
        if not IRIS[0] * g < r < IRIS[1] * g:
            continue
        middles = (deep > 0.6 * r) & (np.hypot(rows - at[0], cols - at[1]) < 0.75 * r)
        blob = np.zeros(ink.shape, bool)
        for level in np.linspace(0.6 * r, r, 7):   # 中に入る丸を重ねた形。まつ毛と髪へ続く細い所が切れる
            some = middles & (deep >= level)
            if some.any():
                blob |= nd.distance_transform_edt(~some) < level
        low = full & (v > v[at]) & (np.abs(u - u[at]) < lower[0] * r / g) & (v - v[at] < lower[1] * r / g)   # 上は、まぶたの線で丸く切れる。下は、角ばった瞳や長い瞳の残りを足す
        low = nd.distance_transform_edt(nd.distance_transform_edt(np.pad(blob | low, 1))[1:-1, 1:-1] <= 0.45 * r) <= 0.45 * r
        got, _n = nd.label(blob | low)
        blob = got == got[at]
        if blob.sum() > lower[2] * math.pi * r * r:
            continue
        wide, tall = np.ptp(u[blob]), np.ptp(v[blob])
        if wide > 1.9 * tall:
            continue
        less = less + 4 * max(0.0, wide / max(tall, 1e-6) - 1.2) + 8 * max(0.0, 0.92 - blob.sum() / max(convex_hull_image(blob).sum(), 1))
        less += 4 * max(0.0, float(white[blob].mean()) - WHITE[2])   # 白目ごとの目の全体
        if own is not None and (blob & ~ink).any():
            less += 4 * max(0.0, float((own > OTHER[0])[blob & ~ink].mean()) - OTHER[1])   # 下まつ毛や肌まで入った形
        past = nd.binary_dilation(blob, iterations=max(1, int(0.035 * g))) & ~blob & (v > v[at])
        less += 3 * float((ink | eye)[past].mean()) if past.any() else 0.0   # 瞳の途中で切れた形と、下まつ毛まで入った形。外は白目か肌のはず
        rim = blob ^ nd.binary_erosion(blob)
        free = rim & (clear > 0.02 * g)
        rim = free if free.sum() > 10 else rim
        sharp = float(np.percentile(steep[rim], 25)) / max(float(np.percentile(view["steep"][view["inside"]], 90)), 1e-6)
        whole = nd.zoom(blob.astype(np.float32), [a / b for a, b in zip(view["ink"].shape, blob.shape)], order=1) if k < 1 else blob.astype(np.float32)
        out.append((min(1.0, 2 * sharp) + math.log(r / g / 0.1) - less, r / g, nd.gaussian_filter(whole, 0.014 * gap) > 0.5))
    return out


def _own_tone(lab, ink, away, skin):
    """瞳そのものの色からの離れ。赤いまつ毛や陰になった白目は、肌と白を結ぶ線からも離れていて、肌との違いだけでは瞳と分けられない。
    瞳は上が暗く下が明るいので、目の点のまわりの暗い方と明るい方の 2 つの色を取り、近い方で測る"""
    near = (away < TONE_AT) & ~ink & ~((lab[..., 0] > skin) & (np.hypot(lab[..., 1], lab[..., 2]) < WHITE[1]))
    if near.sum() < 12:
        return None
    some = lab[near]
    low, high = np.percentile(some[:, 0], (35, 65))
    tones = [np.median(some[pick], 0) for pick in (some[:, 0] <= low, some[:, 0] >= high)]
    return np.min([np.linalg.norm((lab - t) * (0.6, 1, 1), axis=2) for t in tones], axis=0)


def _under_lid(ink, g):
    """上まぶたの線（横に一番長い黒）より下か。瞳と同じ色の前髪がまぶたのすぐ上にあると、髪まで瞳の形に入った"""
    from scipy import ndimage as nd
    marks, _n = nd.label(ink)
    spots = nd.find_objects(marks)
    if not spots:
        return np.ones(ink.shape, bool)
    i = int(np.argmax([w[1].stop - w[1].start for w in spots]))
    lid = marks == i + 1
    if np.ptp(np.flatnonzero(lid.any(0))) < 0.25 * g:
        return np.ones(ink.shape, bool)
    return np.arange(ink.shape[0])[:, None] >= np.where(lid.any(0), lid.argmax(0), 0)[None]


def black_dots(big, z):
    """動物の黒い目のような、まわりより際立って黒い、まとまった小さい形（真偽の配列、big の大きさ）。
    体の点が無い絵では目の場所が分からないので、形だけで決める。確かなのは、丸くて、中に小さな光のある物。それが
    1 つも無い絵では、中に弱い光のある、似た大きさの 2 つの組を採る。それ以外は、耳や、物の間の暗いすき間と見分けられ
    ないので塗らず、線だけで引く"""
    from scipy import ndimage as nd
    from skimage.color import rgb2lab
    from atelier.dev.pro_flow import eye_lines
    small = big.resize((big.width // z, big.height // z), 1)
    light = nd.gaussian_filter(rgb2lab(np.asarray(small.convert("RGB")))[..., 0], 0.6)
    out = np.zeros((big.height, big.width), bool)
    sure, loose = [], []
    for dark in DOT_DARK:   # 濃い茶の目は、黒い目の境では読めない
        for d in _dots(light, dark) + _dots(nd.grey_dilation(light, 3), dark):   # 細い明るい縁だけで、まわりの黒と分かれる目もある
            if d["round"] >= 0.72 and d["shine"] >= 4 and d["alone"] >= 0.65 and d["whole"] >= 0.4 and not any(_same(d, e) for e in sure):
                sure.append(d)
        loose += [d for d in _dots(light, dark, True) if d["glint"] and d["round"] >= 0.45 and d["alone"] >= 0.7 and d["whole"] >= 0.4]
    tiny = [d for d in loose if d["dark"] == DOT_DARK[0] and 3.2 * d["r"] ** 2 < 0.0008 * light.size]
    both = [d for i, d in enumerate(tiny) if any(j != i and _pair(d, e) for j, e in enumerate(tiny))]
    for d in sure or both:
        r = d["r"] * z
        cy, cx = (v * z for v in d["middle"])
        y0, x0 = max(0, int(cy - 2.6 * r)), max(0, int(cx - 2.6 * r))
        fine = nd.gaussian_filter(rgb2lab(np.asarray(big.crop((x0, y0, min(big.width, int(cx + 2.6 * r)), min(big.height, int(cy + 2.6 * r)))).convert("RGB")))[..., 0], 1.0)
        rows, cols = np.ogrid[:fine.shape[0], :fine.shape[1]]
        near = np.hypot(rows + y0 - cy, cols + x0 - cx) < 1.8 * r
        body = _opened(~_opened(~(near & (fine < d["dark"] + 3)), 0.3 * r), 0.5 * r)   # 中を横切る光でつなぎ、外へ続く細い影は切る
        marks, _n = nd.label(body)
        at = marks[min(len(fine) - 1, int(cy - y0)), min(fine.shape[1] - 1, int(cx - x0))]
        if at:
            body = marks == at
            deep = nd.distance_transform_edt(body)
            middle = np.array(np.unravel_index(deep.argmax(), deep.shape), float)
            around = eye_lines.calmed(eye_lines.radii(body, middle), np.ones(eye_lines.TURN), "dot", float(deep.max()))   # 隣のくぼみの影が、こぶになって付いた
            body = eye_lines.inside_of(middle + around[:, None] * eye_lines.RAYS, body.shape)
            shine = nd.gaussian_filter((fine > DOT_SHINE).astype(np.float32), 0.04 * r) > 0.5
            glints, _n = nd.label(shine)
            shine &= ~np.isin(glints, np.unique(glints[~nd.binary_erosion(body)]))   # まぶたの明るい縁は、目の中の光ではない
            out[y0:y0 + len(fine), x0:x0 + fine.shape[1]] |= body & ~shine
    return out


def _opened(shape, r):
    """丸い筆の入らない細い所を外した形"""
    from scipy import ndimage as nd
    pad = int(r) + 2
    core = nd.distance_transform_edt(np.pad(shape, pad, mode="edge")) > r
    return (nd.distance_transform_edt(~core) <= r)[pad:-pad, pad:-pad]


def _same(d, e):
    return math.dist(d["middle"], e["middle"]) < max(d["r"], e["r"])


def _pair(d, e):
    """2 つの黒い形が、1 つの顔の両目とみてよい大きさと間か"""
    far = math.dist(d["middle"], e["middle"]) / max(d["r"], e["r"])
    return 0.45 < d["r"] / e["r"] < 2.2 and 4 < far < 16


def _dots(light, dark, join=False):
    """まとまった黒い形ごとの、目らしさの測り。join なら、中を横切る光で割れた形をつなぐ"""
    from scipy import ndimage as nd
    from skimage.measure import regionprops
    black = light < dark
    marks, _n = nd.label(nd.binary_closing(np.pad(black, 3), iterations=2)[3:-3, 3:-3] if join else black)
    out = []
    for i, where in enumerate(nd.find_objects(marks), 1):
        y0, x0 = (max(0, w.start - 6) for w in where)
        here = light[y0:where[0].stop + 6, x0:where[1].stop + 6]
        one = marks[y0:where[0].stop + 6, x0:where[1].stop + 6] == i
        holes = nd.binary_fill_holes(one) & ~one
        full = one | (holes & ~nd.binary_opening(holes, iterations=5))   # 目の中の小さな光は、丸さを見るときは埋める
        deep = nd.distance_transform_edt(np.pad(full, 1))[1:-1, 1:-1]
        r = float(deep.max())
        if r < 4 or 3.2 * r * r > 0.006 * light.size:
            continue
        core = nd.distance_transform_edt(deep <= 0.8 * r) <= 0.8 * r + 0.5   # 目につながる影の筋を切り、丸い所だけにする
        got, _n = nd.label(core)
        top = np.unravel_index(deep.argmax(), deep.shape)
        core = got == got[top]
        shape = regionprops(core.astype(int))[0]
        ring = nd.binary_dilation(core, iterations=4) & ~nd.binary_dilation(core, iterations=2)
        hull = np.zeros(core.shape, bool)
        hull[shape.slice] = shape.image_convex
        out.append({"dark": dark, "r": r, "middle": np.add(shape.centroid, (y0, x0)),
                    "round": shape.axis_minor_length / max(shape.axis_major_length, 1e-6), "whole": core.sum() / one.sum(),
                    "shine": int((here[nd.distance_transform_edt(np.pad(core, 1))[1:-1, 1:-1] > 0.25 * r] > DOT_SHINE).sum()), "glint": bool((here[nd.binary_erosion(hull)] > dark + 6).sum() >= 3),
                    "alone": float(np.mean(here[ring] > dark + 8))})
    return out
