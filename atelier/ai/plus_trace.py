"""Trace a generated underdrawing into ordered AtelIer brush strokes."""
from __future__ import annotations

import math
import re

from atelier.ai import figure_ink, scene_strokes, stroke_shapes


def contours(reference, *, ink=False, face_points=None):
    """Keep short, connected features at the resolution used for ink."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt, label
    from skimage.color import rgb2lab
    from skimage.feature import canny
    from skimage.morphology import skeletonize

    w, h = reference.size
    scale = min(1.0, 1024 / max(w, h))
    sw, sh = max(2, round(w * scale)), max(2, round(h * scale))
    if ink:
        # Find the centre of an existing brush mark, not both edges of it.
        paper = reference.convert("L").resize((sw, sh), Image.Resampling.LANCZOS)
        edges = np.asarray(paper) < 220
    else:
        lab = rgb2lab(np.asarray(reference.convert("RGB").resize((sw, sh), Image.Resampling.LANCZOS)))
        planes = (lab[..., 0] / 100, lab[..., 1] / 128, lab[..., 2] / 128)
        edges = np.logical_or.reduce([canny(p, sigma=1.0, low_threshold=0.025, high_threshold=0.065) for p in planes])
        # Recover faint features only within the detected face. A second
        # sensitivity pass over hair, clothing and background adds texture lines.
        pts = face_points or {}
        eyes = [pts.get(name) for name in ("left_eye", "right_eye")]
        if all(point is not None for point in eyes) and pts.get("nose") is not None:
            span = math.dist(eyes[0][:2], eyes[1][:2]) * scale
            cx, cy = (coordinate * scale for coordinate in pts["nose"][:2])
            x0, x1 = max(0, int(cx - 0.8 * span)), min(sw, math.ceil(cx + 0.8 * span))
            y0, y1 = max(0, int(cy - 0.85 * span)), min(sh, math.ceil(cy + 0.95 * span))
            if span >= 4 and x1 - x0 >= 4 and y1 - y0 >= 4:
                area = np.s_[y0:y1, x0:x1]
                faint = canny(planes[0][area], sigma=0.8, low_threshold=0.008, high_threshold=0.028)
                edges[area] |= faint & (distance_transform_edt(~edges)[area] > 1.4)
    cells, _ = label(edges, np.ones((3, 3), bool))
    sizes = np.bincount(cells.ravel())
    skeleton = skeletonize(edges & (sizes[cells] >= 4))
    paths = []
    for chain in figure_ink._chains(skeleton):
        if len(chain) < 2:
            continue
        path = [(x * (w - 1) / (sw - 1), y * (h - 1) / (sh - 1)) for y, x in chain]
        reduced = stroke_shapes.rdp(path, 0.55 / scale)
        if len(set(reduced)) > 1:
            paths.append((sum(math.dist(a, b) for a, b in zip(path, path[1:])), reduced))
    paths.sort(key=lambda part: -part[0])
    return [path for _, path in paths]


def composition(reference):
    paths, masses, ground = scene_strokes.composition(reference)
    if not paths:
        paths = contours(reference)[:8]
    return paths, masses, ground


def construction_strokes(reference, layout, phase):
    paths, masses, ground = layout
    if phase == "rough":
        return scene_strokes.pencil(reference, paths, ground)
    # Use the same positions as the sketch, with axes for the enclosed masses.
    return scene_strokes.guides(reference, paths, masses, ground)[0]


def strokes(reference, paths, phase, tool):
    w, h = reference.size
    unit = min(w, h)
    ink = []
    for path in paths:
        length = sum(math.dist(a, b) for a, b in zip(path, path[1:]))
        width = max(1.25, min(3.6, unit * (0.004 if length > unit * 0.12 else 0.0025)))
        points = scene_strokes._drawing_order(path, closed=path[0] == path[-1])
        ink.append(stroke_shapes.stroke(tool, (25, 25, 25), width, points, "下絵の線",
                                        w, h, low=0.69, high=0.98))
    # Work from the upper shapes down. Within a local group keep the
    # existing long-first order, completing each path before lifting the pen.
    band = max(8, h * 0.08)
    ink.sort(key=lambda stroke: int(stroke["points"][0][1] / band))
    return ink


def raised_side(prompt):
    match = re.search(r"\b(?:rais\w*|lift\w*|hold\w*)\b[^,.]{0,28}\b(right|left)[ _](?:arm|hand)\b"
                      r"|\b(right|left)[ _](?:arm|hand)[ _](?:up|raised)\b", prompt, re.I)
    if match:
        return (match[1] or match[2]).lower()
    match = re.search(r"(右|左)(?:手|腕)(?:を)?(?:上げ|挙げ)", prompt)
    return {"右": "right", "左": "left"}[match[1]] if match else None


def pose_result(side, points):
    if not side:
        return None
    wrist = points.get(f"{side}_wrist")
    shoulder = points.get(f"{side}_shoulder")
    if wrist is None or shoulder is None:
        return "unverified"
    if wrist[1] < shoulder[1]:
        return "matched"
    elbow = points.get(f"{side}_elbow")
    # A palm can be raised in front of the chest with its wrist below the
    # shoulder. Body landmarks alone cannot resolve that case.
    if elbow is not None:
        dx, dy = wrist[0] - elbow[0], wrist[1] - elbow[1]
        if dy > abs(dx):
            return "mismatch"
    return "unverified"


def requested_counts(prompt):
    """Extract explicit quantities without guessing counts from articles or tags."""
    words = {"one": 1, "two": 2, "three": 3, "four": 4}
    matches = re.findall(r"\b(one|two|three|four|[1-9])\s+([a-z][a-z -]*?)(?=\s+and\s+|[,.;]|$)",
                         prompt.lower())
    return [(name.strip(), words[number] if number in words else int(number)) for number, name in matches]


def object_counts(image, requested):
    """Use an available open-vocabulary detector. Missing support stays unverified."""
    import os
    import tempfile

    if os.environ.get("ATELIER_CHECK") == "off":
        return {}
    try:
        from atelier.files.paths import use_tools_gen

        use_tools_gen()
        import pieces

        if not pieces.ready():
            return {}
        names = list(dict.fromkeys(name for name, _ in requested))
        with tempfile.TemporaryDirectory() as directory:
            from pathlib import Path

            path = Path(directory) / "source.png"
            image.save(path)
            hits = pieces.detect(str(path), names)
        return {name: len(pieces.clusters([box for label, _, box in hits if label == name])) for name in names}
    except Exception:
        return {}
