"""目を、絵師が描く順と線の形で描くための、目の位置と形の見当（元絵から測る）と、目の線・目の塗りの順。

前の線画と清書は、目の所も他の線と同じく、なぞった道を同じ太さの段（細部）で「上の端から」引いた。上まぶたと下まぶたが
同じ細い線になり、まつ毛の束も無く、目が描き込まれていない顔に見えた。塗りは色を広い順に塗るので、瞳の暗い所・瞳孔・
光の順が広さで決まり、ハイライトが瞳の下塗りより先に塗られることもあった。
人は、線画で上まぶたを太く引いてまつ毛を束で入れ、下まぶたは細く引く。塗りは 白目 → 瞳の下塗り → 瞳の縁と上の暗い所 →
瞳孔 → 下の光 の順で、ハイライトは最後に線画より上に置く（CLIP STUDIO 講座 149339、
docs/knowledge/tech/2026-12-12-human-like-drawing.md）。

目が読めない絵（顔の肌の中に、対になる目の穴が見つからない絵）では None を返し、呼ぶ側は前と同じ描き方のままにする。
"""
from __future__ import annotations

import hashlib
import math

WORK_SIDE = 900        # 目を探す大きさ（長い辺）。全身の絵でも目が数画素に潰れない大きさ（私の推測）
FACE_LEAST = 0.0015    # 肌の塊とみる広さの下限（測る大きさの絵の広さの倍。私の推測）
EYE_LEAST = 12         # 目の穴とみる画素の数の下限（測る大きさで。私の推測）
DARK = 95              # これより暗い画素（明るさ 0〜255）を、まぶたの線・まつ毛・瞳孔の暗い所とみる（私の推測）
DARK_SHARE = 0.10      # 目の穴の中で暗い画素がこの割合より少ない穴は、目でない（私の推測）
SCLERA_LUM = 165       # 白目とみる明るさの下限（私の推測）
SCLERA_SAT = 0.22      # 白目とみる彩度（0〜1）の上限（私の推測）
SHINE_LUM = 228        # ハイライトとみる明るさの下限（私の推測）
ASPECT = (0.75, 5.0)   # 目の穴の幅÷高さの範囲（私の推測）
PAIR_DY = 0.7          # 2 つの目の高さの差の上限（目の高さの倍。私の推測）
PAIR_GAP = (0.5, 4.5)  # 2 つの目の間（中心の横の距離から幅の平均を引いた物）の範囲（幅の平均の倍。私の推測）
PAIR_AREA = 3.5        # 2 つの目の広さの比の上限（私の推測）
SEAL = 0.02           # 目の穴を顔の外から閉じる幅（肌の塊の幅の倍）。細い髪の筋の幅（私の推測）
SKIN_NEAR = 12.0       # 肌の色味からこの差（Lab の a・b）の内を肌とみる（私の推測）
FACE_TOP = 0.42        # 目の穴は肌の塊の高さの上からこの割合の内にある（私の推測）
CORE_SHARE = 0.15      # 顔とみる肌の塊の中で、はっきり肌の色の画素の割合の下限（私の推測）
TOP_DARK = 0.3         # 目の穴の上の 3.5 割の行で、暗い画素の割合の下限（まぶたの線とまつ毛。私の推測）
SKIN_SAT = 0.07        # これより彩度の低い画素（白目・白い服）は肌とみない（私の推測）
RIM = 0.12             # 瞳を探すとき、目の穴の縁から内へ離す幅（目の高さの倍。私の推測）
LASH_LEAST = 4.0       # これより短く（画素）なるまつ毛は引かない。小さな目で 2 画素のまつ毛を引くと、線画に点が残った
                       # （Plus の anime-ideal-female の 512 画素で 2 つ。私の推測）
LID_DIP = 1.5         # 上まぶたの点のうち、窓の中央値より下へこれ（画素）より外れた点は隙間の谷とみて中央値へ戻す（私の推測）
EYE_DETAIL = 10.0      # 目の高さがこれより低い（画素）小さな目は、上まぶたとまつ毛だけを引く。下まぶたと瞳の線は上まぶたから
                       # 2〜4 画素の内を並び、同じ所を 2 本で引いた線になった（384 画素の全身の絵で 6 本。私の推測）
