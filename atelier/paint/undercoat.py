"""完成した絵 1 枚を、Pro の色の工程（下塗り・細部・影・明暗・ハイライト）のレイヤーに分ける。画面も絵の模型も使わない。

前は、面ごとに 1 色で塗った下塗りを、工程ごとに元の絵の明るさへ寄せていた。面の段と、膜では合わせられない色みが最後まで残り、
仕上げが絵の大半を塗り直していた。ここでは行き先（完成した絵）を先に決め、重ねるとその絵になるように各工程へ分ける。

- 影・明暗: 形に沿った大きなまとまりだけを、黒と白の膜にする（色を持たない。#449）
- ハイライト: 下塗りより明るい照り
- 下塗り: 膜を重ねたあとに完成した絵になる色のうち、面の色となだらかな変化。影の膜の分は暗くないので、影を隠すと影だけが消える
- 細部: 同じ色のうち、線・毛束・折り目のような細い形

atelier/dev/pro_flow/stages.py の _colors から移した計算。固有色は、物の影の側を 1 つの面にまとめる flat_shapes で求める
（細かい面から求めると、布の影も髪の照りも下塗りに入り、影と明暗のレイヤーに描く物がほとんど残らなかった）。
値はどれも私の推測で、人物・室内・動物の絵を見て決めた。"""
from __future__ import annotations

import numpy as np

NARROW = 9            # くっきりした縁とみる色の変わる幅の上限（画素。これより広い変わり方は、なだらかな光と陰）
EVEN = 100.0          # 隣の画素と色をそろえる強さ（面の色に留まる強さを 1 とする）
EDGE_LEAST = 1.0      # 縁とみない、鋭さの上限（Lab／画素。紙と塗りの粒）
EDGE_STOP = 0.8       # 鋭さが EDGE_LEAST をこれだけ超えるごとに、色が縁を越えにくくなる
ROUNDS, CLOSE = 200, 3e-3   # 色をそろえる計算の、回数の上限と、終わりにする残りの割合
RIM = 4               # 縁の移り方を写す幅（画素。線と縁のにじみと、ぼけた物の縁の幅）
RIM_NOISE = 60.0      # 縁とみない、色の揺れ（0〜255 の分散）
DARKER, SOFTER = 3.0, 1.5   # 影・明暗の膜にする、下塗りとの明るさの差（0〜255。まとまりの一番強い所）
MASS_FROM = 1.0       # まとまりの縁とみる差（ここから濃さを 0 から上げる）
MASS_LEAST = 150      # まとまりとみる広さの下限（画素）
BRUSH_IN = 3          # まとまりに入る筆の丸の半径（画素。これより細い物は線か折り目とみて、下塗りと細部が持つ）
SOFT_EVEN = 100.0     # 細い物をならす広さ（隣とそろえる強さ。およそ 10 画素より広い変化は下塗りに残る）
LINE_PER = 600        # 線とみる太さの上限は、絵の長い辺のこの画素ごとに 2 画素（832×1216 で 5 画素の窓）
LINE_DEEP, LINE_DARK, LINE_BLEED = 34.0, 120.0, 3.0   # 線とみる、まわりより暗い幅、明るさの上限、縁のにじみとみる幅（0〜255）
PAPER, LINE_REACH = 250, 6.0   # 紙とみる明るさの下限（0〜255）と、線を挟んで紙の反対の面の色を取る、余分な遠さ（画素）
PAPER_LIGHT, PAPER_NEAR = 235, 3   # 四隅の色を紙とみる明るさの下限と、紙と同じ色とみる幅（0〜255）
GRAIN_EVEN = 2.0      # 下塗りから粒を抜くときに、隣とそろえる強さ
FINE = (1.5, 1.5)     # 細部が受け持つ所: ならした色との差（0〜255。まわり 3 画素の平均）がこれを超える所から、次の幅で全部を受け持つ
WHITE_MOST = 0.05     # 明暗の白い膜の濃さの上限。これを超えて明るい所はハイライト。白い膜は濃さの分だけ色を抜くので、明るさの差（14）で
                      # 決めると、元から明るい灯りの色が膜 1 枚で 3 割抜けて白くなった
