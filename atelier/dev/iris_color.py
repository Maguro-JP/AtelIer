"""両目の瞳の色を比べ、違う方の色合いをもう片方にそろえる。どちらも瞳の楕円（iris_shape）の中だけを見る。

色は、人の目の感じ方に近い Lab で比べる。明るさで割った RGB の差では、桃色と橙の瞳（差 12）が、同じ色の瞳どうし（差 23 まで）に埋もれた（B-804）。"""
from __future__ import annotations

MOST = 11.0     # 色合いの差がこれを超えたら、左右の目の色が違う（顔 16 枚で、同じ色の両目は 8.6 まで、桃色と橙の目は 13.6 から。私の推測）
DEEP = 0.4      # 色の濃さの差は、色相の差のこの割合で数える。片側だけに光が当たると、同じ色の目でも濃さが変わる（私の推測）
PALE = 8.0      # 色の濃さがこれより薄い瞳（黒・灰）は、髪や影と見分けられないので、色の違いを言わない（私の推測）
NEAR_L = 7.0    # 色を移すとき、似た明るさとみる幅（L）
NEAR_V = 0.5    # 同じく、似た高さとみる幅（瞳の縦の半径に対する割合）
MOST_DEEPER = 2.0   # 移した色の濃さを強めるのは、この倍まで
GLINT = (78.0, 14.0)   # 目の光: 明るさがこれより明るく、色の濃さがこれより薄い画素は、塗らずに残す

_M = ((0.4124, 0.3576, 0.1805), (0.2126, 0.7152, 0.0722), (0.0193, 0.1192, 0.9505))
_WHITE = (0.9505, 1.0, 1.089)


