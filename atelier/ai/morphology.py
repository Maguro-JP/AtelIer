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