COLOR_OUT = 6.0       # 膜の下の色が、面の色と完成した絵の色の間から外れてよい幅（0〜255）
FILM_MOST = 0.9       # 膜の濃さの上限（下の色が残らないほど濃くしない）
LIGHT_SOFT = 6.0      # ハイライトの縁のなだらかさの上限（明るさ 0〜255。白い膜で上げた分より緩くはしない）
SHINE = 12.0          # 照りとみる、下塗りとの明るさの差（0〜255）
SHINE_REACH = 6.0     # 照りのまわりで、ハイライトを消していく広さ（画素）
SPARK, SPARK_SEEN = 24, 40.0   # ハイライトの点とみない、広さ（画素）と明るさの差の下限
MARK_LUM, MARK_OVER = 188, 38   # 小さな照り（目の光、球の光の点）とみる、明るさの下限と、まわりより明るい幅（0〜255）
MARK_LEAST, MARK_SHARE = 64, 0.0003   # 小さな照りの広さの上限（画素か、絵の広さの割合の大きい方。これより広い明るい所は物の面）
GAP_NEAR, GAP_LEAST, GAP_SHARE = 12, 128, 0.1   # 物の間から見える背景とみる、色の差の上限（0〜255）、広さの下限（画素）、同じ色が絵に占める割合の下限（11 枚の照りは 0.07 以下）
OWN_LEAST, OWN_TINT = 40, 9.0   # 別の色の物とみる、広さの下限（画素）と、まわりの色みからの離れ（Lab。11 枚の照りはほぼ 7.6 以下、髪の間の耳は 10.0）
W8 = np.array([0.299, 0.587, 0.114], np.float32)
LAYERS = ("下塗り", "細部", "影", "明暗", "ハイライト")   # split の返す並び


def _u8(a):
    return np.clip(np.round(a), 0, 255).astype(np.uint8)


def over(below, layer):
    """below（RGB）に layer（RGBA）を重ねた見え方"""
    see = below.convert("RGBA")
    see.alpha_composite(layer)
    return see.convert("RGB")


def split(rgb, ink=None, stop=lambda: None):
    """完成した絵 rgb（uint8 の RGB）を分けた {工程の名前: レイヤー（RGBA の uint8）} と、下塗りの面の数。順に重ねると完成した絵になる。
    ink は清書の線の画素（bool）。無ければ、絵の中の線を使う（線が無いとみると、線で囲まれた物の影の側が別の面になり、下塗りに残った）。
    先に影・明暗の膜とハイライトを、形に沿った大きなまとまりとして決める。下塗りと細部は「上の膜を重ねたら完成した絵になる色」
    （膜を逆に解いた絵）を分け合う。広く続く色と柔らかい変化は下塗り、線・毛束・折り目は細部が持つので、仕上げに残るのは丸めの差と、
    膜の下で 255 を超える色だけになる。前は粒をならした明るさに合わせるだけで、線と色みの残りの全部を仕上げが塗り直した"""
    from scipy import ndimage
    rgb = np.asarray(rgb)
    ink = _drawn(rgb) if ink is None else ink
    even, faces = undercoat(rgb, ink, stop)
    stop()
    shade, tone, light = _films(rgb, even)
    # 膜の下でこの色なら、膜を重ねて完成した絵になる。ハイライトは完成した絵の色で上に重なるので、その下はまわりの下塗りのまま
    inner = np.clip(_under(_under(rgb.astype(np.float32), tone), shade), 0, 255)
    inner += (even - inner) * (light[..., None] / np.float32(255))
    stop()
    # 細い物のある所は細部が描き切る。下塗りのそこは、まわりとならした色。ほかの所は下塗りが描き切る
    sharp = _sharp(_lab(rgb))
    soft = even + _even(inner - even, sharp, SOFT_EVEN)
    share = ndimage.uniform_filter(np.abs(inner - soft).max(2), 3)
    share = ndimage.gaussian_filter(np.clip((share - FINE[0]) / FINE[1], 0, 1), 1.0)
    calm = even + _even(inner - even, sharp, GRAIN_EVEN)   # 粒は下塗りに入れない（筆では、点を打つ以外に描けない）
    under = _u8(calm + (soft - calm) * share[..., None])
    share = _u8(255 * np.clip(share * 2, 0, 1)) * (np.abs(inner - under).max(2) >= 1)
    detail = np.dstack([_u8(inner), share]) * (share > 0)[..., None]
    out = (np.dstack([under, np.full(ink.shape, 255, np.uint8)]), detail, shade, tone, np.dstack([rgb, light]) * (light > 0)[..., None])
    return {k: v.astype(np.uint8) for k, v in zip(LAYERS, out)}, faces


