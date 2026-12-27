"""塗った絵の線を 1 回だけ読み、描き込みラフ・線画・清書の 3 つの工程に、同じ形の線を渡す。画面は使わない。

元の絵の線は 1〜2 画素しか無くにじんでいるので、先に網で 4 倍に広げ、その暗い筋を線の芯と太さにする。
線を読む網（`line_net.py`）は、どの筋が線かを選ぶのに使う。線を描かずに塗った絵では、網の図の線をそのままなぞる。
網を取れないとき（通信が無い、描く部品が無い）は None を返し、呼ぶ側（`stages.py`）が元の大きさの読み方で続ける。
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import numpy as np

GATE = (0.03, 0.28)    # 網の図が前より薄ければ線にせず、後ろより濃ければ筋の濃さのまま
ZOOM = 4               # 道の座標は、元の絵のこの倍
PEN = (22, 22, 25)
PEN_THICK = (0.78, 1.2)   # 線画の細いペンの太さ（元の絵の画素）。清書の太さの違いは、この狭い幅に縮める
SWEEP = (46.0, 90.0)   # 描き込みラフの、鉛筆で一息に引く長さ（元の絵の画素）
SWAY = 0.9             # 描き込みラフの手の揺れ（元の絵の画素）


@dataclass
class Lines:
    whole: list      # 引く線の道の全部 [(点 (y, x), 図の濃さと太さ)]
    clean: list      # 清書のストローク（元の絵の画素）
    pen: list        # 線画のストローク。清書と同じ形で、太さと色だけが違う
    rough: list      # 描き込みラフの鉛筆のストローク。同じ道を、一息の長さに分けて引く


def read(picture, points=None, person=False, stop=lambda: None, labels=None):
    """picture の線を読む。網が使えなければ None。person は人物の絵か（目を、体の点のまわりの濃い形で塗る）"""
    from atelier.dev.pro_flow import line_net
    try:
        big = line_net.widen(picture)
        stop()
        seen = line_net.look(big.resize((big.width // 2, big.height // 2), 4), stop)   # 4 = BOX
    except Exception:   # noqa: BLE001  網が無くても線は引ける。訳は記録に残し、呼ぶ側が画面に出す
        stop()   # 止めたための例外は、網が無いこととして扱わない
        logging.getLogger(__name__).warning("線を読む網を使えませんでした", exc_info=True)
        return None
    stop()
    return from_map(picture, big, seen, points, person, stop, labels)


def wide(a, size):
    from PIL import Image
    return np.asarray(Image.fromarray(np.asarray(a, np.float32)).resize(size, Image.Resampling.BILINEAR))


def even(seen, fat=1):
    """図の濃さをそろえる。fat は、筋の芯と 1〜2 画素ずれても重なるように太らせる幅"""
    from scipy import ndimage as nd
    on = seen[seen > 0.08]
    full = float(np.percentile(on, 90)) if on.size else 1.0
    return nd.gaussian_filter(nd.grey_dilation(np.clip((seen - 0.04) / (max(0.2, full) - 0.04), 0, 1), fat), 1.0)


def from_map(picture, big, seen, points=None, person=False, stop=lambda: None, labels=None):
    """4 倍に広げた絵 big と、その半分の大きさで読んだ図 seen から Lines"""
    from atelier.dev.pro_flow import brow_lines, eye_shape, figure_edge, line_eyes, line_pens, model_lines
    body = figure_edge.figure(picture, points, labels) if person else None
    gate = wide(np.clip((even(seen, 3) - GATE[0]) / (GATE[1] - GATE[0]), 0, 1), big.size)
    whole = model_lines.trace_furrows(big, gate, wide(even(seen), big.size), face=line_eyes.nose_and_mouth(points, ZOOM) if person else None,
                                      person=person, body=body)
    stop()
    dark, blobs, rings = eye_shape.read(big, ZOOM, points) if person else eye_shape.read_beasts(big, ZOOM)
    paths = line_eyes.without_irises(whole, blobs, ZOOM)
    shapes, paths = line_eyes.ink_shapes(dark, ZOOM, paths, ZOOM)
    shapes += line_eyes.iris_strokes(rings, ZOOM)
    if person:
        eyes = eye_shape.eyes_of(points)
        brows = brow_lines.read(picture, eyes, dark) if eyes else []
        shapes += line_eyes.brow_strokes(brows, math.dist(*eyes)) if eyes else []
        paths = line_eyes.calm_eyes(line_eyes.without_brows(paths, brows, ZOOM), picture, points, ZOOM)
        shapes += line_eyes.brow_strokes(line_eyes.lost_marks(picture, points, paths, ZOOM), math.dist(*eyes)) if eyes else []
    stop()
    clean = [scaled(s, 0.5) for s in line_pens.strokes(paths, picture, ZOOM, body=body) + shapes]   # 2 倍の紙の太さで決めてから戻す
    return Lines(whole, clean, [fine(s) for s in clean], sketch(whole, picture.size))


def scaled(stroke, k):
    """ストロークを k 倍の紙に置き直す"""
    return {**stroke, "width": stroke["width"] * k, "points": [((x + 0.5) * k - 0.5, (y + 0.5) * k - 0.5, p) for x, y, p in stroke["points"]]}


def fine(stroke):
    """清書のストロークを、同じ形のまま細いペンの線にする。塗りつぶす所（まつ毛と瞳）は形が変わらないよう太さも同じ"""
    if stroke["what"] == "まつ毛":
        return {**stroke, "color": PEN}
    low, high = PEN_THICK
    return {**stroke, "color": PEN, "width": low + (high - low) * min(1.0, stroke["width"] / 2.0),
            "points": [(x, y, 0.6 + 0.4 * p) for x, y, p in stroke["points"]]}


def sketch(paths, size):
    """描き込みラフ。清書と同じ道を、鉛筆で一息ずつ、少し揺らし、継ぎ目を重ねて引く"""
    from scipy import ndimage as nd
    from atelier.ai import rough_strokes
    from atelier.dev.pro_flow import line_paths
    rng = np.random.default_rng(5)
    unit = min(size)
    width = max(rough_strokes.MIN_WIDTH, unit * rough_strokes.WIDTH_SHARE)
    out = []
    for p, band in paths:
        q = line_paths.resample((p + 0.5) / ZOOM - 0.5)
        if len(q) < max(8, 0.012 * unit):   # 小さい所は線画で描く
            continue
        head = line_paths.headings(q)
        side = np.stack([-head[:, 1], head[:, 0]], 1)
        sway = nd.gaussian_filter1d(rng.normal(0, 1, len(q)), 12, mode="nearest") * math.sqrt(12 * 2 * math.sqrt(math.pi)) * SWAY / 2
        q = q + side * sway[:, None]
        at = 0
        while at < len(q) - 6:
            end = min(len(q), at + int(rng.uniform(*SWEEP)))
            end = len(q) if len(q) - end < 16 else end
            run = q[at:end:3] if (end - 1 - at) % 3 == 0 else np.concatenate([q[at:end:3], q[end - 1:end]])
            t = np.linspace(0, 1, len(run))
            press = 0.5 + 0.35 * np.sin(math.pi * np.clip(t, 0.06, 0.94)) ** 0.5 * min(1.0, 0.5 + float(np.median(band[:, 0])) / 2)
            out.append({"tool": rough_strokes.TOOL, "color": rough_strokes.COLOR, "width": width, "what": "細部",
                        "points": [(float(x), float(y), float(v)) for (y, x), v in zip(run, press)]})
            if end == len(q):
                break
            at = end - int(rng.uniform(4, 9))
    return out
