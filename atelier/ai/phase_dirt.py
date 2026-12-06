"""汚れの物差しと、前より汚い絵を次へ渡さない門（Pro モード）。数字の記録は docs/knowledge/phase-dirt.md。

工程の中の処理（描き重ね、清書、直し、後処理）は、どれも「前の絵を良くするつもり」で絵を変える。
1 つでも前より汚い絵（斑点、粒、破線、縁のギザギザ、二重の輪郭、線の太り、色むら）を次へ渡すと、
あとの工程はその汚れの上に描くので、工程が進むほど汚れが積もる。逆に、どの処理も前より汚い絵を
渡さなければ、工程が進むほど奇麗になるだけになる。そのために、処理ごとの別々の見張りではなく、
1 枚の絵だけで測れる同じ物差し（dirt）と、前と後を比べる 1 つの門（admit）を置く。

物差しは 1 枚の絵から測る（前の絵との差では測らない）。差で測る物差し（phase_tools.new_specks）は、
線の絵どうしでは線の描き直しを全部「新しい塊」と数えてしまい、正しい描き直しまで汚れになった。
1 枚ずつ測って比べれば、線を引き直しても、色を塗っても、影を置いても、汚れが増えていなければ通る。
"""
from __future__ import annotations

# 物差しの境目（どれも私の推測。本物の工程の絵で、汚い例と奇麗な例が分かれる値にした。docs/knowledge/phase-dirt.md）
MARK_DIFF = 40        # 周り（7x7 の中央値）との差がこれを超えた画素を含む塊を「印」（線・点・粒）として数える
MARK_WEAK = 12        # 塊のつながりを見るときの弱い印の差
SPECK_SIDE = 14       # 孤立した印の塊の長い辺がこれ以下なら斑点（点・粒・破線の欠片）
SPECK_NEAR = 2        # この画素数より近い印どうしは 1 つの塊として数える（線の縁の欠片を斑点にしない）
DARK = 96             # 斑点のつながりを見るとき、これより暗い画素を線・暗い面の画素とする
DARK_SHARE = 0.4      # 二重の輪郭と太さを測るとき、一番暗い所から紙までの幅のこの割合より暗い画素を線・暗い面とする（鉛筆の薄い線でも測れるように、決まった明るさでは切らない）
HARD_STEP = 0.6       # 隣の画素との明るさの差が、紙と線の差のこの割合を超えた縁を「硬い縁」（ギザギザ）とする
SOFT_STEP = 0.2       # 縁として数える最小の差（同じ割合）
THIN_STEP = 0.25      # 左右か上下の両隣より、紙と線の差のこの割合を超えて暗い画素を「1 画素の硬い線」とする（中間の濃さを挟まない線）
FLAT_SLOPE = 1.5      # ぼかした明るさ・色の傾きがこれ未満の所を平らな面とする
SIDE_LEAST = 200      # 短い辺がこれ未満の絵は門で比べない。線 1 本が数画素の絵では、線と斑点、縁の階段と形の区別が付かず、物差しが絵の中身で揺れる（描く絵は短い辺 512 以上）

# 門の許す幅（前の絵の値 + max(絶対の幅, 前の値 × 割合) を超えたら「汚れが増えた」。どれも私の推測）
ALLOW = {
    "specks": (10.0, 0.15),   # 孤立した斑点の数。目の光の点や小さな描き足し、明るさをそろえて境目を越えた数個は通す
    "hard": (0.05, 0.0),      # 硬い縁の割合
    "double": (0.03, 0.10),   # 二重の輪郭・輪の跡（線と線の間の細い隙間）
    "mottle": (0.15, 0.15),   # 平らな面の色むら
    "width": (0.5, 0.30),     # 線の太さ（線の絵どうしのときだけ比べる）
    "thin": (500.0, 1.0),     # 1 画素の硬い線の画素の数（色の絵どうしのときだけ比べる）。本物の影の絵で 133、脚の縁に階段の線を足した絵で 1058、滑らかな線で 417
}
NAMES = {"specks": "斑点", "hard": "縁のギザギザ", "double": "二重の輪郭", "mottle": "色むら", "width": "線の太り",
         "thin": "階段の細い線"}