def without_lines(rgb, strands=True):
    """塗りのレイヤーの手本。rgb（uint8）から、まわりより暗い細い線とそのにじみを除き、いちばん近い面の色で埋めた絵。
    線は細部が描く。塗りの筆が線を描くと、線の工程の物が塗りで現れて見える。埋めた所の中だけ、色の継ぎ目をならす
    （画素ごとに近い色を選んだままにすると、線の跡が斑の筋になって残った）。
    strands でなければ、髪の細い房も線と一緒に除く（清書の線がまだ無い絵では、塗りに線を出さない方を取る）"""
    from scipy import ndimage
    rgb = np.asarray(rgb)
    lum = rgb.astype(np.float32) @ W8
    deep = ndimage.grey_closing(lum, 2 * max(2, round(max(lum.shape) / LINE_PER)) + 1) - lum
    line = ndimage.binary_dilation((deep > LINE_DEEP) & (lum < LINE_DARK), np.ones((3, 3))) & (deep > LINE_BLEED)
    if strands and line.any():   # 髪の細い房は、線でなく面なので塗りに残す（抜くと、外の房が背景の色で埋まった。B-620）
        from atelier.ai import flat_shapes
        line &= ndimage.binary_dilation(flat_shapes.drawn_lines(rgb), np.ones((3, 3)), iterations=2)
    if not line.any() or line.all():
        return rgb
    # 紙との境の線は、紙でなく描いた物の側の色で埋める（紙の白で埋めると、物の外の縁に白い筋が残った）
    paper = _paper(rgb)
    sheet = (rgb.min(axis=2) >= PAPER) | (np.abs(rgb.astype(np.int16) - paper).max(axis=2) <= PAPER_NEAR)
    blank = line | sheet
    # 紙のすぐそばの細い残り（線の外のぼけと、縮めたときの明るいにじみ）は、物の面とみない。物とみると、紙に近い色で線を埋めた
    blank |= ndimage.binary_dilation(sheet, np.ones((5, 5))) & ~ndimage.binary_opening(~blank, np.ones((3, 3)))
    off, near = ndimage.distance_transform_edt(line, return_indices=True)
    by_paper = ndimage.binary_dilation(sheet, np.ones((5, 5)))
    if not blank.all():
        far, thing = ndimage.distance_transform_edt(blank, return_indices=True)
        near = np.where(far <= off + LINE_REACH, thing, near)
    full = rgb[near[0], near[1]].astype(np.float32)
    # 紙との境の明るいぼけで、面の色より紙の白に近い画素は紙にする（暗い髪の外の紙に、黒い点を置かない。B-407）
    old = rgb.astype(np.float32)
    outer = line & by_paper & (np.abs(paper - old).max(axis=2) < np.abs(full - old).max(axis=2))
    ink = ((line | ~blank) & ~outer)[..., None].astype(np.float32)
    even = ndimage.gaussian_filter(full * ink, (1.0, 1.0, 0)) / np.maximum(ndimage.gaussian_filter(ink, (1.0, 1.0, 0)), 1e-3)
    return np.where(outer[..., None], np.uint8(paper), np.where(line[..., None], _u8(even), rgb))


def _drawn(rgb):
    """絵の中の、まわりより暗い細い線の芯（bool）"""
    from atelier.ai import flat_shapes
    return (flat_shapes._deep(np.asarray(rgb).astype(np.float32)) > 0) & (np.asarray(rgb) @ W8 < LINE_DARK)