CUT_LEAST = 0.02       # 目の囲みで切った道の残りが、この割合（短い辺）より短ければ捨てる（目尻に浮く切れ端になる。私の推測）
EYE_SHARE = 0.6        # 道の点のこの割合より多くが目の所（少し広げた）にある線を、目の線とみる（私の推測）

# 塗りの順の役目（小さいほど先に塗る）
SCLERA, IRIS, IRIS_DARK, PUPIL, IRIS_LIGHT, SHINE = range(6)
ROLE_NAMES = {SCLERA: "白目", IRIS: "瞳の下塗り", IRIS_DARK: "瞳の縁と上の暗い所", PUPIL: "瞳孔", IRIS_LIGHT: "下の光", SHINE: "ハイライト"}

_CACHE: dict = {}


def _key(rgb) -> str:
    import numpy as np
    a = np.ascontiguousarray(rgb)
    return hashlib.md5(a[::7, ::7].tobytes() + str(a.shape).encode()).hexdigest()


def _lum_sat(rgb):
    import numpy as np
    a = rgb.astype(np.float32)
    lum = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    mx, mn = a.max(-1), a.min(-1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1.0), 0.0)
    return lum, sat


def _skin(rgb):
    """肌の画素。はっきり肌の色の画素（hair_strokes._skin）の色味（Lab の a・b の中央値）を肌の色味とし、色味が SKIN_NEAR の内で、
    白目のような色の無い画素（彩度 SKIN_SAT 未満）でない所を肌とみる。明るさは見ない（アニメの顔は光の側が白く飛び、影の側が
    暗く沈むので、明るさまで比べると顔が半分に割れた）"""
    import numpy as np
    from skimage import color
    from atelier.ai.hair_strokes import _skin as strict
    core = strict(rgb)
    if core.sum() < 30:
        return core
    lab = color.rgb2lab(rgb.astype(np.float32) / 255.0)
    tone = np.median(lab[core][:, 1:], axis=0)
    _, sat = _lum_sat(rgb)
    near = np.linalg.norm(lab[..., 1:] - tone, axis=2) < SKIN_NEAR
    return core | (near & (sat >= SKIN_SAT) & (lab[..., 0] > 25))


def find(image, labels=None):
    """元絵（PIL か RGB の配列）から、目の見当の並び（左から。対になる 2 つ）を返す。読めなければ None。
    目は dict: box（x0, y0, x1, y1。元絵の画素）、mask（box の中の目の穴の真偽の配列）、upper（上まぶたの点の列、目頭から目尻へ）、
    lower（下まぶたの点の列、目尻から目頭へ）、iris（cx, cy, rx, ry）、pupil（x, y）、width、height"""
    import numpy as np
    from PIL import Image
    if isinstance(image, Image.Image):
        rgb = np.asarray(image.convert("RGB"))
    else:
        rgb = np.asarray(image)[..., :3]
    k = _key(rgb)
    if k in _CACHE:
        return _CACHE[k]
    try:
        eyes = _find(rgb, labels)
    except (ValueError, IndexError, MemoryError):
        eyes = None
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[k] = eyes
    return eyes


