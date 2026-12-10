"""Optional ink shading for Pro: reference geometry in, actual pen strokes out."""
from __future__ import annotations

import math
import re

from atelier.ai import stroke_shapes as sh

_HATCH = re.compile(r"ハッチング|斜線で(?:影|陰影)|線で(?:影|陰影)|\bhatch(?:ed|ing)?\b")
_NO_HATCH = re.compile(r"ハッチング(?:なし|無し|不要)|影(?:なし|無し)|\b(?:no|without)\s+(?:hatch(?:ed|ing)?|shadows?)\b")


def requested(text: str) -> bool:
    """Do not introduce hatching for generic ink work or unshaded line art."""
    words = text.casefold()
    return bool(_HATCH.search(words) and not _NO_HATCH.search(words))


def plan(ref, ink, labels):
    """Draw selected dark planes in a material, not all dark pigment as shadow."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as ndi

    if labels is None:
        return []
    labels = np.asarray(labels)
    if labels.ndim != 2:
        return []
    if labels.shape != (ink.height, ink.width):
        labels = np.asarray(Image.fromarray(labels.astype("uint8")).resize(ink.size, Image.Resampling.NEAREST))
    if ref.size != ink.size:
        ref = ref.resize(ink.size, Image.Resampling.LANCZOS)
    w, h = ref.size
    unit = min(w, h)
    gray = ndi.gaussian_filter(np.asarray(ref.convert("L"), dtype=float), max(1.8, unit * .005))
    white = np.asarray(ink.convert("L")) >= 200
    dist = ndi.distance_transform_edt(white)
    native = []
    # Match luminance within its material, not relative to the full paper:
    # a dark coat is not itself a shadow. Skin/hands and backgrounds untouched.
    for key in (2, 4, 5, 6, 7, 17):
        material = labels == key
        if material.sum() < w * h * .001:
            continue
        low, mid, light = np.percentile(gray[material], [12, 42, 75])
        if light - low < 16:
            continue
        shade = material & (gray < mid) & (gray > max(4, low - 28))
        shade = ndi.binary_opening(shade,iterations=max(1, round(unit * .004)))
        safe = shade & (dist > max(2, unit * .004))
        parts, _ = ndi.label(safe)
        for k, box in enumerate(ndi.find_objects(parts), 1):
            if box is None:
                continue
            y, x = np.nonzero(parts[box] == k)
            y += box[0].start
            x += box[1].start
            if len(x) < unit * unit * .0018:
                continue
            xy=np.column_stack((x, y)).astype(float)
            c=xy.mean(0)
            vals, vec=np.linalg.eigh(np.cov(xy.T))
            u=vec[:, -1]
            # Slight diagonal relative to the long axis; long narrow folds
            # keep a shallow angle rather than cutting across their edge.
            angle=math.atan2(u[1], u[0]) + math.radians(17 if vals[1] > vals[0] * 2.5 else 31)
            u=np.array([math.cos(angle),math.sin(angle)])
            v=np.array([-u[1], u[0]])
            ac, bc = (xy - c) @ u, (xy - c) @ v
            spacing = max(5., unit * (.012 if light - low > 40 else .016))
            sample = np.arange(ac.min(), ac.max() + 1, .5)[:, None] * u
            for b in np.arange(bc.min() + spacing / 2, bc.max(), spacing):
                pos = c + sample + b * v
                px, py = pos.round().astype(int).T
                inside = (px >= 0) & (py >= 0) & (px < w) & (py < h)
                hit = (parts[py.clip(0, h - 1), px.clip(0, w - 1)] == k) & inside
                transitions = np.diff(np.r_[False, hit, False].astype(int))
                starts = np.flatnonzero(transitions == 1)
                ends = np.flatnonzero(transitions == -1)
                for a,e in zip(starts, ends):
                    if len(native) >= 256:
                        return native
                    if e - a < max(18, unit * .043):
                        continue
                    end = min(e - 3, a + round(unit * .16))
                    start = a + 3
                    if end - start < 10:
                        continue
                    shade_at = np.mean(gray[py[start:end], px[start:end]])
                    press = float(np.clip(.64 + (mid - shade_at) / 170, .64, .94))
                    points = [tuple(pos[i]) for i in (start, (start + end) // 2, end)]
                    native.append(sh.stroke("pen", (48, 47, 52), max(1.5, unit * .0026), points,
                                            "線で入れる影", w, h, low=.48, high=press))
    return native

def keep_clear(strokes, cleaned_ink):
    """Keep accepted pen shading without thickening the cleaned contours."""
    import numpy as np
    from scipy import ndimage as ndi

    if not strokes:
        return []
    # Preserve geometry and pressure of supported straight strokes, but
    # remove segments that could touch the newly strengthened contour.
    g = np.asarray(cleaned_ink.convert("L"))
    dist = ndi.distance_transform_edt(g >= 175)
    w, h = cleaned_ink.size
    out = []
    for stroke in strokes:
        a, z = np.asarray(stroke["points"])[[0, -1], :2]
        n = max(2, int(np.ceil(np.linalg.norm(z - a) * 2)) + 1)
        pts = a + np.linspace(0, 1, n)[:, None] * (z - a)
        x, y = pts.round().astype(int).T
        good = dist[y.clip(0, h - 1), x.clip(0, w - 1)] > max(2., stroke["width"] * .5 + 1.)
        d = np.diff(np.r_[False, good, False].astype(int))
        for j, k in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
            if k - j < 14:
                continue
            if j == 0 and k == n:
                out.append(stroke)
            else:
                # Keep brush type and pigment, taper both new ends.
                points = [tuple(pts[i]) for i in (j, (j + k - 1) // 2, k - 1)]
                out.append(sh.stroke(stroke["tool"], stroke["color"], stroke["width"], points, stroke["what"], w, h,
                                     low=.48, high=max(p[2] for p in stroke["points"])))
    return out