def _paper(rgb):
    """紙の色（四隅の真ん中の色）。四隅が明るくなければ、紙は白とみる。生成りの紙を物の面とみると、外の線の半分が紙の色で埋まった"""
    k = max(2, min(rgb.shape[:2]) // 20)
    corner = np.median(np.concatenate([rgb[y, x].reshape(-1, 3) for y in (slice(k), slice(-k, None)) for x in (slice(k), slice(-k, None))]), axis=0)
    return corner if corner.min() >= PAPER_LIGHT else np.full(3, 255.0)


def _films(rgb, even):
    """影と明暗の膜（RGBA）と、ハイライトの濃さ（uint8）。even は面の色をならした絵。
    影ははっきり暗い所、明暗はその残り（白い膜で足りる明るい側まで）、ハイライトはそれより明るい所。どれも太い筆の入る広さのある
    まとまりだけを取る。前は画素ごとの明るさの差をそのまま膜にしたので、線の脇の筋と、まだらな染みと、離れた点が膜に出た。
    取らなかった細い物は、下塗りと細部が色で持つ"""
    want = _like_edges(rgb, rgb, 3, 49.0) @ W8
    flat = even @ W8
    room = WHITE_MOST * (255 - flat)
    dark = _mass(rgb, flat - want, DARKER)
    shade = _held(_film(flat - dark, flat), rgb.astype(np.float32), even)
    now = _through(flat, shade)
    tone = _mass(rgb, np.minimum(want, flat + room) - now, SOFTER) - _mass(rgb, now - want, SOFTER)
    tone = _held(_film(now + np.clip(tone, -now, np.maximum(room, 0)), now), _under(rgb.astype(np.float32), shade), even)
    light = np.clip((want - flat - room) / np.clip(room, 1.5, LIGHT_SOFT), 0, 1)
    return shade, tone, _u8(255 * light * _shine(want - flat))


def _mass(rgb, amount, least):
    """明るさの差 amount のうち、BRUSH_IN の丸が入る広さで続き、一番強い所が least を超えるまとまり。縁の移り方は元の絵に合わせる"""
    from scipy import ndimage
    disk = np.hypot(*np.mgrid[-BRUSH_IN:BRUSH_IN + 1, -BRUSH_IN:BRUSH_IN + 1]) <= BRUSH_IN + 0.3
    broad = ndimage.grey_opening(ndimage.gaussian_filter(np.maximum(amount, 0), 1.0), footprint=disk)
    lab, n = ndimage.label(broad > MASS_FROM)
    at = np.arange(n + 1)
    good = (ndimage.maximum(broad, lab, at) > least) & (np.bincount(lab.ravel(), minlength=n + 1) > MASS_LEAST)
    good[0] = False
    # まとまりの境で切らず、濃さを 0 へ落とす
    got = np.maximum(broad - MASS_FROM, 0) * good[lab]
    return np.maximum(_like_edges(rgb, got[..., None], RIM, RIM_NOISE)[..., 0], 0)


def _shine(amount):
    """ハイライトの受け持ち（0〜1）。下塗りより SHINE を超えて明るい照りと、そのまわり。照りの無い、壁のなだらかな明るさは下塗りが持つ。
    目の光は小さくても残し、粒の点は置かない"""
    from scipy import ndimage
    lab, n = ndimage.label(amount > SHINE, np.ones((3, 3)))
    at = np.arange(n + 1)
    good = (np.bincount(lab.ravel(), minlength=n + 1) > SPARK) | (ndimage.maximum(amount, lab, at) > SPARK_SEEN)
    good[0] = False
    if not good.any():
        return np.zeros(amount.shape, np.float32)
    return np.clip(1.5 - ndimage.distance_transform_edt(~good[lab]) / SHINE_REACH, 0, 1).astype(np.float32)


def _film(goal, now):
    """明るさ now を goal にする、黒と白の膜（RGBA）"""
    share = np.where(goal < now, 1 - goal / np.maximum(now, 1), (goal - now) / np.maximum(255 - now, 1))
    alpha = _u8(share * 255)
    return np.dstack([np.repeat(np.where(goal < now, 0, 255)[..., None], 3, 2), alpha]).astype(np.uint8) * (alpha > 0)[..., None]


def _held(film, goal, even):
    """膜の濃さを、膜の下の色（goal から逆に解いた色）が、面の色 even か goal から COLOR_OUT より外れない所までに止める。
    黒に近い画素に濃い膜を掛けると、逆に解いた色の僅かな揺れが何十倍にもなり、膜の下に赤紫や黄の点が出た"""
    from scipy import ndimage
    high, low = np.minimum(np.maximum(goal, even) + COLOR_OUT, 255), np.maximum(np.minimum(goal, even) - COLOR_OUT, 0)
    dark = film[..., 0] == 0
    most = np.where(dark, (1 - goal / high).min(2), ((goal - low) / (255.0 - np.minimum(low, 254))).min(2))
    most = ndimage.uniform_filter(ndimage.minimum_filter(np.clip(most, 0, FILM_MOST), 3), 3)   # 画素ごとに止めると、膜に点ができる
    alpha = np.floor(np.minimum(film[..., 3], most * 255) + 1e-3)
    return np.dstack([film[..., :3], alpha]).astype(np.uint8) * (alpha > 0)[..., None]


def _through(now, film):
    """明るさ now に膜を重ねた明るさ"""
    a = film[..., 3] / np.float32(255)
    return now * (1 - a) + film[..., 0] * a


def _under(goal, film):
    """膜を重ねたあとの色が goal になる、膜の下の色"""
    a = film[..., 3:] / np.float32(255)
    return (goal - film[..., :3] * a) / np.maximum(1 - a, 1 / 255)


def undercoat(rgb, ink, stop=lambda: None):
    """物ごとの固有色の、面の段をならした絵（float32 の RGB）と、面の数。ink は清書の線の画素（bool）"""
    from atelier.ai import flat_shapes
    flat, faces = flat_shapes.flat_shapes(rgb, ink)
    mark = _marks(rgb)
    if mark.any() and not mark.all():   # 照りの下は、まわりの面の色（照りはハイライトが描く。隠すと照りだけが消える）
        from scipy import ndimage
        near = ndimage.distance_transform_edt(mark, return_distances=False, return_indices=True)
        flat = np.where(mark[..., None], flat[near[0], near[1]], flat)
    stop()
    even = _even(flat.astype(np.float32), _sharp(_lab(rgb)))
    stop()
    return np.clip(_like_edges(rgb, even, RIM, RIM_NOISE), 0, 255), int(faces.max())


def _marks(rgb):
    """小さな照りと、そのにじみ（bool）。まわりよりはっきり明るい、小さなまとまり"""
    from scipy import ndimage
    from skimage.morphology import area_opening
    lum = rgb.astype(np.float32) @ W8
    most = max(MARK_LEAST, MARK_SHARE * lum.size)
    # つながりで見る。丸の入らない狭い所を小さな照りとみると、広い背景が物の間に入った切れ込みまで、暗い物の色で埋まった
    over = lum - area_opening(_u8(lum), int(most) + 1, connectivity=2)
    lab, n = ndimage.label((over >= MARK_OVER) & (lum >= MARK_LUM), np.ones((3, 3)))
    small = np.bincount(lab.ravel(), minlength=n + 1) <= most
    small[0] = False
    small &= ~_surfaces(rgb, lab, np.flatnonzero(small))
    return ndimage.binary_dilation(small[lab], np.ones((3, 3)), iterations=2) & (over > LINE_BLEED)


def _surfaces(rgb, lab, picks):
    """小さな明るい塊のうち、照りではなく面の続きの物（番号ごとの bool）。照りは、白いか、まわりと同じ色み。
    - 物の間から見える背景: 絵の広い所と同じ色（目の光のような小さな白は、背景と同じ白でも照り）
    - 髪の間から見える耳のような、別の色の物: 色みがまわりと違う"""
    from scipy import ndimage
    found = np.zeros(int(lab.max()) + 1, bool)
    if not len(picks):
        return found
    colors, tint, places = rgb.astype(np.float32), _lab(rgb)[..., 1:], ndimage.find_objects(lab)
    for k in picks:
        ys, xs = places[k - 1]
        box = slice(max(0, ys.start - 9), ys.stop + 9), slice(max(0, xs.start - 9), xs.stop + 9)
        own = lab[box] == k
        if own.sum() > GAP_LEAST:   # 縁はにじんで暗いので、明るい側の色で比べる
            same = np.abs(colors - np.percentile(colors[box][own], 75, axis=0)).max(axis=2) <= GAP_NEAR
            if same.mean() > GAP_SHARE:
                found[k] = True
                continue
        ring = ndimage.binary_dilation(own, iterations=9) & ~ndimage.binary_dilation(own, iterations=4)
        if own.sum() < OWN_LEAST or not ring.any():
            continue
        mine, near = np.median(tint[box][own], axis=0), np.median(tint[box][ring], axis=0)
        far = float(np.hypot(*near))
        if far > 2:
            mine = mine - max(0.0, float(mine @ near) / far) * near / far
        found[k] = np.hypot(*mine) > OWN_TINT
    return found


def _lab(rgb):
    from skimage.color import rgb2lab
    return rgb2lab(rgb / np.float32(255)).astype(np.float32)


def _sharp(lab3):
    """縁の鋭さ。色の変わり方から、NARROW より広く続く変わり方（灯りの周り、頬の赤み、壁の明るさ）を引いた残り"""
    from scipy import ndimage
    slope = np.sqrt(sum((0.8 if c == 0 else 1.0) * ndimage.gaussian_gradient_magnitude(lab3[..., c], 0.7) ** 2 for c in range(3)))
    r = NARROW // 2
    disk = np.hypot(*np.mgrid[-r:r + 1, -r:r + 1]) <= r + 0.3
    return np.maximum(slope - ndimage.grey_opening(slope, footprint=disk), 0)


def _even(paint, sharp, tie_most=EVEN):
    """面の段のうち、元の絵に鋭い縁の無い所をならす。隣との色の差と、面の色からの差の和が一番小さい絵を解く
    （縦横の順に掃いてならすと、灯りの周りに縦と横の筋と四角が出た）"""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import cg
    h, w = sharp.shape
    at = np.arange(h * w).reshape(h, w)
    first, second, tie = [], [], []
    for a, b in ((np.s_[1:, :], np.s_[:-1, :]), (np.s_[:, 1:], np.s_[:, :-1])):
        over_edge = np.maximum(np.maximum(sharp[a], sharp[b]) - EDGE_LEAST, 0) / EDGE_STOP
        first.append(at[a].ravel())
        second.append(at[b].ravel())
        tie.append((tie_most * np.exp(-over_edge ** 2)).ravel())
    i, j, v = (np.concatenate(x) for x in (first, second, tie))
    links = coo_matrix((np.r_[-v, -v].astype(np.float32), (np.r_[i, j], np.r_[j, i])), (h * w, h * w)).tocsr()
    middle = 1 - np.asarray(links.sum(axis=1)).ravel()
    system, ease = links + diags(middle.astype(np.float32)), diags((1 / middle).astype(np.float32))
    out = np.empty_like(paint)
    for c in range(3):
        start = paint[..., c].ravel()
        out[..., c] = cg(system, start, x0=start, rtol=CLOSE, maxiter=ROUNDS, M=ease)[0].reshape(h, w)
    return out


def _like_edges(picture, paint, reach, noise):
    """paint の縁の移り方を、picture（元の絵）の同じ所の色の移り方に合わせる（色つきの guided filter）。
    picture が平らな所は paint の平均のまま。縁の画素は、両側の色が元の絵と同じ割合で混ざる"""
    from scipy.ndimage import uniform_filter
    guide, p = picture.astype(np.float32), paint.astype(np.float32)
    k = 2 * reach + 1

    def box(x):
        return uniform_filter(x, (k, k) + (0,) * (x.ndim - 2), mode="nearest")
    mean_g, mean_p = box(guide), box(p)
    spread = box(guide[..., :, None] * guide[..., None, :]) - mean_g[..., :, None] * mean_g[..., None, :]
    spread += noise * np.eye(3, dtype=np.float32)
    both = box(guide[..., :, None] * p[..., None, :]) - mean_g[..., :, None] * mean_p[..., None, :]
    share = np.linalg.solve(spread, both)
    rest = mean_p - np.einsum("...i,...ij->...j", mean_g, share)
    return np.einsum("...i,...ij->...j", guide, box(share)) + box(rest)


_KEPT = []   # stages: 覚えた結果（同じ絵を、工程ごとに分け直さない）


def stages(picture, stop=lambda: None):
    """完成した絵を分けて順に重ねた、工程ごとの見え方 {工程の名前: 絵（RGB）} と、下塗りの面の数。同じ絵は覚えた結果を返す"""
    import hashlib
    from PIL import Image, ImageFilter
    img = picture.convert("RGB")
    key = img.size, hashlib.blake2b(img.tobytes(), digest_size=16).digest()
    for k, got in _KEPT:
        if k == key:
            return got
    rgb = np.asarray(img)
    layers, faces = split(rgb, stop=stop)
    out, see = {}, None
    for name, layer in layers.items():
        if see is None and (layer[..., :3] == rgb).all():
            # 平らな色だけの絵では、下塗りが元の絵と画素まで同じになる。元の絵そのものは見せない（tests/test_design_lock の規則 4）
            see = np.asarray(img.filter(ImageFilter.GaussianBlur(0.30)))
        else:
            a = layer[..., 3:] / np.float32(255)
            see = _u8(layer[..., :3] * a + (0 if see is None else see * (1 - a)))
        out[name] = Image.fromarray(see)
    _KEPT.append((key, (out, faces)))
    del _KEPT[:-2]
    return out, faces