def _find_holes(small, skin, strict, lum, sat):
    """顔の肌の塊の中の穴（白目・瞳・まぶたの線）から、対になる 2 つを探す。返すのは左から 2 つの候補（測る大きさの囲みと穴の形）か None"""
    import numpy as np
    from scipy import ndimage
    h, w = small.shape[:2]
    skin = ndimage.binary_opening(skin, iterations=1)
    parts, n = ndimage.label(skin)
    if not n:
        return None
    sizes = ndimage.sum(np.ones_like(parts), parts, index=np.arange(1, n + 1))
    best = None
    for idx in np.argsort(-sizes)[:4]:
        if sizes[idx] < FACE_LEAST * h * w:
            break
        comp = parts == idx + 1
        sl = ndimage.find_objects(comp.astype(np.int32))[0]
        if strict is not None and strict[sl][comp[sl]].mean() < CORE_SHARE:
            continue   # はっきり肌の色の画素の少ない塊（肌に近い色の服・背景）は顔とみない
        c = comp[sl]
        # 髪の筋が目の上を横切ると、目の穴が顔の外へつながって穴にならなかった。細い筋だけを閉じてから穴を埋める
        seal = max(1, int(round(SEAL * c.shape[1])))
        c_pad = np.pad(c, seal + 1)
        closed = ndimage.binary_closing(c_pad, iterations=seal)[seal + 1:-seal - 1, seal + 1:-seal - 1]
        holes = ndimage.binary_fill_holes(closed | c) & ~c
        hl, hn = ndimage.label(holes)
        cands = []
        for j, hs in enumerate(ndimage.find_objects(hl), start=1):
            m = hl[hs] == j
            area = int(m.sum())
            if area < EYE_LEAST:
                continue
            bh, bw = m.shape
            if not (ASPECT[0] <= bw / bh <= ASPECT[1]) or bw > 0.5 * c.shape[1]:
                continue
            y0, x0 = sl[0].start + hs[0].start, sl[1].start + hs[1].start
            if y0 + bh / 2 - sl[0].start > FACE_TOP * c.shape[0]:
                continue   # 目は人物の肌の上の方にある（手をポケットに入れた所の穴を目と読んだ）
            L = lum[y0:y0 + bh, x0:x0 + bw][m]
            S = sat[y0:y0 + bh, x0:x0 + bw][m]
            dark = float((L < DARK).mean())
            light = float(((L >= SCLERA_LUM) & (S <= SCLERA_SAT)).mean())
            if dark < DARK_SHARE or light <= 0.0:
                continue
            # 目の穴は上の端にまぶたの線（暗い画素）がある。上の端に暗い画素の無い穴（服の模様、口の中）は目でない
            top = m[:max(1, int(round(bh * 0.35)))]
            Lt = lum[y0:y0 + top.shape[0], x0:x0 + bw][top]
            if not len(Lt) or float((Lt < DARK).mean()) < TOP_DARK:
                continue
            cands.append(dict(x0=x0, y0=y0, w=bw, h=bh, area=area, mask=m, cx=x0 + bw / 2, cy=y0 + bh / 2))
        for a_i in range(len(cands)):
            for b_i in range(a_i + 1, len(cands)):
                a, b = sorted((cands[a_i], cands[b_i]), key=lambda e: e["cx"])
                hh = max(a["h"], b["h"])
                ww = (a["w"] + b["w"]) / 2
                gap = (b["cx"] - a["cx"]) - ww
                ratio = max(a["area"], b["area"]) / min(a["area"], b["area"])
                if abs(a["cy"] - b["cy"]) > PAIR_DY * hh or not (PAIR_GAP[0] * ww <= gap <= PAIR_GAP[1] * ww) or ratio > PAIR_AREA:
                    continue
                score = (-(a["cy"] + b["cy"]) / 2, (a["area"] + b["area"]) / ratio)
                if best is None or score > best[0]:
                    best = (score, a, b)
    if best is None:
        return None
    return [dict(x0=e["x0"], y0=e["y0"], x1=e["x0"] + e["w"], y1=e["y0"] + e["h"], mask=e["mask"], cx=e["cx"]) for e in best[1:]]


