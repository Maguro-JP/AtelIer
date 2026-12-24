"""塗りのあとの影・明暗・ハイライトを、それぞれ別の工程（別のレイヤー）として描くための画素の計算。

人の描き方では、塗り（固有色）の上に、影・明暗・ハイライトを別のレイヤーで描き足す。前は Pro の影とハイライトが
「塗り」のレイヤーに描き込まれ、Plus は影もハイライトも入った生成の絵をそのまま「塗り」に置いていた。
これでは利用者が影だけを薄くする・ハイライトだけを消すことができない。

- Pro（atelier/ai/phases.py）: from_reference が、手本（模型が描いた絵）の明るさの形から、塗った絵に影・明暗・ハイライトを
  描き足す。手本の無い回だけ、tone と highlight（影は phase_tools.shade_second）の形を見ない描き足しに落ちる。
  形を見ない描き足しは、人物の左右と斜めの勾配で明るさを変えるだけで、服の襞や髪の内側の陰を描けず、
  塗るたびに絵を手本から遠ざけた（catgirl 832×1216 で、手本と違う画素が塗りの 8.2% から 9.4% に増えた）
- Plus（atelier/ai/plus_pipeline.py）: split が、生成した色の絵を「塗り（陰影を抜いた固有色）」「影」「明暗」「ハイライト」の
  積み重ねの 4 枚に分ける。4 枚目は元の絵と同じなので、重ねた見え方は生成の絵から変わらない

値はどれも私の推測。窓はどれも普通のレイヤーに置くので、利用者は不透明度と表示を変えられる。
"""
from __future__ import annotations

import numpy as np
from PIL import Image

ASSUMED_LIGHT = {"readable": True, "dx": -1.0, "dy": -1.0, "side": "左", "assumed": True}   # 光の向きが読めないときの光（左上から。私の推測）
TONE_STEP = 0.07      # 明暗: 主役の光の側の端で明るくし、影の側の端で暗くする割合
LINE_DARK = 70        # これより暗い画素は線とみて、明暗とハイライトで変えない
INK_CORE = 128        # from_reference: 清書の絵でこれより暗い画素を線とみる（線の芯 15〜25 と紙 255 の真ん中。私の推測）
HIGH_SHARE = 0.10     # ハイライト: 光の側の面のうち、明るい方からこの割合を光らせる
HIGH_MIX = 0.4        # ハイライト: 白へ寄せる割合
SPLIT_SHADE = 12      # split: 固有色の塗りよりこれだけ暗い所を影、明るい所をハイライトとみる（0〜255）
PAPER_NEAR = 24       # split: 紙の色との差がこれ以下の所は紙（どの工程でも変えない）
BAND_REACH = 3        # base_colors: 境目の画素の色を探す近さ（画素。境目のぼけの幅より少し広く。私の推測）
BAND_WIDE = 15           # base_colors: 近くに合う色が無い境目の画素の、色を探す広さ（画素。私の推測）
BAND_OFF = 40.0          # base_colors: 近くの色がこれより元の色と違えば、広く探す（各色の差の最大。私の推測）
BAND_WIDTH = 2        # base_colors: 紙と線の芯の際から、境目のぼけとみる幅（画素。私の推測）


def light_or_assumed(lit: dict | None) -> dict:
    """光の向き。読めなければ左上からの光とする（影・明暗・ハイライトを、光が読めない絵でも描けるように）"""
    lit = lit or {}
    return lit if lit.get("readable") else dict(ASSUMED_LIGHT)


def _subject(image, subject):
    from atelier.ai import phase_tools as pt
    if subject is not None:
        return np.asarray(subject, bool)
    try:
        return np.asarray(pt.subject_mask(image), bool)
    except Exception:   # noqa: BLE001  主役の形が取れない絵は、紙でない所を主役とみる
        return np.asarray(pt.silhouette(image), bool)


def _toward_light(m: np.ndarray, lit: dict) -> np.ndarray | None:
    """主役の中の、光の側へ進むほど大きい -1〜1 の値（画素ごと）。主役が小さすぎれば None"""
    ys, xs = np.nonzero(m)
    if len(xs) < 50:
        return None
    h, w = m.shape
    cx, cy = xs.mean(), ys.mean()
    half_w = max(1.0, (xs.max() - xs.min() + 1) / 2.0)
    half_h = max(1.0, (ys.max() - ys.min() + 1) / 2.0)
    lx = 1.0 if lit.get("dx", 0) > 0 else -1.0
    ly = 1.0 if lit.get("dy", 0) > 0 else -1.0
    gx = (np.arange(w, dtype=np.float32)[None, :] - cx) / half_w * lx
    gy = (np.arange(h, dtype=np.float32)[:, None] - cy) / half_h * ly
    return np.clip((gx + 0.6 * gy) / 1.6, -1.0, 1.0)


def tone(image, lit: dict, subject=None, keep=None):
    """明暗: 光の向きに沿って、主役の光の側を少し明るく、影の側を少し暗くする（面の明るさの流れ）。
    線（暗い画素）と keep（顔など、真の所）は変えない。返すのは (絵, 変えた画素の数)"""
    from atelier.ai import phase_tools as pt
    img = image.convert("RGB")
    a = np.asarray(img, np.float32)
    m = _subject(img, subject)
    t = _toward_light(m, light_or_assumed(lit))
    if t is None:
        return image, 0
    lum = pt.luminance(img)
    # 紙（塗っていない所）は変えない。紙の近くの薄い画素を暗くすると、紙から浮いた点（ゴミ）が生まれた
    weight = m & (lum >= LINE_DARK) & np.asarray(pt.silhouette(img), bool)
    if keep is not None:
        weight &= ~np.asarray(keep, bool)
    factor = 1.0 + TONE_STEP * t * weight
    out = np.clip(a * factor[..., None], 0, 255).astype(np.uint8)
    hit = int((np.abs(out.astype(np.int16) - a.astype(np.int16)).max(axis=2) >= 2).sum())
    return Image.fromarray(out), hit


def highlight(image, lit: dict, subject=None, keep=None):
    """ハイライト: 主役の光の側の面のうち、明るい所だけを白へ寄せて光らせる。線と keep は変えない。
    返すのは (絵, 光らせた画素の数)"""
    from scipy import ndimage
    from atelier.ai import phase_tools as pt
    img = image.convert("RGB")
    a = np.asarray(img, np.float32)
    m = _subject(img, subject)
    t = _toward_light(m, light_or_assumed(lit))
    if t is None:
        return image, 0
    lum = pt.luminance(img)
    face = m & (t > 0.2) & (lum >= LINE_DARK)
    if keep is not None:
        face &= ~np.asarray(keep, bool)
    if face.sum() < 20:
        return image, 0
    edge = float(np.percentile(lum[face], 100 * (1 - HIGH_SHARE)))
    spot = face & (lum >= edge)
    spot = ndimage.binary_opening(spot) if spot.sum() > 200 else spot
    if not spot.any():
        return image, 0
    soft = np.clip(ndimage.gaussian_filter(spot.astype(np.float32), 0.8) * 1.5, 0, 1) * face
    out = a + (255.0 - a) * (HIGH_MIX * soft)[..., None]
    out = np.clip(np.round(out), 0, 255).astype(np.uint8)
    hit = int((np.abs(out.astype(np.int16) - a.astype(np.int16)).max(axis=2) >= 2).sum())
    return Image.fromarray(out), hit


REF_SPECK = 16            # from_reference: 写す所・写さない所のうち、これより小さい島（画素）は周りに合わせる（私の推測）
REF_SPECK_SHARE = 2e-5    # from_reference: 同じく、絵の画素の数に対する割合（大きい絵ほど粒も大きい。私の推測）
# from_reference: 手本の色へ寄せる強さの上限。1 にすると写す所が手本（土台の生成画像）と画素まで同じになり、
# 小さい絵では影・明暗・ハイライトのあとの絵が土台そのものになって、土台を見せない設計（tests/test_design_lock の規則 4）を破った（B-212）。
# 塗った色を 15% 残し、手本に「寄せる」だけにする（値は私の推測）
REF_PULL_MOST = 0.85
REF_OVERLAP = 6.0   # from_reference: 明暗が取る差の幅を、影・ハイライトの境より広げる分（境の画素の取り残しを無くす。私の推測）
LIGHT_MARK = (188, 38)   # from_reference: 光の印とみる手本の明るさと、今の絵より明るい差（scene_strokes の下塗りが残す光と同じ）
REF_SOFT = 1.0   # from_reference: 写す所の縁をなだらかにするぼかし（画素。手本の粒の揺れで、写す所が点の集まりにならないように。私の推測）


