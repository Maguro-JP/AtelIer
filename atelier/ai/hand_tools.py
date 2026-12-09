"""Local pigment tools for defects located by Pro's existing hand checks."""
from __future__ import annotations


def restore_ghost_gaps(image, crop_size, rect, angle, paths):
    """Paint over measured translucent marks between intact fingers only."""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy.ndimage import distance_transform_edt

    from atelier.ai.draw_tools import paint_field

    if not paths:
        return image, None
    src = image.convert("RGB")
    a = np.asarray(src, dtype=np.int16)
    color = np.asarray(src).copy()
    allowed = np.zeros(a.shape[:2], dtype=bool)
    w, h = rect[2] - rect[0], rect[3] - rect[1]
    if min(w, h) < 1 or max(w, h) > max(src.size):
        return image, None
    cw, ch = crop_size
    side = max(cw, ch)
    lx, ly = (side - cw) // 2, (side - ch) // 2
    ox, oy = round((cw - w) / 2), round((ch - h) / 2)
    for trail, width, skin, bg in paths:
        mask448 = Image.new("L", (448, 448))
        # Narrower than a finger, so the legal strokes remain intact.
        ImageDraw.Draw(mask448).line(trail, fill=255, width=max(1, round(.36 * width)), joint="curve")
        crop = mask448.resize((side, side), Image.Resampling.NEAREST).crop((lx, ly, lx + cw, ly + ch))
        crop = crop.rotate(-angle).crop((ox, oy, ox + w, oy + h))
        mask = Image.new("L", src.size)
        mask.paste(crop, rect[:2])
        span = float(np.abs(bg - skin).sum())
        if span < 60:
            continue
        depth = np.abs(a - skin).sum(axis=-1)
        targets = (np.asarray(mask) > 0) & (depth >= .30 * span) & (depth <= .80 * span) & ~allowed
        if not targets.any():
            continue
        # Sample only nearby paint on the background side of the contrast.
        seeds = (depth > .85 * span) & (np.abs(a - bg).sum(axis=-1) < .55 * span)
        if not seeds.any():
            continue
        dist, indices = distance_transform_edt(~seeds, return_indices=True)
        targets &= dist <= max(4, w * .18)
        yy, xx = np.nonzero(targets)
        color[yy, xx] = color[indices[0, yy, xx], indices[1, yy, xx]]
        allowed |= targets
    if not allowed.any():
        return image, None
    coverage = Image.fromarray(allowed.astype("uint8") * 255)
    return paint_field(src, coverage, color), coverage


def clear_ghost_finger(image, box, angle):
    """Recheck the gap before attempting a tiny edit; never invent a usable mask."""
    import numpy as np
    from atelier.qc import hand_check

    try:
        hands = hand_check._hands()
        crop, rect, rotation = hands.best_crop(image.convert("RGB"), box, angle, return_transform=True)
        sq, points, presence = hands.landmarks(crop)
    except (ImportError, RuntimeError, OSError, ValueError):
        return image, None
    if (not np.isfinite(presence) or presence < .8 or not np.isfinite(points).all()
            or (points < 0).any() or (points >= 448).any()):
        return image, None
    a = np.asarray(sq, dtype=float)
    joints = np.clip(points[[5, 9, 13, 17]].astype(int), 0, a.shape[0] - 1)
    skin = np.median(a[joints[:, 1], joints[:, 0]], axis=0)
    paths = []
    tested = hands.count_fingers(a, points, skin, ghost_paths=paths)
    if tested["count"] != 4 or not paths:
        return image, None
    return restore_ghost_gaps(image, crop.size, rect, rotation, paths)
