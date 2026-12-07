"""Large compositional strokes from the color regions of the reference image."""
from __future__ import annotations

import math

from atelier.ai import stroke_shapes as sh


def composition(image):
    """Return paths ordered by the area they describe, and the largest closed shapes."""
    import numpy as np
    from PIL import Image
    from skimage.measure import find_contours
    from skimage.segmentation import felzenszwalb
    from scipy.ndimage import binary_fill_holes, label, maximum_filter

    w, h = image.size
    scale = min(1.0, 256 / max(w, h))
    gw, gh = max(2, round(w * scale)), max(2, round(h * scale))
    small = np.asarray(image.convert("RGB").resize((gw, gh), Image.Resampling.BOX))
    labels = felzenszwalb(small, scale=260, sigma=1.1, min_size=max(10, round(gw * gh * 0.0015)))
    areas = np.bincount(labels.ravel())
    used = np.zeros((gh, gw), bool)
    paths, masses = [], []
    unit = min(w, h)

    def points(boundary):
        return [(float(x * (w - 1) / (gw - 1)), float(y * (h - 1) / (gh - 1))) for y, x in boundary]

    # Keep small, visually distinct focal shapes even when the background
    # alone fills the stroke budget. Rank by local color contrast.
    min_area, max_area = gw * gh * 0.0015, gw * gh * 0.028

    def compact_regions(regions):
        counts = np.bincount(regions.ravel())
        for i in np.flatnonzero((counts >= min_area) & (counts <= max_area)):
            mask = regions == i
            yy, xx = np.nonzero(mask)
            y0, y1, x0, x1 = yy.min(), yy.max(), xx.min(), xx.max()
            if y0 == 0 or x0 == 0 or y1 == gh - 1 or x1 == gw - 1:
                continue
            height, width = y1 - y0 + 1, x1 - x0 + 1
            mask = binary_fill_holes(mask)
            area = mask.sum()
            if not (0.42 <= width / height <= 2.4 and 0.53 * width * height <= area <= max_area):
                continue
            ring = maximum_filter(mask, size=9) & ~maximum_filter(mask, size=3)
            contrast = np.abs(np.median(small[mask], axis=0) - np.median(small[ring], axis=0)).max()
            if contrast >= 35:
                yield contrast, area, mask, (x0, y0, x1, y1)

    # Group connected chromatic pixels across brightness changes before
    # considering segments that can split a subject into lit and dark faces.
    hsv = np.asarray(Image.fromarray(small).convert("HSV"))
    hue = hsv[..., 0].astype(np.int16)
    chromatic = (hsv[..., 1] >= 75) & (np.ptp(small, axis=2) >= 20)
    chromatic_regions = []
    for center in range(0, 256, 32):
        hue_distance = np.abs((hue - center + 128) % 256 - 128)
        regions, _ = label(chromatic & (hue_distance <= 42))
        chromatic_regions.extend(compact_regions(regions))
    candidates = sorted(chromatic_regions, key=lambda item: item[1], reverse=True)
    candidates.extend(sorted(compact_regions(labels), key=lambda item: item[0], reverse=True))
    focal = []
    for _contrast, area, mask, (x0, y0, x1, y1) in candidates:
        if (used & mask).sum() > area * 0.3:
            continue
        boundary = max(find_contours(mask, 0.5), key=len)
        used |= mask
        focal.append(sh.rdp(points(boundary), 0.005 * unit))
        x0, y0 = points([(y0, x0)])[0]
        x1, y1 = points([(y1, x1)])[0]
        masses.append((x0, y0, x1, y1))
        if len(focal) == 5:
            break
    used = maximum_filter(used, size=5)
    for i in np.argsort(-areas, kind="stable"):
        if areas[i] < gw * gh * 0.003:
            break
        region = labels == i
        claimed = np.zeros_like(used)
        for boundary in find_contours(region, 0.5):
            cells = np.clip(np.rint(boundary).astype(int), (0, 0), (gh - 1, gw - 1))
            marked = used[tuple(cells.T)]
            if marked.mean() > 0.75:
                continue
            # Adjacent regions share a boundary. Only draw its uncovered stretches.
            new = np.flatnonzero(~marked)
            runs = np.split(new, np.flatnonzero(np.diff(new) > 1) + 1)
            for run in runs:
                if len(run) < 5:
                    continue
                pts = points(boundary[run])
                if sum(math.dist(a, b) for a, b in zip(pts, pts[1:])) < 0.075 * unit:
                    continue
                paths.append(sh.rdp(pts, 0.009 * unit))
                claimed[tuple(cells[run].T)] = True
            if len(runs) == 1 and len(new) == len(boundary) and len(boundary) >= 12:
                if np.allclose(boundary[0], boundary[-1]):
                    lo, hi = boundary.min(axis=0), boundary.max(axis=0)
                    masses.append((lo[1] / (gw - 1) * (w - 1), lo[0] / (gh - 1) * (h - 1),
                                   hi[1] / (gw - 1) * (w - 1), hi[0] / (gh - 1) * (h - 1)))
        used |= maximum_filter(claimed, size=5)
        if len(paths) >= 24:
            break
    return paths[:24 - len(focal)] + focal, masses