def from_reference(image, reference, kind: str, hold=None, keep_lines: bool = True, ink=None):
    """Pro の影・明暗・ハイライト: 手本（模型が描いた絵）の明るさの形を、今の絵（塗った絵）に写す。返すのは (絵, 変えた画素の数)。
    手本と今の絵の明るさを、粒をならして比べる（SPLIT_SHADE は split と同じ物差し）。
    - 影: 手本が SPLIT_SHADE より暗い所を、手本の色へ寄せる（暗くするだけ）
    - 明暗: 明るさの差が SPLIT_SHADE の内の所（面の明るさの流れと、色の残りの差）を、手本の色へ寄せる
    - ハイライト: 手本が SPLIT_SHADE より明るい所を、手本の色へ寄せる（明るくするだけ）
    寄せる強さは REF_PULL_MOST まで（手本の色そのものは置かない。土台を写した絵にしない）
    どの工程も、画素を手本の色へ寄せるだけ（今の色と手本の色の間）なので、手本との違いはどの画素でも増えない。
    線の芯（今の絵の LINE_DARK より暗い画素）は、明暗とハイライトで明るくしない（清書の線を消さない）。
    hold（真の所。アタリで消した物の囲み）は変えない。手本は今の絵の大きさにそろえる。
    keep_lines が偽（線を強調しない画風）なら、線の芯も手本の明るさへ寄せる。線は下絵で、色で消えてよい（利用者の決まり）。
    前は線の芯を明るくしなかったので、手本ではなめらかな面に、塗りの境目の清書の線がひび割れのような細い線で残った（B-415）。
    ink（清書の線の絵）があれば、守る線の芯は、今の絵で LINE_DARK より暗く、清書でも線（明るさ INK_CORE より暗い）の画素だけにする。
    暗さだけで守ると、下塗りの塗り分けが暗い面の縁を 1 画素外へ塗った所（清書にも手本にも線の無い所）まで線の芯とみて
    明るくせず、仕上げまで黒い斑点で残った（剣士の manga の描き終わりで、832×1216 で 5 画素、228×280 で 3 画素。B-436）"""
    from scipy import ndimage
    if kind not in ("影", "明暗", "ハイライト"):
        raise ValueError(kind)
    img = image.convert("RGB")
    ref = reference.convert("RGB")
    if ref.size != img.size:
        ref = ref.resize(img.size, Image.Resampling.LANCZOS)
    a = np.asarray(img, np.float32)
    r = np.asarray(ref, np.float32)
    w8 = np.array([0.299, 0.587, 0.114], np.float32)
    la, lr = a @ w8, r @ w8
    # 今の絵の明るさをならすとき、手本と大きく違う画素（手本に無い線・継ぎ目）は混ぜない。混ぜると線の両脇の画素の差が
    # 線の暗さで明るい向きへずれ、影にも明暗にもハイライトにも取られずに塗りの平らな色のまま残った（B-415）
    calm = (np.abs(la - lr) <= REST_OUTLIER).astype(np.float32)
    wsum = ndimage.gaussian_filter(calm, REF_SOFT)
    la_s = np.where(wsum > 0.05, ndimage.gaussian_filter(la * calm, REF_SOFT) / np.maximum(wsum, 1e-6), la)
    d = ndimage.gaussian_filter(lr, REF_SOFT) - la_s
    ink_ok = (la >= LINE_DARK) if keep_lines else np.ones(la.shape, bool)
    if keep_lines and ink is not None:
        line = ink.convert("L")
        if line.size != img.size:
            line = line.resize(img.size, Image.Resampling.LANCZOS)
        ink_ok |= np.asarray(line, np.float32) >= INK_CORE
    # 影とハイライトは、ならした差に加えて画素そのものの差（REF_OVERLAP より大きい差）でも取る。明暗で周りが寄せられると、取り残された画素のならした差は
    # 境の内へ戻り、どの工程にも取られずに塗りの平らな色の筋で残った（B-415）
    raw = lr - la
    if kind == "影":
        take, way = (d < -SPLIT_SHADE) | (raw < -REF_OVERLAP), lr < la
    elif kind == "ハイライト":
        take, way = (d > SPLIT_SHADE) | (raw > REF_OVERLAP), (lr > la) & ink_ok
    else:
        # 影・ハイライトの境 SPLIT_SHADE より REF_OVERLAP だけ広く取る。境ちょうどの画素は、影・ハイライトの工程で周りが寄せられると
        # ならした差が境の内へ入り、どの工程にも取られずに塗りの平らな色のまま残った（なめらかな面に暗い輪の筋。B-415）
        take, way = np.abs(d) <= SPLIT_SHADE + REF_OVERLAP, ink_ok | (lr <= la)
    # 小さな島と小さな穴は写す所の形にしない（手本の粒の揺れで島ができると、写した色が斑点になった）
    least = max(REF_SPECK, int(REF_SPECK_SHARE * take.size))
    take = _drop_small(take, least)
    take = ~_drop_small(~take, least)
    # 縁だけをなだらかにする（写す所の中は REF_PULL_MOST まで手本の色へ寄せる。外へは広げない）
    alpha = np.clip(ndimage.gaussian_filter(take.astype(np.float32), REF_SOFT) * 2.0, 0.0, REF_PULL_MOST) * take * way
    if kind == "影":
        # 差の小さい所ほど弱く寄せる。境を超えた所を同じ強さで寄せると、なだらかな面の中の境ちょうどの所に、手本に無い段が
        # 等高線のように出て、壁や布がまだらの島に見えた（B-540）。残した差は、次の明暗の工程が取る幅の中に入る
        much = np.maximum(np.abs(d), np.abs(raw))
        alpha *= np.clip((much - REF_OVERLAP) / SPLIT_SHADE, 0.0, 1.0)
    # 小さな光の印（瞳の光、金具の点）は、下塗りが残した物（scene_strokes._light_marks と同じ物差し）。ならした差では周りに
    # 埋もれて明暗の工程が取り、ハイライトの工程に描く物が無くなったので、明暗では取らず、ハイライトで置く（B-540）
    marks = (lr >= LIGHT_MARK[0]) & (raw >= LIGHT_MARK[1])
    if kind == "ハイライト":
        alpha = np.where(marks & way, REF_PULL_MOST, alpha)
    elif kind == "明暗":
        alpha = np.where(marks, 0.0, alpha)
    if hold is not None:
        hm = np.asarray(hold, bool)
        if hm.shape == alpha.shape:
            alpha = alpha * ~hm
    # 残す差（今の色 − 手本の色）を、手本がなめらかな所では粒をならしてから残す。塗りは面ごとの平らな色なので、差には
    # 塗りの面の境目の段がそのまま入っている。差を 15% 残すと、手本ではなめらかな空・布・金属・髪のグラデーションに、
    # 塗りの境目の段が薄く残った（B-415）。ならした差は、元の差と同じ向きで元の差より大きくしない（手本との違いを増やさない）
    rest = _smooth_rest(a - r, lr, ink_ok)
    out = np.clip(np.round(r + rest * (1.0 - alpha)[..., None] + (a - r - rest) * (alpha <= 0)[..., None]),
                  0, 255).astype(np.uint8)
    hit = int((np.abs(out.astype(np.int16) - a.astype(np.int16)).max(axis=2) >= 2).sum())
    return Image.fromarray(out), hit


REST_SOFT = 3.0    # _smooth_rest: 残す差をならすぼかし（画素。塗りの面の境目の段を、なめらかに消える幅にする。私の推測）
REST_OUTLIER = 36.0   # _smooth_rest: 差がこれより大きい画素は、ならす元に入れない（線・継ぎ目。SPLIT_SHADE の 3 倍。私の推測）
REST_FLAT = 12.0   # _smooth_rest: 5×5 の中の手本の明るさの幅がこれ以下の所も、なめらかな所とみる（human_paint の SMOOTH_RANGE と同じ）
REST_BEND = 4.0   # _smooth_rest: 手本の明るさとそのぼかしの差が 5×5 の中でこれ以下の所を、手本がなめらかな所とみる（私の推測）
REST_LINE = 24.0   # _smooth_rest: 周り（REST_LINE_WIDTH の閉じ）よりこれだけ暗い所を、手本の線とみる（SPLIT_SHADE の 2 倍。私の推測）
REST_KEEP_MOST = 10.0   # _smooth_rest: 残す差の大きさの上限（0〜255。15% を残すと 1.5 まで。手本と画素まで同じにはしない。私の推測）
REST_LINE_WIDTH = 7   # _smooth_rest: 手本の線とみる太さの上限（画素。256×320 の外の線は 3〜4 画素。私の推測）