def speck_mask(image):
    """孤立した小さな印（斑点・粒・破線の欠片）の画素と、その数。返すのは (真偽の配列, 数)。
    塊のつながりは弱い印（MARK_WEAK）で見て、数えるのは強い印（MARK_DIFF）を含む塊だけにする。境目を 1 つにすると、
    境目すれすれの薄い縁が、絵を少しずらす・ぼかすだけで切れたり繋がったりして、同じ絵でも数が 35 から 62 まで揺れた"""
    import numpy as np
    from PIL import ImageFilter
    from scipy import ndimage
    im = image.convert("RGB")
    a = np.asarray(im, np.int16)
    med = np.asarray(im.filter(ImageFilter.MedianFilter(7)), np.int16)
    dev = np.abs(a - med).max(axis=2)
    strong = dev > MARK_DIFF
    if not strong.any():
        return strong, 0
    # 太い線や暗い面は、中央値との差が出ないので印にならない。そのままだと、太い線に付いた短い枝や縁の欠片が
    # 「孤立した塊」に数えられる。暗い画素も塊のつながりに入れて、線につながっている物は線の一部として扱う
    weak = (dev > MARK_WEAK) | (a.max(axis=2) < DARK)
    k = 2 * SPECK_NEAR + 1
    near = ndimage.binary_dilation(weak, structure=np.ones((k, k), bool))
    lab, n = ndimage.label(near, structure=np.ones((3, 3), bool))
    has = np.zeros(n + 1, bool)
    has[np.unique(lab[strong])] = True
    keep = np.zeros(n + 1, bool)
    for j, sl in enumerate(ndimage.find_objects(lab), 1):
        keep[j] = has[j] and max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) <= SPECK_SIDE + 2 * SPECK_NEAR
    return keep[lab] & weak, int(keep.sum())


