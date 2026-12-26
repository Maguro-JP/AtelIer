"""Pro の細部の工程の描き込み: どこを描き込むかと、模型が描き込んだ絵を採れるか。

前の細部は、元の絵（手本）と下塗りの差を筆で足していた。下塗りは同じ手本の色を写すので差がほとんど残らず、1 本も描かなかった（B-810）。
手本に無い描き込みは、手本を見ても出てこない。今は、アタリ（裏で元の絵を直す所）の最後に、描き込める所の囲みの中だけを、模型に頼みの言葉だけで弱く描き直させる（絵を広げて
描くので、髪の束・縫い目・スポークの細さまで描ける。1 回描きの絵に乗る布目のような粒も消える）。
描き込んだ分は細部の工程まで取っておき、細部の工程が画面に描く。

- 囲み（area）: 髪・布・金具・床・葉のように、もう形のある所。肌・空・壁のなめらかな所には描き込む物が無いので入れない。
  顔と手は前の工程で形を直し終えた物なので、囲みから外す
- 採る単位（pieces・take）: 離れた囲みを 1 つずつ、丸ごと採るか、丸ごと元の絵のままにする。良くなった画素だけを拾って元の絵に混ぜると、
  ひだと髪の束が途中で食い違い、継ぎはぎになった（本物の模型の絵で、混ぜた絵は元の絵より悪かった）
- 描き込みの濃さは、模型の粒より大きい起伏（band）で比べる。細かい起伏の量で比べると、粒の残った元の絵の方が描き込みが多いと数えた"""
from __future__ import annotations

FORM = 5.0        # 形のある所とみる、明るさの細かい起伏の平均（0〜255。私の推測）
CELL = 1 / 48     # 起伏をならす広さ（短い辺の割合。768 の絵で 16 画素。私の推測）
EDGE = 26.0       # 縁とみる明るさ・色の変わり（1 画素あたり、0〜255。私の推測）
NEAR = 1 / 150    # 縁が動いたとみない離れ（短い辺の割合。768 の絵で 5 画素。私の推測）
GRAIN = 1.5       # 模型の粒とみる細かさ（ぼかしの幅、画素。本物の模型の絵で、粒はこれより細かい所に出た）
FIRM = 1.6        # 描き込みの濃さを元の絵に合わせるとき、濃くする倍率の上限（私の推測）
FAINT = 0.98      # 編み目や筋の濃さが元の絵のこの割合に届かない物は、ぼやけたとみて採らない（本物の模型の絵で、細部の減った絵は 0.92〜0.975）
MOTTLED = 1.1     # 濃さがこの割合を超えた物は、まだらになったとみて採らない（同じく、四角いまだらの絵は 1.15〜1.21、整った絵は 1.02 まで）
SEAM = 1 / 64     # 囲みの縁で元の絵になじませる幅（短い辺の割合。768 の絵で 12 画素。私の推測）
BROKEN = 0.12     # 囲みの中の濃い縁のうち、消えた・新しく出た物がこの割合を超えたら、形が変わったとみて採らない（私の推測）


def _lum(a):
    import numpy as np
    return a @ np.array([0.299, 0.587, 0.114], np.float32)


def _rgb(image):
    import numpy as np
    return np.asarray(image.convert("RGB"), np.float32)


def relief(a):
    """明るさの細かい起伏（画素ごと）"""
    import numpy as np
    from scipy.ndimage import gaussian_filter
    lum = _lum(a)
    return np.abs(lum - gaussian_filter(lum, 2.5))


def area(image, hold=(), off=()):
    """描き込む囲み（L の絵、白が描き込む所）。hold は触らない枠（顔・手。枠の隅まで入る楕円で外す）、off は触らない所の印（アタリで消した物、
    直した所。L の絵か bool の配列）。描き込める所が無ければ None"""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import binary_dilation, binary_fill_holes, gaussian_filter
    a = _rgb(image)
    h, w = a.shape[:2]
    side = min(h, w)
    on = gaussian_filter(relief(a), side * CELL / 2) > FORM / 2
    on = binary_dilation(on, iterations=max(2, round(side / 96)))
    on = _small_gaps(on, binary_fill_holes(on), side)
    yy, xx = np.mgrid[0:h, 0:w]
    for x0, y0, x1, y1 in hold:
        rx, ry = max(1.0, (x1 - x0) / 2 * 1.42), max(1.0, (y1 - y0) / 2 * 1.42)   # 枠の隅の指先まで入る大きさ
        on &= ((xx - (x0 + x1) / 2) / rx) ** 2 + ((yy - (y0 + y1) / 2) / ry) ** 2 > 1
    for m in off:
        m = m if isinstance(m, Image.Image) else Image.fromarray(np.uint8(m) * 255)
        on &= ~binary_dilation(np.asarray(m.convert("L").resize(image.size, Image.Resampling.NEAREST)) > 0, iterations=2)
    return Image.fromarray(np.uint8(on) * 255) if on.any() else None


