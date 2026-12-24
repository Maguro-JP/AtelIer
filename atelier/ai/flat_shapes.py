"""下塗りの面を、元の絵の縁のとおりに分けて、面ごとの色で塗る（Pro の「塗り」の手本）。使うのは light_steps.base_colors。

前は、色味の升で面を作り、暗い細い画素を「線」として面から外し、面の外の画素の色を近くの面から選んでいた。これでは、
- 髪の暗い房が線とみなされて面から外れ、残った明るい画素だけで髪の面の色が決まった（髪が肌色か灰色の塊になった）
- 線の際の画素の色を 1 画素ずつ選ぶので、物の縁がぎざぎざに欠けた
- なだらかな明るさの変化を面の境目で切るので、縁のくっきりした帯に割れた

ここでは、どの画素も初めから面に入れる。
1. 色の変わり方の谷から広げた細かい面（watershed）を作る。面の境目は、元の絵の色が一番急に変わる所になる
2. 隣り合う面を、まとめて失う色の差が小さい組から順にまとめる（Mumford–Shah の面のまとめ方）。細い線と粒は面積が小さいので
   先に隣へまとまり、なだらかな境目の組は、離れた色でもまとまる
3. 面ごとに 1 色で塗る。中の色がなだらかに変わる面は、なだらかな色で塗る。元の絵に無い段はならす
4. 線だけでできた面は、隣の面の色で埋める（線は線画・清書の物）。髪の細い房は線ではないので残す
5. 線で囲まれた 1 つの物の中の、線で仕切られていない影の側と、小さな光は、まとめて 1 色にする（影・明暗・ハイライトの工程が描く）

値はどれも私の推測で、試しの 28 枚（人物・室内・動物・物）を見て決めた。"""
from __future__ import annotations

import numpy as np

KEEP = 140.0          # 面をまとめる組の上限（失う色の差の 2 乗 × 面積 ÷ 触れ合う長さ）。600 では手と机が周りにまとまり、160 では靴の甲が、180 では靴の光も消えた
STEPS = (20.0, 8)     # 面をまとめる上限を、この値から KEEP まで何段で上げるか（似た組から先にまとめるため）
LIGHT_WEIGHT = 0.8    # 色の差に入れる明るさ（Lab の L）の重み（影の差を、色味の差より少し軽くみる）
REACH = 3             # 境目の段を測る幅（境目の両側へ何画素か。にじみの幅）
SOFT_EDGE = 3.0       # 境目の段がこれより小さければ、なだらかな変化とみて、面の色の差より段の方でまとめるかを決める
INK_EDGE = 4.0        # 清書の線の所の境目の段に足す値（色の近い物どうしを、線で分ける）

SHINE_WIDTH = 0.008   # 暗い面の中の光の筋とみる太さの上限（絵の長い辺の割合）
SHINE_LIGHT = 48.0    # 光の筋とみる、暗い面との明るさの差の上限（白い縁取りは筋とみない）
SHINE_HUE = 18.0      # 光の筋とみる、暗い面との色味（Lab の a, b）の差の上限
SHINE_HELD = 0.45     # 光の筋とみる、縁のうち暗い面に接する割合の下限
DARK_L = 30.0         # 暗い面（黒い髪・黒い服）とみる明るさの上限
DARK_SHARE = 0.006    # 光の筋をまとめる暗い面の大きさの下限（絵の画素の割合。小さい面に当てると、瞳に白目がまとまり、黒い靴の光も消えた）

TONE_MID = (0.3, 0.7)    # 面の色に使う画素の、明るさの順位の幅（房と光の筋を入れない）
SMOOTH_LEAST = 0.003     # なだらかな色で塗るかを見る面の大きさの下限（絵の画素の割合）
SMOOTH_BLUR = 0.03       # なだらかな色のぼかし（絵の長い辺の割合）
SMOOTH_SPREAD = 4.0      # 面の中の色の開き（0〜255 の中央値）がこれを超え、
SMOOTH_GAIN = 0.6        # なだらかな色との開きがその割合より小さくなる面だけ、なだらかな色で塗る

CLOSED = 0.5          # 1 つの物とみる、縁のうち（2 つの面が触れ合う所を除いて）線のある割合の下限
OPEN = 0.2            # 線で仕切られていないとみる、触れ合う所のうち線のある割合の上限
SHADE_LIGHT = 30.0    # 同じ物の影の側とみる、明るさの差の上限
SHADE_ANGLE = 8.0     # 同じ物の影の側とみる、色相の角度の差の上限（light_steps.BASE_ANGLE と同じ）
SHADE_CHROMA = (15.0, 1.4)   # 色相で比べる色の濃さの下限と、濃さの比の上限（light_steps.BASE_CHROMA, BASE_CHROMA_RATIO と同じ）
SPOT_INSIDE = 0.9     # 光の点とみる、縁のうち周りの 1 つの面に接する割合の下限
SPOT_AREA = 0.01      # 光の点とみる大きさの上限（絵の画素の割合。顔より小さく。light_steps.HIGH_AREA と同じ）
SPOT_LIGHT = (8.0, 50.0)   # 光の点とみる、周りとの明るさの差の幅（light_steps.HIGH_LIFT, HIGH_MAX_L と同じ）
SPOT_PALE = 0.6       # 光の点とみる、周りの色の濃さに対する割合の上限（light_steps.HIGH_PALE と同じ）

