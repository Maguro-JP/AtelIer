"""Continuous pen strokes for figure edges measured against the accepted sketch."""
from __future__ import annotations

import math

from atelier.ai import stroke_shapes as sh


def _chains(mask):
    """Follow each skeleton edge once, favoring a smooth continuation at junctions."""
    import numpy as np

    cells = set(zip(*np.nonzero(mask)))
    neighbors = {}
    for y, x in cells:
        adjacent = []
        for dy, dx in ((-1, 0), (0, -1), (0, 1), (1, 0), (-1, -1), (-1, 1), (1, -1), (1, 1)):
            node = (y + dy, x + dx)
            if node in cells and not (dy and dx and ((y + dy, x) in cells or (y, x + dx) in cells)):
                adjacent.append(node)
        neighbors[y, x] = adjacent
    unseen = {tuple(sorted((a, b))) for a, adjacent in neighbors.items() for b in adjacent}

    def walk(a, b):
        path = [a, b]
        unseen.remove(tuple(sorted((a, b))))
        while b != path[0]:
            choices = [c for c in neighbors[b] if tuple(sorted((b, c))) in unseen]
            if not choices:
                break
            dy, dx = b[0] - a[0], b[1] - a[1]

            def alignment(c):
                ny, nx = c[0] - b[0], c[1] - b[1]
                return (dy * ny + dx * nx) / math.hypot(ny, nx)

            c = max(choices, key=alignment)
            if len(neighbors[b]) > 2 and alignment(c) < 0.5:
                break
            unseen.remove(tuple(sorted((b, c))))
            path.append(c)
            a, b = b, c
        return path

    for node in sorted(neighbors, key=lambda point: (len(neighbors[point]) != 1, point)):
        if len(neighbors[node]) == 2:
            continue
        for other in neighbors[node]:
            if tuple(sorted((node, other))) in unseen:
                yield walk(node, other)
    while unseen:
        yield walk(*min(unseen))


def paths(reference, draft, *, ink_only=False, trim_short=False):
    """Measure the visible ink detail, keeping sketch-supported shapes first."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt
    from skimage.feature import canny
    from skimage.morphology import skeletonize

    from atelier.ai import phase_tools as pt

    w, h = draft.size
    scale = min(1.0, 480 / max(w, h))
    sw, sh_ = max(2, round(w * scale)), max(2, round(h * scale))
    rgb = reference.convert("RGB").resize((sw, sh_), Image.Resampling.BOX)
    fine = np.asarray(pt.lines_from(rgb).convert("L"))
    rough = np.asarray(draft.convert("L").resize((sw, sh_), Image.Resampling.BOX))
    if not (rough < 225).any():
        return [], 0
    near = distance_transform_edt(rough >= 225) <= max(2, 0.013 * min(sw, sh_))
    # A bright hand against a warm wall can have an edge in color with
    # almost no dark ink. Use those edges only near the accepted sketch.
    samples = np.asarray(rgb, dtype=np.float32) / 255.0
    color_edges = np.logical_or.reduce([
        canny(samples[..., channel], sigma=1.0, low_threshold=0.035, high_threshold=0.075)
        for channel in range(3)
    ])
    dark = (fine < 128) | ((fine < 170) & near)
    separate = distance_transform_edt(~dark) > 1.3
    skeleton = skeletonize((fine < 150) if ink_only else (dark | (color_edges & near & separate)))
    lengths = []
    scale_x, scale_y = (w - 1) / (sw - 1), (h - 1) / (sh_ - 1)
    for pixels in _chains(skeleton):
        length = sum(math.dist(a, b) for a, b in zip(pixels, pixels[1:]))
        if length < max(5.5 if trim_short else 3.5, (0.018 if trim_short else 0.01) * min(sw, sh_)):
            continue
        y, x = zip(*pixels)
        direction = sh.rdp([(float(px * scale_x), float(py * scale_y)) for py, px in pixels], 0.9 / scale)
        if len(set(direction)) < 2:
            continue
        strong = length >= 0.075 * min(sw, sh_)
        anchored = float(near[y, x].mean()) >= 0.45
        lengths.append((strong and anchored, length, direction))
    lengths.sort(key=lambda item: (not item[0], -item[1], item[2][0][1], item[2][0][0]))
    return [path for _, _, path in lengths], sum(major for major, _, _ in lengths)


def detail_area(labels):
    """The clothing and hair are eligible. Skin and background stay protected."""
    import numpy as np
    from atelier.ai.rough_blocks import LABEL_TO_BLOCK

    if labels is None:
        return None
    return np.isin(labels, [number for number, name in LABEL_TO_BLOCK.items() if name != "顔"])