def pencil(image, paths):
    w, h = image.size
    width = max(3.5, min(w, h) * 0.007)
    strokes = []
    for pts in paths:
        closed = pts[0] == pts[-1]
        smooth = sh.chaikin(pts[:-1] if closed else pts, closed=closed, times=1)
        if closed:
            smooth.append(smooth[0])
        strokes.append(sh.stroke("pencil", (65, 65, 65), width, smooth, "大きな面の境", w, h,
                                 low=0.55, high=0.86))
    return strokes


def guides(image, paths, masses):
    """Check major alignments and mark the centers of the separate masses."""
    w, h = image.size
    unit = min(w, h)
    width = max(3.5, unit * 0.006)
    lines = []
    for path in paths:
        closed = path[0] == path[-1]
        contour = sh.rdp(path, 0.006 * unit)
        smooth = sh.chaikin(contour[:-1] if closed else contour, closed=closed, times=1)
        if closed:
            smooth.append(smooth[0])
        lines.append((smooth, "面の境のアタリ"))
    for x0, y0, x1, y1 in masses[:8]:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        dx, dy = (x1 - x0) * 0.19, (y1 - y0) * 0.19
        lines.extend([([(cx - dx, cy), (cx + dx, cy)], "塊の中心"),
                      ([(cx, cy - dy), (cx, cy + dy)], "塊の中心")])
    horizon = {"readable": False}
    for path in sorted(paths, key=lambda p: abs(p[-1][0] - p[0][0]), reverse=True):
        a, b = path[0], path[-1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        if abs(dx) < 0.75 * w:
            break
        if abs(dy) > 0.18 * abs(dx) or len(sh.rdp(path, 0.018 * unit)) > 2:
            continue
        lines.append(([a, b], "地平線"))
        horizon = {"readable": True, "row": (a[1] + b[1]) / 2,
                   "tilt": math.degrees(math.atan(dy / dx))}
        break
    strokes = [sh.stroke("color_pencil", (49, 104, 176), width, pts, name, w, h,
                         low=0.67, high=0.91) for pts, name in lines if len(set(pts)) > 1]
    return strokes, horizon


def pen_reference(base, draft):
    """Preserve the source edges and reinforce only ink supported by the draft."""
    import numpy as np
    from PIL import Image
    from atelier.ai import phase_tools as pt

    detail = pt.rough_from(base).convert("L").resize(draft.size)
    source_ink = 255 - np.asarray(detail, dtype=np.float32)
    draft_ink = 255 - np.asarray(draft.convert("L"), dtype=np.float32)
    ink = source_ink + 0.22 * np.minimum(source_ink, draft_ink)
    return Image.fromarray(np.clip(255 - ink, 0, 255).round().astype(np.uint8)).convert("RGB")