def _smooth_rest(diff, lr, ink_ok):
    """from_reference の残す差 diff（今 − 手本、色ごと）を、手本がなめらかで、守る線の芯でない所（ink_ok）だけ、粒をならした差に替えた配列。
    ならした差は元の差と同じ符号で、大きさは元の差を超えない（手本との違いを増やさない）。どの画素も、大きさは REST_KEEP_MOST までにする"""
    from scipy import ndimage
    # なめらかさは、明るさの幅に加えて曲がり（ぼかした明るさとの差）でも見る。幅だけで見ると、急でもなめらかな坂（金属の反射の帯）を
    # なめらかでないとみて、線の差をそのまま 15% 残した
    # 手本の線（周りより REST_LINE だけ暗い細い所。暗さだけで見ると暗い布や髪の面まで線になる）は、なめらかさを見る前に、
    # いちばん近い線でない画素の明るさに替える。線を入れたまま 5×5 で見ると、外の線から 4〜5 画素の内側までをなめらかでないと
    # みて、塗りの面の縁の明るい帯の差を 15% のまま残し、動物の耳の線の内側に段の筋が残った（256×320 の動物で、
    # ハイライトのあとの工程の絵の段 110 画素。B-423）
    line = ndimage.grey_closing(lr, size=REST_LINE_WIDTH) - lr > REST_LINE
    lf = lr
    if line.any() and not line.all():
        near = ndimage.distance_transform_edt(line, return_distances=False, return_indices=True)
        lf = lr[near[0], near[1]]
    bend = np.abs(lf - ndimage.gaussian_filter(lf, 1.5))
    calm = ndimage.maximum_filter(lf, size=5, mode="nearest") - ndimage.minimum_filter(lf, size=5, mode="nearest") <= REST_FLAT
    flat = ((ndimage.maximum_filter(bend, size=5, mode="nearest") <= REST_BEND) | calm) & ink_ok & ~line
    if not flat.any():
        return np.clip(diff, -REST_KEEP_MOST, REST_KEEP_MOST).astype(np.float32)
    # ならす元からは、差の大きい細い画素（手本に無い線・継ぎ目）を外す。線の大きな差がならした差に混ざると、周りの差の符号を
    # 打ち消して、線の両脇に段を作った。外すのは周り（REST_LINE_WIDTH の開き・閉じ）より REST_OUTLIER だけ飛び出した細い所だけにする。
    # 差の大きさだけで外すと、平らな塗りと急な手本のグラデーション（金属の反射の帯、球、背景の輪）の差が広く REST_OUTLIER を超えた面も
    # ならす元から外れ、その面の中は残す差が 0（手本そのもの）、面の縁は 15% の差（5〜7）になって、縁に沿う段の筋が残った
    # （832×1216 の金属で、影・明暗・ハイライトのあとの段 2,225 画素）
    dl = diff @ np.array([0.299, 0.587, 0.114], np.float32)
    narrow = ((dl - ndimage.grey_opening(dl, size=REST_LINE_WIDTH) > REST_OUTLIER)
              | (ndimage.grey_closing(dl, size=REST_LINE_WIDTH) - dl > REST_OUTLIER))
    src = flat & ~narrow
    w = ndimage.gaussian_filter(src.astype(np.float32), REST_SOFT)
    soft = np.stack([ndimage.gaussian_filter(diff[..., c] * src, REST_SOFT) for c in range(diff.shape[2])], axis=2)
    soft = soft / np.maximum(w, 1e-6)[..., None]
    soft = np.where(np.sign(soft) == np.sign(diff), np.sign(diff) * np.minimum(np.abs(soft), np.abs(diff)), 0.0)
    # 残す差の大きさは、なめらかな所もそうでない所も REST_KEEP_MOST までにする。差には塗りの面の境の段がそのまま入っていて
    # （平らな塗りの 2 つの面の境で 76）、ならしても 15% を残すと、手本ではなめらかな所に 5〜9 の段の筋が残った（832×1216 の金属で、
    # 外す所を細い所に限った上の直しだけでは 5,596 画素）。なめらかな所だけを切ると、切らない所（手本の縁や模様の近く）との境に
    # 段ができ、模型の絵の手本で段が増えた（832×1216 のコートの絵で 2,056 → 2,556 画素）。どこでも切ると 7 画素
    soft = np.where(flat[..., None], soft, diff)
    return np.clip(soft, -REST_KEEP_MOST, REST_KEEP_MOST).astype(np.float32)


def cast_part(before, after, subject):
    """影の工程で変えた画素のうち、落ち影（主役の外の、光が遮られて床や壁に落ちた影）の所（bool）。主役の中の画素は
    立体の陰として影のレイヤーに残す。subject（真の所が主役）が読めなければ None（分けずに影のレイヤーに置く）"""
    if subject is None:
        return None
    a = np.asarray(before.convert("RGB"), np.int16)
    b = np.asarray(after.convert("RGB").resize(before.size), np.int16)
    sub = np.asarray(subject, bool)
    if sub.shape != a.shape[:2]:
        return None
    moved = np.abs(b - a).max(axis=2) > 0
    cast = moved & ~sub
    return cast if cast.any() else None


def _drop_small(mask: np.ndarray, least: int) -> np.ndarray:
    """mask の上下左右につながった島のうち、least 画素より小さい島を外した配列"""
    from scipy import ndimage
    lab, n = ndimage.label(mask)
    if not n:
        return mask
    size = np.bincount(lab.ravel(), minlength=n + 1)
    big = size >= least
    big[0] = False
    return big[lab]


DETAIL_AB = 12.0      # split: 固有色の塗りと Lab の a, b がこれより離れた画素は、下塗りでまとめた別の色の物（ボタン・飾り・模様）とみて
                      # 細部の段で塗り分ける（base_colors が同じ物とみる BASE_AB と同じ幅。私の推測）
DETAIL_LEAST = 0.0005  # has_detail: 細部の段で塗り分ける画素が絵のこの割合より少なければ、細部の段を描かない（境目のにじみだけ。私の推測）


def split(picture) -> dict:
    """色の絵を、塗り・細部・影・明暗・ハイライトの積み重ねの 5 枚に分ける。返すのは {名前: 絵}。
    「塗り」は物ごとの固有色だけの絵（base_colors）。影・明暗・ハイライトを全部外しても、塗りとして完成している
    （前は周りの明るさにそろえただけで、ゆるい明暗とハイライトの跡が塗りに残った）。
    「細部」は塗りに、明るさが塗りと SPLIT_SHADE の内で、色味（Lab の a, b）が DETAIL_AB より離れた画素を戻した絵。塗りは小さな面を隣にまとめるので、
    ボタン・飾り・模様のような小さな別の色の物が隣の色に塗られている。それを影の前に塗り分ける（#453）。
    「影」は細部に、塗りより SPLIT_SHADE より暗い画素を戻した絵、「明暗」はさらに、塗りより明るい画素のうちハイライトでない
    （SPLIT_SHADE の内の）画素と、ほかの差の残りを戻した絵、「ハイライト」は元の絵そのもの（重ねた見え方は元の絵と同じ）。
    紙と線の芯は「塗り」のまま変えない"""
    from skimage.color import rgb2lab
    img = picture.convert("RGB")
    orig = np.asarray(img)
    flat = np.asarray(base_split(img)["flat"])
    w8 = np.array([0.299, 0.587, 0.114], np.float32)
    d = orig.astype(np.float32) @ w8 - flat.astype(np.float32) @ w8
    differ = np.abs(orig.astype(np.int16) - flat.astype(np.int16)).max(axis=2) > 0
    shade = differ & (d < -SPLIT_SHADE)
    high = differ & (d > SPLIT_SHADE)
    # 細部は明るさが塗りと近い（影でもハイライトでもない）所だけ。光の点は色味も白へ寄るので、明るさで分けないと
    # ハイライトの段の画素を細部の段が先に塗ってしまった
    mid = differ & ~shade & ~high
    detail = np.zeros_like(differ)
    if mid.any():
        ab = np.hypot(*(rgb2lab(orig[mid] / 255.0)[..., 1:] - rgb2lab(flat[mid] / 255.0)[..., 1:]).T)
        detail[mid] = ab > DETAIL_AB
    detailed = flat.copy()
    detailed[detail] = orig[detail]
    shaded = detailed.copy()
    shaded[shade] = orig[shade]
    toned = orig.copy()
    toned[high] = flat[high]
    return {"塗り": Image.fromarray(flat.copy()), "細部": Image.fromarray(detailed), "影": Image.fromarray(shaded),
            "明暗": Image.fromarray(toned), "ハイライト": img.copy()}


def has_detail(steps) -> bool:
    """細部の段で塗り分ける所があるか。無い題材（DETAIL_LEAST より少ない）は細部の段を描かない"""
    a = np.asarray(steps["塗り"])
    b = np.asarray(steps["細部"])
    return int((a != b).any(axis=2).sum()) > DETAIL_LEAST * a.shape[0] * a.shape[1]


SPOT_SHARE = 0.005    # split_finish: ハイライトとみる明るい島の大きさの上限（絵の画素のこの割合。目の光・艶の点・縁の光。私の推測）