SHEET = 235           # 四隅の色がこれより明るければ紙とみて、紙の所を塗らない（pro_layers.RIM_PAPER と同じ）
SHEET_NEAR = 24       # 紙とみる画素の、紙の色との差の上限（各色の差の最大。light_steps.PAPER_NEAR と同じ）
SHEET_SAME = 8.0      # 絵の縁につながらない面を紙とみる、紙の色との差の上限（白い肌の顔は 20 ほど）

LEVEL_REACH = 40.0    # _level: 段をならす幅（画素）
LEVEL_SOFT = 1.0      # _level: 隣の画素との色の差がこれ以下の所は、なだらかとみる
LEVEL_STOP = 1.5      # _level: なだらかを超えた差の合計がこれだけあれば、越えない（物の縁）

LUM = np.array([0.299, 0.587, 0.114], np.float32)   # 明るさの重み（ITU-R BT.601）
LINE_DEPTH = 25.0     # 線とみる、周りより暗い差（0〜255）
LINE_LUM = 128.0      # 線とみる明るさの上限（0〜255）
VIVID = (35.0, 1.15)  # 色のある物とみて線にしない、色の濃さ（Lab の彩度）の下限と、隣の一番濃い色に対する割合の下限
RIM_DIP = 10.0        # 紙の上の絵で、物の外の輪郭の線とみる、紙と物のどちらよりも暗い差（Lab の L）の下限
RIM_SIDE = 0.2        # 同じく、まわりのうち紙の割合と、明るい物に接する割合の下限（房は両側とも紙か、片側が髪）
OUTLINE_APART = 5.5   # 両側の面の色の開きがこれを超える線は、物の輪郭の線（帽子と背景の間）
SIDE_SHARE = 0.0015   # 線の両側の物とみる面の大きさの下限（絵の画素の割合）
STRAND_L = 55.0       # 房をつなぐ暗い面の明るさの上限
STRAND_GAPS = (2, 5, 8)   # 房の切れ目とみる間（画素。房は途中で明るさが変わって、面が切れる）
STRAND_HOPS = 12      # 髪からたどる房の数の上限
OUTLINED = 3.0        # 紙の上の太い主線の絵とみる、房の候補が髪より明るい差（面積で重みを付けた中央値）の上限（塗りで描いた絵の多くは 3〜22 明るい）
LINE_SURE = (0.8, 0.25)   # 太い主線の絵で、太い線とみる、暗い筋の画素の割合と、縁の画素の割合の下限
MARK_THICK = 0.6      # 太い主線の絵で、線でなく目や口とみるかたまりの、一番太い所の半分の幅の下限（線の太さの上限に対する割合。0.5 では顔の輪郭の切れ端も残った）
LOCK = (0.7, 0.4, 2.0)     # 紙の中に離れて伸びる髪の束とみて線にしない、まわりのうち紙の色の割合と、紙そのものの割合と、大きさ（線の太さの上限の 2 乗の倍数）の下限
MARK_LONG = 0.05      # 太い主線の絵で、線でなく目や口とみるかたまりの長さの上限（絵の長い辺の割合）
LINE_BIT = 0.3        # 太い主線の絵で、線の切れ端がまざる面とみる、暗い筋の画素の割合の下限


def _off(d: np.ndarray) -> np.ndarray:
    """Lab の差の大きさ"""
    return np.sqrt((LIGHT_WEIGHT * d[..., 0]) ** 2 + d[..., 1] ** 2 + d[..., 2] ** 2)