def _small_gaps(on, filled, side):
    """囲みの中の小さな穴（袖や布の、起伏の少ない真ん中）を埋める。穴の縁で描き込みが途切れると、布の中に境が出る"""
    import numpy as np
    from scipy.ndimage import label
    lab, _n = label(filled & ~on)
    sizes = np.bincount(lab.ravel())
    small = sizes < (side / 8) ** 2
    small[0] = False
    return on | small[lab]


def _edges(a):
    """縁の強さ。色ごとに見て一番大きい物"""
    import numpy as np
    from scipy.ndimage import gaussian_filter
    out = np.zeros(a.shape[:2], np.float32)
    for c in range(3):
        gy, gx = np.gradient(gaussian_filter(a[..., c], 1.0))
        out = np.maximum(out, np.hypot(gx, gy))
    return out


def band(a):
    """粒（1〜2 画素の揺れ）より大きく、面の濃淡より細かい起伏（編み目、髪の筋、しわ、スポークの太さ）"""
    from scipy.ndimage import gaussian_filter
    lum = _lum(a)
    return gaussian_filter(lum, GRAIN) - gaussian_filter(lum, GRAIN * 4)


def _firm(a, b, side):
    """描き込んだ絵 b の、編み目や筋の濃さを元の絵 a に合わせる。模型の描き直しは形を整えるが、濃淡を薄くした
    （編み物の絵で元の 0.82 倍）。濃くするだけで、薄くはしない"""
    import numpy as np
    from scipy.ndimage import gaussian_filter
    was, now = (gaussian_filter(np.abs(band(x)), side * CELL) for x in (a, b))
    gain = gaussian_filter(np.clip((was + 0.5) / (now + 0.5), 1, FIRM), side * CELL)[..., None]
    soft = np.stack([gaussian_filter(b[..., c], GRAIN * 4) for c in range(3)], axis=2)
    return soft + (b - soft) * gain


def join(base, drawn, mask):
    """描き込んだ絵を元の絵につないだ絵。大きな色むらは元の絵に合わせ（細かい色まで合わせると、形の変わった所に前の物の色が残った）、
    囲みの縁では内側だけで元の絵になじませる（縁で切ると、平らな壁に薄い輪が見えた）。囲みの外は 1 画素も変えない"""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt, gaussian_filter
    a, b = _rgb(base), _rgb(drawn)
    side = min(base.size)
    on = np.asarray(mask.convert("L").resize(base.size, Image.Resampling.NEAREST)) > 0
    if not on.any():
        return base
    b = _firm(a, b, side)
    b = b + np.stack([gaussian_filter(a[..., c] - b[..., c], side / 35) for c in range(3)], axis=2)
    if not on.all():
        t = np.clip(distance_transform_edt(on) / max(2.0, side * SEAM), 0, 1)
        b = a + (b - a) * (t * t * (3 - 2 * t))[..., None].astype(np.float32)
    out = np.clip(np.rint(b), 0, 255).astype(np.uint8)
    out[~on] = a[~on]
    return Image.fromarray(out)


def pieces(base, drawn, mask):
    """囲みを離れた物ごとに分け、形が保たれ、ぼやけもまだらにもなっていない物の囲みだけを返す（L の絵のリスト。大きい順）"""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import label, maximum_filter
    a, b = _rgb(base), _rgb(drawn)
    ea, eb, fa, fb = _edges(a), _edges(b), np.abs(band(a)), np.abs(band(b))
    r = 2 * max(1, round(min(ea.shape) * NEAR)) + 1
    lost = (ea > EDGE) & (maximum_filter(eb, r) < EDGE / 2)
    new = (eb > EDGE) & (maximum_filter(ea, r) < EDGE / 2)
    lab, n = label(np.asarray(mask.convert("L").resize(base.size, Image.Resampling.NEAREST)) > 0)
    out = []
    for k in range(1, n + 1):
        on = lab == k
        if lost[on].sum() > BROKEN * max(1, (ea > EDGE)[on].sum()) or new[on].sum() > BROKEN * max(1, (eb > EDGE)[on].sum()):
            continue
        if not fa[on].sum() * FAINT <= fb[on].sum() <= fa[on].sum() * MOTTLED:
            continue
        out.append((int(on.sum()), on))
    out.sort(key=lambda item: -item[0])
    return [Image.fromarray(np.uint8(on) * 255) for _size, on in out]


def unmoved(before, now):
    """描き込む前の絵 before から変わっていない所（L の絵、白が同じ所）。変わった所のすぐ脇も外す"""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt
    moved = (_rgb(before) != _rgb(now)).any(axis=2)
    if moved.any():
        moved = distance_transform_edt(~moved) <= max(2.0, min(moved.shape) * SEAM)
    return Image.fromarray(np.uint8(~moved) * 255)


def carry(before, after, picture, mask):
    """元の絵に足した描き込み（after − before）のうち mask の中だけを、今の塗りの絵に足す。まだ描いていない影は、影の工程に残す"""
    import numpy as np
    from PIL import Image
    after = Image.composite(after, before, mask)
    if before.size != picture.size:
        before, after = (im.resize(picture.size, Image.Resampling.LANCZOS) for im in (before, after))
    a, b, c = _rgb(before), _rgb(after), _rgb(picture)
    return Image.fromarray(np.clip(np.rint(c + b - a), 0, 255).astype(np.uint8))