def split_finish(picture) -> dict:
    """split の 5 枚に「仕上げ」を足した 6 枚。返すのは {名前: 絵}（塗り・細部・影・明暗・ハイライト・仕上げ の順）。
    split の「ハイライト」は、明暗の段で抜いた明るい画素を全部戻すので、顔や服の広い光の面まで「ハイライト」に入っていた。
    ここでは明るい画素の島（8 方向につながった所）のうち、SPOT_SHARE より小さい島（光の点・艶・縁の光）だけをハイライトに戻し、
    残りの広い光の面は「仕上げ」で戻す。仕上げは元の絵そのものなので、重ねた見え方は前と同じ（生成の絵から変わらない）"""
    from scipy import ndimage
    img = picture.convert("RGB")
    steps = split(img)
    orig = np.asarray(img)
    toned = np.asarray(steps["明暗"])
    lit = (toned != orig).any(axis=2)
    spots = np.zeros_like(lit)
    if lit.any():
        lab, n = ndimage.label(lit, structure=np.ones((3, 3), dtype=np.uint8))
        size = np.bincount(lab.ravel(), minlength=n + 1)
        small = size <= max(1.0, SPOT_SHARE * lit.size)
        small[0] = False
        spots = small[lab]
    high = toned.copy()
    high[spots] = orig[spots]
    steps["ハイライト"] = Image.fromarray(high)
    steps["仕上げ"] = img.copy()
    return steps


_BASE_CACHE: list = []   # base_split の覚え（絵の中身の指紋, 結果）。同じ工程の絵を塗り・明暗・窓の置き直しで何度も分けない


def base_split(picture, ink=None) -> dict:
    """固有色の塗り（base_colors）と、元の絵が塗りよりハイライトとみるほど明るい画素（high）。
    返すのは {"flat": 絵, "high": bool の配列}。832×1216 で 1 秒ほどかかるので、同じ絵は覚えた結果を返す"""
    import hashlib
    img = picture.convert("RGB")
    walls = None
    if ink is not None:
        walls = np.asarray(ink.convert("L").resize(img.size)) < INK_CORE
        walls = walls if walls.any() else None   # 線がまだ無ければ、絵の色だけで分ける
    key = (img.size, hashlib.blake2b(img.tobytes() + (b"" if walls is None else np.packbits(walls).tobytes()), digest_size=16).digest())
    for k, got in _BASE_CACHE:
        if k == key:
            return got
    flat = base_colors(img, ink=walls)
    w8 = np.array([0.299, 0.587, 0.114], np.float32)
    d = np.asarray(img, np.float32) @ w8 - np.asarray(flat, np.float32) @ w8
    got = {"flat": flat, "high": d > SPLIT_SHADE}
    _BASE_CACHE.append((key, got))
    del _BASE_CACHE[:-2]
    return got


BASE_MID = (0.5, 0.8)     # base_colors: 面の代表の色に使う画素の明るさの順位の幅。中ほどより少し明るい側（光の当たる面の色。下の影の面と、上の 1 割ほどのハイライトを入れない。私の推測）
BASE_SMALL = 0.002        # base_colors: 塗る所の画素のこの割合より小さい面は、接する所の一番多い隣の面にまとめる（ハイライトの点、影の欠片。私の推測）
BASE_HUE = 0.035          # base_colors: 隣り合う面の色味（r, g, b の割合の平均）の差がこれ以下なら、同じ物の明るさ違いとみてまとめる（私の推測）
BASE_BIN = 0.03           # base_colors: 初めの面を分ける色味の刻み（r と g の割合）
BASE_ANGLE = 8.0          # base_colors: 色の濃い面どうしは、色相（Lab の色相の角度）の差がこれ以下で、色の濃さの比が BASE_CHROMA_RATIO の内なら、
                          # 同じ物の明るさ違いとみる（アニメの影は色味を少し濃く寄せる。私の推測）
BASE_CHROMA_RATIO = 1.4   # base_colors: 色相で比べる 2 つの面の色の濃さ（Lab の彩度）の比の上限（1.6 では赤茶の髪と肌が 1 つになり、1.3 では
                          # 青い服とその影（彩度の比 1.32）が別の物になった）
BASE_AB = 12.0            # base_colors: 色味の差でまとめる 2 つの面の、Lab の a, b の差の上限（淡い肌と白い服は r, g, b の割合が近いが、
                          # 肌は赤と黄に寄り、白い服の影は青に寄る。私の推測）
BASE_DARK_L = 25.0        # base_colors: Lab の L がこれより暗い面どうしは、色味によらず同じ暗い物とみる（私の推測）
BASE_LOOSE = 2.0          # base_colors: 小さな面を隣にまとめるときに、しきい値を緩める倍率
BASE_TINY = 24            # base_colors: これより小さい面（画素）は、明るさ（Lab の L）の差が BASE_TINY_L より小さければ、色味によらず
                          # 接する所の一番多い隣にまとめる（ぼけの粒）。明るさの離れた粒（瞳の欠片）はまとめない（目が肌の色に消えた）
BASE_TINY_L = 20.0
HIGH_PALE = 0.6           # base_colors: 隣より明るく、色の濃さが隣のこの割合より淡い、塗る所の HIGH_AREA より小さい面はハイライトとみて隣にまとめる
HIGH_AREA = 0.01          # base_colors: ハイライトとみる面の大きさの上限（塗る所の画素の割合。顔の肌の面より小さく。私の推測）
HIGH_MAX_L = 50.0         # base_colors: ハイライトとみる面の、隣より明るい差（Lab の L）の上限。黒い髪の隙間の白や黒い袖の白い飾りを
                          # ハイライトとして暗い面にまとめると、面の色が明るい側へ引かれ、黒い髪が灰になって隣の白まで流れた（私の推測）
SHINE_HELD = 0.5          # base_colors: 光とみる小さな面の、周りのうち相手の面に接する割合の下限（私の推測）
HIGH_LIFT = 8.0           # base_colors: ハイライトとみる面の、隣より明るい差（Lab の L）の下限
BASE_CHROMA = 15.0        # base_colors: 色相で比べる面の色の濃さ（Lab の彩度）の下限。これより淡い色（白・灰・肌の明るい所）の色相は揺れるので比べない
BASE_GRAY_L = 30.0        # base_colors: 色の淡い面（Lab の彩度が BASE_CHROMA より淡い、白・灰・黒）どうしは、色味が近くても明るさ（Lab の L）の差が
                          # これを超えればまとめない。淡い色は色味の割合がどれも同じになり、黒い髪と灰の帽子、白い飾りと灰の鎧が 1 つの面になって、
                          # 塗りの色が隣の物へ流れて見えた（液漏れ）。アニメの影の段の差はこれより小さい（私の推測）
THICK_DARK = 3            # base_colors: 暗い画素のうち、この半径の円が収まる太さの所は線でなく暗い色の面（黒い服など）とみる


