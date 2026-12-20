"""人の手と同じ形の筆圧の列（入りで上がり、途中で強弱があり、抜きで下がる）を作る。

AI が描くストローク（Pro の線の工程、Plus と Pro の道具の操作、塗り）は、どれもここで筆圧の列を作る。
前は線の筆圧を左右対称の山（sin の 0.6 乗）で作り、塗りと目安の線は筆圧を一定（1.0 や 0.9）にしていた。
筆圧で太さの変わる道具でも、AI の線は真ん中が同じ太さの管になり、塗りには入りも抜きも無かった。

人の線の筆圧（作画ソフトの筆圧の記録で見られる形。出典は docs/knowledge/tech/2026-12-20-pressure-all-tools.md）:
- 入りは短く（紙に付けてすぐ押す）、抜きは長い（払いながら筆を上げる）
- 途中の筆圧は一定でなく、ゆるい波で強くなったり弱くなったりする
同じ線は何度描いても同じ筆圧になるよう、波の位相は種（seed）で決める（乱数を使わない）。
"""
from __future__ import annotations

import math

import numpy as np

RISE = 3.0      # 入りの長さ（太さの何倍か）。紙に付けてから押し切るまで（私の推測）
FALL = 6.0      # 抜きの長さ（太さの何倍か）。払いは入りより長い（私の推測）
# 入りと抜きの長さの、線の長さに対する割合の下限と上限（短い線でも入りと抜きを残す）。上限を 0.3・0.45 にすると、
# 短い線（アタリの肩の印など）がほとんど入りと抜きだけになって薄れ、線から離れた物に見えて検品が崩れとして拾った
RISE_SHARE = (0.06, 0.15)
FALL_SHARE = (0.1, 0.25)
SWELL = 0.12    # 途中の強弱の深さ（一番強い所から何割弱くなるか。私の推測）
WAVE = 20.0     # 強弱の波 1 つの長さ（太さの何倍か。私の推測）
WAVES_MOST = 3.0   # 1 本の中の強弱の波の数の上限（細い長い線で筆圧が細かく波打つと震えた線に見える。私の推測）


def _smooth(k):
    k = np.clip(k, 0.0, 1.0)
    return k * k * (3.0 - 2.0 * k)


def human(u, low: float = 0.3, high: float = 1.0, length: float | None = None, size: float | None = None,
          swell: float = SWELL, seed: int = 0, rise: float = RISE, fall: float = FALL):
    """道のりの進み u（0〜1。数か配列）での筆圧。端は low、真ん中の一番強い所は high。
    length（線の長さ、画素）と size（筆圧 1 での太さ、画素）を渡すと、入りと抜きの長さと強弱の波の数を太さに合わせる"""
    arr = np.clip(np.asarray(u, np.float64), 0.0, 1.0)
    if length and size and length > 0:
        r = min(max(rise * size / length, RISE_SHARE[0]), RISE_SHARE[1])
        f = min(max(fall * size / length, FALL_SHARE[0]), FALL_SHARE[1])
        waves = min(WAVES_MOST, max(1.0, length / max(1.0, WAVE * size)))
    else:
        r, f, waves = 0.15, 0.25, 1.0
    envelope = _smooth(arr / r) * _smooth((1.0 - arr) / f)
    phase = (seed * 0.6180339887) % 1.0 * 2.0 * math.pi
    # 強弱は入りと抜きの間だけに掛ける（端の筆圧は low のまま）
    wave = 1.0 - swell * (0.5 - 0.5 * np.cos(2.0 * math.pi * waves * arr + phase))
    out = low + (high - low) * envelope * wave
    return float(out) if np.ndim(u) == 0 else out


def ends(u, peak: float, low_share: float = 0.6, length: float | None = None, size: float | None = None):
    """真ん中は一定の筆圧 peak のまま、入りと抜きだけを付ける（目安の真っ直ぐな線。途中で太さを変えると、
    縮めて見たとき線が段になって切れて見えた）。端は peak × low_share"""
    return human(u, peak * low_share, peak, length, size, swell=0.0)


FILL_LOW = 0.85    # 塗りの入りと抜きの筆圧。押し付けて運ぶので端でも弱めすぎない（細くすると帯の端に塗り残しが出た。私の推測）
FILL_SWELL = 0.4   # 塗りの途中の強弱。端と真ん中の差（1 − FILL_LOW）に対する割合で、筆圧にして 0.06 ほど（線より浅い。私の推測）


def fill(points, size: float):
    """塗りのストロークの点の列に付ける筆圧の列。押し付けて運び、入りと抜きだけ軽く、途中に浅い強弱を付ける"""
    u, total = along(points)
    if len(u) < 2 or total <= 0:
        return np.ones(len(u))
    seed = int(abs(points[0][0]) * 7 + abs(points[0][1]) * 13)
    return human(u, FILL_LOW, 1.0, total, size, swell=FILL_SWELL, seed=seed)


def along(points) -> tuple[np.ndarray, float]:
    """点の列（(x, y, ...) の並び）の道のりの進み（0〜1）と長さ"""
    p = np.asarray([q[:2] for q in points], np.float64).reshape(-1, 2)
    if len(p) < 2:
        return np.zeros(len(p)), 0.0
    seg = np.hypot(*np.diff(p, axis=0).T)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    total = float(arc[-1])
    return (arc / total if total > 0 else np.zeros(len(p))), total