def _find(rgb, labels):
    """目の対を探して形を測る（顔の肌の穴から。まぶたの線の暗い塊から探す形も試したが、library の 107 枚で、穴で読めなかった絵を 1 枚も足さず、
    ミミズクの羽の模様を目と読んだので入れていない）"""
    import numpy as np
    from PIL import Image

    from atelier.ai.hair_strokes import _skin as strict_skin
    H, W = rgb.shape[:2]
    f = min(1.0, WORK_SIDE / max(H, W))
    if f < 1.0:
        small = np.asarray(Image.fromarray(np.ascontiguousarray(rgb)).resize(
            (max(8, round(W * f)), max(8, round(H * f))), Image.BILINEAR))
    else:
        small = rgb
    h, w = small.shape[:2]
    lum, sat = _lum_sat(small)
    if labels is not None:
        lab = np.asarray(Image.fromarray(np.asarray(labels, np.uint8)).resize((w, h), Image.NEAREST))
        skin, strict = lab == 11, None
    else:
        skin, strict = _skin(small), strict_skin(small)
    pair = _find_holes(small, skin, strict, lum, sat)
    if pair is None:
        return None
    s = 1.0 / f
    face_cx = (pair[0]["cx"] + pair[1]["cx"]) / 2 * s
    out = []
    for e in pair:
        X0, Y0 = int(math.floor(e["x0"] * s)), int(math.floor(e["y0"] * s))
        X1, Y1 = min(W, int(math.ceil(e["x1"] * s))), min(H, int(math.ceil(e["y1"] * s)))
        m = np.asarray(Image.fromarray(e["mask"].astype(np.uint8) * 255).resize((X1 - X0, Y1 - Y0), Image.NEAREST)) > 0
        eye = _shape(rgb, (X0, Y0, X1, Y1), m, face_cx)
        if eye is None:
            return None
        out.append(eye)
    return out


def _shape(rgb, box, m, face_cx):
    """目の穴（元絵の大きさ）から、上まぶた・下まぶた・瞳・瞳孔を測る"""
    import numpy as np
    from scipy import ndimage
    x0, y0, x1, y1 = box
    lum, sat = _lum_sat(rgb[y0:y1, x0:x1])
    bh, bw = m.shape
    cols = [x for x in range(bw) if m[:, x].any()]
    if len(cols) < 3:
        return None
    upper, lower, lid = [], [], np.zeros_like(m)
    for x in cols:
        ys = np.nonzero(m[:, x])[0]
        dk = ys[lum[ys, x] < DARK]
        top = int(dk[0]) if len(dk) else int(ys[0])
        upper.append((x0 + x + 0.5, y0 + top + 0.5))
        lower.append((x0 + x + 0.5, y0 + ys[-1] + 0.5))
        # 上まぶたの線の太さ（上の端から続く暗い画素）。瞳の見当から外す
        run = top
        while run + 1 < bh and m[run + 1, x] and lum[run + 1, x] < DARK and run - top < max(2, bh // 3):
            run += 1
        lid[int(ys[0]):run + 1, x] = True
    upper = _lid_without_lashes(upper)
    inner_left = (x0 + x1) / 2 > face_cx   # 右の目（絵の右）は目頭が左
    if not inner_left:
        upper, lower = upper[::-1], lower[::-1]
    lower = lower[::-1]   # 下まぶたは目尻から目頭へ
    sclera = m & (lum >= SCLERA_LUM) & (sat <= SCLERA_SAT)
    # 瞳は、目の穴の縁（上まぶたと下まぶたの線）から内へ離れた所で探す。縁を入れると下まぶたの線が瞳につながり、瞳を目より
    # 大きく読んだ
    rim = max(1, int(round(RIM * bh)))
    inner = ndimage.binary_erosion(m, iterations=rim)
    iris_px = inner & ~sclera & ~lid
    parts, n = ndimage.label(iris_px)
    if not n:
        return None
    sizes = ndimage.sum(iris_px, parts, index=np.arange(1, n + 1))
    iris = parts == int(np.argmax(sizes)) + 1
    # 縁から離した分だけ、瞳の色の所（白目とまぶたの線でない所）の中で戻す（小さな目では瞳が目の高さいっぱいにある）
    iris = ndimage.binary_dilation(iris, iterations=rim, mask=m & ~sclera & ~lid)
    ys, xs = np.nonzero(iris)
    if len(ys) < 4:
        return None
    cx, cy = x0 + xs.mean() + 0.5, y0 + ys.mean() + 0.5
    rx = min(max(1.0, (xs.max() - xs.min() + 1) / 2), 0.45 * bw)
    ry = min(max(rx, (ys.max() - ys.min() + 1) / 2), 0.6 * bh)
    il = lum[ys, xs]
    dk = il <= np.percentile(il, 20)
    px, py = (x0 + xs[dk].mean() + 0.5, y0 + ys[dk].mean() + 0.5) if dk.any() else (cx, cy)
    return dict(box=(x0, y0, x1, y1), mask=m, upper=upper, lower=lower, iris=(cx, cy, rx, ry), pupil=(px, py),
                width=float(x1 - x0), height=float(y1 - y0), inner_left=inner_left)


def scale(eyes, size_from, size_to):
    """目の見当を、size_from の絵の座標から size_to の絵の座標へ移す（線画の紙が元絵と違う大きさのとき）"""
    import numpy as np
    from PIL import Image
    if not eyes or tuple(size_from) == tuple(size_to):
        return eyes
    sx, sy = size_to[0] / size_from[0], size_to[1] / size_from[1]
    out = []
    for e in eyes:
        x0, y0, x1, y1 = e["box"]
        box = (int(math.floor(x0 * sx)), int(math.floor(y0 * sy)), max(int(math.floor(x0 * sx)) + 1, int(math.ceil(x1 * sx))),
               max(int(math.floor(y0 * sy)) + 1, int(math.ceil(y1 * sy))))
        m = np.asarray(Image.fromarray(e["mask"].astype(np.uint8) * 255).resize((box[2] - box[0], box[3] - box[1]), Image.NEAREST)) > 0
        cx, cy, rx, ry = e["iris"]
        out.append(dict(e, box=box, mask=m, upper=[(x * sx, y * sy) for x, y in e["upper"]],
                        lower=[(x * sx, y * sy) for x, y in e["lower"]], iris=(cx * sx, cy * sy, rx * sx, ry * sy),
                        pupil=(e["pupil"][0] * sx, e["pupil"][1] * sy), width=e["width"] * sx, height=e["height"] * sy))
    return out


# ---- 線（線画・清書） ----

def eye_paths(paths, eyes, size):
    """道ごとに、目の線か（点の EYE_SHARE より多くが、少し広げた目の囲みの中）"""
    if not eyes:
        return [False] * len(paths)
    boxes = []
    for e in eyes:
        x0, y0, x1, y1 = e["box"]
        pad = 0.15 * e["width"]
        boxes.append((x0 - pad, y0 - pad, x1 + pad, y1 + pad))
    out = []
    for path in paths:
        if len(path) < 2:
            out.append(False)
            continue
        inside = sum(1 for p in path if any(b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3] for b in boxes))
        out.append(inside / len(path) > EYE_SHARE)
    return out


