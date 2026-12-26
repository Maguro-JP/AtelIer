"""Large compositional strokes from the color regions of the reference image."""
from __future__ import annotations

import math

from atelier.person import eye_strokes
from atelier.person import hair_strokes
from atelier.ai import stroke_shapes as sh


def _scene_planes(rgb):
    """Find large silhouettes only when the upper and lower palettes separate."""
    import numpy as np
    from scipy.ndimage import binary_dilation, binary_fill_holes, gaussian_filter, label
    from skimage.color import rgb2lab
    from skimage.measure import find_contours

    h, w = rgb.shape[:2]
    lab = gaussian_filter(rgb2lab(rgb), (2, 2, 0))
    band = max(1, h // 5)
    upper = np.median(lab[:band].reshape(-1, 3), axis=0)
    lower = np.median(lab[-band:].reshape(-1, 3), axis=0)
    direction = lower[1:] - upper[1:]
    distance = np.linalg.norm(direction)
    if distance < 22:
        return [], []
    toward_lower = (lab[..., 1:] - upper[1:]) @ direction / distance**2

    groups, _ = label(toward_lower > 0.57)
    counts = np.bincount(groups.ravel())
    # An elevated bank can enter from the side while the foreground bank
    # enters from below. Require contact with the frame and large area.
    border = np.unique(np.concatenate((groups[-1], groups[:, 0], groups[:, -1])))
    ground = np.isin(groups, [i for i in border if i and counts[i] >= 0.05 * w * h])
    ground = binary_fill_holes(ground)
    if ground[-band:].mean() < 0.42 or ground[:band].mean() > 0.40:
        return [], []

    ground_edges = [p for p in find_contours(ground, 0.5) if len(p) >= 0.38 * w]
    # Outside the lower palette, keep only the largest independently bright
    # masses. Smaller variations inside them are deferred until line art.
    bright = ((lab[..., 0] > upper[0] + 9) & (toward_lower > 0.12)
              & (toward_lower < 0.55) & ~ground)
    groups, _ = label(bright)
    counts = np.bincount(groups.ravel())
    bright_edges = []
    near_ground = binary_dilation(ground, iterations=4)
    for i in sorted(range(1, len(counts)), key=lambda i: counts[i], reverse=True)[:3]:
        if counts[i] >= 0.024 * w * h:
            mask = binary_fill_holes(groups == i)
            for path in find_contours(mask, 0.5):
                cells = np.rint(path).astype(int)
                clear = np.flatnonzero(~near_ground[tuple(cells.T)])
                runs = np.split(clear, np.flatnonzero(np.diff(clear) > 1) + 1)
                bright_edges.extend(path[run] for run in runs if len(run) >= 0.35 * w)
    return sorted(ground_edges, key=len, reverse=True)[:3], sorted(bright_edges, key=len, reverse=True)[:3]


def _compact_regions(rgb, regions):
    import numpy as np
    from scipy.ndimage import binary_fill_holes, maximum_filter

    gh, gw = rgb.shape[:2]
    min_area, max_area = gw * gh * 0.0015, gw * gh * 0.028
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
        contrast = np.abs(np.median(rgb[mask], axis=0) - np.median(rgb[ring], axis=0)).max()
        if contrast >= 35:
            yield contrast, area, mask, (x0, y0, x1, y1)


def _chromatic_regions(rgb):
    import numpy as np
    from PIL import Image
    from scipy.ndimage import label

    # Group connected chromatic pixels across brightness changes before
    # considering segments that can split a subject into lit and dark faces.
    hsv = np.asarray(Image.fromarray(rgb).convert("HSV"))
    hue = hsv[..., 0].astype(np.int16)
    chromatic = (hsv[..., 1] >= 75) & (np.ptp(rgb, axis=2) >= 20)
    chromatic_regions = []
    for center in range(0, 256, 32):
        hue_distance = np.abs((hue - center + 128) % 256 - 128)
        regions, _ = label(chromatic & (hue_distance <= 42))
        chromatic_regions.extend(_compact_regions(rgb, regions))
    return chromatic_regions


def _foreground_edges(rgb):
    """Find foreground surfaces that narrow into the scene."""
    import numpy as np
    from scipy.ndimage import binary_fill_holes, gaussian_filter
    from skimage.measure import find_contours
    from skimage.segmentation import felzenszwalb

    h, w = rgb.shape[:2]
    labels = felzenszwalb(rgb, scale=75, sigma=1.1, min_size=max(10, round(w * h * 0.0013)))
    floor = labels[-1]
    candidates = []
    for i in np.unique(floor):
        width = int((floor == i).sum())
        if not 0.15 * w <= width <= 0.75 * w:
            continue
        mask = labels == i
        rows = mask.sum(axis=1)
        upper = np.flatnonzero(rows)[0]
        height = h - upper
        if not 0.14 * h <= height <= 0.46 * h:
            continue
        if np.median(rows[upper:upper + height // 2]) > 0.7 * width:
            continue
        surface = binary_fill_holes(mask)
        outline = gaussian_filter(surface.astype(float), 1.25)
        for path in find_contours(outline, 0.5):
            if len(path) >= 0.4 * w:
                candidates.append(path)
    return sorted(candidates, key=len, reverse=True)[:2]


def composition(image, *, detail=False):
    """Return drawing paths, enclosed masses, and the number of leading ground edges."""
    import numpy as np
    from PIL import Image
    from skimage.measure import find_contours
    from skimage.segmentation import felzenszwalb
    from scipy.ndimage import maximum_filter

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

    chromatic_regions = _chromatic_regions(small)
    candidates = sorted(chromatic_regions, key=lambda item: item[1], reverse=True)
    candidates.extend(sorted(_compact_regions(small, labels), key=lambda item: item[0], reverse=True))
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
    ground, bright = _scene_planes(small)
    focal_margin = maximum_filter(used, size=5)

    def visible_edges(edges):
        for edge in edges:
            cells = np.rint(edge).astype(int)
            visible = np.flatnonzero(~focal_margin[tuple(cells.T)])
            runs = np.split(visible, np.flatnonzero(np.diff(visible) > 1) + 1)
            yield from (edge[run] for run in runs if len(run) >= 0.18 * gw)

    ground, bright = list(visible_edges(ground)), list(visible_edges(bright))
    foreground = list(visible_edges(_foreground_edges(small)))
    floor_paths = [sh.rdp(points(p), 0.007 * unit) for p in foreground]
    planes = [sh.rdp(points(p), 0.012 * unit) for p in ground + bright] if ground else []
    if ground and not detail:
        return planes + focal + floor_paths, masses, len(ground)
    # Claim the planned silhouettes before finding smaller boundaries.
    for path in ground + bright + foreground:
        cells = np.rint(path).astype(int)
        used[tuple(cells.T)] = True
    used = maximum_filter(used, size=9 if ground else 5)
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
    if ground:
        return planes + focal + floor_paths + paths[:12], masses, len(ground)
    return paths[:24 - len(focal) - len(floor_paths)] + focal + floor_paths, masses, 0


MAIN_NEAR = 0.02     # 構図の大きな形の境目とみる、境目からの距離（割合、短い辺。境目は縮めた絵で測り、角を落としてあるので数画素ずれる。私の推測）
MAIN_SHARE = 0.5     # 点のこの割合より多くが大きな形の境目に乗る線を、主の線とみる（私の推測）
MAIN_LONG = 0.4      # 端から端の広がりがこれより大きい線（割合、短い辺）は、大きな形の境目に乗らなくても主の線とみる（柱・天井の角・棚板。私の推測）


def main_first(paths, major, structure, size):
    """元絵からなぞった線（paths。前から major 本が長い線）を、構図の大きな形（structure。composition の道）の輪郭から先に並べ、
    その本数と一緒に返す。長さだけで主の線を決めると、部屋の小物や布のひだまで外の輪郭と同じ太さになり、何が大きな形か読めない"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy.ndimage import distance_transform_edt

    w, h = size
    sheet = Image.new("L", (w, h), 0)
    pen = ImageDraw.Draw(sheet)
    for path in structure:
        if len(path) >= 2:
            pen.line([tuple(p[:2]) for p in path], fill=255, width=1)
    marks = np.asarray(sheet) > 0
    unit = min(w, h)
    near = distance_transform_edt(~marks) <= MAIN_NEAR * unit if marks.any() else marks
    main, fine = [], []
    for path in paths[:major]:
        dots = np.asarray(sh.densify([tuple(p[:2]) for p in path], 1.0))
        x, y = np.rint(dots).astype(int).T
        reach = math.hypot(*np.ptp(dots, axis=0))   # 広がり。道のりで見ると、小さな箱の一周が柱と同じ長さになる
        on = near[y.clip(0, h - 1), x.clip(0, w - 1)].mean() > MAIN_SHARE
        (main if on or reach >= MAIN_LONG * unit else fine).append(path)
    if not main:   # 大きな形が読めない絵は、長さで決めた主の線のまま
        return list(paths), major
    return main + fine + list(paths[major:]), len(main)


FAINT_SIGMA = 2.0    # 薄い境目を測るぼかしの幅（画素。薄い色の差は、紙の目やノイズに埋もれるので広めにならす。私の推測）
FAINT_LOW, FAINT_HIGH = 0.012, 0.03   # 薄い境目の強さ（0〜1 の色の差。trace_lines の EDGE_LOW・EDGE_HIGH より弱い段まで見る。私の推測）
FAINT_LEAST = 0.15   # 足す薄い境目の長さの下限（割合、短い辺。0.1 では、部屋の床の影と布のむらが短い線になった。私の推測）


def faint_borders(reference, paths, structure):
    """かすんだ遠い山の稜線のような、色の差が薄くて trace_lines が線とみない境目を、元の絵の画素の上でなぞった道。
    薄い境目を絵全体で拾うと壁の濃淡や雲のむらまで線になるので、大きな色の塊の境目（structure。composition の道）に沿う所だけを見る。
    structure は縮めた絵の粗い道なので、それ自体は引かず、近くにある元の絵の境目を引く。引いた線（paths）のそばは足さない"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy.ndimage import binary_dilation, distance_transform_edt
    from skimage.feature import canny
    from skimage.morphology import skeletonize

    from atelier.ai import figure_ink, trace_lines

    w, h = reference.size
    unit = min(w, h)

    def away(lines):
        sheet = Image.new("L", (w, h), 0)
        pen = ImageDraw.Draw(sheet)
        for line in lines:
            if len(line) >= 2:
                pen.line([tuple(p[:2]) for p in line], fill=255, width=1)
        marks = np.asarray(sheet) > 0
        return distance_transform_edt(~marks) if marks.any() else np.full((h, w), np.inf)

    rgb = np.asarray(reference.convert("RGB"), np.float32) / 255.0
    edges = np.logical_or.reduce([canny(rgb[..., c], sigma=FAINT_SIGMA, low_threshold=FAINT_LOW, high_threshold=FAINT_HIGH)
                                  for c in range(3)])
    # 赤・緑・青の境目は 1〜2 画素ずれて梯子になり、稜線が短く切れるので、太らせて 1 本の芯にする（薄い所は線がまばらで、隣の線とはくっつかない）
    edges = figure_ink._prune_spurs(skeletonize(binary_dilation(edges, np.ones((3, 3), bool))), trace_lines.SPUR * unit)
    edges &= away(paths) > trace_lines.MISSED_TOUCH
    along = away(structure) <= MAIN_NEAR * unit
    chains = []
    for c in figure_ink._chains(edges):
        y, x = np.asarray(c).T
        if len(c) >= 2 and along[y, x].mean() > MAIN_SHARE:   # 線ごとに選ぶ（粗い道が離れた所で稜線を切ると、点々の線になる）
            chains.append([(float(x), float(y)) for y, x in figure_ink._smooth(c, trace_lines.SMOOTH)])
    linked = trace_lines._link(chains, trace_lines.LINK_GAP * unit)
    least = FAINT_LEAST * unit
    kept = trace_lines._trim_doubles([p for p in trace_lines._cut_light(reference, linked, scene=True)
                                      if sum(math.dist(a, b) for a, b in zip(p, p[1:])) >= least], (w, h), shortest=least)
    return [trace_lines.fit(p) for p in kept]


def _drawing_order(points, *, closed):
    """Start at the upper end, or at the left end of a nearly level line."""
    if closed:
        start = min(range(len(points)), key=lambda i: (points[i][1], points[i][0]))
        return points[start:] + points[:start] + [points[start]]
    a, b = points[0], points[-1]
    nearly_level = 2 * abs(a[1] - b[1]) < abs(a[0] - b[0])
    axis = 0 if nearly_level else 1
    return points[::-1] if (b[axis], b[1 - axis]) < (a[axis], a[1 - axis]) else points


def pencil(image, paths, ground_count):
    w, h = image.size
    width = max(3.5, min(w, h) * 0.007)
    strokes = []
    for i, pts in enumerate(paths):
        closed = pts[0] == pts[-1]
        smooth = sh.chaikin(pts[:-1] if closed else pts, closed=closed, times=1)
        smooth = _drawing_order(smooth, closed=closed)
        ground = i < ground_count
        strokes.append(sh.stroke("pencil", (65, 65, 65), width, smooth,
                                 "地面の大きな境" if ground else "大きな面の境", w, h,
                                 low=0.55, high=0.90 if ground else 0.76))
    return strokes


def guides(image, paths, masses, ground_count):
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
        # The visible rough already establishes the broad silhouettes.
        # Check short stretches at separated locations on those silhouettes.
        xs, ys = zip(*smooth)
        span = max(max(xs) - min(xs), max(ys) - min(ys))
        if ground_count and span > 0.35 * unit:
            samples = sh.densify(smooth, max(1, 0.015 * unit))
            radius = max(1, min(len(samples) // 10, 5))
            for fraction in (0.15, 0.50, 0.85):
                i = round(fraction * (len(samples) - 1))
                lines.append((samples[max(0, i - radius):i + radius + 1], "面の境のアタリ"))
        else:
            lines.append((smooth, "面の境のアタリ"))
    for x0, y0, x1, y1 in masses[:8]:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        dx, dy = (x1 - x0) * 0.19, (y1 - y0) * 0.19
        lines.extend([([(cx - dx, cy), (cx + dx, cy)], "塊の中心"),
                      ([(cx, cy - dy), (cx, cy + dy)], "塊の中心")])
    horizon = {"readable": False}
    slope = None
    reference_edges = paths[:ground_count] if ground_count else paths
    for path in sorted(reference_edges, key=lambda p: abs(p[-1][0] - p[0][0]), reverse=True):
        a, b = sorted((path[0], path[-1]))
        dx, dy = b[0] - a[0], b[1] - a[1]
        if dx < 0.75 * w:
            break
        tilt = math.degrees(math.atan2(dy, dx))
        straight = len(sh.rdp(path, 0.018 * unit)) == 2
        if abs(dy) <= 0.18 * dx and straight:
            lines.append(([a, b], "地平線"))
            horizon = {"readable": True, "row": (a[1] + b[1]) / 2, "tilt": tilt}
            break
        if slope is None and ground_count and abs(dy) > 0.18 * dx:
            # Mark the measured rise/run between reference points, even if
            # the terrain between them is curved. Keep it off the pen layer.
            slope = (a, b, tilt)
    if slope is not None:
        a, b, tilt = slope
        # Two short marks indicate direction without cutting through the drawing.
        dx, dy = b[0] - a[0], b[1] - a[1]
        for start, stop in ((0.07, 0.17), (0.83, 0.93)):
            marks = [(a[0] + t * dx, a[1] + t * dy + 0.025 * unit) for t in (start, stop)]
            lines.append((marks, "斜面の向き"))
        horizon["slope"] = {"tilt": tilt, "ends": [a, b]}
    strokes = [sh.stroke("color_pencil", (49, 104, 176), width, pts, name, w, h,
                         low=0.67, high=0.91) for pts, name in lines if len(set(pts)) > 1]
    return strokes, horizon


MINOR_WIDTH = 1.8   # 補足の線の太さの下限（画素。私の推測）
CORNER_KEEP = 2.0   # 線画・清書の線が、なぞる道の角から離れてよい距離（画素）。長い辺の角を辺の 1/4 で落とすと、部屋の隅や家具の角が
                    # 斜めに切れて元絵の線から 6 画素より離れ、目安の線の見張り（ink_source）も下描きをなぞったとみて止まった（私の推測）
CLOSE_WIDTH = 1.25  # 目と口の中の線（trace_lines.ClosePath）の太さ（画素。832 画素の絵で。私の推測）

# 清書の G ペン。G ペンは筆圧でペン先が開いて太くなる（docs/knowledge/tech/2026-12-12-gpen-line.md）。前の清書は線画の道を
# 線画より太い 1 つの太さで引き直すだけで、内側の細い線まで外の輪郭と同じ黒い太線になり、線画のガタつきもそのまま太って
# 「線を太くしただけで汚い」線になった。太さは道具の実物の寸法（mm、tool_motion）から決め、外の輪郭 > 中の長い線 > 細部の順にする
GPEN_OUTER_MM = 1.2    # 外の輪郭の一番太い所（筆圧 1、重なりの所の太り）。0.8 mm では線画の細いペン（2.5 画素）と同じ太さに
                       # 見え、「線画を太くしただけ」と言われた（実寸の人物 2 枚で清書の太さの中央値が線画の 1.13〜1.17 倍）（私の推測）
GPEN_INNER_MM = 0.8    # 中の長い線（髪の束・服の境）の一番太い所（私の推測）
GPEN_DETAIL_MM = 0.5   # 細部（目・口・しわ・短い線）の一番太い所（私の推測）
GPEN_EYE_MM = (0.8, 0.55)   # 目の上まぶた・まつ毛の太さの元（前の外の輪郭・中の線の太さ。目の線の形は eye_strokes が決める）
# 小さい絵で実物の太さが細すぎるときの下限（画素）。段ごとに分け、小さい絵でも外の輪郭 > 中の線 > 細部の順を崩さない（私の推測）
GPEN_FLOOR = {"outer": 2.4, "inner": 1.9, "detail": 1.5}
# 清書の道具の使い分け（2026-12-13、利用者の指摘「清書って全部の線を太くすれば良いわけじゃ無い。細い線でも良い。普通の細ペンも
# 使って良い」）。外の輪郭と中の長い線（手前の物の形・服の大きい境）は G ペンで入り抜きを付けて太めに、細部（顔の中・服のしわ・
# 短い線）と髪の流れは細いペン（pen）で、筆圧で変わらない細い線にする。細いペンの線は入り抜きで細らないので、短い線も切れ端にならない
FINE_TIERS = ("detail", "hair")   # 細いペンで引く線の段
FINE_SCALE = {"detail": 1.0, "hair": 0.8}   # 細いペンの線の太さ（細部は G ペンの細部の太さのまま、髪の流れは中の線の 0.8 倍。私の推測）
FOLD_SHARE = 0.6       # 折り返しの所の線の太さの上限（両側の線の間の倍）。両側の線の間に 4 割の白を残す（私の推測）
ROOM_SHARE = 0.35      # 外の輪郭が、向かい合う外の輪郭との間に取ってよい太さ（間の倍）。線は間の両側から半分ずつ入るので、間の 6 割 5 分が白く残る（私の推測）
ROOM_LEAST = 2.0       # それで細くする下限（画素。線画のペンの細さほど。線が合流する所で切れて見えない。私の推測）
ROOM_COS = 0.5         # 進む向きの差が 60 度より小さい（逆向きも）2 点を、並んで走る線とみる（私の推測）
FOLD_COS = -0.5        # 向きの差が 120 度より大きい（cos がこれより小さい）2 点を、折り返しの両側とみる。直角の角（90 度）は細くしない（私の推測）
GPEN_LOW = 0.15        # 入り抜きの一番細い所の筆圧（Gペンの筆の min_size より上。私の推測）
GPEN_TIP_PX = 0.7      # 入り抜きの先の一番細い太さ（画素）。これより細いと縁の薄い画素だけになり、線が途切れて点に見えた（私の推測）
GPEN_LOOP_LOW = 0.7    # 閉じた輪（目・ボタン）のつなぎ目の筆圧。輪のつなぎ目で切れて見えないよう細くしすぎない（私の推測）
GPEN_JOINT = 0.85     # ほかの線につながる端の筆圧。つながる所で細くすると、線と線の継ぎ目が欠けて見えた（私の推測）
GPEN_IN = 3.0          # 入りの長さ（一番太い所の太さの何倍か）。入りは速く太くなる（私の推測）
GPEN_OUT = 5.0         # 抜きの長さ（同じ）。抜きは払って長く細くなる（私の推測）
GPEN_SMOOTH = 3.0      # 道をならす幅（画素、道のりに沿ったぼかしの σ）。1 画素の段とガタつきを消す（私の推測）
GPEN_KEEP = 1.2        # ならした道が線画の道から離れてよい距離の上限（画素）。清書は線画の線を 1 本ずつ忠実になぞる
GPEN_BODY = (0.7, 0.16)   # 線の胴の筆圧（両端の間の一番細い所と、真ん中の膨らみ）。胴を一番太い所より細くし、重なりの所だけを太らせる（私の推測）
GPEN_SWELL = 0.3       # 重なりの所（ほかの線の端が触れる所）で足す筆圧。G ペンは線が合わさる所で筆圧が掛かりインクが溜まる（私の推測）
GPEN_SWELL_REACH = 2.5  # 太らせる範囲（その線の太さの何倍の距離か）（私の推測）
CLOSE_POWER = 0.7      # 小さく写った顔の周りで線を細くする割合（close_up の大きさの比の何乗か）。比のまま（1 乗）では 1 画素を切り、線が灰色に薄れる（私の推測）
CLOSE_REACH = (1.3, 2.5)   # 細くする広さ（2 つの目の間の倍）。内側まで一番細く、外側で元の太さに戻る。前髪まで入り、頭の外の縁と肩では体の線の太さへ戻る（私の推測）
CLOSE_BOLD = 0.6       # 清書の上まぶたと G ペンの線（顔・髪・服の形の輪郭）の細り方（割合の何乗か）。ほかの線と同じだけ細くすると、全身を見たとき顔だけが薄く抜けた（私の推測）
CLOSE_LEAST = 1.0      # 細くした線の下限（画素）。これより細いと縁の薄い画素だけになり、途切れて見える（私の推測）
# 入り抜きと強弱（2026-12-13、利用者の指摘「線画のクオリティが低すぎる」「全然魅力が見せれてない」）。実寸の剣士の絵で、清書の
# 細いペンの線（105 本、全体の 6 割）が筆圧一定で両端まで同じ太さの管になり、開いた線のうち入り抜きのある線は 16% だった。
# 線画の鉛筆も全部が 1.8 画素の 1 つの太さで、紙の目で点線に割れた。人のペン入れは、離れた端を払って細くし、外の輪郭を太く、
# 内側を細く引く。短い細いペンの線は前のまま一定の筆圧にする（入り抜きで細ると浮いた切れ端に見えた。decisions.md 2026-12-13）
FINE_TAPER = 4.0       # 細いペンの線で、長さが太さのこの倍より長い物だけ、離れた端に入り抜きを付ける（私の推測）
FINE_LOW = 0.35        # 細いペンの抜きの一番細い所の筆圧（ペンの筆の min_size 0.15 より上。私の推測）
FINE_BODY = (0.92, 0.08)   # 細いペンの胴の筆圧（ほぼ一定で、真ん中を少しだけ太く。私の推測）
PENCIL_MM = {"outer": 0.5, "inner": 0.4, "minor": 0.3}   # 線画の鉛筆の太さ（実物の芯 0.3〜0.5 mm。私の推測）
PENCIL_FLOOR = {"outer": 2.4, "inner": 2.0, "minor": MINOR_WIDTH}   # 小さい絵での下限（画素。紙の目で割れない太さ。私の推測）
PENCIL_BODY = (0.86, 0.1)  # 鉛筆の線の胴の筆圧（私の推測）
PENCIL_LOW = 0.3       # 鉛筆の離れた端の筆圧（私の推測）
PENCIL_TIP_PX = 1.4    # 鉛筆の抜きの先の一番細い太さ（画素）。0.7 では紙の目で先が 6 画素以下の点に割れた（384 画素の絵で 3 つ、1.2 では 512 画素の狐の子で 7 つ。私の推測）
# 外の輪郭の G ペンの強弱（2026-12-13、利用者の指摘「外の輪郭を描く G ペンの太さが一様で、重く見える」）。前の外の輪郭は
# 胴の筆圧が 0.7〜0.86 でほぼ一定、両端もほかの線につながるので細らず、実寸の剣士の絵で太さの 90 分位 ÷ 10 分位が 1.41 の
# 一様に太い線だった。人の G ペンは、曲がり角と重なりの手前で筆圧が掛かって太く、まっすぐ伸びる所は速く引いて細く、
# 影になる側（光と反対を向く縁）を太く引いて形の厚みを出す。線の数・位置は変えず、筆圧だけを変える
OUTER_STRETCH = 0.46   # まっすぐ伸びる所（曲がり 0、光の側）の胴の筆圧（私の推測）
OUTER_CURVE = 0.38     # 曲がり角で足す筆圧（私の推測）
OUTER_SHADE = 0.32     # 影の側（縁の外向きが光と反対）で足す筆圧（私の推測）
OUTER_BEND_R = 2.5     # 曲がりの半径がその線の太さのこの倍より小さい所を、曲がり角として一番太くする（私の推測）
OUTER_DARK = 40.0      # 元の絵で、縁のすぐ内側が奥より明るさでこれだけ暗い所を、影の側として一番太くする（0〜255。私の推測）
OUTER_TEE = 0.35       # ほかの線の途中に突き当たる端（T の字）の筆圧。突き当たる先の線が継ぎ目を覆うので、人は抜いて入れる（私の推測）


def gpen_pressure(s, length, peak, *, closed, joint_in=False, joint_out=False, low=GPEN_LOW, body=GPEN_BODY, joint=GPEN_JOINT):
    """G ペンの筆圧（0〜1）。s は道のり、length は線の長さ、peak は一番太い所の太さ（画素）。
    入りは GPEN_IN×peak、抜きは GPEN_OUT×peak の長さでなめらかに太く・細くなり（短い線は長さの 3 割まで）、
    その間はほぼ一定の太さに真ん中で少し膨らむ。前の pressure_at は線の全長で正弦の山を作るので、長い線は
    真ん中だけが太くどこも同じ形にならず、短い閉じた線は入り抜きが無かった。joint_in・joint_out は、その端が
    ほかの線につながる（離れた端ではない）こと。つながる端は細くしない"""
    if length <= 0:
        return 1.0
    low = GPEN_LOOP_LOW if closed else low
    low_in = joint if joint_in else low
    low_out = joint if joint_out else low
    lin = min(0.3 * length, GPEN_IN * peak)
    lout = min(0.35 * length, GPEN_OUT * peak)

    def smooth(t):
        t = min(1.0, max(0.0, t))
        return t * t * (3 - 2 * t)
    rise = smooth(s / lin) if lin > 0 else 1.0
    fall = smooth((length - s) / lout) if lout > 0 else 1.0
    body = body[0] + body[1] * math.sin(math.pi * min(1.0, max(0.0, s / length)))
    return round(min(low_in + (body - low_in) * rise, low_out + (body - low_out) * fall), 3)


def gpen_smooth(points, *, closed):
    """線画の道を、1 画素の段とガタつきを消した 1 本の迷いの無い道にする。道のりに沿ってぼかし（σ = GPEN_SMOOTH）、
    元の道から GPEN_KEEP 画素より離れた所は、その距離まで戻す（清書は線画の形から離れない）。端の点は動かさない"""
    import numpy as np
    from scipy.ndimage import gaussian_filter1d
    pts = np.asarray(points, np.float64)
    if len(pts) < 4:
        return [tuple(p) for p in points]
    seg = np.hypot(*np.diff(pts, axis=0).T)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    if arc[-1] < 4:
        return [tuple(p) for p in points]
    s = np.linspace(0.0, arc[-1], max(4, int(math.ceil(arc[-1])) + 1))   # 1 画素おきに並べ直す
    r = np.stack([np.interp(s, arc, pts[:, 0]), np.interp(s, arc, pts[:, 1])], 1)
    mode = "wrap" if closed else "nearest"
    body = r[:-1] if closed else r
    sm = np.stack([gaussian_filter1d(body[:, k], GPEN_SMOOTH, mode=mode) for k in (0, 1)], 1)
    if closed:
        sm = np.vstack([sm, sm[:1]])
    d = sm - r
    far = np.hypot(*d.T)
    over = far > GPEN_KEEP
    sm[over] = r[over] + d[over] * (GPEN_KEEP / far[over])[:, None]
    if not closed:
        sm[0], sm[-1] = r[0], r[-1]
    return [(float(x), float(y)) for x, y in sm]


def _outer_contour(paths, size, *, with_shape=False):
    """道ごとに、絵の外の輪郭（線で囲んだ形の一番外の縁）に乗る線か。線を太らせて穴を埋めた形の縁の近くに、
    点の半分以上がある線を外の輪郭とみる"""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy.ndimage import binary_dilation, binary_fill_holes, distance_transform_edt
    w, h = size
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    for path in paths:
        if len(path) > 1:
            d.line([tuple(p) for p in path], fill=255, width=1)
    m = np.asarray(im) > 0
    reach = max(2, int(round(min(w, h) * 0.004)))
    shape = binary_fill_holes(binary_dilation(m, iterations=reach))
    edge = distance_transform_edt(shape) <= 1.0
    near = distance_transform_edt(~edge) <= reach + 2
    out = []
    for path in paths:
        xs = np.clip(np.rint([p[0] for p in path]).astype(int), 0, w - 1)
        ys = np.clip(np.rint([p[1] for p in path]).astype(int), 0, h - 1)
        out.append(bool(len(path) > 1 and near[ys, xs].mean() >= 0.5))
    return (out, shape) if with_shape else out


def _tee_ends(paths, reach):
    """道ごとに (始めの端, 終わりの端) が、ほかの線の途中（その線の端から reach の 2 倍より離れた所）に突き当たるか"""
    import numpy as np
    from scipy.spatial import cKDTree
    pts, owner, mid = [], [], []
    for i, path in enumerate(paths):
        arc = np.concatenate([[0.0], np.cumsum([math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:])])]) if len(path) > 1 else np.zeros(1)
        closed = len(path) > 1 and tuple(path[0][:2]) == tuple(path[-1][:2])
        for p, a in zip(path, arc):
            pts.append(p[:2])
            owner.append(i)
            mid.append(closed or min(a, arc[-1] - a) > 2 * reach)
    if not pts:
        return []
    tree = cKDTree(np.asarray(pts, np.float64))
    owner, mid = np.asarray(owner), np.asarray(mid)
    out = []
    for i, path in enumerate(paths):
        ends = []
        for p in (path[0], path[-1]):
            near = [k for k in tree.query_ball_point(p[:2], reach) if owner[k] != i]
            ends.append(bool(near) and bool(mid[near].all()))
        out.append(tuple(ends))
    return out


def _outer_weight(xy, width, shape, light, lum=None):
    """外の輪郭の線の、点ごとの胴の筆圧（0〜1）。曲がり角で太く、まっすぐ伸びる所で細く、影の側の縁で太い。
    shape は線で囲んだ形（真偽の配列）、light は光の来る向き（light_steps.light_or_assumed の dx・dy）。
    lum（元の絵の明るさ、shape と同じ大きさ）があれば、縁のすぐ内側が奥より暗い所（絵の影が縁に落ちている所）も影の側とみる。
    光の向きだけでは、上下の明るさの差（髪と脚の色の差）に引かれて左右の影が読めなかった"""
    import numpy as np
    from scipy.ndimage import distance_transform_edt, gaussian_filter, gaussian_filter1d
    a = np.asarray(xy, np.float64)
    n = len(a)
    if n < 3:
        return np.full(n, OUTER_STRETCH + OUTER_CURVE)
    seg = np.hypot(*np.diff(a, axis=0).T)
    ds = max(float(np.median(seg)), 1e-3)
    sig = max(1.0, 0.6 * width / ds)
    sm = np.stack([gaussian_filter1d(a[:, k], sig, mode="nearest") for k in (0, 1)], 1)
    tx, ty = np.gradient(sm[:, 0]), np.gradient(sm[:, 1])
    theta = np.unwrap(np.arctan2(ty, tx))
    kappa = np.abs(np.gradient(theta)) / ds
    kappa = gaussian_filter1d(kappa, sig, mode="nearest")
    t = np.clip(kappa * OUTER_BEND_R * width, 0.0, 1.0)
    bend = t * t * (3 - 2 * t)
    shade = np.zeros(n)
    if shape is not None and shape.any():
        # 形の外向き: 形の内側の距離の勾配の逆向き（縁を少しぼかして向きをならす）
        inside = gaussian_filter(distance_transform_edt(shape) - distance_transform_edt(~shape), max(2.0, width))
        gy, gx = np.gradient(inside)
        h, w = shape.shape
        xs = np.clip(np.rint(a[:, 0]).astype(int), 0, w - 1)
        ys = np.clip(np.rint(a[:, 1]).astype(int), 0, h - 1)
        nx, ny = -gx[ys, xs], -gy[ys, xs]
        norm = np.hypot(nx, ny) + 1e-9
        lx, ly = float(light.get("dx", -1.0)), float(light.get("dy", -1.0))
        ln = math.hypot(lx, ly)
        if ln < 1e-6:
            lx, ly, ln = -1.0, -1.0, math.sqrt(2.0)
        facing = (nx * lx + ny * ly) / norm / ln   # 1 なら光の方を向く縁、-1 なら光と反対（影の側）
        u = np.clip(-facing / 0.7, 0.0, 1.0)
        u = u * u * (3 - 2 * u)
        if lum is not None:
            ux, uy = nx / norm, ny / norm
            near_d = width + 2.0
            deep_d = near_d + max(6.0, 0.02 * min(w, h))

            def at(d):
                qx = np.clip(np.rint(a[:, 0] - ux * d).astype(int), 0, w - 1)
                qy = np.clip(np.rint(a[:, 1] - uy * d).astype(int), 0, h - 1)
                return lum[qy, qx], shape[qy, qx]
            near, _ = at(near_d)
            deep, inside_deep = at(deep_d)
            v = np.clip((deep - near) / OUTER_DARK, 0.0, 1.0) * inside_deep
            # 縁の内側が形の中のふつうの明るさより暗い所（暗い色の面・影の塊が縁に接する所）も、影の側として太くする
            mid = float(np.median(lum[shape]))
            v = np.maximum(v, np.clip((mid - near) / (2.0 * OUTER_DARK), 0.0, 1.0))
            u = np.clip(0.5 * u + v * v * (3 - 2 * v), 0.0, 1.0)
        shade = gaussian_filter1d(u, sig, mode="nearest")
    return np.clip(OUTER_STRETCH + OUTER_CURVE * bend + OUTER_SHADE * shade, 0.0, 1.0)


def _joints(paths, reach):
    """道ごとに (始めの端, 終わりの端) がほかの線につながるか。端から reach 画素の内に、ほかの道の点があればつながるとみる"""
    import numpy as np
    from scipy.spatial import cKDTree
    pts, owner = [], []
    for i, path in enumerate(paths):
        for p in path:
            pts.append(p[:2])
            owner.append(i)
    if not pts:
        return []
    tree = cKDTree(np.asarray(pts, np.float64))
    owner = np.asarray(owner)
    out = []
    for i, path in enumerate(paths):
        ends = []
        for p in (path[0], path[-1]):
            near = tree.query_ball_point(p[:2], reach)
            ends.append(bool(len(near) and (owner[near] != i).any()))
        out.append(tuple(ends))
    return out


def _gpen_ink(image, paths, *, major_count, accepted_pen_grid, hair=None, eyes=None, light=None, reference=None, close=None):
    """清書の G ペンのストローク。道は線画の道をならした物（線画から GPEN_KEEP 画素の内）、太さは外の輪郭・中の長い線・細部の
    3 段、筆圧は入り抜きのある形（gpen_pressure）。線の色は墨 1 色"""
    from atelier.paint import tool_motion
    w, h = image.size
    px_mm = tool_motion.px_per_mm((w, h))
    from atelier.ai import light_steps
    outer, shape = _outer_contour(paths, (w, h), with_shape=True)
    joints = _joints(paths, max(3.0, GPEN_OUTER_MM * px_mm))
    tees = _tee_ends(paths, max(3.0, GPEN_OUTER_MM * px_mm))
    light = light_steps.light_or_assumed(light)
    lum = None
    if reference is not None:
        import numpy as np
        from PIL import ImageFilter
        lum = np.asarray(reference.convert("L").resize((w, h)).filter(ImageFilter.GaussianBlur(2)), np.float32)
    is_hair, root = _hair_of(paths, hair)
    strokes, touches, silhouettes = [], [], []
    for i, path in enumerate(paths):
        closed = path[0] == path[-1]
        points = sh.chaikin(path[:-1] if closed else path, closed=closed, times=1, keep=CORNER_KEEP)
        points = _drawing_order(points, closed=closed)
        major = i < major_count
        points = gpen_smooth(points, closed=closed)
        if closed:   # ならすと一番上の点が動くので、輪はならした後の一番上から描き始める
            points = _drawing_order(points[:-1], closed=True)
        elif is_hair[i]:   # 髪の線は根元から毛先へ払う
            points = hair_strokes.root_first(points, root)
        tier = "outer" if outer[i] and major else "inner" if major else "detail"
        if tier == "inner" and is_hair[i]:
            tier = "hair"   # 髪の流れは細いペン
        mm = {"outer": GPEN_OUTER_MM, "inner": GPEN_INNER_MM, "hair": GPEN_INNER_MM, "detail": GPEN_DETAIL_MM}[tier]
        floor = GPEN_FLOOR["inner" if tier == "hair" else tier]
        width = round(max(floor, mm * px_mm) * FINE_SCALE.get(tier, 1.0), 2)
        if getattr(path, "fine", False):
            width = _close_width(w, h)
        step = max(0.75, width * 0.25)   # 入り抜きの細い所でも太さが点の間で跳ばないよう、細かく並べる
        if accepted_pen_grid:
            step = max(1.8, min(w, h) * 0.003) * (1 if major else 0.68)
        what = "輪郭" if major else "形の補足"
        # what は線画と同じ名前のまま（線画の線と清書の線を 1 本ずつ突き合わせる所がある）。外の輪郭かどうかは太さに出る
        if tier in FINE_TIERS:
            # 細いペンは重なりの所の太りを付けない。短い線は筆圧一定（入り抜きで細ると切れ端に見える）、長い線は離れた端だけを払う
            mark = sh.stroke("pen", (22, 22, 25), width, points, what, w, h, step=step, flat=1.0)
            j0, j1 = joints[i]
            if is_hair[i] and not closed:
                j1 = False
            _taper(mark, path, (j0, j1), width, closed=closed, low=FINE_LOW, body=FINE_BODY, joint=1.0, least=FINE_TAPER)
            _thin_folds(mark, width, closed=closed, low=GPEN_TIP_PX / width)
            strokes.append(mark)
            continue
        mark = sh.stroke("gpen", (22, 22, 25), width, points, what, w, h, step=step)
        xy = [(x, y) for x, y, _ in mark["points"]]
        dist = [0.0]
        for a, b in zip(xy, xy[1:]):
            dist.append(dist[-1] + math.dist(a, b))
        j0, j1 = joints[i]
        if xy and path[0] != path[-1] and math.dist(xy[0], path[0]) > math.dist(xy[0], path[-1]):
            j0, j1 = j1, j0   # 描く向きを逆にした線は、端のつながりも入れ替える
        if is_hair[i] and not closed:
            j1 = False   # 髪の毛先は、ほかの線（毛束のもう 1 本）に合わさっていても払って尖らせる
        tip = max(GPEN_LOW, GPEN_TIP_PX / width)   # 抜きの先も GPEN_TIP_PX 画素の線で残し、薄れて点や切れ端に割れないようにする
        if tier == "outer":
            # 外の輪郭: 入り抜きの形（胴 1）に、曲がり・影の側で決めた胴の筆圧を掛ける。ほかの線の端に続く端は胴のまま
            # （続く線も同じ所で同じ太さになる）、ほかの線の途中に突き当たる端は OUTER_TEE まで抜く
            t0, t1 = tees[i]
            if xy and path[0] != path[-1] and math.dist(xy[0], path[0]) > math.dist(xy[0], path[-1]):
                t0, t1 = t1, t0
            weight = _outer_weight(xy, width, shape, light, lum)
            lo_in = max(tip, OUTER_TEE) if (j0 and t0) else tip
            lo_out = max(tip, OUTER_TEE) if (j1 and t1) else tip
            env = [min(gpen_pressure(s, dist[-1], width, closed=closed, joint_in=j0 and not t0, joint_out=True, low=lo_in, body=(1.0, 0.0), joint=1.0),
                       gpen_pressure(s, dist[-1], width, closed=closed, joint_in=True, joint_out=j1 and not t1, low=lo_out, body=(1.0, 0.0), joint=1.0))
                   for s in dist]
            mark["points"] = [(x, y, round(max(tip, e * float(wt)), 3)) for (x, y), e, wt in zip(xy, env, weight)]
        else:
            mark["points"] = [(x, y, gpen_pressure(s, dist[-1], width, closed=closed, joint_in=j0, joint_out=j1, low=tip))
                              for (x, y), s in zip(xy, dist)]
        _thin_folds(mark, width, closed=closed, low=tip)
        strokes.append(mark)
        if tier == "outer":
            silhouettes.append((mark, closed))
        touches.extend((i, mark["points"][k][:2]) for k, joined in ((0, j0), (-1, j1)) if joined and mark["points"])
    _swell(strokes, touches)
    _fit_room(silhouettes, [m for m in strokes if not any(m is s for s, _ in silhouettes)])
    if eyes:
        # 目は、なぞった道の代わりに、上まぶた（太い）・まつ毛の束・下まぶた（細い）・瞳を、まぶたの向きに沿って引く（eye_strokes）
        tiers = {"lid": 1.25 * max(GPEN_FLOOR["outer"], GPEN_EYE_MM[0] * px_mm), "lash": max(GPEN_FLOOR["inner"], GPEN_EYE_MM[1] * px_mm),
                 "lower": max(GPEN_TIP_PX * 2, 0.5 * max(GPEN_FLOOR["detail"], GPEN_DETAIL_MM * px_mm)),
                 "iris": max(GPEN_FLOOR["detail"], GPEN_DETAIL_MM * px_mm)}
        # 顔の中の線なので細いペンで引く（太さの段はそのまま）
        strokes = eye_strokes.replace(paths, strokes, eyes, (w, h), "pen", width_of=lambda tier: _eye_width(tiers[tier], close, CLOSE_BOLD if tier == "lid" else 1.0))
    return strokes


def _thin_folds(mark, width, *, closed, low):
    """線が自分の別の所に折り返して近づく所（細い髪の束の先、手の小さな曲がり、鋭い角）で、太さを両側の線の間の FOLD_SHARE 倍まで
    細くする（筆圧を下げる）。G ペンの太さ（輪郭で 9 画素ほど）のまま、間が 6〜17 画素の折り返しを引くと、両側の線が重なって
    丸い塊（インクだまり）になった（剣士の前髪の先と手）。道に沿って太さより離れた点どうしだけを測る
    （まっすぐ続く線の隣の点どうしは測らない）。折り返しは、近い 2 点の進む向きが FOLD_COS より逆を向く所（U の字の先、細い束の両側、
    鋭い角）で、直角の角は細くしない"""
    import numpy as np
    from scipy.spatial import cKDTree
    pts = mark["points"]
    if len(pts) < 4 or width <= 0:
        return
    xy = np.asarray([p[:2] for p in pts], float)
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    total = arc[-1]
    pairs = cKDTree(xy).query_pairs(width / FOLD_SHARE, output_type="ndarray")
    if not len(pairs):
        return
    i, j = pairs[:, 0], pairs[:, 1]
    along = np.abs(arc[i] - arc[j])
    if closed:
        along = np.minimum(along, total - along)
    d = np.hypot(*(xy[i] - xy[j]).T)
    tangent = np.gradient(xy, axis=0)
    tangent /= np.maximum(np.hypot(*tangent.T), 1e-9)[:, None]
    fold = (along >= width) & ((tangent[i] * tangent[j]).sum(axis=1) <= FOLD_COS)
    if not fold.any():
        return
    gap = np.full(len(pts), np.inf)
    np.minimum.at(gap, i[fold], d[fold])
    np.minimum.at(gap, j[fold], d[fold])
    cap = np.maximum(low, FOLD_SHARE * gap / width)
    mark["points"] = [(x, y, round(min(p, float(c)), 3)) for (x, y, p), c in zip(pts, cap)]


def _room_beside(xy, way, inside, widest):
    """外の輪郭の点 xy（進む向き way）ごとの、脇を並ぶ中の線との間が半分白く残る太さ。並ぶ線が無ければ無限大。
    中の線の端が輪郭に付く所は、間が無いので数えない"""
    import numpy as np
    from scipy.spatial import cKDTree
    room = np.full(len(xy), np.inf)
    if not inside:
        return room
    beside = [np.asarray([p[:2] for p in m["points"]], float) for m in inside]
    ways = [np.gradient(q, axis=0) for q in beside]
    ways = np.concatenate([v / np.maximum(np.hypot(*v.T), 1e-9)[:, None] for v in ways])
    thick = np.repeat([float(m["width"]) for m in inside], [len(q) for q in beside])
    beside = np.concatenate(beside)
    d, j = cKDTree(beside).query(xy, distance_upper_bound=widest + float(thick.max()))
    i = np.flatnonzero(np.isfinite(d))
    d, j = d[i], j[i]
    step = beside[j] - xy[i]
    side = np.abs((step * way[i]).sum(1)) <= 0.5 * d
    left = d - thick[j]
    facing = side & (np.abs((way[i] * ways[j]).sum(1)) >= ROOM_COS) & (left >= 1.0)
    room[i[facing]] = left[facing]
    return room


def _fit_room(silhouettes, inside=()):
    """細い形（指、袖口の折り返し、細い布）の外の輪郭を、向かい合う輪郭との間の ROOM_SHARE 倍までの太さにする。
    太さは絵の大きさだけで決まるので、幅 8〜12 画素の指にも 6〜9 画素の線が引かれ、指が線で埋まった（B-522）。
    1 本の線の折り返しだけでなく、別の線どうしの間も測り、折り返しの先（指先、指の股）にも両脇の細さを続ける。
    中の線（inside のストローク）がすぐ脇を並ぶ所は、間の半分が白く残る太さまでにする（肩に沿う襟の白い線が、
    太い輪郭とその脇の線に埋まって黒い塊になった）。silhouettes は (外の輪郭のストローク, 閉じた輪か) の並び"""
    import numpy as np
    from scipy.ndimage import gaussian_filter1d, minimum_filter1d
    from scipy.spatial import cKDTree
    lines = [(m, c) for m, c in silhouettes if len(m["points"]) >= 4]
    if not lines:
        return
    spots, ways, arcs, owner = [], [], [], []
    for k, (mark, _closed) in enumerate(lines):
        xy = np.asarray([p[:2] for p in mark["points"]], float)
        way = np.gradient(xy, axis=0)
        spots.append(xy)
        ways.append(way / np.maximum(np.hypot(*way.T), 1e-9)[:, None])
        arcs.append(np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]))
        owner.append(np.full(len(xy), k))
    totals = np.asarray([a[-1] for a in arcs])
    rings = np.asarray([c for _, c in lines])
    widths = np.asarray([m["width"] for m, _ in lines], float)
    xy, way, arc, own = np.concatenate(spots), np.concatenate(ways), np.concatenate(arcs), np.concatenate(owner)
    room = _room_beside(xy, way, [m for m in inside if len(m["points"]) >= 2], float(widths.max()))
    pairs = cKDTree(xy).query_pairs(float(widths.max()) / ROOM_SHARE, output_type="ndarray")
    if not len(pairs) and not np.isfinite(room).any():
        return
    pairs = pairs.reshape(-1, 2)
    i, j = pairs[:, 0], pairs[:, 1]
    step = xy[j] - xy[i]
    d = np.hypot(*step.T)
    along = np.abs(arc[i] - arc[j])
    along = np.where(rings[own[i]], np.minimum(along, totals[own[i]] - along), along)
    # 向かい合う: 並んで走り、相手が自分の横にある（前と後ろに続く線は数えない）
    side = np.maximum(np.abs((step * way[i]).sum(1)), np.abs((step * way[j]).sum(1))) <= 0.5 * d
    facing = side & (np.abs((way[i] * way[j]).sum(1)) >= ROOM_COS) & ((own[i] != own[j]) | (along > 1.5 * d)) & (d > 1.0)
    gap = np.full(len(xy), np.inf)
    np.minimum.at(gap, i[facing], d[facing])
    np.minimum.at(gap, j[facing], d[facing])
    start = 0
    for (mark, closed), width, a in zip(lines, widths, arcs):
        n = len(a)
        cap = np.minimum(1.0, np.minimum(ROOM_SHARE * gap[start:start + n], room[start:start + n]) / width)
        start += n
        if (cap >= 1.0).all():
            continue
        grid = max(float(np.median(np.diff(a))), 1e-3)
        mode = "wrap" if closed else "nearest"
        cap = minimum_filter1d(cap, 2 * int(np.ceil(1.2 * width / grid)) + 1, mode=mode)
        cap = np.maximum(gaussian_filter1d(cap, 0.5 * width / grid, mode=mode), ROOM_LEAST / width)
        mark["points"] = [(x, y, round(min(p, float(c)), 3)) for (x, y, p), c in zip(mark["points"], cap)]


def _taper(mark, path, joints, width, *, closed, low, body, joint, least=0.0, tip_px=GPEN_TIP_PX):
    """ストロークの筆圧を、離れた端で払って細く、つながる端は joint のままにする（gpen_pressure の形）。
    長さが太さの least 倍より短い線と閉じた輪は変えない。描く向きを逆にした線は、端のつながりも入れ替える"""
    xy = [(x, y) for x, y, _ in mark["points"]]
    if len(xy) < 3 or closed:
        return
    dist = [0.0]
    for a, b in zip(xy, xy[1:]):
        dist.append(dist[-1] + math.dist(a, b))
    if dist[-1] < least * width:
        return
    j0, j1 = joints
    if math.dist(xy[0], path[0][:2]) > math.dist(xy[0], path[-1][:2]):
        j0, j1 = j1, j0
    tip = min(joint, max(low, tip_px / max(width, 1e-6)))
    mark["points"] = [(x, y, gpen_pressure(s, dist[-1], width, closed=False, joint_in=j0, joint_out=j1, low=tip, body=body, joint=joint))
                      for (x, y), s in zip(xy, dist)]


def _swell(strokes, touches):
    """重なりの所の太り: ほかの線の端が触れる所の近く（その線の太さの GPEN_SWELL_REACH 倍の内）の筆圧を、なめらかに足す。
    touches は (触れた線の番号, 端の点)。自分の端では太らせない（つながる端の筆圧は GPEN_JOINT のまま）"""
    import numpy as np
    from scipy.spatial import cKDTree
    if not touches:
        return
    owner = np.asarray([i for i, _ in touches])
    tree = cKDTree(np.asarray([p for _, p in touches], np.float64))
    for i, st in enumerate(strokes):
        if len(st["points"]) < 3:   # 細いペン（丸ペン）も筆圧で太さが変わるので、重なりの所の太りを付ける
            continue
        reach = GPEN_SWELL_REACH * st["width"]
        xy = np.asarray([p[:2] for p in st["points"]], np.float64)
        bump = np.zeros(len(xy))
        for k, near in enumerate(tree.query_ball_point(xy, reach)):
            for j in near:
                if owner[j] == i:
                    continue
                t = 1.0 - math.dist(xy[k], tree.data[j]) / reach
                bump[k] = max(bump[k], t * t * (3 - 2 * t))
        if bump.any():
            st["points"] = [(x, y, round(min(1.0, p + GPEN_SWELL * b), 3)) for (x, y, p), b in zip(st["points"], bump)]


def _hair_of(paths, hair):
    """道ごとに髪の線か、と根元の見当。hair は髪の形（真偽の配列）か None（読めない・人物でない絵）"""
    if hair is None:
        return [False] * len(paths), None
    return hair_strokes.hair_paths(paths, hair), hair_strokes.crown(hair)


def _close_width(w, h):
    """目と口の中の線の太さ（画素）。絵の大きさに合わせ、紙の画素より細くしない"""
    return round(max(CLOSE_WIDTH, CLOSE_WIDTH * min(w, h) / 832), 2)


def close_scale(close):
    """小さく写った顔の周りの線の太さの割合（1 以下）。close は trace_lines.close_up の (中心の横, 縦, 目の間, 大きさの比) か None"""
    return 1.0 if close is None else min(1.0, close[3] ** CLOSE_POWER)


def _eye_width(width, close, keep=1.0):
    """目の線の太さ（画素）。小さく写った顔では、顔の大きさに合わせて CLOSE_LEAST まで細くする。keep を 1 より小さくすると細り方を弱める"""
    return round(max(width * close_scale(close) ** keep, min(width, CLOSE_LEAST)), 2)


def fit_close(strokes, close, bold=None):
    """小さく写った顔の周りを、顔の大きさに合う細さで引く。太さは紙の大きさから決めるので、全身の絵の 9 画素の瞳や
    数画素おきの前髪にも、顔が大きい絵と同じ 3〜6 画素の線が引かれ、隣の線とくっついて塊になった（B-544）。
    bold は、細り方を弱める道具の名前（清書の G ペン）。点の並びは変えず筆圧だけを下げる（画面の筆も同じ道と筆圧をなぞる）。
    中心から離れるほど元の太さへなめらかに戻す。筆圧で濃さが変わる画材（鉛筆・木炭）は、下げると薄れて消えるので変えない。
    目の線は、線どうしの間を太さから決める部品（eye_strokes）が受け持つので、ink で初めから細く引いてある"""
    least = close_scale(close)
    if least >= 1.0:
        return strokes
    from atelier.paint import stroke_render
    from atelier.paint.brush import pressure_width
    cx, cy, gap, _ratio = close
    inner, outer = (r * gap for r in CLOSE_REACH)
    out = []
    for st in strokes:
        brush = stroke_render.brush_for(st["tool"])
        if (st["what"].startswith("目・") or not brush.size_pressure or brush.opacity_pressure
                or all(math.dist(p[:2], (cx, cy)) >= outer for p in st["points"])):
            out.append(st)
            continue
        most = least ** (CLOSE_BOLD if bold == st["tool"] else 1.0)
        points = []
        for x, y, p in st["points"]:
            t = min(1.0, max(0.0, (math.dist((x, y), (cx, cy)) - inner) / (outer - inner)))
            share = most + (1.0 - most) * t * t * (3 - 2 * t)
            now = pressure_width(brush, p)
            want = max(now * share, min(now, CLOSE_LEAST / st["width"]))
            points.append((x, y, round(min(p, want ** (1.0 / brush.size_curve)), 3)))
        out.append(dict(st, points=points))
    return out


EYE_CLEAR = 0.08     # 目の線からこれ（目の幅の倍）より離れて通る線は、目の線と二重にならない（私の推測）


def _beside_eyes(whole, cut, eyes):
    """目の囲みの中で切られた線（cut）のうち、目の線に触れずに脇を通り抜ける所。目尻のすぐ外を下りる頬の輪郭が、囲みの角に
    掛かっただけで切れ、顔の輪郭が目の高さで途切れた"""
    import numpy as np

    from atelier.ai import trace_lines
    out = []
    for run in trace_lines.unbroken(whole, cut):
        at = np.asarray([q[:2] for q in run], float)
        clear = True
        for eye in eyes:
            cx, cy, rx, ry = eye["iris"][:4]
            a = np.linspace(0, 2 * np.pi, 48)
            shapes = [np.stack([cx + rx * np.cos(a), cy + ry * np.sin(a)], 1)]
            shapes += [np.asarray(line, float)[:, :2] for line in (eye["upper"], eye["lower"]) if len(line)]
            shapes = np.concatenate(shapes)
            far = np.hypot(at[:, None, 0] - shapes[None, :, 0], at[:, None, 1] - shapes[None, :, 1]).min(1)
            inside = np.hypot((at[:, 0] - cx) / max(rx, 1e-6), (at[:, 1] - cy) / max(ry, 1e-6)) < 1
            clear &= bool(((far > EYE_CLEAR * eye["width"]) & ~inside).mean() > 0.85)
        if clear:
            out.append(run)
    return out


def _rejoin(paths, major_count, runs):
    """runs（切られた所）を、両側に残った線へつなぎ戻した (道, 主の線の数)。目の近くだけの短い線のままだと、目の線として外される"""
    lines = [(i < major_count, path) for i, path in enumerate(paths)]
    for run in runs:
        joined, major, kind = [tuple(q[:2]) for q in run], False, list
        for at_end in (False, True):
            tip = joined[-1 if at_end else 0]
            ends = [(math.dist(path[k][:2], tip), i, k) for i, (_, path) in enumerate(lines) for k in (0, -1)]
            far, i, k = min(ends, default=(math.inf, 0, 0))
            if far > 1.5:
                continue
            first, path = lines.pop(i)
            major, kind = major or first, type(path) if type(path) is not list else kind
            path = [tuple(q[:2]) for q in (path if (k == 0) == at_end else path[::-1])]
            joined = joined + path[1:] if at_end else path[:-1] + joined
        lines.append((major, kind(joined)))
    return [p for m, p in lines if m] + [p for m, p in lines if not m], sum(m for m, _ in lines)


def ink(image, paths, tool, *, major_count, accepted_pen_grid=False, hair=None, eyes=None, light=None, reference=None, even=False, close=None):
    """Trace the measured silhouettes with the app pen and explicit pressure.
    hair（髪の形、image と同じ大きさの真偽の配列）を渡すと、髪の線を根元から毛先へ引き、G ペンでは毛先を尖らせる。
    eyes（eye_strokes.find の目の見当、image と同じ大きさの座標）を渡すと、目の所のなぞった道を、上まぶた（太い）・まつ毛の束・
    下まぶた（細い）・瞳の線に替える。None なら前と同じ線。even（Pro の線画）は目の線も主の線と同じ太さで引く（まぶたの強弱は清書の役目）。light（phase_tools.light の光の向き）は G ペンの外の輪郭で
    影の側を太くする向きで、None なら左上からの光とみる。reference（元の絵）を渡すと、縁の内側に絵の影が落ちている所も太くする。
    close（trace_lines.close_up）を渡すと、目の線を顔の大きさに合う細さにする（ほかの線は fit_close が細くする）"""
    eyes = eye_strokes.for_ink(eyes)
    if eyes:
        whole = paths
        paths, major_count = eye_strokes.cut_paths(paths, major_count, eyes, image.size)
        paths, major_count = _rejoin(paths, major_count, _beside_eyes(whole, paths, eyes))
    if tool == "gpen":
        return _gpen_ink(image, paths, major_count=major_count, accepted_pen_grid=accepted_pen_grid, hair=hair, eyes=eyes, light=light, reference=reference, close=close)
    is_hair, root = _hair_of(paths, hair)
    w, h = image.size
    width = max(1.8, min(w, h) * 0.003)
    strokes = []
    pencil = tool == "pencil"
    if pencil:
        from atelier.paint import tool_motion
        px_mm = tool_motion.px_per_mm((w, h))
        outer = _outer_contour(paths, (w, h))
        joints = _joints(paths, max(3.0, PENCIL_MM["outer"] * 2 * px_mm))
        pencil_width = {k: round(max(PENCIL_FLOOR[k], PENCIL_MM[k] * px_mm), 2) for k in PENCIL_MM}
    for i, path in enumerate(paths):
        closed = path[0] == path[-1]
        points = sh.chaikin(path[:-1] if closed else path, closed=closed, times=1, keep=CORNER_KEEP)
        points = _drawing_order(points, closed=closed)
        if is_hair[i] and not closed:   # 髪の線は根元から毛先へ払う
            points = hair_strokes.root_first(points, root)
        major = i < major_count
        # 細い補足の線も、入り・抜きの細い所で途切れて点にならない太さを持たせる（1.3 画素の線の端が 1 画素の点に割れた）
        thin = max(width * 0.68, MINOR_WIDTH)
        # 鉛筆の線画は、線の始めと終わりを少し抜いた鉛筆の筆圧にする（ペンの線は一定に近い筆圧）。色は前と同じ濃さで、
        # 清書がこの線をなぞって読めるようにする（低い筆圧の値は私の推測）
        low, high = (0.7, 0.95) if tool == "pencil" else (0.86, 0.97)
        if getattr(path, "mark", False):
            # 顔の線（目・眉。trace_lines.face_lines）は短くても主の線の濃さで引く。補足の灰では紙の目に消え、顔が白く抜けた
            broad = _close_width(w, h) if getattr(path, "fine", False) else max(thin, width * 0.85)
            strokes.append(sh.stroke(tool, (22, 22, 25), broad, points, "顔", w, h,
                                     step=broad * 0.5 if getattr(path, "fine", False) else width * 0.5, low=0.75, high=1.0))
            continue
        # 補足の線（顔の中・髪の流れ・服のしわ）は、前の 68 の灰では鉛筆の紙の目に消え、何の絵か読めなかった。細いまま濃くする（私の推測）
        if pencil:
            # 鉛筆の線画も強弱を付ける: 外の輪郭を太く、中の長い線、補足の線の順に細く。離れた端は払って細くする
            tier = ("outer" if outer[i] else "inner") if major else "minor"
            pw = pencil_width[tier]
            mark = sh.stroke(tool, (22, 22, 25) if major else (40, 40, 42), pw, points, "輪郭" if major else "形の補足", w, h,
                             step=max(0.75, pw * 0.4), flat=PENCIL_BODY[0])
            j0, j1 = joints[i]
            if is_hair[i] and not closed:
                j1 = False
            _taper(mark, path, (j0, j1), pw, closed=closed, low=PENCIL_LOW, body=PENCIL_BODY, joint=PENCIL_BODY[0], tip_px=PENCIL_TIP_PX)
            strokes.append(mark)
            continue
        strokes.append(sh.stroke(tool, (22, 22, 25) if major else (50, 50, 52),
                                 width if major else thin, points, "輪郭" if major else "形の補足", w, h,
                                 step=None if major else width * 0.68, low=low, high=high))
    if eyes:
        # 線画の目も、上まぶたは主の線より太く、下まぶたは細く引く（太さの段は私の推測）
        tiers = {"lid": width * 1.4, "lash": width * 1.1, "lower": max(1.2, width * 0.6), "iris": max(width * 0.68, MINOR_WIDTH * 0.75)}
        if even:
            tiers = dict.fromkeys(tiers, width)   # Pro の線画は太さのそろったペンの線まで。強弱は清書が G ペンで付ける
        strokes = eye_strokes.replace(paths, strokes, eyes, (w, h), tool, width_of=lambda tier: _eye_width(tiers[tier], close))
    return strokes


def flat_color(reference, size, *, stop, parts=None, figure=False, protect_edges=False, ink_guide=None):
    """Choose a solid pigment for each connected area of the selected sketch."""
    import numpy as np
    from PIL import Image, ImageFilter
    from scipy.ndimage import find_objects
    from skimage.measure import label
    from skimage.segmentation import felzenszwalb

    w, h = size
    # Keep standard Pro landscape canvases at full size when identifying
    # paint areas. Downsampling blends narrow markings into the ground.
    # 人物の絵は初めから細い面を残す。640 画素へ縮めて広い面に分けると、指・瞳・髪の束が背景や隣の面と平均され、
    # 挙げた手の指 3 本の肌の色が背景に消えた（B-494）。描き直しの回（protect_edges）は、縮めずに分ける
    fine = figure or protect_edges
    limit = 1400 if protect_edges else (960 if figure else 1152)
    ratio = min(1.0, limit / max(w, h))
    work = reference.convert("RGB").resize((max(2, round(w * ratio)), max(2, round(h * ratio))),
                                           Image.Resampling.BOX)
    rgb = np.asarray(work)
    # Small shapes such as pupils and fingers must survive the base colors.
    # Every connected piece still gets a single solid pigment.
    min_area = 7 if figure else max(14, round(work.width * work.height * 0.00015))
    # A rejected first attempt has already shown that coarse areas are too
    # destructive. Keep narrow contours by using smaller regions and less blur.
    regions = felzenszwalb(rgb, scale=(45 if figure else 60) if fine else 100,
                           sigma=0.45 if fine else 0.65,
                           min_size=max(4, min_area // 2) if fine else min_area)
    next_id = int(regions.max()) + 1
    claimed = np.zeros(regions.shape, bool)
    for _, area, mask, _ in sorted(_chromatic_regions(rgb), key=lambda item: item[1], reverse=True):
        if (claimed & mask).sum() > 0.3 * area:
            continue
        claimed |= mask
        # The silhouette can separate object and background, but must
        # not merge separate pigments again.
        _, groups = np.unique(regions[mask], return_inverse=True)
        regions[mask] = next_id + groups
        next_id += int(groups.max()) + 1
    if parts is not None:
        # A region may have similar colors on both sides of a part boundary.
        # Give the two sides independent paint actions and pigment samples.
        part_ids = np.asarray(Image.fromarray(np.asarray(parts, dtype=np.int32)).resize(
            work.size, Image.Resampling.NEAREST))
        regions = regions.astype(np.int64) + next_id * part_ids.astype(np.int64)
    if ink_guide is not None:
        # The finer regions still lost a checked part. Split the paint masks
        # at accepted ink, but sample pigment from the reference, not from ink.
        ink = np.asarray(ink_guide.convert("L").resize(work.size, Image.Resampling.BOX)) < 155
        regions = regions.astype(np.int64) * 2 + ink.astype(np.int64)
    regions = label(regions + 1, connectivity=1)
    # A smooth change of colour has no border of its own. Where the areas were
    # cut there, the cut followed the grain of the picture and left islands.
    regions = _join_smooth(regions, rgb, None if ink_guide is None else ink)
    counts = np.bincount(regions.ravel())
    sample_bounds = find_objects(regions + 1)
    colors = []
    for i in np.argsort(-counts, kind="stable"):
        if counts[i]:
            box = sample_bounds[i]
            colors.append((int(i), tuple(map(int, np.median(rgb[box][regions[box] == i], axis=0).round()))))
    full = np.asarray(reference.convert("RGB").resize(size, Image.Resampling.LANCZOS)
                      if reference.size != tuple(size) else reference.convert("RGB"))
    pigments = np.zeros((int(regions.max()) + 1, 3), np.float32)
    for i, color in colors:
        pigments[i] = color
    # The areas are found on a reduced copy only to keep the large strokes few.
    # Spreading their numbers with NEAREST made every edge a staircase of the
    # reduction ratio. Each full-size pixel takes the neighbouring area whose
    # pigment is closest to the reference, so edges follow the original picture.
    ids = _snap_regions(regions, pigments, full, size)
    layer = Image.fromarray(_even_tones(ids, full, stop))
    drawn = len(np.unique(ids))
    # Paint large first, then correct small. One pigment per large area erased
    # eyes, mouths, fingers and shoe marks; small full-size touches put back
    # only the places that still differ clearly from the reference.
    if ink_guide is None:
        for off, least in ((None, None), (WIDE_GAP, WIDE_MIN_AREA)) if figure else ((None, None),):
            stop()
            layer, touches = _small_touches(layer, full, ids, off, least)
            drawn += touches
    stop()
    # The last soft touch is a brush edge, not a repair of steps (those are drawn above). On a
    # picture of flat colours the paint would otherwise equal the reference to the pixel, and the
    # reference itself must never be shown (tests/test_design_lock, rule 4).
    done = Image.fromarray(_edges_like(np.asarray(layer), ids, full))
    if ink_guide is not None:   # a one-pixel ink line keeps its exact colour
        return done, drawn
    return done.filter(ImageFilter.GaussianBlur(0.25 if protect_edges else 0.30)), drawn


# A pixel is corrected when it differs from the reference by more than this
# RGB distance after the large areas are painted (私の推測).
TOUCH_GAP = 48
# Touches smaller than this many full-size pixels are left to the large area,
# so isolated anti-aliased edge pixels do not each become a stroke. It grows
# with the long side beyond TOUCH_SIDE so a 4K picture does not need several
# times more strokes for the same marks (私の推測).
TOUCH_MIN_AREA = 8
WIDE_GAP = 20          # 広い面のずれとして塗り直す差と、その広さ（画素。私の推測）
WIDE_MIN_AREA = 60
TOUCH_SIDE = 1216
# A bright place up to this share of the picture is left to the highlight step (私の推測).
LIGHT_MOST = 0.0003
# Width of one pigment step when grouping the pixels of a touch (私の推測).
TOUCH_STEP = 40


_flat_color_body = flat_color   # unshaded が使う本体。flat_color を差し替えた試験でも、物差しは本物の塗り分けで作る


def unshaded(reference, size, *, stop, parts=None, figure=False):
    """影と光を除いた手本。手本そのものを下塗りと同じ塗り分け（面に分ける）で塗った絵で、下塗りの出口の検品が
    「下塗りに求めてよい物」を決める物差しにする。眼鏡の光・赤い目・尖った耳のように陰と光でしか読めない語は、
    手本では読めてもこの絵では読めない。それを下塗りに求めると、どう直しても同じ崩れが出続けた（B-396 の原因）。
    描いた下塗りが崩れていても物差しは変わらないよう、手本からだけ作る"""
    return _flat_color_body(reference, size, stop=stop, parts=parts, figure=figure)[0]


def _snap_regions(regions, pigments, full, size):
    """Spread area numbers from the reduced segmentation to the full size.
    Each pixel chooses among the four nearest reduced areas the one whose pigment
    is closest to its own reference colour."""
    import numpy as np

    w, h = size
    h0, w0 = regions.shape
    if (w0, h0) == (w, h):
        return regions.astype(np.int32)
    ys = (np.arange(h) + 0.5) * h0 / h - 0.5
    xs = (np.arange(w) + 0.5) * w0 / w - 0.5
    y0 = np.clip(np.floor(ys).astype(int), 0, h0 - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, w0 - 1)
    y1, x1 = np.minimum(y0 + 1, h0 - 1), np.minimum(x0 + 1, w0 - 1)
    out = np.empty((h, w), np.int32)
    chunk = max(1, 2_000_000 // max(1, w))   # bound memory on 4K pictures
    for top in range(0, h, chunk):
        rows = slice(top, min(h, top + chunk))
        ry0, ry1 = y0[rows][:, None], y1[rows][:, None]
        cand = np.stack([regions[ry0, x0[None, :]], regions[ry0, x1[None, :]],
                         regions[ry1, x0[None, :]], regions[ry1, x1[None, :]]])
        ref = full[rows].astype(np.float32)
        cost = ((pigments[cand] - ref[None]) ** 2).sum(axis=-1)
        out[rows] = np.take_along_axis(cand, cost.argmin(axis=0)[None], axis=0)[0]
    return out


# Two neighbouring areas are one surface when the reference changes by less than
# this per pixel (work size, after light smoothing) along their border (私の推測).
JOIN_STEP = 1.4
# Width of the smoothing of the pigment inside one surface, as a share of the
# short side (私の推測).
EVEN_SHARE = 0.05


def _join_smooth(regions, rgb, ink=None):
    """Join neighbouring areas whose common border is not an edge in the reference.
    The weakest borders go first and the border is measured again after each round,
    so one weak spot does not let a surface leak through a real outline."""
    import numpy as np
    from scipy.ndimage import gaussian_filter

    s = gaussian_filter(rgb.astype(np.float32), (1.0, 1.0, 0))
    pairs, steps = [], []
    for axis in (0, 1):
        n = regions.shape[axis]
        p, q = np.take(regions, range(n - 1), axis), np.take(regions, range(1, n), axis)
        d = np.abs(np.diff(s, axis=axis)).max(axis=2)
        cut = p != q
        if ink is not None:
            cut &= np.take(ink, range(n - 1), axis) == np.take(ink, range(1, n), axis)
        pairs.append(np.stack([p[cut], q[cut]], axis=1))
        steps.append(d[cut])
    pairs, steps = np.concatenate(pairs).astype(np.int64), np.concatenate(steps).astype(np.float64)
    count = int(regions.max()) + 1
    name = np.arange(count)
    length = np.ones(len(steps))
    for limit in np.linspace(JOIN_STEP / 6, JOIN_STEP, 6):
        while len(pairs):
            lo, hi = pairs.min(axis=1), pairs.max(axis=1)
            key, inverse = np.unique(lo * count + hi, return_inverse=True)
            total = np.bincount(inverse, weights=steps)
            length = np.bincount(inverse, weights=length)
            pairs, steps = np.stack([key // count, key % count], axis=1), total
            mean = total / length
            # each area joins the neighbour across its weakest border
            best = np.full(count, np.inf)
            np.minimum.at(best, pairs[:, 0], mean)
            np.minimum.at(best, pairs[:, 1], mean)
            go = (mean <= limit) & (mean <= best[pairs[:, 0]]) & (mean <= best[pairs[:, 1]])
            if not go.any():
                break
            into = np.arange(count)
            into[pairs[go, 1]] = pairs[go, 0]
            while True:
                nxt = into[into]
                if (nxt == into).all():
                    break
                into = nxt
            name = into[name]
            pairs = into[pairs]
            left = pairs[:, 0] != pairs[:, 1]
            pairs, steps, length = pairs[left], steps[left], length[left]
    _, out = np.unique(name[regions], return_inverse=True)
    return out.reshape(regions.shape).astype(np.int64)


def _even_tones(ids, full, stop):
    """The pigment of each surface. A small one is a single colour; a wide one follows
    the slow change of the reference inside the surface only, so nothing leaks over a border."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import find_objects, gaussian_filter

    sigma = max(2.0, EVEN_SHARE * min(ids.shape))
    f = max(1, int(sigma / 3))   # wide smoothing needs no full-size pixels; a 4K picture took 15 s without this

    def spread(a):
        h, w = a.shape
        a = np.pad(a.astype(np.float32), ((0, -h % f), (0, -w % f)))
        small = gaussian_filter(a.reshape(a.shape[0] // f, f, a.shape[1] // f, f).mean(axis=(1, 3)), sigma / f)
        return np.asarray(Image.fromarray(small).resize(a.shape[::-1], Image.Resampling.BILINEAR))[:h, :w] if f > 1 else small

    paint = np.empty(full.shape, np.uint8)
    for i, box in enumerate(find_objects(ids + 1)):
        if box is None:   # an area may give all its pixels to its neighbours (B-496)
            continue
        stop()
        mask = ids[box] == i
        color = full[box]
        flat = np.median(color[mask], axis=0)
        h, w = mask.shape
        if max(h, w) <= 2 * sigma:
            paint[box][mask] = flat.round().astype(np.uint8)
            continue
        weight = spread(mask)
        for c in range(3):
            tone = spread(np.where(mask, color[..., c] - flat[c], 0))
            paint[box][..., c][mask] = np.clip(tone[mask] / np.maximum(weight[mask], 1e-6) + flat[c], 0, 255).round().astype(np.uint8)
    return paint


def _edges_like(paint, ids, full):
    """Give each border the coverage it has in the reference. A pixel on a border is a mix
    of the two surfaces it touches; the share is read from the reference colour. Without it a
    border could only step by whole pixels, and blurring the picture only softened the steps."""
    import numpy as np

    h, w = ids.shape
    src, ref = paint.astype(np.float32), full.astype(np.float32)
    best = ((src - ref) ** 2).sum(axis=2)
    out = src.copy()
    lights = _light_marks(paint, full)
    for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
        a = np.s_[max(0, -dy):h - max(0, dy), max(0, -dx):w - max(0, dx)]
        b = np.s_[max(0, dy):h - max(0, -dy), max(0, dx):w - max(0, -dx)]
        yy, xx = np.nonzero(ids[a] != ids[b])
        if not len(yy):
            continue
        yy, xx = yy + a[0].start, xx + a[1].start
        own, other, want = src[yy, xx], src[yy + dy, xx + dx], ref[yy, xx]
        way = other - own
        share = np.clip(((want - own) * way).sum(axis=1) / np.maximum((way ** 2).sum(axis=1), 1e-6), 0, 1)
        mixed = own + share[:, None] * way
        off = ((mixed - want) ** 2).sum(axis=1)
        # A small light stays for the highlight step, as in _small_touches.
        better = (off < best[yy, xx]) & ~lights[yy, xx]
        yy, xx = yy[better], xx[better]
        best[yy, xx], out[yy, xx] = off[better], mixed[better]
    return np.clip(out.round(), 0, 255).astype(np.uint8)


def _light_marks(paint, full):
    """Bright marks above the painted area belong to the highlight step, which finds
    them with the same measure (highlights()). Putting them in the undercoat would leave
    that step nothing to paint. Only marks of highlight size wait for it: a wide bright
    area is a paint area of its own, and left out here, nothing ever painted it (B-502)."""
    import numpy as np
    from PIL import Image
    from skimage.measure import label

    lit = np.asarray(Image.fromarray(full).convert("L"), np.int16)
    painted = np.asarray(Image.fromarray(paint).convert("L"), np.int16)
    bright = (lit >= 188) & (lit - painted >= 38)
    spots = label(bright, background=0, connectivity=2)
    return bright & (np.bincount(spots.ravel())[spots] <= LIGHT_MOST * bright.size)


def _small_touches(layer, full, ids, off=None, least=None):
    """Correct, at full size, the places where the large areas lost the reference.
    Each connected group of similar reference colours gets one mean pigment.
    Its pixels take a new area number in ids, so its border is drawn like any other."""
    import numpy as np
    from PIL import Image
    from skimage.measure import label

    paint = np.asarray(layer).copy()
    ref = full.astype(np.int32)
    gap = np.sqrt(((paint.astype(np.int32) - ref) ** 2).sum(axis=-1))
    wrong = gap > (TOUCH_GAP if off is None else off)
    wrong &= ~_light_marks(paint, full)
    if not wrong.any():
        return layer, 0
    q = (ref // TOUCH_STEP).astype(np.int64)
    key = (q[..., 0] * 64 + q[..., 1]) * 64 + q[..., 2] + 1
    # A touch stays inside one large area so it never bridges two shapes.
    key = np.where(wrong, key + (ids.astype(np.int64) + 1) * 64 ** 3, 0)
    groups = label(key, background=0, connectivity=2)
    flat = groups.ravel()
    counts = np.bincount(flat)
    keep = counts >= (TOUCH_MIN_AREA if least is None else least) * max(1.0, max(ids.shape) / TOUCH_SIDE)
    keep[0] = False
    if not keep[1:].any():
        return layer, 0
    sums = np.stack([np.bincount(flat, weights=full[..., c].ravel(), minlength=len(counts)) for c in range(3)], axis=1)
    mean = (sums / np.maximum(counts, 1)[:, None]).round().astype(np.uint8)
    chosen = keep[groups]
    paint[chosen] = mean[groups[chosen]]
    ids[chosen] = groups[chosen] + int(ids.max()) + 1
    return Image.fromarray(paint), int(keep.sum())


def highlights(reference, painting, masses):
    """Place short bright strokes found inside an already painted focal form."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import distance_transform_edt, label

    w, h = painting.size
    rgb = np.asarray(reference.convert("RGB").resize((w, h), Image.Resampling.LANCZOS))
    lit = np.asarray(Image.fromarray(rgb).convert("L"), dtype=np.int16)
    painted = np.asarray(painting.convert("L"), dtype=np.int16)
    sx, sy = w / reference.width, h / reference.height
    strokes = []
    for x0, y0, x1, y1 in masses[:5]:
        x0, y0, x1, y1 = int(x0 * sx), int(y0 * sy), min(w, round(x1 * sx) + 1), min(h, round(y1 * sy) + 1)
        if x1 - x0 < 8 or y1 - y0 < 8:
            continue
        margin = max(2, round(0.12 * min(x1 - x0, y1 - y0)))
        crop = np.s_[y0 + margin:y1 - margin, x0 + margin:x1 - margin]
        available = (lit[crop] >= 188) & (lit[crop] - painted[crop] >= 38)
        regions, _ = label(available)
        counts = np.bincount(regions.ravel())
        possible = np.flatnonzero((counts >= 3) & (counts <= 0.17 * available.size))
        possible = possible[possible != 0]
        if not len(possible):
            continue
        support = regions == max(possible, key=lambda i: counts[i])
        yy, xx = np.nonzero(support)
        coords = np.column_stack((xx, yy))
        center = coords.mean(axis=0)
        _, spread, axes = np.linalg.svd(coords - center, full_matrices=False)
        max_width = 0.17 * min(x1 - x0, y1 - y0)
        major, minor = 4 * spread / np.sqrt(len(coords))
        # A curved or clipped highlight need not contain its centroid.
        # Place the brush at a supported point and keep its tip inside the mark.
        clearance = distance_transform_edt(np.pad(support, 1))[1:-1, 1:-1]
        radius = clearance[yy, xx]
        deepest = radius >= radius.max() - 0.5
        distance = np.sum((coords - center) ** 2, axis=1)
        center = coords[np.argmin(np.where(deepest, distance, np.inf))].astype(float)
        room = float(clearance[int(center[1]), int(center[0])]) - 0.5
        width = min(max(2.5, float(minor)), max_width, 2 * room)
        if major > 1.5 * minor:
            width *= .71  # Reserve room for a tapered stroke in a long narrow highlight.
        color = tuple(map(int, np.median(rgb[y0 + margin + yy, x0 + margin + xx], axis=0)))
        half = max(0.0, min(room - width / 2, 0.45 * width, float(major - minor) / 2))
        center += (x0 + margin, y0 + margin)
        endpoints = [tuple(center - axes[0] * half), tuple(center + axes[0] * half)]
        path = _drawing_order(endpoints, closed=False)
        if half >= .6:
            # Include a pressure-bearing midpoint even on short highlights.
            # Constant pressure 1 made both ends as thick as the middle.
            path = [path[0], tuple(center), path[-1]]
            strokes.append(sh.stroke("brush", color, width, path, "塗った面のハイライト", w, h,
                                     step=max(.3,half*.5), low=.38, high=.91))
        else:
            strokes.append(sh.stroke("brush", color, width, [tuple(center)], "塗った面のハイライト", w, h,
                                     flat=1.0))
    return strokes


def detail_strokes(reference, painting, *, allowed=None):
    """Choose sustained small marks inside color areas, away from their edges."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import binary_erosion, gaussian_filter, label, maximum_filter, minimum_filter

    w, h = painting.size
    scale = min(1.0, 384 / max(w, h))
    sw, sh_ = max(2, round(w * scale)), max(2, round(h * scale))
    source = np.asarray(reference.convert("RGB").resize((sw, sh_), Image.Resampling.BOX), dtype=np.float32)
    painted = np.asarray(painting.convert("RGB").resize((sw, sh_), Image.Resampling.BOX), dtype=np.float32)
    smooth = gaussian_filter(source, (2.4, 2.4, 0))
    contrast = np.abs(source - smooth).max(axis=2)
    difference = source - painted
    # Keep small hue variations. A large lightness change is a tone or a
    # highlight, which has already been handled by its own phase.
    color_delta = np.ptp(difference, axis=2)
    luminance = np.array([0.299, 0.587, 0.114])
    light_delta = np.abs(difference @ luminance)
    # Fine relief can share the area's hue. Use the local variation,
    # rather than the area's overall lightness, to find these marks.
    relief = np.abs((source - smooth) @ luminance)
    painted_edge = (maximum_filter(painted, (5, 5, 1)) - minimum_filter(painted, (5, 5, 1))).max(axis=2)
    detail = color_delta > 12
    if allowed is None:
        detail |= (relief > 12) & (light_delta > 10)
    usable = (contrast > 12) & detail & (light_delta < 35) & (painted_edge < 15)
    if allowed is not None:
        resized = np.asarray(Image.fromarray(np.asarray(allowed, dtype=np.uint8)).resize(
            (sw, sh_), Image.Resampling.NEAREST), dtype=bool)
        # Keep the entire brush tip inside the permitted parts.
        usable &= binary_erosion(resized, iterations=4)
    regions, _ = label(usable, np.ones((3, 3), dtype=bool))
    sizes = np.bincount(regions.ravel())
    xs, ys = w / sw, h / sh_
    choices = []
    for i in np.flatnonzero((sizes >= 12) & (sizes <= max(60, 0.0025 * sw * sh_))):
        if i == 0:
            continue
        yy, xx = np.nonzero(regions == i)
        pts = np.column_stack((xx, yy))
        center = pts.mean(axis=0)
        _, deviation, axes = np.linalg.svd(pts - center, full_matrices=False)
        major, minor = 4 * deviation / np.sqrt(len(pts))
        if major < 7 or major > 28 or major < 2 * minor:
            continue
        extent = min(0.38 * major, 8.0)
        a, b = center - axes[0] * extent, center + axes[0] * extent
        steps = np.rint(np.linspace(a, b, max(3, round(2 * extent)))).astype(int)
        if ((steps[:, 0] < 0) | (steps[:, 0] >= sw) | (steps[:, 1] < 0) | (steps[:, 1] >= sh_)).any():
            continue
        if (regions[steps[:, 1], steps[:, 0]] == i).mean() < 0.8:
            continue
        local = np.median(painted[yy, xx], axis=0)
        sample = np.median(source[yy, xx], axis=0)
        mix = local + 0.7 * (sample - local)
        # 明るさの細部（手本の明るさが細かく変わる所）でない印は、色味だけの細部。明るさは塗りの明るさのままにする（明るさの
        # 違いは影・明暗・ハイライトの工程が受け持つ。上の注）。手本の明るさがなめらかな所に、塗りと明るさの違う 1 色の筆を置くと、
        # 筆の縁が手本に無い明るさの段になった（B-450）
        relief_mark = float(relief[yy, xx].mean()) > 12
        if not relief_mark:
            mix = mix + float((local - mix) @ luminance)
        color = tuple(map(int, np.clip(mix, 0, 255).round()))
        width = max(1.8, min(4.0, float(minor) * 0.70)) / scale
        path = _drawing_order([(a[0] * xs, a[1] * ys), (b[0] * xs, b[1] * ys)], closed=False)
        stroke = sh.stroke("brush", color, width, path, "形に沿う細部", w, h, low=0.65, high=0.96)
        choices.append((float(contrast[yy, xx].mean()) * major, stroke, relief_mark))
    choices.sort(key=lambda item: item[0], reverse=True)
    picked = choices[:16 if allowed is None else 8]
    clips = {}
    for _, stroke, relief_mark in picked:
        # 明るさの細部の筆は、手本の明るさがなめらかでない所にだけ置く。色味だけの筆は、どれかの色がなめらかでない所に置く
        if relief_mark not in clips:
            clips[relief_mark] = detail_clip(reference, (w, h), by_color=not relief_mark)
        stroke["clip"] = clips[relief_mark]
    return [stroke for _, stroke, _ in picked]


def detail_clip(reference, size, *, by_color=False):
    """細部の筆が色を置いてよい所（bool の (h, w)）。手本のなめらかな所（human_paint._smooth_area。肌・空・布・金属の
    なめらかな色の変化。by_color なら色ごとに見て、どの色もなめらかな所）の外で、上下左右の隣もなめらかな所の外の画素。
    筆はこの外に色を置かない（stroke_render の clip）。

    細部の筆は 1 本に 1 色で、縁は 1〜2 画素で変わる。手本ではなめらかな所に筆の縁がかかると、手本に無い段になった（832×1216 の
    模型の絵 5 枚の細部の工程の絵で、なめらかな所に 166〜607 画素）。手本のなめらかな所には描き足す細部が無い（明るさの幅が
    SMOOTH_RANGE 以下）ので、そこへ伸びた筆の部分だけを置かない。筆を柔らかくしたり色を薄めたりすると、段は減っても細部の所の
    色まで手本から遠くなった（カピバラで、細部の所の手本との差 24.5 → 14.9 が 23.3 まで戻った）。隣もなめらかな所の外に限るのは、
    筆の色の端となめらかな所の画素が隣り合うと、そこが段になったため"""
    import numpy as np
    from PIL import Image
    from atelier.paint.human_paint import _smooth_area

    w, h = size
    ref = reference.convert("RGB")
    if ref.size != (w, h):
        ref = ref.resize((w, h), Image.Resampling.LANCZOS)
    a = np.asarray(ref, dtype=np.float32)
    if by_color:
        # 色味だけの細部の筆（明るさは塗りのまま）は、明るさが同じで色味だけが違う手本の細部にも置く。なめらかさは色ごとに見る
        rough = np.zeros(a.shape[:2], bool)
        for c in range(3):
            rough |= ~_smooth_area(np.repeat(a[..., c:c + 1], 3, axis=2))
    else:
        rough = ~_smooth_area(a)
    inner = rough.copy()
    inner[1:] &= rough[:-1]
    inner[:-1] &= rough[1:]
    inner[:, 1:] &= rough[:, :-1]
    inner[:, :-1] &= rough[:, 1:]
    return inner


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
