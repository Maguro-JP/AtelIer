"""背景の、奥へ向かう線（建物の軒、道の縁、廊下の壁と床の境）が集まる消失点を、元の絵から測る。

消失点の高さが目の高さになる（平らな地面に平行な線は、目の高さへ集まる）。2 本の線の交点だけで決めると、看板 1 枚や影 1 本で
どこへでも動いたので、線の過半が同じ点を指し、点の左と右の両方から集まるときだけ、消失点とする。
"""
import math

LINE_LEAST = 0.06     # 線とみる長さ（絵の対角の倍。私の推測）
OFF_MOST = 2.0        # 線が消失点を指しているとみる向きのずれ（度。私の推測）
LINES_LEAST = 5       # 同じ点を指す線の本数の下限（私の推測）
SHARE_LEAST = 0.55    # 斜めの線の長さの合計のうち、同じ点を指す線の割合の下限（私の推測）
SIDE_LEAST = 2        # 消失点の左と右のそれぞれに要る本数（私の推測）
WAYS_LEAST = 4        # 違う向き（6 度より離れた）の線の数の下限。広がったスカートの両脇は 2 つの向きで 1 点を指す（私の推測）
SHOWN_MOST = 6        # アタリに引く線の本数。多く引くと、絵の線と見分けがつかない（私の推測）

BONES = (("left_shoulder", "right_shoulder"), ("left_hip", "right_hip"), ("left_shoulder", "left_hip"), ("right_shoulder", "right_hip"),
         ("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"), ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist"),
         ("left_hip", "left_knee"), ("left_knee", "left_ankle"), ("right_hip", "right_knee"), ("right_knee", "right_ankle"))


def outside(size, points: dict, H: float):
    """人物の外（真偽の絵）。人物の腕や服の縁を、奥へ向かう線と取り違えない"""
    import numpy as np
    from PIL import Image, ImageDraw
    im = Image.new("L", size, 255)
    d = ImageDraw.Draw(im)
    for a, b in BONES:
        if a in points and b in points:
            d.line([tuple(points[a][:2]), tuple(points[b][:2])], fill=0, width=max(3, round(0.8 * H)))
    for name in points:
        x, y = points[name][:2]
        r = (0.9 if name in ("nose", "left_eye", "right_eye", "left_ear", "right_ear") else 0.4) * H
        d.ellipse((x - r, y - r, x + r, y + r), fill=0)
    return np.asarray(im) > 0


def slanted(base, mask=None):
    """背景の斜めの線分。返すのは N×4 の配列（始めの x, y、終わりの x, y）"""
    import numpy as np
    from skimage.feature import canny
    from skimage.transform import probabilistic_hough_line
    grey = np.asarray(base.convert("L"), dtype=float) / 255
    edge = canny(grey, sigma=2.0, low_threshold=0.03, high_threshold=0.08, mask=mask)
    found = probabilistic_hough_line(edge, threshold=10, line_length=max(12, round(LINE_LEAST * math.hypot(*base.size))), line_gap=4, rng=0)
    s = np.array(found, dtype=float).reshape(-1, 4)
    angle = np.degrees(np.arctan2(s[:, 3] - s[:, 1], s[:, 2] - s[:, 0])) % 180
    return s[((angle > 6) & (angle < 80)) | ((angle > 100) & (angle < 174))]


def measure(base, points=None, H=None):
    """消失点。返すのは {"point": (x, y), "segments": 線ごとの [外の端, 消失点], "count", "share"}。測れなければ None"""
    import numpy as np
    s = slanted(base, outside(base.size, points, H) if points and H else None)
    if len(s) < LINES_LEAST:
        return None
    d = s[:, 2:] - s[:, :2]
    length = np.hypot(d[:, 0], d[:, 1])
    way = d / length[:, None]
    normal = np.stack([way[:, 1], -way[:, 0]], axis=1)
    rho = (normal * s[:, :2]).sum(axis=1)
    middle = (s[:, :2] + s[:, 2:]) / 2
    i, j = np.triu_indices(len(s), 1)
    det = normal[i, 0] * normal[j, 1] - normal[i, 1] * normal[j, 0]
    cross = np.abs(det) >= math.sin(math.radians(8))   # ほぼ平行な 2 本の交点は、少しのずれで大きく動く
    i, j, det = i[cross], j[cross], det[cross]
    if not len(i):
        return None
    spots = np.stack([rho[i] * normal[j, 1] - rho[j] * normal[i, 1], normal[i, 0] * rho[j] - normal[j, 0] * rho[i]], axis=1) / det[:, None]

    def aimed(p):
        """点 p を指す線（p が線分の途中に掛かる線は、奥へ向かう線ではない）"""
        to = p[..., None, :] - middle
        far = np.hypot(to[..., 0], to[..., 1])
        off = np.abs(to[..., 0] * way[:, 1] - to[..., 1] * way[:, 0]) / np.maximum(far, 1.0)
        return (off < math.sin(math.radians(OFF_MOST))) & (far > length / 2)

    hit = np.concatenate([aimed(part) for part in np.array_split(spots, max(1, len(spots) // 4000 + 1))])
    best = int((hit * length).sum(axis=1).argmax())
    on = hit[best]
    # 同じ点を指す線の全部から、一番近い点を出し直す（選んだ 2 本だけのずれを残さない）
    w = length[on]
    point = np.linalg.lstsq(normal[on] * w[:, None], rho[on] * w, rcond=None)[0]
    on = aimed(point)
    share = float(length[on].sum() / length.sum())
    left, right = int((middle[on, 0] < point[0]).sum()), int((middle[on, 0] > point[0]).sum())
    width, height = base.size
    if on.sum() < LINES_LEAST or share < SHARE_LEAST or min(left, right) < SIDE_LEAST \
            or not (0 <= point[0] <= width and 0 <= point[1] <= height):   # 絵の外の点は、髪や棚の縁が偶然集まった物を拾った
        return None
    ends = np.where((np.hypot(*(s[:, :2] - point).T) > np.hypot(*(s[:, 2:] - point).T))[:, None], s[:, :2], s[:, 2:])
    order = [k for k in np.argsort(-length) if on[k]]
    shown = []
    for k in order:   # 同じ向きの線は 1 本だけ見せる
        a = math.atan2(*(ends[k] - point)[::-1])
        if all(abs(math.remainder(a - b, 2 * math.pi)) > math.radians(6) for b, _e in shown):
            shown.append((a, ends[k]))
        if len(shown) == SHOWN_MOST:
            break
    if len(shown) < WAYS_LEAST:
        return None
    spot = (float(point[0]), float(point[1]))
    return {"point": spot, "segments": [[(float(e[0]), float(e[1])), spot] for _a, e in shown], "count": int(on.sum()), "share": round(share, 2)}