def _touching(lab: np.ndarray, *more):
    """隣り合う面の組（小さい番号が先）と、触れ合う長さ。more は (縦か横, その向きの境目の値) を返す関数で、組ごとの合計も返す"""
    n = int(lab.max()) + 1
    keys, extra = [], [[] for _ in more]
    for ax in (0, 1):
        i = np.arange(lab.shape[ax] - 1)
        p, q = np.take(lab, i, ax), np.take(lab, i + 1, ax)
        k = p != q
        keys.append(np.minimum(p, q)[k].astype(np.int64) * n + np.maximum(p, q)[k])
        for got, f in zip(extra, more):
            got.append(f(ax)[k])
    key, back = np.unique(np.concatenate(keys), return_inverse=True)
    back = back.reshape(-1)
    return (np.stack([key // n, key % n], 1), np.bincount(back, minlength=len(key)).astype(np.float64),
            *(np.bincount(back, np.concatenate(x), len(key)) for x in extra))


class _Regions:
    """面と、隣り合う組。まとめるたびに、面の色の和・面積・触れ合う長さ・境目の段の和を足し合わせる"""

    def __init__(self, lab3: np.ndarray, seg: np.ndarray, ink: np.ndarray):
        self.n = int(seg.max()) + 1
        self.seg = seg
        s = seg.ravel()
        self.area = np.bincount(s, minlength=self.n).astype(np.float64)
        self.sum = np.stack([np.bincount(s, lab3[..., c].ravel(), self.n) for c in range(3)], 1)
        self.into = np.arange(self.n)

        def step(ax):
            m = seg.shape[ax]
            i = np.arange(m - 1)
            d = _off(np.take(lab3, np.maximum(i - REACH + 1, 0), ax) - np.take(lab3, np.minimum(i + REACH, m - 1), ax))
            return d + INK_EDGE * (np.take(ink, i, ax) | np.take(ink, i + 1, ax))
        self.pair, self.length, self.step = _touching(seg, step)

    def mean(self, i):
        return self.sum[i] / self.area[i, None]

    def around(self):
        return np.bincount(self.pair[:, 0], self.length, self.n) + np.bincount(self.pair[:, 1], self.length, self.n)

    def merge(self, cost, limit: float) -> None:
        """cost が limit より小さい組を、互いに一番近い隣どうしの組からまとめる。まとめる組が無くなるまで"""
        while len(self.pair):
            c = cost(self)
            ok = c < limit
            if not ok.any():
                return
            p, c = self.pair[ok], c[ok]
            # 同じ値の組は番号の順に選ぶ（順が決まらないと、互いに別の隣を指してまとまらない）
            t = np.arange(len(c))
            order = np.lexsort((np.r_[t, t], np.r_[c, c]))
            who, other = np.r_[p[:, 0], p[:, 1]][order], np.r_[p[:, 1], p[:, 0]][order]
            first, at = np.unique(who, return_index=True)
            best = np.full(self.n, -1)
            best[first] = other[at]
            i = first[(best[best[first]] == first) & (first < best[first])]
            self._join(i, best[i])

    def _join(self, i, j) -> None:
        to = np.arange(self.n)
        to[i] = j
        self.sum[j] += self.sum[i]
        self.area[j] += self.area[i]
        self.area[i] = 0
        self.into = to[self.into]
        q = np.sort(to[self.pair], 1)
        k = q[:, 0] != q[:, 1]
        key, back = np.unique(q[k, 0].astype(np.int64) * self.n + q[k, 1], return_inverse=True)
        back = back.reshape(-1)
        self.pair = np.stack([key // self.n, key % self.n], 1)
        self.length = np.bincount(back, self.length[k], len(key))
        self.step = np.bincount(back, self.step[k], len(key))

    def labels(self) -> np.ndarray:
        """画素ごとの面の番号（0 から詰めた番号）"""
        _, lab = np.unique(self.into[self.seg], return_inverse=True)
        return lab.reshape(self.seg.shape)


def _loss(r: _Regions) -> np.ndarray:
    """組をまとめて失う色の差。境目の段がなだらか（SOFT_EDGE より小さい）なら、面の色が離れていても小さくみる"""
    i, j = r.pair[:, 0], r.pair[:, 1]
    step = r.step / r.length
    d = np.minimum(_off(r.mean(i) - r.mean(j)), step * np.clip(step / SOFT_EDGE, 1, 4))
    return r.area[i] * r.area[j] / (r.area[i] + r.area[j]) * d ** 2 / r.length


def _shine(r: _Regions) -> np.ndarray:
    """暗い大きな面（黒い髪）の中の、細い光の筋。色味が近く、縁の半分ほどが暗い面に接する物だけ"""
    i, j = r.pair[:, 0], r.pair[:, 1]
    around = r.around()
    d = r.mean(i) - r.mean(j)
    hue = np.hypot(d[:, 1], d[:, 2])
    out = np.full(len(i), np.inf)
    for a, b, up in ((i, j, d[:, 0]), (j, i, -d[:, 0])):
        ok = ((2 * r.area[a] < SHINE_WIDTH * max(r.seg.shape) * around[a]) & (up > 0) & (up < SHINE_LIGHT) & (hue < SHINE_HUE)
              & (r.length >= SHINE_HELD * around[a]) & (r.mean(b)[:, 0] < DARK_L) & (r.area[b] > DARK_SHARE * r.seg.size))
        out = np.where(ok, np.minimum(out, hue + up), out)
    return out


def regions(a: np.ndarray, lab3: np.ndarray, ink: np.ndarray) -> np.ndarray:
    """画素ごとの面の番号。a は絵（float32 の RGB）、ink は清書の線の画素"""
    from scipy import ndimage
    from skimage.segmentation import watershed
    slope = np.sqrt(sum(ndimage.gaussian_gradient_magnitude(lab3[..., c], 0.7) ** 2 for c in range(3)))
    seeds, _ = ndimage.label(slope <= ndimage.minimum_filter(slope, 3))
    r = _Regions(lab3, watershed(slope, seeds) - 1, ndimage.binary_dilation(ink, iterations=2))
    for limit in np.geomspace(STEPS[0], KEEP, STEPS[1]):
        r.merge(_loss, limit)
    r.merge(_shine, np.inf)
    r.merge(_loss, KEEP)
    return r.labels()


def flat_shapes(rgb: np.ndarray, ink: np.ndarray):
    """下塗りの絵（uint8）と、画素ごとの面の番号（1 から。0 は紙）。rgb は絵（uint8 の RGB）、ink は清書の線の画素（bool。無ければ全部 False）"""
    from scipy import ndimage
    from skimage.color import rgb2lab
    rgb = np.asarray(rgb)
    a = rgb.astype(np.float32)
    lab3 = rgb2lab(a / 255.0).astype(np.float32)
    ink = np.asarray(ink, bool)
    lab = regions(a, lab3, ink)
    sheet, paper = _sheet(a, lab)
    lines, outlined = _lines(a, lab3, lab, sheet)
    lab, shaded = _one_object(a, lab3, lab, ink)
    out = _tones(a, lab, shaded)
    lab = lab + 1
    lab[sheet] = 0
    if lines.any():
        # 線は、いちばん近い物の色で埋める。紙の色で埋めると、物の縁の内側に紙の白が残った。物から離れた線は紙の色。
        # 色は太さのある面からだけ取る。線の縁のにじみの細い面から取ると、輪郭に沿って櫛の歯のような筋が並んだ。
        # 段をならす（_level）前に埋めるのも同じ理由（ならすと、線の暗さが隣の物の縁へにじむ）
        solid = _solid(lab) & ~lines & ~sheet
        if solid.any():
            off, (iy, ix) = ndimage.distance_transform_edt(~solid, return_indices=True)
            near = lines & ((off <= 3 * _line_width(lab.shape)) | (not sheet.any()))
            # 元の色（lab3）も、埋めた色の元の画素の物にする。線の色のままだと、線の両側の色が _level で混ざった
            for x in (out, lab, lab3):
                x[near] = x[iy[near], ix[near]]
            # 暗い物の細い所の色で埋めて、まだ細く暗い筋に見える画素は、いちばん近い明るい物の色にする（帽子の外の輪郭に髪の色が伸びた）
            for _ in range(3):
                still, bright = near & thin_dark(out), solid & (out @ LUM >= LINE_LUM) & (out.min(axis=2) < SHEET)
                if outlined:   # 物の縁に付いた線の屑（線の太さの四角の半分より小さい、細く暗い点）も
                    ids, _ = ndimage.label(thin_dark(out), structure=np.ones((3, 3), bool))
                    still |= (ids > 0) & (np.bincount(ids.ravel()) < _line_width(lab.shape) ** 2 / 2)[ids] & ~sheet
                if still.any() and bright.any():
                    away, (iy, ix) = ndimage.distance_transform_edt(~bright, return_indices=True)
                    still &= away <= 4 * _line_width(lab.shape)   # 遠い物の色を持ってくると、髪の先に肌色の欠けが出た
                    for x in (out, lab, lab3):
                        x[still] = x[iy[still], ix[still]]
            lines &= ~near
        if sheet.any():
            out[lines], lab[lines] = paper, 0
    out = _level(out, lab3)
    same = np.abs(a - paper).max(axis=2) <= SHEET_NEAR
    out[sheet] = np.where(same[sheet][:, None], rgb[sheet], np.round(paper).astype(np.uint8))
    return out, lab


def _solid(lab: np.ndarray) -> np.ndarray:
    """線より太い面の画素（面の中に、線の太さの半分より大きな四角が収まる所を含む面。bool）"""
    from scipy import ndimage
    k = _line_width(lab.shape)
    same = ndimage.maximum_filter(lab, k) == ndimage.minimum_filter(lab, k)
    wide = np.zeros(int(lab.max()) + 1, bool)
    wide[np.unique(lab[same])] = True
    return wide[lab]


def _sheet(a: np.ndarray, lab: np.ndarray):
    """紙（塗らずに残す所。bool）と紙の色。紙の上の絵は、紙とその縁のぼけでできた面を塗らない。四隅まで色のある場面には紙が無い。
    前は場面でも、四隅に近い色の所を紙とみて元の色のまま残し、壁がそこだけ塗られずに段になった"""
    k = max(2, min(lab.shape) // 20)
    paper = np.median(np.concatenate([a[y, x].reshape(-1, 3) for y in (slice(k), slice(-k, None)) for x in (slice(k), slice(-k, None))]), axis=0)
    if paper.min() < SHEET:
        return np.zeros(lab.shape, bool), paper
    li = lab.ravel()
    size = np.bincount(li)
    n = len(size)
    sheet = np.bincount(li, (np.abs(a - paper).max(axis=2) <= SHEET_NEAR).ravel(), n) > 0.5 * size
    # 絵の縁につながらない面は、紙とほとんど同じ色の大きな面（腕と体の間）だけを紙とみる。白い肌の顔は紙の色に近く、
    # 紙とみると、顔の中に塗り残しの白い斑が出た。小さな面は物の中の白に近いハイライト
    edge = np.zeros(n, bool)
    edge[np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])] = True
    mean = np.stack([np.bincount(li, a[..., c].ravel(), n) for c in range(3)], 1) / size[:, None]
    sheet &= edge | ((size >= SPOT_AREA * lab.size) & (np.abs(mean - paper).max(axis=1) <= SHEET_SAME))
    return sheet[lab], paper


def _one_object(a: np.ndarray, lab3: np.ndarray, lab: np.ndarray, ink: np.ndarray):
    """線で囲まれた 1 つの物の中の、線で仕切られていない影の側と小さな光を、同じ面にまとめる。
    返すのは (面の番号, まとめた面か（面ごとの bool）)。色相の近さだけでまとめると、線の無い所で肌と木の壁が 1 つになるので、
    2 つの面の外側が線で囲まれ、間に線が無いときだけまとめる。線は、清書にあって、元の絵でも両側より暗い筋の物だけを数える。
    影の境目をなぞった清書の線は、元の絵では明るい側から暗い側への段で、筋ではない。清書の線だけで囲まれているとみると、線の
    混んだ本棚で、同じ茶色の箱と棚と床が 1 つになった"""
    from scipy import ndimage
    if not ink.any():
        return lab, np.zeros(int(lab.max()) + 1, bool)
    wall = ndimage.binary_dilation(ink, iterations=2) & ndimage.binary_dilation(thin_dark(a), iterations=2)
    border = np.zeros(lab.shape)
    border[0] = border[-1] = 1
    border[:, 0] += 1
    border[:, -1] += 1
    shaded = np.zeros(int(lab.max()) + 1, bool)
    for _ in range(8):   # まとめると、残りの面の外側も変わるので見直す（段の多い影でも、ふつう 2〜3 回で終わる）
        n = int(lab.max()) + 1
        li = lab.ravel()
        area = np.bincount(li, minlength=n)
        mean = np.stack([np.bincount(li, lab3[..., c].ravel(), n) for c in range(3)], 1) / area[:, None]

        def on(mask):
            return lambda ax: (np.take(mask, np.arange(lab.shape[ax] - 1), ax) | np.take(mask, np.arange(1, lab.shape[ax]), ax)).astype(np.float64)
        pair, length, inked = _touching(lab, on(wall))
        i, j = pair[:, 0], pair[:, 1]
        # 絵の端は、線で囲まれていない縁に数える（壁や床は、端で切れているだけで 1 つの物の輪郭ではない）
        around = np.bincount(i, length, n) + np.bincount(j, length, n) + np.bincount(li, border.ravel(), n)
        drawn = np.bincount(i, inked, n) + np.bincount(j, inked, n)

        def closed(x):
            return drawn[x] - inked >= CLOSED * (around[x] - length)
        chroma = np.hypot(mean[:, 1], mean[:, 2])
        turn = np.arctan2(mean[i, 2], mean[i, 1]) - np.arctan2(mean[j, 2], mean[j, 1])
        lo, hi = np.minimum(chroma[i], chroma[j]), np.maximum(chroma[i], chroma[j])
        kin = ((lo >= SHADE_CHROMA[0]) & (hi <= SHADE_CHROMA[1] * lo) & (np.degrees(np.abs(np.angle(np.exp(1j * turn)))) <= SHADE_ANGLE)
               & (np.abs(mean[i, 0] - mean[j, 0]) <= SHADE_LIGHT) & closed(i) & closed(j))
        for x, y in ((i, j), (j, i)):   # x が y の中の光の点
            up = mean[x, 0] - mean[y, 0]
            kin |= ((length >= SPOT_INSIDE * around[x]) & (area[x] <= SPOT_AREA * lab.size) & (up >= SPOT_LIGHT[0]) & (up <= SPOT_LIGHT[1])
                    & (chroma[y] >= SHADE_CHROMA[0]) & (chroma[x] <= SPOT_PALE * chroma[y]))
        kin &= inked <= OPEN * length
        if not kin.any():
            break
        # 1 回に、面ごとに 1 組だけまとめる（一度につなぐと、隣から隣へ離れた色まで 1 つになる）
        to, used = np.arange(n), np.zeros(n, bool)
        for t in np.flatnonzero(kin)[np.argsort(_off(mean[i[kin]] - mean[j[kin]]), kind="stable")]:
            if not used[pair[t]].any():
                used[pair[t]] = True
                to[i[t]] = j[t]
        _, names = np.unique(to, return_inverse=True)
        was = shaded | used
        shaded = np.zeros(int(names.max()) + 1, bool)
        shaded[names[was]] = True
        lab = names[lab]
    return lab, shaded


def _tones(a: np.ndarray, lab: np.ndarray, shaded: np.ndarray) -> np.ndarray:
    """面ごとの色で塗った絵（float32）。中の色がなだらかに変わる面（壁・空）は、なだらかな色で塗る。
    1 色にすると、隣の面との間に元の絵に無い段が出た。shaded の面（影の側をまとめた面）は、いつも 1 色"""
    from scipy import ndimage
    li = lab.ravel()
    n = int(lab.max()) + 1
    lum = (a @ np.array([0.299, 0.587, 0.114], np.float32)).ravel()
    size = np.bincount(li, minlength=n)
    start = np.r_[0, np.cumsum(size)[:-1]]
    rank = np.empty(li.size)
    rank[np.lexsort((lum, li))] = np.arange(li.size)
    place = (rank - start[li]) / size[li]
    mid = ((place >= TONE_MID[0]) & (place <= TONE_MID[1])) | (size[li] < 4)
    tone = np.stack([np.bincount(li[mid], a[..., c].ravel()[mid], n) for c in range(3)], 1)
    tone = (tone / np.bincount(li[mid], minlength=n)[:, None]).astype(np.float32)
    out = tone[lab]
    boxes = ndimage.find_objects(lab + 1)
    for i in np.flatnonzero((size > SMOOTH_LEAST * li.size) & ~shaded):
        here, px = lab[boxes[i]] == i, a[boxes[i]]
        soft = _soft_tone(px, here, tone[i], SMOOTH_BLUR * max(lab.shape))
        spread = np.median(np.abs(px[here] - tone[i]).max(axis=1))
        if spread > SMOOTH_SPREAD and np.median(np.abs(px[here] - soft[here]).max(axis=1)) < SMOOTH_GAIN * spread:
            out[boxes[i]][here] = soft[here]
    return out


def _soft_tone(px: np.ndarray, here: np.ndarray, tone: np.ndarray, sigma: float) -> np.ndarray:
    """面 here の中だけでぼかした色（4 分の 1 の大きさで計算する）。面の外の色は混ぜない"""
    from scipy import ndimage
    k = 4
    h, w = here.shape
    H, W = -(-h // k), -(-w // k)

    def blur(x):
        x = np.pad(x, ((0, H * k - h), (0, W * k - w))).reshape(H, k, W, k).mean(axis=(1, 3))
        return ndimage.gaussian_filter(x, sigma / k, mode="constant")
    weight = blur(here.astype(np.float32)) + 1e-4
    at = np.meshgrid(np.clip((np.arange(h) + 0.5) / k - 0.5, 0, H - 1), np.clip((np.arange(w) + 0.5) / k - 0.5, 0, W - 1), indexing="ij")
    return np.stack([ndimage.map_coordinates(blur(np.where(here, px[..., c] - tone[c], 0).astype(np.float32)) / weight + tone[c], at, order=1)
                     for c in range(3)], 2)


def _level(out: np.ndarray, lab3: np.ndarray) -> np.ndarray:
    """面の境目の段のうち、元の絵の色がなだらかに変わる所の段をならす（元の絵の縁は越えない）。返すのは uint8"""
    u = out.copy()
    # 隣の画素との間の「遠さ」。なだらかな所は 1、縁では LEVEL_STOP の差ごとに LEVEL_REACH だけ遠くなる
    gap = [1 + LEVEL_REACH / LEVEL_STOP * np.maximum(_off(np.diff(lab3, axis=ax)) - LEVEL_SOFT, 0) for ax in (0, 1)]
    for turn in range(3):   # 縦と横を交互に、幅を狭めながら 3 回（1 回では縦横の筋が残る）
        s = LEVEL_REACH * np.sqrt(3) * 2 ** (2 - turn) / np.sqrt(63)
        for ax in (0, 1):
            v = np.moveaxis(u, ax, 0)
            keep = np.exp(-np.sqrt(2) / s * np.moveaxis(gap[ax], ax, 0))[..., None].astype(np.float32)
            # 前からの和と後ろからの和を、重みの和で割る。割らずに順に混ぜると、縁のすぐ内の 1 画素が列の全体の色を引いた
            total, weight = _swept(v, keep)
            v = total / weight
            u = np.moveaxis(v, 0, ax)
    return np.clip(np.round(u), 0, 255).astype(np.uint8)


def _swept(v: np.ndarray, keep: np.ndarray):
    """列（0 の軸）ごとに、離れるほど軽くした周りの画素の和と、重みの和。keep は隣の画素との間で残る重み"""
    one = np.ones(v.shape[:2] + (1,), np.float32)
    x = np.concatenate([v, one], 2)
    ahead, back = x.copy(), x.copy()
    for y in range(1, len(x)):
        ahead[y] += keep[y - 1] * ahead[y - 1]
    for y in range(len(x) - 2, -1, -1):
        back[y] += keep[y] * back[y + 1]
    both = ahead + back - x
    return both[..., :3], both[..., 3:]


def _line_width(shape) -> int:
    """線とみる太さの上限（画素。pro_layers.without_lines と同じ）"""
    return 2 * max(2, round(max(shape) / 600)) + 1


def thin_dark(rgb: np.ndarray) -> np.ndarray:
    """周りより暗い細い画素（線の太さの内で、両側が明るい。bool）"""
    from scipy import ndimage
    k = _line_width(rgb.shape[:2]) + 2
    lum = np.asarray(rgb, np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    return (ndimage.grey_closing(lum, size=(k, k)) - lum > LINE_DEPTH) & (lum < LINE_LUM)


def _lines(a: np.ndarray, lab3: np.ndarray, lab: np.ndarray, sheet: np.ndarray):
    """線（線画・清書の物）だけでできた面の画素（bool。紙の上の太い主線の絵では、線の切れ端がまざる面の中の線も）と、太い主線の絵か。
    髪の細い房は線にしない。前は房まで線とみて、髪の外の房が背景の色になった"""
    h, w = lab.shape
    k = _line_width(lab.shape)
    deep = thin_dark(a)
    li = lab.ravel()
    n = int(lab.max()) + 1
    area = np.bincount(li, minlength=n)
    rim = np.zeros((h, w), bool)
    down, right = lab[1:] != lab[:-1], lab[:, 1:] != lab[:, :-1]
    rim[1:] |= down
    rim[:-1] |= down
    rim[:, 1:] |= right
    rim[:, :-1] |= right
    dark, thin = np.bincount(li, deep.ravel(), n) / area, np.bincount(li, rim.ravel(), n) / area
    line = (dark > 0.6) & (thin > 0.5)
    on_paper = bool(sheet.any())
    if not line.any() and not on_paper:
        return line[lab], False
    mean = np.stack([np.bincount(li, lab3[..., c].ravel(), n) for c in range(3)], 1) / area[:, None]
    pair, length = _touching(lab)
    # 両隣のどちらよりも色の濃い筋（唇の合わせ目、赤いひも）は、色のある物で、線ではない。線は物の色より濃くならない
    chroma = np.hypot(mean[:, 1], mean[:, 2])
    beside = np.zeros(n)
    for x, y in ((pair[:, 0], pair[:, 1]), (pair[:, 1], pair[:, 0])):
        wide = length >= 0.1 * np.sqrt(area[x])
        np.maximum.at(beside, x[wide & ~line[y]], chroma[y[wide & ~line[y]]])
    line &= ~((chroma >= VIVID[0]) & (chroma >= VIVID[1] * beside))
    lock = np.zeros(n, bool)
    if on_paper:   # 両側とも紙の太い筋（後ろへ流れる髪の束の先）は、物の輪郭ではなく物そのもの
        white = np.bincount(li, sheet.ravel(), n) > 0
        lock = _locks(lab, sheet, a.min(axis=2) >= SHEET, (dark > LINE_BIT) & ~white & (area >= LOCK[2] * k * k), k)
        for _ in range(3):   # 束の根元は隣の束との間が狭く、まわりの紙が少ない。束に触れる似た色の面も束とみる
            for x, y in ((pair[:, 0], pair[:, 1]), (pair[:, 1], pair[:, 0])):
                go = lock[x] & (dark[y] > LINE_BIT) & (area[y] < 40 * k * k) & (length >= 2) & (_off(mean[x] - mean[y]) < 40)
                lock[y[go]] = True
        ring = _rings(lab, lock)
        lock &= ~ring
        line = (line | (ring & (dark > LINE_SURE[0]))) & ~lock
    rims = _rims(mean, area, pair, length, white, k) & ~lock if on_paper else np.zeros(n, bool)
    if not line.any():
        return rims[lab], False
    # 両側が違う物の線（帽子と背景の間、足と床の間）は、物の輪郭の線
    x, y, m = np.r_[pair[:, 0], pair[:, 1]], np.r_[pair[:, 1], pair[:, 0]], np.r_[length, length]
    side = line[x] & ~line[y] & (mean[y, 0] >= DARK_L) & (area[y] > SIDE_SHARE * h * w)
    x, y, m = x[side], y[side], m[side]
    total = np.maximum(np.bincount(x, m, n), 1e-9)
    middle = np.stack([np.bincount(x, m * mean[y, c], n) for c in range(3)], 1) / total[:, None]
    outline = np.bincount(x, m * _off(mean[y] - middle[x]), n) / total > OUTLINE_APART
    # 房は、太い暗い面（髪）から、似た色のままたどれる
    dim = (line | (mean[:, 0] < STRAND_L)) & ~outline
    link = np.where(dim[lab], lab, -1)
    hops = [pair[(length >= 2) & dim[pair].all(axis=1)]]
    for q in STRAND_GAPS:
        for u, v in ((link[q:], link[:-q]), (link[:, q:], link[:, :-q]), (link[q:, q:], link[:-q, :-q]), (link[q:, :-q], link[:-q, q:])):
            near = (u >= 0) & (v >= 0) & (u != v)
            hops.append(np.stack([u[near], v[near]], 1))
    hops = np.unique(np.concatenate(hops), axis=0)
    root = np.where(~line & (mean[:, 0] < DARK_L) & (area > 40 * k * k), np.arange(n), -1)
    for _ in range(STRAND_HOPS):
        for x, y in ((hops[:, 0], hops[:, 1]), (hops[:, 1], hops[:, 0])):
            go = (root[x] >= 0) & (root[y] < 0)
            far = mean[root[x[go]]] - mean[y[go]]
            go[go] = (_off(far) < 40) & (np.hypot(far[:, 1], far[:, 2]) < 20) & (_off(mean[x[go]] - mean[y[go]]) < 22)
            root[y[go]] = root[x[go]]
    strand = np.nonzero(line & (root >= 0))[0]
    if on_paper and len(strand):
        # 外の房は、周りの光で髪より明るい。紙の上の絵（設定画）で、房の候補が髪と同じか暗ければ、候補は太い主線。
        # 背景まで塗った絵に当てると、目と細い房まで消えた
        lift = mean[strand, 0] - mean[root[strand], 0]
        order = np.argsort(lift)
        share = np.cumsum(area[strand][order])
        if lift[order][np.searchsorted(share, share[-1] / 2)] < OUTLINED:
            return _without_marks((line | rims | ((dark > LINE_SURE[0]) & (thin > LINE_SURE[1]) & ~lock))[lab] | ((dark > LINE_BIT) & ~lock)[lab] & deep, k), True
    return (rims | (line & (root < 0)))[lab], False


def _locks(lab: np.ndarray, sheet: np.ndarray, pale: np.ndarray, may: np.ndarray, k: int) -> np.ndarray:
    """may の面のうち、まわりがほとんど紙の面（面ごとの bool）。すぐ隣はにじみの細い面なので、線の太さだけ離れた所を見る。
    紙の色（pale）だけで見ると白い服のしわの線が入り、紙（sheet）だけで見ると束どうしの間の細いすき間が外れる"""
    from scipy import ndimage
    out = np.zeros(len(may), bool)
    boxes = ndimage.find_objects(lab + 1)
    for i in np.flatnonzero(may):
        box = tuple(slice(max(0, b.start - k), b.stop + k) for b in boxes[i])
        far = ndimage.distance_transform_edt(lab[box] != i)
        ring = (far > k - 2) & (far <= k)
        out[i] = ring.any() and pale[box][ring].mean() >= LOCK[0] and sheet[box][ring].mean() >= LOCK[1]
    return out


def _rings(lab: np.ndarray, lock: np.ndarray) -> np.ndarray:
    """束とみた面のうち、つながった形が自分より広い所を囲む物（面ごとの bool）。まだ色の無い絵の輪郭も両側が紙で、
    束とみると、線だけの絵の線を下塗りに塗った"""
    from scipy import ndimage
    out = np.zeros(len(lock), bool)
    ids, _ = ndimage.label(lock[lab], structure=np.ones((3, 3), bool))
    for i, box in enumerate(ndimage.find_objects(ids), 1):
        here = ids[box] == i
        if ndimage.binary_fill_holes(here).sum() > 2 * here.sum():
            out[np.unique(lab[box][here])] = True
    return out


def _without_marks(lines: np.ndarray, k: int) -> np.ndarray:
    """線の画素から、短くて線より太いかたまり（目、口、飾り）を外す。線と一緒に除くと、目が周りの色のまだらになった"""
    from scipy import ndimage
    ids, n = ndimage.label(lines, structure=np.ones((3, 3), bool))
    if not n:
        return lines
    long = np.array([max(b[0].stop - b[0].start, b[1].stop - b[1].start) for b in ndimage.find_objects(ids)]) > MARK_LONG * max(lines.shape)
    thick = ndimage.maximum(ndimage.distance_transform_edt(lines), ids, np.arange(1, n + 1)) >= MARK_THICK * k
    return lines & ~np.r_[False, thick & ~long][ids]


def _rims(mean: np.ndarray, area: np.ndarray, pair: np.ndarray, length: np.ndarray, white: np.ndarray, k: int) -> np.ndarray:
    """紙の上の物の、外の輪郭の線（面ごとの bool）。片側が紙、もう片側が明るい物で、どちらよりも暗い細い面。
    線の色が髪に近く、髪の近くまで続いていると、房としてたどれてしまい、白い頭巾の輪郭が下塗りに灰色の線で残った"""
    n = len(area)
    x, y, m = np.r_[pair[:, 0], pair[:, 1]], np.r_[pair[:, 1], pair[:, 0]], np.r_[length, length]
    around = np.maximum(np.bincount(x, m, n), 1e-9)
    slim = 2 * area / around <= k
    over = mean[y, 0] - mean[x, 0] >= RIM_DIP
    paper = np.bincount(x, m * (white[y] & over), n) / around
    body = np.bincount(x, m * (~white[y] & over & ~slim[y]), n) / around
    return slim & ~white & (paper >= RIM_SIDE) & (body >= RIM_SIDE)