def to_lab(rgb):
    import numpy as np
    a = np.asarray(rgb, np.float64) / 255
    a = np.where(a > 0.04045, ((a + 0.055) / 1.055) ** 2.4, a / 12.92)
    x = a @ np.array(_M).T / np.array(_WHITE)
    f = np.where(x > 0.008856, np.cbrt(x), 7.787 * x + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def to_rgb(lab):
    """0〜255 に収まらない値も、そのまま返す"""
    import numpy as np
    fy = (lab[..., 0] + 16) / 116
    f = np.stack([fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200], -1)
    x = np.where(f > 0.206893, f ** 3, (f - 16 / 116) / 7.787) * np.array(_WHITE)
    a = x @ np.linalg.inv(np.array(_M)).T
    return 255 * np.where(a > 0.0031308, 1.055 * np.maximum(a, 0) ** (1 / 2.4) - 0.055, 12.92 * a)


def tint(image, iris):
    """瞳の色合い（Lab の a, b）。明るい方の半分の、色の濃い画素の平均。測る画素が足りなければ None"""
    import numpy as np
    from atelier.dev import iris_shape
    weight, box = iris_shape.cover(image, iris)
    a = to_lab(np.asarray(image.crop(box).convert("RGB")))[weight > 0.6]
    if len(a) < 12:
        return None
    a = a[a[:, 0] >= np.median(a[:, 0])]
    deep = np.hypot(a[:, 1], a[:, 2])
    return a[deep >= np.percentile(deep, 60)][:, 1:].mean(0)


def apart(a, b) -> float:
    """2 つの色合いの差。色相の差は Lab の距離のまま、濃さの差は DEEP 倍で数える"""
    import math
    import numpy as np
    da, db = (float(np.hypot(*t)) for t in (a, b))
    hue = max(0.0, float(np.sum((np.asarray(a) - np.asarray(b)) ** 2)) - (da - db) ** 2)
    return math.hypot(math.sqrt(hue), DEEP * (da - db))


def compare(image, left, right) -> dict | None:
    """両目（体の点）の瞳の色合いの差。返すのは {"diff", "bad", "irises", "colors"}（colors は、明るさをそろえて見せる RGB）。瞳の形か色が測れなければ None"""
    import numpy as np
    from atelier.dev import iris_shape
    found = iris_shape.irises(image, left, right)
    if found is None:
        return None
    tints = [tint(image, i) for i in found]
    if any(t is None for t in tints):
        return None
    diff = apart(*tints)
    return {"diff": round(diff, 1), "bad": diff > MOST and min(float(np.linalg.norm(t)) for t in tints) >= PALE, "irises": found,
            "colors": [[round(float(v)) for v in np.clip(to_rgb(np.array([50.0, *t])), 0, 255)] for t in tints]}


def _spread(have, want, values):
    """values を、have の中の順位が同じ want の値に替えた物"""
    import numpy as np
    at = np.linspace(0, 100, 33)
    knots = np.maximum.accumulate(np.percentile(have, at)) + np.arange(33) * 1e-3
    return np.interp(values, knots, np.percentile(want, at))


def lend(source, iris, image, onto):
    """source の瞳（iris）の色合いを、image の瞳（onto）に移した絵。似た明るさ・似た高さの画素の色合いを移し、色の濃さの広がりも合わせる。
    明るさは変えないので、陰・線・光の形は残る。瞳の楕円の外は 1 画素も変えない。返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from PIL import Image
    from atelier.dev import iris_shape
    parts = []
    for picture, (x, y, rx, ry) in ((source, iris), (image, onto)):
        weight, box = iris_shape.cover(picture, (x, y, rx, ry))
        high = np.broadcast_to(((np.arange(box[1], box[3]) - y) / ry)[:, None], weight.shape)
        parts.append((weight, box, to_lab(np.asarray(picture.crop(box).convert("RGB"))), high))
    (give, _box, src, up), (weight, box, dst, high) = parts
    seen, put = give > 0.6, weight > 0.02
    if seen.sum() < 12 or not put.any():
        return image, 0
    far = ((dst[put][:, 0][:, None] - src[seen][:, 0][None]) / NEAR_L) ** 2 + ((high[put][:, None] - up[seen][None]) / NEAR_V) ** 2
    close = np.exp(-0.5 * (far - far.min(1, keepdims=True)))
    ab = close @ src[seen][:, 1:] / close.sum(1, keepdims=True)
    # 似た画素の平均は、色を薄くする。濃さの広がりを、元の瞳と同じにする
    deep = np.hypot(*ab.T)
    ab *= np.clip(_spread(deep, np.hypot(*src[seen][:, 1:].T), deep) / np.maximum(deep, 1), 1, MOST_DEEPER)[:, None]
    new = np.concatenate([dst[put][:, :1], ab], 1)
    # 0〜255 に収まらない濃さは、明るさを保ったまま薄める
    out = to_rgb(new)
    for keep in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.0):
        over = (out.min(1) < -0.5) | (out.max(1) > 255.5)
        if not over.any():
            break
        out[over] = to_rgb(new[over] * np.array([1, keep, keep]))
    old = np.asarray(image.crop(box).convert("RGB"), np.float64)
    glint = np.clip((dst[put][:, 0] - GLINT[0]) / 6, 0, 1) * np.clip((GLINT[1] - np.hypot(dst[put][:, 1], dst[put][:, 2])) / 6, 0, 1)
    done = old.copy()
    done[put] += (np.clip(out, 0, 255) - old[put]) * (weight[put] * (1 - glint))[:, None]
    done = np.rint(done).astype(np.uint8)
    made = image.convert("RGB")
    made.paste(Image.fromarray(done), box[:2])
    return made, int((done != old).any(2).sum())


def even(image, irises, want=None):
    """左右の瞳のうち、合わせる先でない方の色合いを、もう片方にそろえた絵（lend）。
    合わせる先は、want（頼まれた色の RGB）に近い目、無ければ見えている瞳の広い目。返すのは (絵, 変えた画素の数)"""
    import numpy as np
    from atelier.dev import iris_shape
    tints = [tint(image, i) for i in irises]
    if any(t is None for t in tints):
        return image, 0
    if want is not None:
        goal = to_lab(np.asarray(want, np.float64))[1:]
        to = int(np.argmin([np.linalg.norm(t - goal) for t in tints]))
    else:
        to = int(np.argmax([iris_shape.cover(image, i)[0].sum() for i in irises]))
    return lend(image, irises[to], image, irises[1 - to])
