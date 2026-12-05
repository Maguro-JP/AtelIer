"""描いたレイヤーと手本を比べて、どこまで近いかを数え、描き足し・消しの操作を作る（完成するまで描く）。

- 線の工程: 手本の線（インク）を覆った割合（cover）と、手本に線の無い所へ描いた割合（extra）。手本に無い所へ描いた線は
  消しゴムのストロークでなぞって消し、そのあとで足りない所を細い道具で描き足す（消してから描く）
- 塗りの工程: 塗る所（手本が下の見え方と違う所）の色の差の平均と、差が小さい画素の割合（close）。塗らない所に付いた色は
  消しゴムで消し、色の違う所は細い筆で、その所の 1 色ずつ塗り直す
繰り返すたびに道具の太さの上限を下げる（細い道具・小さい筆に持ち替える）。止めるのは呼ぶ側で、進みが止まったとき
（progressed が False を続けて返したとき）だけ。回数と秒では切らない。
"""
from __future__ import annotations

import numpy as np

from atelier.paint.fill_ops import fill_ops
from atelier.paint.line_ops import line_ops
from atelier.paint.stroke_marks import dilate, label
from atelier.paint.stroke_paths import cell_size, pieces, trace
from atelier.paint.tool_ops import ink_mask, rgb_on_white, stroke_to_op

DRAWN_ALPHA = 48     # 描いた線とみるレイヤーの濃さ（0〜255）
LINE_TOL = 2         # 手本の線からこの画素までは「線の上」とみる（線の縁の揺れ）
COLOR_TOL = 24       # 色の差（各色の差の最大）がこれ以下なら合っている
REGION_MIN = 10      # 手本と下の見え方の差がこれより大きい所を「塗る所」とみる
SPECK = 3            # これより小さい外れ（画素の数）は直さない（紙の目・縁の 1 画素の揺れ）
PROGRESS_MIN = 0.002   # 誤りがこれだけ減らない回は「進まなかった」とみる
ERASE_MARGIN = 2.0     # 消しゴムを消す線より広くする幅（直径。左右 1 画素ずつ）


def target_ink(sample) -> np.ndarray:
    return ink_mask(rgb_on_white(sample))


def drawn_ink(layer_rgba: np.ndarray) -> np.ndarray:
    return layer_rgba[..., 3] >= DRAWN_ALPHA


def composite(below_rgb: np.ndarray, layer_rgba: np.ndarray, opacity: float = 1.0) -> np.ndarray:
    """下の見え方の上にレイヤー（前乗算でない RGBA）を重ねた見え方"""
    a = layer_rgba[..., 3:4].astype(np.float32) / 255.0 * opacity
    return np.rint(below_rgb.astype(np.float32) * (1 - a) + layer_rgba[..., :3].astype(np.float32) * a).astype(np.uint8)


def score_lines(layer_rgba: np.ndarray, sample) -> dict:
    t = target_ink(sample)
    d = drawn_ink(layer_rgba)
    n = max(1, int(t.sum()))
    cover = float((t & dilate(d, 1)).sum()) / n
    extra = float((d & ~dilate(t, LINE_TOL)).sum()) / n
    return {"cover": round(cover, 4), "extra": round(extra, 4), "error": round((1 - cover) + extra, 4)}


def region_of(sample, below) -> np.ndarray:
    A, B = rgb_on_white(sample).astype(np.int16), rgb_on_white(below).astype(np.int16)
    return np.abs(A - B).max(axis=2) > REGION_MIN


def score_colors(visible_rgb: np.ndarray, sample, region: np.ndarray) -> dict:
    A = rgb_on_white(sample).astype(np.int16)
    d = np.abs(visible_rgb.astype(np.int16) - A).max(axis=2)
    n = max(1, int(region.sum()))
    mean = float(d[region].mean()) if region.any() else 0.0
    close = float((d[region] <= COLOR_TOL).sum()) / n
    outside = float(((d > COLOR_TOL) & ~region).sum()) / n
    return {"mean_diff": round(mean, 2), "close": round(close, 4), "outside": round(outside, 4),
            "error": round((1 - close) + outside, 4)}


def _erase_ops(mask: np.ndarray, width: int, cap: float, start) -> list:
    """消す所（bool）を、消しゴムでなぞるストロークにする。小さい外れ（SPECK 画素未満）はなぞらない"""
    if mask.sum() < SPECK:
        return []
    lab, n = label(mask)
    if n:
        sizes = np.bincount(lab.ravel(), minlength=n + 1)
        keep = sizes >= SPECK
        keep[0] = False
        mask = keep[lab]
    if not mask.any():
        return []
    key = np.where(mask, 0, -1).astype(np.int32)
    ops = []
    h, w = mask.shape
    for pc in pieces(key, ["erase"], cell_size((w, h))):
        for st in trace(pc, width, max(1.0, pc.thickness_px() / 2.0)):
            op = stroke_to_op(st, "eraser", (255, 255, 255), "erase", width, size_cap=cap)
            # 消しゴムの縁は柔らかい（硬さ 0.85）ので、消す線より 1 画素ずつ広くなぞる。同じ太さでなぞると線の縁が薄く残り、
            # 次の回でも細い残りをなぞるだけで減らなくなった
            op.size += ERASE_MARGIN
            ops.append(op)
    return ops


def refine_lines(layer_rgba: np.ndarray, sample, tool: str, color, round_no: int, start=(0.0, 0.0)) -> list:
    """線の工程の描き足しと消し。round_no が進むほど道具の太さの上限を下げる"""
    t = target_ink(sample)
    d = drawn_ink(layer_rgba)
    h, w = t.shape
    cap = max(1.0, 6.0 / (1 + round_no))
    extra = d & ~dilate(t, LINE_TOL)
    ops = _erase_ops(extra, w, max(2.0, cap * 2), start)
    missing = t & ~dilate(d, 1)
    if missing.sum() >= SPECK:
        ops += line_ops(sample, tool, color=color, start=start, size_cap=cap, only=missing)
    return ops


def refine_fill(layer_rgba: np.ndarray, below_rgb: np.ndarray, sample, tool: str, round_no: int, start=(0.0, 0.0)) -> list:
    """塗りの工程の描き足しと消し。塗らない所に付いた色を消してから、色の違う所を細い筆で塗り直す"""
    region = region_of(sample, below_rgb)
    vis = composite(below_rgb, layer_rgba)
    A = rgb_on_white(sample)
    h, w = region.shape
    bad = np.abs(vis.astype(np.int16) - A.astype(np.int16)).max(axis=2) > COLOR_TOL
    cap = max(2.0, 40.0 / (1 + round_no))
    ops = _erase_ops(bad & ~region & (layer_rgba[..., 3] > 0), w, cap, start)
    fix = bad & region
    if fix.sum() >= SPECK:
        # 消す所を消したあとの見え方から塗り直す（消した所は下の見え方に戻る）
        vis2 = vis.copy()
        gone = bad & ~region
        vis2[gone] = below_rgb[gone]
        ops += fill_ops(A, vis2, tool, start=start, size_cap=cap, only=fix)
    return ops


def progressed(errors: list) -> bool:
    """誤りの数字の並びから、まだ進んでいるか。最後の 2 回が続けて PROGRESS_MIN より減らなければ止まったとみる"""
    if len(errors) < 3:
        return not errors or errors[-1] > 0
    if errors[-1] <= 0:
        return False
    return (errors[-3] - errors[-2]) > PROGRESS_MIN or (errors[-2] - errors[-1]) > PROGRESS_MIN
