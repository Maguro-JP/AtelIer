"""元の絵を広げる。縁のぎざぎざだけを拡大の模型の絵で整え、ほかは元の絵をなめらかに広げた物のまま残す。

拡大の模型の絵をそのまま使うと、編み目の太い畝が細い硬い線に痩せ、布目が平らになり、毛が太い曲線に寄った。元の絵に無い形を作るのは、
細い線が込み合った所と、淡い濃淡の所なので、模型の絵は、はっきりした長い輪郭の上だけに使う。そこでも、元の絵の近くに無い明るさは入れない
（輪郭が元より黒く硬くなるのを防ぐ）。"""
from __future__ import annotations

LINE = 5.0             # 線とみる明るさの段差（1 画素あたり。1.4 画素ぼかした絵で測る）
CALM, BUSY = 4.0, 9.0  # 輪郭とみる段差。周りに線が少なければ弱い段差から、込み合っていれば強い段差だけ（私の推測）
SPARSE = 0.07          # 周りの線の割合が、これより多い所から、輪郭とみる段差を上げる
CROWDED = 0.16, 0.30   # 周りの線の割合。この間で、模型の絵を使う割合を 1 から 0 へ下げる（編み目・草・毛の束）
LONG = 60              # これより小さい（画素）切れ端は、輪郭ではなく模様とみる
ROOM = 4.0             # 元の絵の近くの明るさの幅から、はみ出してよい分


def _step(a, s: float):
    import numpy as np
    from scipy import ndimage
    return np.max([np.hypot(ndimage.gaussian_filter(a[..., c], s, order=(1, 0)), ndimage.gaussian_filter(a[..., c], s, order=(0, 1))) for c in range(3)], 0)


def outline(base):
    """拡大の模型の絵を使う割合（0〜1 の配列、元の絵の大きさ）。はっきりした長い輪郭が 1"""
    import numpy as np
    from scipy import ndimage
    step = _step(np.asarray(base.convert("RGB"), np.float32), 1.4)
    ridge = (step > LINE) & (step >= 0.9 * ndimage.maximum_filter(step, 3))
    crowd = ndimage.gaussian_filter(ridge.astype(np.float32), 8.0)
    least = np.clip(CALM + 60 * (crowd - SPARSE), CALM, BUSY)
    k = np.clip((step - least) / (0.7 * least), 0, 1) * np.clip((CROWDED[1] - crowd) / (CROWDED[1] - CROWDED[0]), 0, 1)
    part, _n = ndimage.label(k > 0.3, np.ones((3, 3)))
    size = np.bincount(part.ravel())
    size[0] = 0
    k = k * ndimage.maximum_filter((size >= LONG)[part], 3)
    return np.clip(ndimage.gaussian_filter(ndimage.maximum_filter(k, 5), 1.2), 0, 1)


def blend(base, net):
    """元の絵 base と、拡大の模型の絵 net から、広げた絵を作る（net と同じ大きさ）"""
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    def grown(x, how):
        return np.asarray(Image.fromarray(x.astype(np.float32)).resize(net.size, how))
    base = base.convert("RGB")
    a, m = np.asarray(base, np.float32), np.asarray(net.convert("RGB"), np.float32)
    soft = np.asarray(base.resize(net.size, Image.Resampling.BICUBIC), np.float32)
    low, high = (np.stack([grown(f(a[..., c], 3), Image.Resampling.BILINEAR) for c in range(3)], 2) for f in (ndimage.minimum_filter, ndimage.maximum_filter))
    m = np.clip(m, low - ROOM, high + ROOM)
    k = np.clip(grown(outline(base), Image.Resampling.BICUBIC), 0, 1)[..., None]
    return Image.fromarray(np.clip(np.rint(soft + (m - soft) * k), 0, 255).astype(np.uint8))


def enlarge(base, scale: float | None = None):
    """元の絵を scale 倍（無ければ 1.5 倍）に広げた絵"""
    from atelier.dev import base_quality as bq
    return blend(base, bq.enlarge(base, scale or bq.SCALE))