def base_colors(picture, *, with_parts: bool = False, ink=None):
    """色の絵から、物ごとの固有色だけの「塗り」の絵を作る（影・明暗・ハイライトを抜いた色）。
    塗りのレイヤーは、影・明暗・ハイライトを外しても塗りとして完成しているべきで、手本の陰影の色をそのまま塗りに置くと、
    ハイライトを外した肌に肌でない色が残った。

    - 初めの面は、色味（明るさを除いた r, g の割合）を BASE_BIN で刻んだ同じ升の、上下左右につながった画素。
      影は明るさを変えても色味をあまり変えないので、同じ物の影の面と光の面は近い升になる
    - 隣り合う面（線の芯を挟まない）を、色味の差の小さい組から順にまとめる。まとめるかは、まとめた面どうしの色味の平均で決める
      （1 画素ずつの近さでつなぐと、髪から肌、肌から白い服へと、なだらかな移り目を伝って全部が 1 つになった）
    - 小さな面（ハイライトの点、影の欠片、線の縁のぼけ）は、接する所の一番多い隣の面にまとめる
    - まとめた面ごとに、明るさの中ほどの画素（BASE_MID の順位）の平均の色を固有色にし、面の画素を全部その 1 色で塗る
    - 線の芯（細い暗い画素）は線のまま。太い暗い所（黒い服）は面として塗る。紙（PAPER_NEAR の内）は変えない
    - ink（清書の線の画素。bool の配列）があれば、線を面の境目にする。線の切れ目でだけ触れ合う面はまとめない（CONTACT）
    返すのは絵。with_parts なら (絵, 画素ごとの面の番号（0 は面でない所）)"""
    from scipy import ndimage
    img = picture.convert("RGB")
    a = np.asarray(img, np.float32)
    h, w = a.shape[:2]
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    k = max(2, min(w, h) // 20)
    corners = np.concatenate([a[:k, :k].reshape(-1, 3), a[:k, -k:].reshape(-1, 3),
                              a[-k:, :k].reshape(-1, 3), a[-k:, -k:].reshape(-1, 3)])
    paper = np.median(corners, axis=0)
    dark = lum < LINE_DARK
    disk = np.hypot(*np.mgrid[-THICK_DARK:THICK_DARK + 1, -THICK_DARK:THICK_DARK + 1]) <= THICK_DARK
    core = dark & ~ndimage.binary_opening(dark, structure=disk)
    near = (np.abs(a - paper).max(axis=2) <= PAPER_NEAR) & ~dark
    # 紙の色に近くても、絵の縁につながらない小さな所（HIGH_AREA より小さい）は紙でなく、面の中の白に近いハイライト。
    # 紙とみると、塗りのハイライトの所が抜けて紙のまま残った
    nl, nn = ndimage.label(near)
    if nn:
        edge_ids = np.unique(np.r_[nl[0], nl[-1], nl[:, 0], nl[:, -1]])
        size = np.bincount(nl.ravel(), minlength=nn + 1)
        enclosed = (size < HIGH_AREA * h * w)
        enclosed[edge_ids] = False
        enclosed[0] = False
        near &= ~enclosed[nl]
    paint = ~near & ~core
    # 紙と線の芯の際のぼけ（BAND_WIDTH の幅）は面に入れず、あとで近くの面か紙の色にする（_band_colors）。面に入れると、
    # 線の縁のぼけが線に沿って長くつながった暗い面になり、塗りに線の影のような帯が残った
    wall = core if ink is None else core | (ink & ~ndimage.binary_opening(ink, structure=disk))
    band = paint & (wall | ndimage.binary_dilation(~paint, iterations=BAND_WIDTH))
    face = paint & ~band
    if ink is not None:
        # 清書の線と絵の線の際に残った細いすき間は、物の面ではない（ぼけの色のまま面になり、白い筋が残った）。近くの面の色にする
        bits, _m = ndimage.label(face)
        solid = np.zeros(_m + 1, bool)
        solid[np.unique(bits[ndimage.binary_opening(face, structure=np.ones((5, 5), bool))])] = True
        thin = face & ~solid[bits]
        band |= thin
        face &= ~thin
    flat = np.asarray(img).copy()
    chroma = a / np.maximum(a.sum(axis=2, keepdims=True), 1.0)
    q = np.floor(chroma[..., :2] / BASE_BIN).astype(np.int32)
    code = q[..., 0] * 64 + q[..., 1] + 1
    code[~face] = 0
    # 同じ升の上下左右のつながり（升ごとに数え、番号を重ならないように足す）
    lab = np.zeros((h, w), np.int64)
    n = 0
    for c in np.unique(code[code > 0]):
        sub, m = ndimage.label(code == c)
        lab[sub > 0] = sub[sub > 0] + n
        n += m
    if not n:
        return (Image.fromarray(flat), lab) if with_parts else Image.fromarray(flat)
    li = lab.ravel()
    area = np.bincount(li, minlength=n + 1).astype(np.float64)
    hsum = np.stack([np.bincount(li, chroma[..., c].ravel(), n + 1) for c in range(3)], 1)
    hsum[0] = 0
    from skimage.color import rgb2lab
    lab3 = rgb2lab(a / 255.0)
    absum = np.stack([np.bincount(li, lab3[..., c].ravel(), n + 1) for c in range(3)], 1)   # L, a, b の和
    absum[0] = 0
    lp = []
    for p, q2 in ((lab[:, :-1], lab[:, 1:]), (lab[:-1], lab[1:])):
        ok = (p > 0) & (q2 > 0) & (p != q2)
        lp.append(np.stack([p[ok], q2[ok]], 1))
    pr = np.sort(np.concatenate(lp), axis=1).reshape(-1, 2)
    pr, touch = np.unique(pr, axis=0, return_counts=True)
    pf = pr   # 線と紙の際は面に入れていないので、隣り合う面は線を挟まない
    root = np.arange(n + 1)

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    def resolve(ids):
        """find を配列のまま（1 つずつ呼ぶと、面の組の数だけ回って 832×1216 で数秒かかった）"""
        r = root[ids]
        while True:
            up = root[r]
            if (up == r).all():
                return r
            r = up

    def join(i, j):
        ri, rj = find(i), find(j)
        if ri == rj:
            return False
        area[rj] += area[ri]
        hsum[rj] += hsum[ri]
        absum[rj] += absum[ri]
        root[ri] = rj
        return True

    paint_n = max(1.0, float(paint.sum()))

    beside = None
    if ink is not None:   # 線を挟んで隣り合う所も数えた、面どうしの触れ合う長さ（光が、どの面に囲まれているかを見る）
        _, (iy, ix) = ndimage.distance_transform_edt(lab == 0, return_indices=True)
        full = lab[iy, ix]
        across = np.concatenate([np.stack([p.ravel(), q2.ravel()], 1)[(p != q2).ravel()]
                                 for p, q2 in ((full[:, :-1], full[:, 1:]), (full[:-1], full[1:]))])
        beside, beside_n = np.unique(np.sort(across, axis=1), axis=0, return_counts=True)

    def held(gi, gj):
        """小さい方の面の周りのうち、相手の面に接する割合"""
        a_, b_ = resolve(beside[:, 0]), resolve(beside[:, 1])
        out = a_ != b_
        a_, b_, m = a_[out], b_[out], beside_n[out]
        around = np.bincount(a_, m, n + 1) + np.bincount(b_, m, n + 1)
        both, back = np.unique(np.minimum(a_, b_) * (n + 1) + np.maximum(a_, b_), return_inverse=True)
        length = np.bincount(back.reshape(-1), m)
        want = np.minimum(gi, gj) * (n + 1) + np.maximum(gi, gj)
        at = np.minimum(np.searchsorted(both, want), len(both) - 1)
        small = np.where(area[gi] <= area[gj], gi, gj)
        return np.where(both[at] == want, length[at], 0) / np.maximum(around[small], 1)

    def apart(gi, gj, loose=1.0, light=True):
        """まとめた面どうしの違い（0 以下なら同じ物）。色味の差から BASE_HUE を引いた値（Lab の a, b の差が BASE_AB を超える組は
        除く）と、色の濃い面どうしの色相の差から BASE_ANGLE を引いた値（の BASE_HUE 倍の目盛り）と、ハイライトの組の小さい方。
        loose は小さな面を隣にまとめるときの緩め（しきい値に掛ける倍率）"""
        gi, gj = np.atleast_1d(gi), np.atleast_1d(gj)
        ai, aj = absum[gi] / area[gi, None], absum[gj] / area[gj, None]
        d = np.abs(hsum[gi] / area[gi, None] - hsum[gj] / area[gj, None]).max(axis=1) - BASE_HUE * loose
        d = np.where(np.hypot(ai[:, 1] - aj[:, 1], ai[:, 2] - aj[:, 2]) <= BASE_AB * loose, d, np.inf)
        ci, cj = np.hypot(ai[:, 1], ai[:, 2]), np.hypot(aj[:, 1], aj[:, 2])
        pale = np.minimum(ci, cj) < BASE_CHROMA   # 片方だけ淡い組も。紺の靴下（彩度 17）と灰の壁（7）が、明るさを見ずに 1 つになった
        d = np.where(pale & (np.abs(ai[:, 0] - aj[:, 0]) > BASE_GRAY_L * loose), np.inf, d)
        ang = np.degrees(np.abs(np.angle(np.exp(1j * (np.arctan2(ai[:, 2], ai[:, 1]) - np.arctan2(aj[:, 2], aj[:, 1]))))))
        ratio = np.maximum(ci, cj) / np.maximum(np.minimum(ci, cj), 1e-3)
        by_hue = np.where((ci >= BASE_CHROMA) & (cj >= BASE_CHROMA) & (ratio <= BASE_CHROMA_RATIO * loose),
                          (ang - BASE_ANGLE * loose) / BASE_ANGLE * BASE_HUE, np.inf)
        # ハイライト: 小さく、隣より明るく、隣より淡い面（白へ寄せた光）
        hi_i = (area[gi] < HIGH_AREA * paint_n) & (ai[:, 0] > aj[:, 0] + HIGH_LIFT) & (ci < HIGH_PALE * cj)
        hi_j = (area[gj] < HIGH_AREA * paint_n) & (aj[:, 0] > ai[:, 0] + HIGH_LIFT) & (cj < HIGH_PALE * ci)
        by_high = np.where((hi_i | hi_j) & (np.abs(ai[:, 0] - aj[:, 0]) <= HIGH_MAX_L), -1e-6, np.inf)
        # 暗い面どうし（黒い髪・瞳・黒い服）は、暗い画素の色味の揺れが大きいので、色味によらず同じ暗い物とみる
        # （色味の升で細かく割れた瞳の欠片が、ごく小さな粒として隣の肌にまとめられ、目が消えた）
        by_dark = np.where((ai[:, 0] < BASE_DARK_L * loose) & (aj[:, 0] < BASE_DARK_L * loose), -1e-6, np.inf)
        near_by = np.minimum(np.minimum(d, by_hue), by_dark)
        return np.minimum(near_by, by_high) if light else near_by

    changed = True
    lit = ink is None   # 清書の線があるときは、同じ色の面をまとめ終えてから、光を探す
    while changed and len(pf):   # まとめた面の平均が動くので、まとめるものが無くなるまで見直す
        changed = False
        gi, gj = resolve(pf[:, 0]), resolve(pf[:, 1])
        live = gi != gj
        if not live.any():
            break
        d = np.where(live, apart(gi, gj, light=lit), np.inf)
        if ink is not None and lit:
            # 光は、その面の中にある。ほかの面とも接する淡い小さな面（赤い帯の隣の灰の布）は、光ではなく別の物
            d = np.where((apart(gi, gj, light=False) <= 0) | (held(gi, gj) >= SHINE_HELD), d, np.inf)
        if ink is not None:
            # まとめた面どうしの触れ合う長さが、小さい方の面の大きさ（面積の平方根）に比べて短い組は、線の切れ目で触れているだけ
            lo, hi = np.minimum(gi, gj), np.maximum(gi, gj)
            pair, back = np.unique(lo * (n + 1) + hi, return_inverse=True)
            long = np.bincount(back.reshape(-1), touch)[back.reshape(-1)]
            d = np.where(long >= CONTACT * np.sqrt(np.minimum(area[gi], area[gj])), d, np.inf)
        for t in np.argsort(d):
            if d[t] > 0:
                break
            ri, rj = find(gi[t]), find(gj[t])
            if ri != rj and apart(ri, rj, light=lit)[0] <= 0:
                changed |= join(ri, rj)
        if not changed and not lit:
            changed = lit = True
    small_at = BASE_SMALL * max(1.0, float(paint.sum()))
    changed = True
    while changed:   # 小さな面を、接する所の一番多い隣へ（小さい順に）
        changed = False
        gi, gj = resolve(pr[:, 0]), resolve(pr[:, 1])
        live = gi != gj
        best: dict = {}
        for s, o, t in zip(np.r_[gi[live], gj[live]], np.r_[gj[live], gi[live]], np.r_[touch[live], touch[live]]):
            if area[s] < small_at:
                best[s] = best.get(s, {})
                best[s][o] = best[s].get(o, 0) + t
        for s in sorted(best, key=lambda x: area[x]):
            rs = find(s)
            if rs != s or area[rs] >= small_at:
                continue
            # 色の離れた小さな面（目、口、ボタン）は物そのものなので、その面の色のまま残す。まとめるのは、ごく小さな粒と、
            # 緩めた物差しで同じ物の明るさ違いかハイライトとみる隣だけ
            ok = [o for o in best[s] if apart(rs, find(o), BASE_LOOSE)[0] <= 0 or (
                area[rs] < BASE_TINY and abs(absum[rs, 0] / area[rs] - absum[find(o), 0] / area[find(o)]) < BASE_TINY_L)]
            if ok:
                changed |= join(rs, find(max(ok, key=best[s].get)))
    if ink is not None:
        # 線を挟んで隣り合う面のうち、同じ物の明るさ違い（肌の光の側と影の側、線で分かれた髪の束）は、同じ固有色にする。
        # 面が出来上がってから、面の全体の色で比べる（途中でつなぐと、線の切れ目を伝って別の物まで 1 つになる）
        _, (iy, ix) = ndimage.distance_transform_edt(lab == 0, return_indices=True)
        full = lab[iy, ix]
        across = []
        for p, q2 in ((full[:, :-1], full[:, 1:]), (full[:-1], full[1:])):
            across.append(np.stack([p.ravel(), q2.ravel()], 1)[(p != q2).ravel()])
        near_by = np.unique(np.sort(np.concatenate(across), axis=1), axis=0)
        gi, gj = resolve(near_by[:, 0]), resolve(near_by[:, 1])
        pair = np.unique(np.sort(np.stack([gi, gj], 1)[gi != gj], axis=1), axis=0)
        if len(pair):
            # 線をまたぐときは、色みそのもの（Lab の a, b）が近い面だけ（色相だけの近さでまとめると、顔と桃色のマフラーが 1 つになる）。
            # 近い組から順に、まとめる前の色と今の色の両方が近いときだけまとめる（隣から隣へ、離れた色までつながらないように）
            def off(p, q2):
                mi, mj = absum[p] / area[p, None], absum[q2] / area[q2, None]
                ab = np.hypot(mi[:, 1] - mj[:, 1], mi[:, 2] - mj[:, 2])
                return np.where(np.abs(mi[:, 0] - mj[:, 0]) <= BASE_GRAY_L, ab, np.inf)
            first = off(pair[:, 0], pair[:, 1])
            for t in np.argsort(first):
                if first[t] > ACROSS_AB:
                    break
                ri, rj = find(pair[t, 0]), find(pair[t, 1])
                if ri != rj and off(np.array([ri]), np.array([rj]))[0] <= ACROSS_AB:   # まとめた面の今の色でも近いこと
                    join(ri, rj)
    group = resolve(np.arange(n + 1))
    glab = group[lab]
    glab[lab == 0] = 0
    gi = glab.ravel()
    idx = np.nonzero(gi > 0)[0]
    order = idx[np.lexsort((lum.ravel()[idx], gi[idx]))]
    gs = gi[order]
    starts = np.r_[0, np.nonzero(gs[1:] != gs[:-1])[0] + 1]
    ends = np.r_[starts[1:], len(gs)]
    rgb = a.reshape(-1, 3)
    colors = np.zeros((n + 1, 3), np.uint8)
    for s, e in zip(starts, ends):
        c = e - s
        lo = s + int(c * BASE_MID[0])
        hi = max(lo + 1, s + int(np.ceil(c * BASE_MID[1])))
        colors[gs[s]] = np.clip(np.round(rgb[order[lo:hi]].mean(axis=0)), 0, 255).astype(np.uint8)
    flat[face] = colors[glab[face]]
    if ink is not None:   # Plus の段の分け（split）は、離れた色の小さな物を細部の段で塗り分けるので、ここでは分けない
        least = max(APART_LEAST, APART_SHARE * paint_n)
        glab, flat = _split_apart(a, lab3, lum, face, glab, flat, least, HIGH_AREA * paint_n)
        glab, flat = _walled(a, lab3, lum, face, wall, glab, flat, least)
    if band.any():
        settled = face | (~paint & ~core & ~ndimage.binary_dilation(paint, iterations=1))
        flat[band] = _band_colors(a, flat, band, settled, face, core)   # 清書の線は絵の境目と 1〜2 画素ずれるので、越えた先の色も比べる
    if with_parts:
        return Image.fromarray(flat), glab
    return Image.fromarray(flat)


CONTACT = 0.3         # base_colors: 清書の線があるとき、触れ合う長さが小さい方の面の面積の平方根のこの割合より短い組はまとめない（私の推測）
ACROSS_AB = 8.0       # base_colors: 清書の線をまたいで同じ固有色にする面の、Lab の a, b の差の上限（BASE_AB より狭い。私の推測）
APART_LOOSE = 1.5     # _split_apart: 画素の色と面の色が別の物とみる差の、面どうしの差（BASE_AB・BASE_ANGLE・BASE_CHROMA_RATIO）に掛ける倍率（私の推測）
APART_LEAST = 24      # _split_apart: 分ける塊の画素の下限
APART_SHARE = 2e-4    # _split_apart: 同じく、塗る所の画素に対する割合（832×1216 で 200 画素ほど。私の推測）
LINED_L = 9.0         # _walled: 面の色と別の物とみる明るさ（Lab の L）の差（私の推測）
LINED_DENT = 8.0      # _walled: 両側より暗い筋とみる明るさの差（0〜255。私の推測）
LINED_SHARE = 0.5     # _walled: 縁のうち、線（線の際のぼけも）に接する割合の下限（私の推測）
STEEP_STEP = 20.0     # _walled: 縁とみる明るさの段（0〜255。LINED_L の差を明るさに直した大きさ。私の推測）
STEEP_SHARE = 0.7     # _walled: はっきりした縁に囲まれた塊とみる、縁のうち段のある割合の下限（私の推測）
SHADE_MOST = 22.0     # _walled: 同じ物の影とみる暗さ（Lab の L の差）の上限。試した 3 枚の布と肌の影は 9〜19、壁と床は 26（私の推測）
APART_ROUNDS = 6      # _split_apart: 分けた面の中をもう一度見る回数の上限（分ける物が無くなれば終わる）


def _off_color(px: np.ndarray, fc: np.ndarray) -> np.ndarray:
    """画素の色 px が、面の色 fc（どちらも Lab）の明るさ違いとみられないか。物差しは面をまとめるとき（base_colors の apart）と同じ"""
    ab = np.hypot(px[..., 1] - fc[..., 1], px[..., 2] - fc[..., 2])
    dl = np.abs(px[..., 0] - fc[..., 0])
    cp, cf = np.hypot(px[..., 1], px[..., 2]), np.hypot(fc[..., 1], fc[..., 2])
    turn = np.arctan2(px[..., 2], px[..., 1]) - np.arctan2(fc[..., 2], fc[..., 1])
    ang = np.degrees(np.abs(np.angle(np.exp(1j * turn))))
    ratio = np.maximum(cp, cf) / np.maximum(np.minimum(cp, cf), 1e-3)
    pale = np.minimum(cp, cf) < BASE_CHROMA
    same = (ab <= BASE_AB * APART_LOOSE) & ~(pale & (dl > BASE_GRAY_L))
    same |= (cp >= BASE_CHROMA) & (cf >= BASE_CHROMA) & (ang <= BASE_ANGLE * APART_LOOSE) & (ratio <= BASE_CHROMA_RATIO * APART_LOOSE)
    same |= (px[..., 0] < BASE_DARK_L) & (fc[..., 0] < BASE_DARK_L)
    return ~same


def _shine(px, fc) -> bool:
    """塊の色 px が、面の色 fc（どちらも Lab）を白へ寄せた光（明るく淡い所）とみられるか"""
    return bool(px[0] > fc[0] + HIGH_LIFT and np.hypot(px[1], px[2]) < HIGH_PALE * np.hypot(fc[1], fc[2])
                and px[0] - fc[0] <= HIGH_MAX_L)


def _walled(a, lab3, lum, face, wall, glab, flat, least):
    """まとめた面の中の、面の色と明るさが LINED_L より違い、同じ面の続きとの間の LINED_SHARE 以上が線で仕切られた塊を、その塊の色の面に分ける。
    返すのは (面の番号, 絵)。色相の近い物どうし（肌と木の壁）は、線の切れ目を伝って「同じ物の明るさ違い」として 1 つの面になり、
    足と手が壁の色で塗られた。同じ物の中のなめらかな明るさの変化と影は、面の続きとの間に線が無いので分けない。
    外の紙や別の面との間の線は数えない（数えると、外の線に沿った顔の影の側が別の物になり、肌の下塗りが 2 色になった）"""
    from scipy import ndimage
    from skimage.color import rgb2lab
    first = glab   # 分ける前の面の番号。先に分けた隣（スカートのひだ）との間の線も数える
    glab, flat = glab.copy(), flat.copy()
    top = int(glab.max())
    cross = ndimage.generate_binary_structure(2, 1)
    across = max(3, round(max(face.shape) / 200))   # 線の向こうの面を探す距離。線の太さより少し広い（私の推測）
    # 仕切りの線は 2 通りに見る。元の絵でも両側より暗い筋の所（dented）と、清書か元の絵に線のある所の全部（inked。際のぼけも）。
    # 影の境目に引いた清書の線は、元の絵では明るい側から暗い側への段差で、dented に入らない
    dent = ndimage.grey_closing(lum, size=(2 * across + 1,) * 2) - lum > LINED_DENT
    dented = ndimage.binary_dilation(wall & ndimage.binary_dilation(dent, iterations=1), iterations=2) & ~face
    inked = ndimage.binary_dilation(wall, iterations=2) & ~face
    # 元の絵で明るさが急に変わる所。なだらかな明るさの変化（壁の光のにじみ）には、縁が無い
    steep = ndimage.grey_dilation(lum, size=(2 * across + 1,) * 2) - ndimage.grey_erosion(lum, size=(2 * across + 1,) * 2) > STEEP_STEP
    inner = np.zeros_like(face)
    inner[1:-1, 1:-1] = True   # 絵の端は線に数えない
    for _ in range(APART_ROUNDS):
        dl = lab3[..., 0] - rgb2lab(flat.astype(np.float32) / 255.0)[..., 0]
        found = False
        for way in (1, -1):
            off = face & (way * dl > LINED_L)
            # 塊は、まとめた面ごとに数える（隣の面の塊とつなぐと、暗い上着がマフラーの赤になる）
            same = np.ones_like(face)
            for q, r in (((slice(1, None),), (slice(None, -1),)), ((slice(None), slice(1, None)), (slice(None), slice(None, -1)))):
                same[q] &= glab[q] == glab[r]
            sub, m = ndimage.label(ndimage.binary_opening(off & same, structure=np.ones((3, 3), bool)))
            if not m:
                continue
            size = np.bincount(sub.ravel(), minlength=m + 1)
            for i, box in enumerate(ndimage.find_objects(sub), 1):
                if size[i] < least:
                    continue
                y0, y1, x0, x1 = (max(0, box[0].start - across - 2), box[0].stop + across + 2,
                                  max(0, box[1].start - across - 2), box[1].stop + across + 2)
                cut = (slice(y0, y1), slice(x0, x1))
                here = sub[cut] == i
                group = face[cut] & (glab[cut] == glab[cut][here][0])
                here = ndimage.binary_dilation(here, cross) & off[cut] & group
                ring = ndimage.binary_dilation(here, cross) & ~here & inner[cut]
                if not ring.any():
                    continue
                rest = ndimage.binary_dilation(group & ~here, iterations=across)
                kin = ndimage.binary_dilation(face[cut] & (first[cut] == first[cut][here][0]) & ~here, iterations=across)

                def share(lines):
                    """(同じ面の続きとの間のうち線で仕切られた割合, 縁のうち同じ面の続きに向く割合)"""
                    walled, bare = int((ring & lines & kin).sum()), int((ring & ~lines & rest).sum())
                    return walled / max(1, walled + bare), (walled + bare) / ring.sum()
                # 輪郭の淡い物（壁の前の足や手）は暗い筋にならないので、清書の線で仕切られ、周りの半分以上が同じ面の続きなら分ける。
                # 顔や服の影の側は、続きに向くのが片側だけなので分けない
                far, near = share(dented[cut])[0], share(inked[cut])
                # 面の色は光の当たる側の色なので、それより明るい塊は影ではない。小さく淡い光（_shine）でなく、はっきりした縁に
                # 囲まれていれば、別の物。影より大きく暗い塊（SHADE_MOST）も同じ。スカートのひだは暗い折り目に、顔は髪に、
                # 床は壁の柱にじかに続くので、線で仕切られた割合だけでは足りなかった
                edged = (ring & steep[cut]).sum() >= STEEP_SHARE * ring.sum()
                if way > 0:
                    other = edged and not _shine(np.median(lab3[cut][here], axis=0),
                                                 rgb2lab(flat[cut][here][:1][None] / 255.0)[0, 0])
                else:
                    other = edged and np.median(dl[cut][here]) < -SHADE_MOST
                if not other and far < LINED_SHARE and not (near[0] >= LINED_SHARE and near[1] >= LINED_SHARE):
                    # 面の続きが近くに無い塊（離れた所の肌など）は、縁の全体で見る
                    if near[1] > 0 or (ring & inked[cut]).sum() < LINED_SHARE * ring.sum():
                        continue
                own = _base_tone(a[cut], lum[cut], here)
                # 塊は差が LINED_L を超える所で切ってあるので、ゆっくり暗くなる 1 枚のひだが途中で 2 色に割れる。
                # 続きのうち、元の色より塊の色に近い画素も塊に入れる
                l_new, l_old = rgb2lab(np.stack([own, flat[cut][here][0]])[None] / 255.0)[0, :, 0]
                room, here = _spread_near(lab3[..., 0], face, glab, cut, here, l_new, l_old)
                top += 1
                glab[room][here] = top
                flat[room][here] = own
                found = True
        if not found:
            break
    # 塊を分けたあとに、元の面から切り離されて残った所（分けた顔の中の口）は、離れた面の色のままにせず、その所の色で塗る
    for g in np.unique(first[(glab != first) & face]):
        left = face & (glab == g)
        if not left.any():
            continue
        # 残った面の色も、残った画素から取り直す（ひだの明るい画素も入れて決めた色のままだと、上着が元の絵より明るくなる）
        flat[left] = _base_tone(a, lum, left)
        rest, m = ndimage.label(left, structure=np.ones((3, 3), bool))
        if m < 2:
            continue
        size = np.bincount(rest.ravel(), minlength=m + 1)
        size[0] = 0
        for i in np.flatnonzero(size >= least):
            if i == size.argmax():
                continue
            here = rest == i
            own = _base_tone(a, lum, here)
            pair = rgb2lab(np.stack([own, flat[here][0]])[None] / 255.0)[0]
            if np.hypot(*(pair[0] - pair[1])[1:]) > LINED_L or abs(pair[0, 0] - pair[1, 0]) > LINED_L:
                top += 1
                glab[here], flat[here] = top, own
    return glab, flat


def _spread_near(light, face, glab, cut, here, l_new, l_old):
    """塊 here（cut の中の bool の配列）を、同じ面のうち明るさが l_old より l_new に近い、つながった画素まで広げる。返すのは (範囲, 塊)。
    範囲は塊の大きさから始め、広げた塊が範囲の端に届いたら倍にする（端で切ると、塗りに四角い角が残った）"""
    from scipy import ndimage
    y0, x0, group = cut[0].start, cut[1].start, glab[cut][here][0]
    h, w = face.shape
    tall, wide = here.shape
    while True:
        ya, yb, xa, xb = max(0, y0 - tall), min(h, y0 + here.shape[0] + tall), max(0, x0 - wide), min(w, x0 + here.shape[1] + wide)
        room = (slice(ya, yb), slice(xa, xb))
        seed = np.zeros((yb - ya, xb - xa), bool)
        seed[y0 - ya:y0 - ya + here.shape[0], x0 - xa:x0 - xa + here.shape[1]] = here
        near = face[room] & (glab[room] == group) & (np.abs(light[room] - l_new) < np.abs(light[room] - l_old))
        ids, m = ndimage.label(near | seed)
        keep = np.zeros(m + 1, bool)
        keep[ids[seed]] = True
        got = keep[ids]
        if not ((ya > 0 and got[0].any()) or (yb < h and got[-1].any()) or (xa > 0 and got[:, 0].any()) or (xb < w and got[:, -1].any())):
            return room, got
        tall, wide = tall * 2, wide * 2


def _base_tone(a, lum, here):
    """here の画素の固有色（明るさの順位が BASE_MID の画素の平均）"""
    lo, hi = np.quantile(lum[here], BASE_MID)
    return np.clip(np.round(a[here & (lum >= lo) & (lum <= hi)].mean(axis=0)), 0, 255).astype(np.uint8)


def _split_apart(a, lab3, lum, face, glab, flat, least, shine_most):
    """まとめた面の中の、面の色と別の物とみるほど色の離れた塊を、その塊の色の面に分ける。返すのは (面の番号, 絵)。
    面は隣どうしの平均の差でまとめるので、線の無い境目のぼけを伝って、色の離れた物まで 1 つの面になる。前はまとめた色が画素の色と
    合うかを見ず、赤いマフラーが顔と同じ肌色に、背景の木が壁の色になり、つぶれた物を影の工程が細い筆で描き直した（B-514）"""
    from scipy import ndimage
    from skimage.color import rgb2lab
    glab, flat = glab.copy(), flat.copy()
    look = face.copy()
    top = int(glab.max())
    for _ in range(APART_ROUNDS):
        off = look & _off_color(lab3, rgb2lab(flat.astype(np.float32) / 255.0))
        if not off.any():
            break
        # 境目のぼけの細い帯は物ではないので、太さのある塊だけを分ける（太さのある所につながる細い先は一緒に分ける）
        thick = ndimage.binary_opening(off, structure=np.ones((3, 3), bool))
        # 塊は、色味の近い画素どうしのつながりで数える（1 つの面の中の、赤い布と黒い木を 1 つの塊にしない）
        step = np.floor((lab3 + (0.0, 128.0, 128.0)) / (BASE_GRAY_L, 2 * BASE_AB, 2 * BASE_AB)).astype(np.int64)
        code = (step[..., 0] * 64 + step[..., 1]) * 64 + step[..., 2]
        look = np.zeros_like(face)
        before = flat.copy()
        for c in np.unique(code[thick]):
            sub, m = ndimage.label(off & (code == c))
            if not m:
                continue
            size = np.bincount(sub.ravel(), minlength=m + 1)
            for i in np.flatnonzero(size[1:] >= least) + 1:
                here = sub == i
                if not (here & thick).any():
                    continue
                # 白へ寄せた小さな光はハイライトで、別の物ではない。大きさを見ないと、赤いマフラーとまとまった顔まで
                # マフラーの光とみて、顔が赤いまま残った
                if size[i] < shine_most and _shine(np.median(lab3[here], axis=0),
                                                   rgb2lab(np.median(before[here], axis=0)[None, None] / 255.0)[0, 0]):
                    continue
                v = lum[here]
                lo, hi = np.quantile(v, BASE_MID)
                mid = (lum >= lo) & (lum <= hi) & here
                top += 1
                glab[here] = top
                flat[here] = np.clip(np.round(a[mid].mean(axis=0)), 0, 255).astype(np.uint8)
                look |= here
    return glab, flat


def _band_colors(a: np.ndarray, flat: np.ndarray, band: np.ndarray, settled: np.ndarray,
                 face: np.ndarray, core: np.ndarray) -> np.ndarray:
    """band の各画素に置く色。BAND_REACH 画素の内の settled（面と紙）の塗りの色のうち、元の色（a）に一番近い色。
    線の芯（core）を越えた向こうの色は選ばない（線の内側のぼけの画素が、線の外の紙の色になると、線と塗りの間に
    細い塗り残しが出た）。内に無ければ一番近い面の色"""
    from scipy import ndimage
    ys, xs = np.nonzero(band)
    h, w = band.shape
    src = a[ys, xs]
    best = np.full(len(ys), np.inf, np.float32)
    got = np.zeros((len(ys), 3), np.uint8)
    for dy in range(-BAND_REACH, BAND_REACH + 1):
        for dx in range(-BAND_REACH, BAND_REACH + 1):
            yy, xx = ys + dy, xs + dx
            ok = (yy >= 0) & (yy < h) & (xx >= 0) & (xx < w)
            ok[ok] = settled[yy[ok], xx[ok]]
            for f in (1 / 3, 2 / 3):   # 間に線の芯があれば、向こう側の色
                my, mx = ys + round(dy * f), xs + round(dx * f)
                inside = ok & (my >= 0) & (my < h) & (mx >= 0) & (mx < w)
                ok[inside] &= ~core[my[inside], mx[inside]]
            if not ok.any():
                continue
            cand = flat[yy[ok], xx[ok]]
            # 色の差を先に、同じくらいなら近い方（距離を小さく足す）
            cost = np.abs(cand.astype(np.float32) - src[ok]).max(axis=1) + 0.5 * np.hypot(dy, dx)
            take = cost < best[ok]
            idx = np.nonzero(ok)[0][take]
            best[idx] = cost[take]
            got[idx] = cand[take]
    # 近くに面の無い所（線が込み入った髪のてっぺん）と、近くの色がどれも元の色と違う所は、広く探して元の色に近い色にする。
    # いちばん近い面の色にすると、線の間に残った小さな光の色が、髪のてっぺんに広がった
    far = np.flatnonzero(best > BAND_OFF)
    for dy in range(-BAND_WIDE, BAND_WIDE + 1, BAND_REACH):
        for dx in range(-BAND_WIDE, BAND_WIDE + 1, BAND_REACH):
            if not len(far):
                break
            yy, xx = ys[far] + dy, xs[far] + dx
            ok = (yy >= 0) & (yy < h) & (xx >= 0) & (xx < w)
            ok[ok] = face[yy[ok], xx[ok]]
            cand = flat[yy[ok], xx[ok]]
            at = far[ok]
            cost = np.abs(cand.astype(np.float32) - src[at]).max(axis=1) + 0.5 * np.hypot(dy, dx)
            take = cost < best[at]
            best[at[take]] = cost[take]
            got[at[take]] = cand[take]
    # それでも元の色と違う塊（細い帯のまま絵の端まで続く壁や枠）は、面に無い色の物なので、その塊の色で塗る。
    # 離れた面の色にすると、窓の明るい色が枠と壁に広がった
    alone = np.zeros((h, w), bool)
    alone[ys, xs] = best > BAND_OFF
    alone &= a @ np.array([0.299, 0.587, 0.114], np.float32) >= LINE_DARK   # 線の画素は物ではない
    lone, m = ndimage.label(ndimage.binary_opening(alone, structure=np.ones((3, 3), bool)))
    if m:
        lone_size = np.bincount(lone.ravel(), minlength=m + 1)
        own = lone[ys, xs]
        for i in np.flatnonzero(lone_size[1:] >= APART_LEAST) + 1:
            at = own == i
            got[at] = np.clip(np.round(np.median(src[at], axis=0)), 0, 255).astype(np.uint8)
            best[at] = 0
    left = ~np.isfinite(best)
    if left.any():
        _, (iy, ix) = ndimage.distance_transform_edt(~face, return_indices=True)
        got[left] = flat[iy[ys[left], xs[left]], ix[ys[left], xs[left]]]
    return got