def cut_paths(paths, major_count, eyes, size):
    """目の線（strokes）が受け持つ目の囲み（少し広げた）の中を走る所を、道から切った (道, 主の線の数)。
    目の囲みを横切る長い線（目尻から出る顔や髪の線）は丸ごと残ると、上まぶたの線と同じ所を 2 本で引いた（線画・清書の二重線）。
    囲みの外の所は元の道の種類（顔の線の印など）のまま残す"""
    from atelier.ai import stroke_shapes as sh
    if not eyes:
        return paths, major_count
    boxes = []
    for e in eyes:
        x0, y0, x1, y1 = e["box"]
        pad = 0.15 * e["width"]
        boxes.append((x0 - pad, y0 - pad, x1 + pad, y1 + pad))
    least = max(CUT_LEAST * min(size), 4.0)
    major, minor = [], []
    for i, path in enumerate(paths):
        if len(path) < 2:
            continue
        dense = sh.densify([tuple(p[:2]) for p in path], 1.0)
        hit = [any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes) for x, y in dense]
        if not any(hit):
            (major if i < major_count else minor).append(path)
            continue
        if sum(hit) / len(hit) > EYE_SHARE:
            continue   # 目の線そのもの（前と同じく strokes に任せる）
        run = []
        for q, inside in zip(dense + [None], hit + [True]):
            if not inside and q is not None:
                run.append(q)
                continue
            if len(run) >= 2 and sum(math.dist(a, b) for a, b in zip(run, run[1:])) >= least:
                piece = type(path)(sh.rdp(run, 0.4)) if type(path) is not list else sh.rdp(run, 0.4)
                (major if i < major_count else minor).append(piece)
            run = []
    return major + minor, len(major)


