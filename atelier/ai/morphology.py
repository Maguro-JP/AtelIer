"""白黒の型を四角に広げる・削る（PIL の MaxFilter・MinFilter と画素まで同じ結果）。

PIL の MaxFilter(2r+1) は 1 画素ごとに (2r+1)^2 の画素を見るので、囲みを広げる r が大きいほど遅くなった
（832x1216 で r=12 が 0.6 秒、r=36 が 4.6 秒）。四角の最大は横と縦に分けて取れるので、1 本ずつ
倍々の幅で最大を取る（幅 K に log2(K) 回）。端は端の画素を写す（PIL と同じ）。scipy は使わない（入れていない人がいる）。
"""
from __future__ import annotations

import numpy as np


def _slide(a: np.ndarray, size: int, axis: int, op) -> np.ndarray:
    r = size // 2
    t = np.moveaxis(a, axis, 0)
    p = np.concatenate([np.repeat(t[:1], r, 0), t, np.repeat(t[-1:], r, 0)])
    n = t.shape[0]
    m, span = p, 1
    while span * 2 <= size:
        m = op(m[:-span], m[span:])
        span *= 2
    # ここで m[i] は p[i:i+span] の最大（最小）。残りの幅は、ずらした所と重ねて取る
    out = m[:n] if span == size else op(m[:n], m[size - span:size - span + n])
    return np.ascontiguousarray(np.moveaxis(out, 0, axis))


def _box(a: np.ndarray, size: int, op) -> np.ndarray:
    a = np.asarray(a)
    if size <= 1:
        return a.copy()
    if size % 2 == 0:
        raise ValueError("size は奇数にします（PIL の MaxFilter と同じ）")
    return _slide(_slide(a, size, 0, op), size, 1, op)


def max_filter(a: np.ndarray, size: int) -> np.ndarray:
    """PIL の ImageFilter.MaxFilter(size) と同じ（2 次元の配列）"""
    return _box(a, size, np.maximum)


def min_filter(a: np.ndarray, size: int) -> np.ndarray:
    """PIL の ImageFilter.MinFilter(size) と同じ（2 次元の配列）"""
    return _box(a, size, np.minimum)


def grow_image(mask, size: int):
    """mask.filter(MaxFilter(size)) と同じ絵。L 以外の型は PIL のまま広げる（型を変えない）"""
    from PIL import Image, ImageFilter
    if mask.mode != "L":
        return mask.filter(ImageFilter.MaxFilter(size))
    return Image.fromarray(max_filter(np.asarray(mask), size), "L")


def shrink_image(mask, size: int):
    """mask.filter(MinFilter(size)) と同じ絵。L 以外の型は PIL のまま削る（型を変えない）"""
    from PIL import Image, ImageFilter
    if mask.mode != "L":
        return mask.filter(ImageFilter.MinFilter(size))
    return Image.fromarray(min_filter(np.asarray(mask), size), "L")


BAND_ROWS = 128   # banded: 3×3 の窓で 1 回に掛ける帯の行の数（1024 幅で 1 帯 20 ミリ秒ほど。私の推測）
BAND_X = 4        # banded: 広い窓で 1 回に掛ける帯の行の数（窓の幅の何倍か。上下に足す行の無駄は 4 分の 1。私の推測）


def banded(img, filt):
    """Pillow の順位のフィルター（中央値・最大・最小）と最頻値のフィルターを、横の帯ごとに掛けた絵。結果は絵全体に 1 回掛けた
    ものと同じ（帯の上下にフィルターの半分の幅の行を足して掛け、足した行は捨てる）。Pillow のこのフィルターは計算の間 GIL を
    離さず、832×1216 の中央値（窓 7）で 0.4〜1.2 秒、裏のスレッドで掛けても画面のスレッドが止まった（B-552）。帯ごとに掛ければ、
    帯の間で画面のスレッドが動ける。最大と最小だけなら、max_filter と min_filter の方が速い"""
    from PIL import Image
    w, h = img.size
    margin = filt.size // 2
    rows = BAND_ROWS if filt.size <= 3 else min(BAND_ROWS, BAND_X * filt.size)
    if h <= rows:
        return img.filter(filt)
    out = Image.new(img.mode, img.size)
    for y0 in range(0, h, rows):
        y1 = min(h, y0 + rows)
        a, b = max(0, y0 - margin), min(h, y1 + margin)
        part = img.crop((0, a, w, b)).filter(filt)
        out.paste(part.crop((0, y0 - a, w, y1 - a)), (0, y0))
    return out
