"""描き直した手の色と輪郭を、元の手に合わせる。計算だけで、描く模型は使わない。

描き直した手は、指の数が正しくても、指先の桃色が濃くなり、縁の線が白っぽく細くなって切れて見える所と、縁の内側に白い筋が残る所があった。
混ぜ方を替えても同じ筋が出たので、模型が描いた物である。形は変えず、肌の色を元の手へ寄せ、縁の筋を肌で埋め、薄い縁の線だけを元の手の線の色に戻す。"""
from __future__ import annotations

PALE = 2.5       # 周りの肌より a* がこれより低く、明るい所は、縁の白い筋とみる
TIP = 0.6        # 肌の真ん中の色より赤い所を、弱める割合
INK = 0.8        # 縁の線を、肌の色から元の手の線の色へ寄せる割合


def _skin(lab, inner):
    """線と影を除いた肌の色"""
    import numpy as np
    v = lab[inner]
    return np.median(v[v[:, 0] >= np.percentile(v[:, 0], 15)], 0)


def tidy(made, big, now, was, points):
    """made の手（now の画素）の色と縁を、big の手（was の画素）に合わせた絵。points は made の手の関節（腕の側は触らない）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from skimage.color import lab2rgb, rgb2lab
    s = max(1.0, min(big.size) / 768)
    p = np.asarray(points, float)[:, :2]
    palm = float(np.linalg.norm(p[9] - p[0])) or 1.0
    ys, xs = np.nonzero(now)
    m = int(20 * s)
    at = (slice(max(0, ys.min() - m), ys.max() + m), slice(max(0, xs.min() - m), xs.max() + m))
    old, lab = rgb2lab(np.asarray(big.convert("RGB"))), rgb2lab(np.asarray(made.convert("RGB"))[at])
    hand = ndimage.binary_opening(now[at], iterations=2)
    thin = round(3 * s)
    core, before = ndimage.binary_erosion(hand, iterations=thin), ndimage.binary_erosion(was, iterations=thin)
    if core.sum() < 100 or before.sum() < 100:
        return made
    want, mean = _skin(old, before), _skin(lab, core)
    rim = old[ndimage.binary_dilation(was, iterations=2) & ~before]
    ink = np.median(rim[rim[:, 0] <= np.percentile(rim[:, 0], 15)], 0)
    # 縁を線で描かない絵もある。元の手の縁に、地より暗い線が無ければ足さない（指の隙間の地を線と読んで、縁がぎざぎざになった）
    beside = old[ndimage.binary_dilation(was, iterations=3 * thin) & ~ndimage.binary_dilation(was, iterations=2 * thin)]
    lined = ink[0] < np.percentile(beside[:, 0], 25) - 2 if len(beside) else True
    depth = ndimage.gaussian_filter(ndimage.distance_transform_edt(hand) - ndimage.distance_transform_edt(~hand), 1.0)
    # 手首から手の側へ、なだらかに効かせる
    way = p[[5, 9, 13, 17]].mean(0) - p[0]
    way /= np.linalg.norm(way) or 1.0
    yy, xx = np.mgrid[at[0].start:at[0].start + hand.shape[0], at[1].start:at[1].start + hand.shape[1]]
    mine = np.clip(((xx - p[0][0]) * way[0] + (yy - p[0][1]) * way[1]) / (0.35 * palm), 0, 1)
    gap = lab - mean
    skin = (hand & (np.abs(gap[..., [0, 2]]).max(2) < 12) & (gap[..., 1] > -9) & (gap[..., 1] < 20)).astype(float)      # 桃色の濃い指先も肌
    near = ndimage.gaussian_filter(skin, 4 * s)
    low = np.stack([ndimage.gaussian_filter(lab[..., c] * skin, 4 * s) for c in range(3)], 2) / np.maximum(near, 1e-4)[..., None]
    light = ndimage.gaussian_filter(lab[..., 0], 0.4)
    valley = ndimage.grey_closing(light, size=(round(5 * s) | 1,) * 2) - light      # 両側より暗い細い線の深さ
    # 手の画素は、白い筋の内側で止まることがある。筋の外の線までを手に入れる。指の股の地は、外の地と同じ色なので入れない
    off = (~ndimage.binary_dilation(hand, iterations=round(5 * s))).astype(float)
    share = ndimage.gaussian_filter(off, 6 * s)
    around = np.stack([ndimage.gaussian_filter(lab[..., c] * off, 6 * s) for c in range(3)], 2) / np.maximum(share, 1e-4)[..., None]
    own = np.linalg.norm(lab - around, axis=2) > 6
    white = (lab[..., 0] > low[..., 0] - 3) & (lab[..., 1] < low[..., 1] - PALE) & (lab[..., 2] < low[..., 2] + 5) & own
    shut = ndimage.binary_closing(hand | ((valley > 3) & (depth > -7 * s)), iterations=round(3 * s))
    band = shut & white & (depth > -6 * s) & (depth < 7 * s)
    pale = band | (hand & (depth < 7 * s) & (lab[..., 0] > low[..., 0] - 8) & (lab[..., 1] < low[..., 1] - PALE) & (valley < 4))
    hand = ndimage.binary_opening(hand | band, iterations=1)
    depth = ndimage.gaussian_filter(ndimage.distance_transform_edt(hand) - ndimage.distance_transform_edt(~hand), 1.0)
    fill = np.clip(ndimage.gaussian_filter(ndimage.binary_dilation(pale).astype(float), 0.7) * 1.6, 0, 1) * np.clip(depth + 1, 0, 1) * mine
    out = lab + (low - lab) * fill[..., None]
    line = low + (ink - low) * INK
    draw = np.clip((valley - 1.5) / 7, 0, 1) * np.exp(-(depth / (2.2 * s)) ** 2) * np.clip(near / 0.1, 0, 1) * mine
    draw *= lined * (out[..., 0] > line[..., 0])      # もう濃い線は触らない
    out = out + (line - out) * draw[..., None]
    # 元の手の線より赤い線は、明るさを変えずに、色みだけを元の線へ寄せる
    red = np.clip((out[..., 1] - ink[1] - 4) / 10, 0, 1) * np.clip((low[..., 0] - out[..., 0] - 10) / 15, 0, 1) * np.clip(near / 0.1, 0, 1) * np.clip(depth / s + 3, 0, 1) * mine
    narrow = np.clip((ndimage.grey_closing(light, size=(round(8 * s) | 1,) * 2) - light - 4) / 8, 0, 1)
    red *= np.maximum(narrow, np.exp(-(depth / (2.2 * s)) ** 2))      # 細い線と輪郭だけ。広い陰の色は、その絵の塗り方
    out[..., 1:] += (ink[1:] - out[..., 1:]) * 0.8 * lined * red[..., None]
    move = np.broadcast_to(want - mean, out.shape).copy()
    move[..., 1] -= TIP * np.maximum(low[..., 1] - mean[1] - 1, 0)
    out = out + move * (np.clip(depth / (2 * s) + 0.5, 0, 1) * np.clip(near / 0.3, 0, 1) * mine)[..., None]
    done = np.asarray(made.convert("RGB")).copy()
    changed = np.abs(out - lab).max(2) > 0.05      # 色の数え方を往復するだけで、画素を変えない
    done[at][changed] = np.uint8(np.clip(np.rint(lab2rgb(out) * 255), 0, 255))[changed]
    return Image.fromarray(done)