def restore_new_specks(before, after, mask=None):
    """門の物差し（speck_mask）で、後の絵に新しく出た孤立した印（前の絵の印に重ならない塊）の画素だけを、前の絵の画素に戻す。
    mask を渡すと、その囲みの中だけを戻す（囲みの外には触れない）。戻す物が無い・測れないときは after をそのまま返す。
    門が「斑点が増えた」で戻した直しに使う。差で数える見張りの物差し（phase_tools.restore_new_marks）は、門の 1 枚ずつの
    物差しと別物で、門の斑点を戻しきれない"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    if before is None or after is None or before is after or before.size != after.size:
        return after
    try:
        ma, na = speck_mask(after)
        mb, _nb = speck_mask(before)
    except Exception:   # noqa: BLE001  測れない絵は戻さない
        return after
    if not na:
        return after
    k = 2 * SPECK_NEAR + 1
    lab, n = ndimage.label(ndimage.binary_dilation(ma, structure=np.ones((k, k), bool)), structure=np.ones((3, 3), bool))
    old = np.unique(lab[ndimage.binary_dilation(mb, iterations=1)])
    new = ma & ~np.isin(lab, old[old > 0])
    if mask is not None:
        new &= np.asarray(mask.convert("L")) > 127
    if not new.any():
        return after
    # 印の画素だけを戻すと、7x7 の中央値との差が縁に残って同じ印に数えられるので、塊を 1 画素広げて戻す
    new = ndimage.binary_dilation(new, iterations=1)
    if mask is not None:
        new &= np.asarray(mask.convert("L")) > 127
    return Image.composite(before.convert("RGB"), after.convert("RGB"), Image.fromarray(np.uint8(new) * 255))


def dirt(image) -> dict:
    """1 枚の絵の汚れを測る。同じ絵なら同じ値で、線の絵でも色の絵でも測れる。
    specks: 孤立した小さな印の数（斑点、ブツブツ、粒、破線の欠片）
    hard: 縁のうち、中間の明るさを挟まずに 1 画素で切り替わる縁の割合（縁のギザギザ）
    double: 暗い画素どうしの細い隙間の量（二重の輪郭、輪のような跡）。暗い所の縁の長さあたり
    mottle: 平らな面の中の明るさ・色のむら（色むら、にじみの粒）
    width: 暗い所の太さの平均（線の絵どうしのときだけ、線の太りとして比べる）
    thin: 両隣より際立って暗い 1 画素の線の画素の数（部位分けの境をなぞった階段の線など）。縁のギザギザ（hard）は絵全体の縁に
          対する割合なので、塗りの絵の脚の縁に 1 画素の黒い線を 1849 画素足しても 0.037 → 0.060 で門を通った（帳簿 B-147）
    line: 線の絵（白い紙に線だけ）かどうか"""
    import numpy as np
    from scipy import ndimage
    a = np.asarray(image.convert("RGB"), np.float32)
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    _mask, specks = speck_mask(image)
    # 縁のギザギザ: 紙と線の差に対する、隣り合う画素の明るさの段
    low = float(np.percentile(lum, 1))
    span = max(float(np.percentile(lum, 95)) - low, 1.0)
    dx = np.abs(np.diff(lum, axis=1)) / span
    dy = np.abs(np.diff(lum, axis=0)) / span
    soft = int((dx > SOFT_STEP).sum() + (dy > SOFT_STEP).sum())
    hard = float((dx > HARD_STEP).sum() + (dy > HARD_STEP).sum()) / soft if soft > 200 else 0.0
    mid_ = lum[1:-1, 1:-1]
    thin_x = np.minimum(lum[1:-1, :-2], lum[1:-1, 2:]) - mid_
    thin_y = np.minimum(lum[:-2, 1:-1], lum[2:, 1:-1]) - mid_
    thin = int(((thin_x > THIN_STEP * span) | (thin_y > THIN_STEP * span)).sum())
    # 二重の輪郭と太さ
    dark = lum < low + span * DARK_SHARE if span >= 40 else np.zeros(lum.shape, bool)
    nd = int(dark.sum())
    double = width = 0.0
    if nd:
        edge = dark & ~ndimage.binary_erosion(dark, structure=np.ones((3, 3), bool))
        per = max(int(edge.sum()), 1)
        closed = ndimage.binary_closing(dark, structure=np.ones((5, 5), bool))
        double = float((closed & ~dark).sum()) / per
        width = 2.0 * nd / per
    # 平らな面の色むら
    gy, gx = np.gradient(ndimage.gaussian_filter(lum, 2.0))
    flat = np.hypot(gx, gy) < FLAT_SLOPE
    mottle = float(np.abs(lum - ndimage.uniform_filter(lum, 5))[flat].mean()) if int(flat.sum()) > 100 else 0.0
    mid = float(((lum > 40) & (lum < 200)).mean())
    sat = float((a.max(axis=2) - a.min(axis=2)).mean())
    if sat and int(flat.sum()) > 100:
        # 明るさが同じ色どうしの粒も拾い、なだらかな色の変化や面の境目は除く。
        for channel in (0, 2):
            chroma = a[..., channel] - lum
            cy, cx = np.gradient(ndimage.gaussian_filter(chroma, 2.0))
            color_flat = flat & (np.hypot(cx, cy) < FLAT_SLOPE)
            if int(color_flat.sum()) > 100:
                color_mottle = np.abs(chroma - ndimage.uniform_filter(chroma, 5))[color_flat].mean()
                mottle = max(mottle, float(color_mottle))
    return {"specks": int(specks), "hard": round(hard, 3), "double": round(double, 3),
            "mottle": round(mottle, 2), "width": round(width, 2), "thin": thin, "line": bool(mid <= 0.10 and sat <= 15.0)}


def worse(before: dict, after: dict, skip=()) -> list[str]:
    """後の絵の汚れが前より増えた項目の言葉の一覧（空なら増えていない）。before・after は dirt の返り値。
    線の太さは、前も後も線の絵のときだけ比べる（色を塗ると暗い面が出来て、太さの意味が変わる）"""
    out = []
    for key, (least, ratio) in ALLOW.items():
        if key in skip:
            continue
        if key == "width" and not (before.get("line") and after.get("line")):
            continue
        if key == "thin" and (before.get("line") or after.get("line") or "thin" not in before):
            continue   # 線の絵は 1 画素の線そのものが絵。前の版の測り（thin が無い）とは比べない
        b, a = float(before.get(key) or 0.0), float(after.get(key) or 0.0)
        if a > b + max(least, b * ratio):
            out.append(f"{NAMES[key]}が増えた（{b:g} → {a:g}）")
    return out


def comparable(before: dict, after: dict) -> bool:
    """同じ種類の絵（線の絵どうし、色の絵どうし）かどうか。線の絵に初めて色を塗った絵は、線の絵とは比べない"""
    return bool(before.get("line")) == bool(after.get("line"))


def _measured(image, memo):
    """測った値を使い回す（同じ絵は、次の処理の「前の絵」としてもう一度測られる）。memo は {id: (絵, 値)} で、新しい 8 枚だけ持つ。
    絵そのものを持っておくので、捨てられた絵の番号が別の絵に使い回されても取り違えない"""
    if memo is None:
        return dirt(image)
    got = memo.get(id(image))
    if got is not None and got[0] is image:
        return got[1]
    value = dirt(image)
    memo[id(image)] = (image, value)
    while len(memo) > 8:
        memo.pop(next(iter(memo)))
    return value


def admit(before, after, ref=None, skip=(), memo=None):
    """門: 後の絵が前の絵より汚ければ前の絵を返す。返すのは (採る絵, 汚れが増えた項目の一覧, 測った数字)。
    ref は比べる相手を替えるときに渡す（線の絵に初めて色を塗るときは、同じ構図の色の絵と比べる）。
    比べる相手が無い・大きさが違う・小さすぎる（SIDE_LEAST）・種類が違う（線の絵と色の絵）ときは、比べずに後の絵を通す"""
    if after is None or after is before:
        return after, [], {}
    base = ref if ref is not None else before
    if base is None or base.size != after.size or min(after.size) < SIDE_LEAST:
        return after, [], {}
    try:
        db, da = _measured(base, memo), _measured(after, memo)
    except Exception:   # noqa: BLE001  測れない絵は比べられない。門で描くのを止めない
        return after, [], {}
    if not comparable(db, da):
        return after, [], {"before": db, "after": da}
    why = worse(db, da, skip)
    return (before if why else after), why, {"before": db, "after": da}