def _lid_without_lashes(upper):
    """上まぶたの点の列（左から右、列ごとに一番上の暗い画素）から、まつ毛の先で上へ跳ねた点を外す。
    列ごとの一番上の暗い画素は、まぶたの線から上へ伸びるまつ毛の先を拾い、上まぶたの線がまつ毛の形のギザギザになった。
    まつ毛は数列の幅の細い突き出しなので、目の幅の 5 分の 1 ほどの窓の中央値でならす（まぶたの弧はゆるやかで、中央値では
    形が変わらない）。まつ毛はまつ毛の束（lash_paths）が別に引く"""
    import numpy as np
    n = len(upper)
    k = max(3, (n // 5) | 1)
    if n < 5:
        return upper
    ys = np.array([p[1] for p in upper], np.float64)
    half = k // 2
    pad = np.pad(ys, half, mode="edge")
    med = np.array([np.median(pad[i:i + k]) for i in range(n)])
    # まつ毛の先（上へ跳ねた点。y が小さい）は中央値へ下ろす。下へ外れた点は、1 列だけの谷（まつ毛の間の明るい隙間で
    # 一番上の暗い画素が下がった所）になる DIP 画素より深い所だけを戻し、ゆるやかな下がりは元のまま（目の形を変えない）
    out = np.maximum(ys, med)
    out = np.where(out - med > LID_DIP, med, out)
    return [(x, float(y)) for (x, _), y in zip(upper, out)]


def _smooth_pts(pts, times=2):
    from atelier.ai import stroke_shapes as sh
    if len(pts) < 3:
        return [tuple(p) for p in pts]
    return sh.chaikin(list(pts), closed=False, times=times)


def _taper(n, *, rise=0.25, fall=0.15, low=0.3, peak_at=0.7):
    """点 n 個の筆圧。入り（rise の長さで low から太く）、一番太いのは peak_at のあたり、抜き（fall の長さで細く）"""
    out = []
    for k in range(n):
        t = k / max(1, n - 1)
        up = min(1.0, t / rise) if rise > 0 else 1.0
        down = min(1.0, (1 - t) / fall) if fall > 0 else 1.0
        body = 0.85 + 0.15 * math.exp(-((t - peak_at) / 0.35) ** 2)
        out.append(round(low + (body - low) * min(up * up * (3 - 2 * up), down * down * (3 - 2 * down)), 3))
    return out


def lash_paths(eye):
    """まつ毛の束（2〜3 本）。目尻の側の上まぶたから、外へ・上へ払う。長さは目の幅の割合（私の推測）"""
    up = eye["upper"]
    if len(up) < 3:
        return []
    sx0, ex = up[0][0], up[-1][0]
    outward = 1 if ex >= sx0 else -1   # 目尻の向き（右の目は右、左の目は左）
    wdt = eye["width"]
    out = []
    for frac, lift, length in ((1.0, 0.3, 0.24), (0.9, 0.65, 0.19), (0.78, 1.0, 0.14)):
        i = min(len(up) - 1, int(round(frac * (len(up) - 1))))
        sx, sy = up[i]
        # 横の外向きから lift だけ上へ起こす（絵の座標は下が正なので、上は sin が負）。目尻の線の向きは使わない
        # （目尻で下がる上まぶたの向きを元にすると、まつ毛が下を向いた）
        a = (0.0 if outward > 0 else math.pi) - lift * outward
        L = length * wdt
        if L < LASH_LEAST:
            continue
        bend = a + 0.2 * outward   # 根元は少し横へ寝かせ、先で起こす（払う形）
        mx, my = sx + 0.5 * L * math.cos(bend), sy + 0.5 * L * math.sin(bend)
        out.append([(sx, sy), (mx, my), (sx + L * math.cos(a), sy + L * math.sin(a))])
    return out


def iris_path(eye):
    """瞳の輪郭のうち、上まぶたより下に見える所（下から左右へ回って上まぶたで止まる 1 本）"""
    cx, cy, rx, ry = eye["iris"]
    up = eye["upper"]
    xs = [p[0] for p in up]

    def lid_y(x):
        j = min(range(len(xs)), key=lambda i: abs(xs[i] - x))
        return up[j][1]
    pts = []
    for k in range(0, 49):
        a = math.pi / 2 + (k / 48) * 2 * math.pi   # 下から回る
        x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
        pts.append((x, y, y > lid_y(x) + 0.5))
    # 下の点を含む、上まぶたより下の続き
    start = 0
    if not pts[start][2]:
        return []
    i0 = start
    while i0 - 1 > -len(pts) and pts[i0 - 1][2]:
        i0 -= 1
    i1 = start
    while i1 + 1 < len(pts) and pts[i1 + 1][2] and i1 + 1 - i0 < len(pts) - 1:
        i1 += 1
    seq = [pts[i] for i in range(i0, i1 + 1)]
    return [(x, y) for x, y, _ in seq] if len(seq) >= 3 else []


def strokes(eyes, size, tool, *, width_of):
    """目の線のストローク。順は目ごとに 上まぶた（目頭から目尻へ）→ まつ毛の束（根元から払う）→ 下まぶた（目尻から目頭へ）→ 瞳。
    width_of(tier) は線の太さの段（"lid", "lash", "lower", "iris"）の太さ（画素）を返す"""
    from atelier.ai import stroke_shapes as sh
    w, h = size
    ink = (22, 22, 25)
    out = []
    for e in eyes:
        upper = _smooth_pts(e["upper"])
        lw = width_of("lid")
        st = sh.stroke(tool, ink, lw, upper, "目・上まぶた", w, h, step=max(0.6, lw * 0.3))
        pr = _taper(len(st["points"]), rise=0.3, fall=0.12, low=0.35, peak_at=0.75)
        st["points"] = [(x, y, p) for (x, y, _), p in zip(st["points"], pr)]
        out.append(st)
        for lash in lash_paths(e):
            sw = width_of("lash")
            st = sh.stroke(tool, ink, sw, _smooth_pts(lash, 2), "目・まつ毛", w, h, step=max(0.5, sw * 0.3))
            n = len(st["points"])
            pr = [round(0.2 + 0.8 * (1 - k / max(1, n - 1)) ** 1.5, 3) for k in range(n)]   # 根元で太く、先へ払って細く
            st["points"] = [(x, y, p) for (x, y, _), p in zip(st["points"], pr)]
            out.append(st)
        if e.get("height", EYE_DETAIL) < EYE_DETAIL:
            continue
        lower = e["lower"]
        # 下まぶたは目尻の側の 6 割だけを細く引く（全部を引くと目が線で囲まれて見えた。私の推測）
        lower = lower[:max(2, int(round(0.6 * len(lower))))]
        if len(lower) >= 2:
            sw = width_of("lower")
            st = sh.stroke(tool, ink, sw, _smooth_pts(lower), "目・下まぶた", w, h, step=max(0.5, sw * 0.3))
            pr = _taper(len(st["points"]), rise=0.3, fall=0.4, low=0.35, peak_at=0.4)
            st["points"] = [(x, y, p) for (x, y, _), p in zip(st["points"], pr)]
            out.append(st)
        ring = iris_path(e)
        if ring:
            sw = width_of("iris")
            st = sh.stroke(tool, ink, sw, ring, "目・瞳", w, h, step=max(0.5, sw * 0.3))
            pr = _taper(len(st["points"]), rise=0.15, fall=0.15, low=0.45, peak_at=0.5)
            st["points"] = [(x, y, p) for (x, y, _), p in zip(st["points"], pr)]
            out.append(st)
    return out


def replace(paths, strokes_of_paths, eyes, size, tool, *, width_of):
    """道ごとのストローク（strokes_of_paths、道と同じ並び）から目の線を外し、目の線（strokes）を最初の目の線のあった所に入れる。
    目の線が道に無いときは、ほかの線の後に入れる"""
    flags = eye_paths(paths, eyes, size)
    mine = strokes(eyes, size, tool, width_of=width_of)
    out, put = [], False
    for flag, st in zip(flags, strokes_of_paths):
        if flag:
            if not put:
                out += mine
                put = True
            continue
        out.append(st)
    if not put:
        out += mine
    return out


# ---- 塗り ----

def paint_roles(goal_rgb, eyes=None):
    """塗りの手本（RGB の配列）の画素ごとの、目の塗りの役目（SCLERA〜SHINE、目でない所は -1）。目が読めなければ None"""
    import numpy as np
    rgb = np.asarray(goal_rgb)[..., :3]
    if eyes is None:
        try:
            eyes = find(rgb)
        except Exception:   # noqa: BLE001  目を測れなくても塗りは止めない（前の塗る順のまま）。訳は記録に残す
            import logging
            logging.getLogger(__name__).warning("目の位置を測れませんでした", exc_info=True)
            return None
    if not eyes:
        return None
    H, W = rgb.shape[:2]
    roles = np.full((H, W), -1, np.int8)
    for e in eyes:
        x0, y0, x1, y1 = e["box"]
        m = e["mask"]
        if m.shape != (y1 - y0, x1 - x0):
            continue
        lum, sat = _lum_sat(rgb[y0:y1, x0:x1])
        yy, xx = np.mgrid[y0:y1, x0:x1] + 0.5
        cx, cy, rx, ry = e["iris"]
        d = np.hypot((xx - cx) / rx, (yy - cy) / ry)
        iris = m & (d <= 1.05)
        r = roles[y0:y1, x0:x1]
        r[m & ~iris & (lum >= SCLERA_LUM - 30)] = SCLERA
        if iris.any():
            med = float(np.median(lum[iris]))
            px, py = e["pupil"]
            dp = np.hypot((xx - px) / rx, (yy - py) / ry)
            dark_cut = float(np.percentile(lum[iris], 20))
            r[iris] = IRIS
            r[iris & (lum < med - 6)] = IRIS_DARK
            r[iris & (d >= 0.8) & (lum < med + 6)] = IRIS_DARK
            r[iris & (dp <= 0.45) & (lum <= dark_cut)] = PUPIL
            r[iris & (yy > cy) & (lum > med + 6)] = IRIS_LIGHT
        r[m & (lum >= SHINE_LUM) & (sat <= SCLERA_SAT) & (d <= 1.05)] = SHINE
    return roles if (roles >= 0).any() else None


def _fresh(color, taken):
    """color と 1〜2 段だけ違う、まだ使っていない芯の色。Pro の塗り（fill_ops.shape_ops）と道具の色ごとの整え
    （tool_player の refine_group）は、芯の色で組を見分けるので、分けた組に同じ色を持たせると前の組と 1 つに数えられた"""
    import numpy as np
    if color is None:
        return None
    base = [int(v) for v in color]
    for step in (0, 1, -1, 2, -2):
        for ch in (2, 1, 0):
            c = list(base)
            c[ch] = min(255, max(0, c[ch] + step))
            t = tuple(c)
            if t not in taken:
                taken.add(t)
                return np.asarray(c, dtype=color.dtype) if hasattr(color, "dtype") else tuple(c)
    taken.add(tuple(base))
    return color


def reorder_groups(key, seeds, order, roles):
    """塗りの色の組（key: 画素ごとの色の番号、seeds: 番号ごとの色、order: 塗る順）を、目の所だけ別の組に分け、
    目でない所を前の順のまま塗り終えてから、目の所を 白目 → 瞳の下塗り → 瞳の縁と上の暗い所 → 瞳孔 → 下の光 → ハイライト の順に塗る。
    返すのは (key, seeds, order)。roles が None なら前のまま"""
    import numpy as np
    if roles is None:
        return key, seeds, order
    eye = (roles >= 0) & (key >= 0)
    if not eye.any():
        return key, seeds, order
    key = key.copy()
    seeds = list(seeds)
    taken = {tuple(int(v) for v in c) for c in seeds}
    made = []
    for g in np.unique(key[eye]).tolist():
        pix = eye & (key == g)
        role_counts = np.bincount(roles[pix].astype(np.int64), minlength=6)
        for role in np.nonzero(role_counts)[0].tolist():
            part = pix & (roles == role)
            new = len(seeds)
            seeds.append(_fresh(seeds[g], taken))
            key[part] = new
            made.append((role, -int(part.sum()), new))
    sizes = np.bincount(key[key >= 0], minlength=len(seeds))
    rest = [g for g in order if sizes[g]]
    return key, seeds, rest + [g for _, _, g in sorted(made)]
