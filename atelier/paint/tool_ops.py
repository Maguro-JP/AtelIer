"""AI がアプリの道具で描くときの「操作」（1 本のストローク）。手本から作り（line_ops・fill_ops・refine_ops）、
tool_player が 1 つずつ Canvas の道具の経路（tool_stroke_begin → tool_stroke_to → tool_stroke_end）で実行する。

1 つの操作は、道具 1 つ・色 1 つ・太さ 1 つと、点と筆圧の列。紙に付けてから上げるまでの 1 本で、操作の間は道具を上げて移る。
色を替える・道具を替えるのは操作の間だけ（持ち替え）。模型の絵は手本として読むだけで、キャンバスに貼らない。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from atelier.paint import tool_motion

# 工程の画材（tool_motion.TOOLS の鍵、工程の印の tool）→ ブラシの欄の名前（atelier/paint/brush.py の PRESETS）
BRUSH_OF = {"pencil": "鉛筆", "color_pencil": "色鉛筆", "pen": "細いペン", "gpen": "Gペン",
            "brush": "筆", "watercolor": "水彩の筆", "eraser": "消しゴム", "blend": "馴染ませ",
            # 足した画材（brush.PRESETS の後ろの 5 つ）。頼みの語（phases.request_tool_medium）か、工程が名前で選ぶ
            "hard_pencil": "鉛筆（H）", "charcoal": "木炭", "pastel": "パステル", "brush_pen": "筆ペン", "kneaded_eraser": "練り消し"}
# アタリを色鉛筆で引くときの 1 本の色（水色。下描きを水色の色鉛筆で取る描き方が多い。値は私の推測）。
# 頼みに色の指定があれば指定が勝つ。決めるのは呼ぶ側（どの色で引くかを line_ops の color に渡す）
ATARI_COLOR = (70, 150, 220)
# 鉛筆の芯の 1 色（黒鉛の濃い灰色。濃さは筆圧と紙の目で変わる。値は私の推測）。ラフ画の鉛筆は手本の色を使わず、この 1 色で引く
PENCIL_COLOR = (70, 70, 70)
INK_DROP = 22    # 線の手本で、紙の明るさよりこれだけ暗い所を線とみる（これより薄い所は紙のトーンや線の縁のごく薄い所）
INK_LUM = 235   # 紙が明るくても、これより明るい所は線とみない


def ink_mask(rgb: np.ndarray) -> np.ndarray:
    """線の手本の、線とみる画素（bool）。紙の明るさは絵の明るい方から 1 割の所で測る（灰色の紙でも線を拾う）。
    決まった暗さ（明るさ 200 より暗い所）だけを線にすると、縮めた絵の細い線（灰色の 1〜2 画素）を落とした"""
    a = rgb.astype(np.float32)
    lm = a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114
    paper = float(np.percentile(lm, 90))
    return lm < min(INK_LUM, paper - INK_DROP)


@dataclass
class Op:
    """1 本のストローク。points は (N, 2) の絵の画素、pressures は (N,) の筆圧（0〜1）、size は筆圧 1 での太さ（画素）"""
    tool: str                      # tool_motion.TOOLS の鍵（速さと道具の先の形）
    color: tuple                   # (r, g, b)。このストロークが置く 1 色（消しゴムは使わない）
    size: float
    points: np.ndarray
    pressures: np.ndarray
    kind: str = "line"             # line・fill・erase
    group: object = None           # 塗りの色の順（fill_ops.shape_ops）。同じ group の操作が 1 色。無ければ None
    lead: float = 0.0              # 1 本の線の途中から切り出した操作が、元の線の始めから何画素進んだ所から始まるか（穂先の入りをやり直さない）
    length: float = field(init=False, default=0.0)

    def __post_init__(self):
        self.points = np.asarray(self.points, np.float64).reshape(-1, 2)
        self.pressures = np.clip(np.asarray(self.pressures, np.float64).reshape(-1), 0.0, 1.0)
        if len(self.pressures) != len(self.points):
            raise ValueError("筆圧の数は点の数と一致させてください")
        self.color = tuple(int(v) for v in self.color[:3])
        seg = np.hypot(*np.diff(self.points, axis=0).T) if len(self.points) > 1 else np.zeros(0)
        self.arc = np.concatenate([[0.0], np.cumsum(seg)])
        self.length = float(self.arc[-1])

    @property
    def brush(self) -> str:
        return BRUSH_OF.get(self.tool, "細いペン")

    def at(self, s: float):
        """道のり s での (x, y, 筆圧)"""
        if len(self.points) == 1:
            return float(self.points[0, 0]), float(self.points[0, 1]), float(self.pressures[0])
        s = min(max(s, 0.0), self.length)
        return (float(np.interp(s, self.arc, self.points[:, 0])), float(np.interp(s, self.arc, self.points[:, 1])),
                float(np.interp(s, self.arc, self.pressures)))


def rgb_on_white(img) -> np.ndarray:
    """PIL の絵（RGBA なら白い紙の上に置いた見え方）を uint8 の RGB にする"""
    if isinstance(img, np.ndarray):
        a = img
        if a.ndim == 3 and a.shape[2] == 4:
            al = a[..., 3:4].astype(np.float32) / 255.0
            return np.rint(a[..., :3] * al + 255.0 * (1 - al)).astype(np.uint8)
        return a[..., :3].astype(np.uint8)
    if img.mode in ("RGBA", "LA", "P"):
        im = img.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        return np.asarray(bg.convert("RGB"))
    return np.asarray(img.convert("RGB"))


ERASE_LOW = 0.85   # 消しゴムの入りと抜きの筆圧（消す強さ）。真ん中は押し切って消す（私の推測）
LINE_LOW = 0.35    # 筆圧で太さの変わらない道具（濃さだけが変わる道具を含む）の入りと抜きの筆圧の下限（私の推測）


def taper(u: np.ndarray, low: float, length: float | None = None, size: float | None = None, seed: int = 0) -> np.ndarray:
    """入りで上がり、途中で強弱があり、抜きで下がる筆圧の掛け率（stroke_pressure.human。low は端の一番弱い所）。
    前は左右対称の山（sin の 0.6 乗）で、途中の強弱が無く、筆圧で太さの変わらない道具（low=1）は筆圧が一定だった"""
    from atelier.paint.stroke_pressure import human
    return human(u, low, 1.0, length, size, seed=seed)


def stroke_to_op(st, tool: str, color, kind: str, width: int, size_cap: float | None = None, min_size: float = 1.0,
                 px_mm: float | None = None, press: bool = False, wide: float = 1.0) -> Op:
    """stroke_paths.Stroke（通り道と、その道が受け持つ画素）を操作にする。太さは道が受け持つ画素までの距離（need）から決め、
    筆圧は点ごとの need の割合と入り抜き（道具の low）を掛ける。筆圧で太さの変わらない道具（細いペン）は、太さだけが効く。
    px_mm を渡すと、太さを道具の実物の太さの範囲（tool_motion.size_range_px）に収める。塗り（fill）は、点の縁の薄い所で
    受け持つ画素が塗り残らないよう、点のほぼ塗りつぶせる半径（tool_fit.solid_share）で need を覆う太さにする。
    press（線の内側を押して埋める線。refine_ops の内側の描き足し）は、筆圧を塗りと同じ形にする（押して運び、入りと抜きだけ軽く、
    途中に浅い強弱）。受け持つ画素の割合では弱めない（弱めると穂先が細り、線の内側に紙が残った）。
    wide（1 より大きい数）を渡すと、太さを道具の実物の幅の wide 倍まで受ける（line_ops の wide）"""
    st.settle(width)
    need = np.maximum(np.asarray(st.need, np.float64) - 0.5, 0.5)
    if not len(need):
        need = np.array([0.5])
    half = float(np.percentile(need, 70))
    reach = half
    if kind == "fill":
        from atelier.paint.brush import PRESETS
        from atelier.paint.tool_fit import solid_share
        b = next((x for x in PRESETS if x.name == BRUSH_OF.get(tool, "")), None)
        if b is not None:
            reach = half / solid_share(b)
    size = max(min_size, 2.0 * reach)
    if size_cap is not None:
        size = max(min_size, min(size, size_cap))
    if px_mm is not None:
        lo, hi = tool_motion.size_range_px(tool, px_mm)
        size = max(min(min_size, lo), min(size, hi * max(1.0, float(wide))))
    t = tool_motion.TOOLS.get(tool, tool_motion.TOOLS["pen"])
    if len(st.path) > 1 and st.length > 0:
        u = st.arc / st.length
        seed = int(abs(st.path[0][0]) * 7 + abs(st.path[0][1]) * 13)
        if tool in ("eraser", "kneaded_eraser"):
            # 消しゴムは筆圧で消す強さが変わる。受け持つ画素の割合で弱めると消し残したので、押し切って消し、入りと抜きだけ弱める
            pr = taper(u, ERASE_LOW, st.length, size, seed)
        elif press:
            from atelier.paint.stroke_pressure import fill
            pr = fill(st.path, size)
        else:
            low = t.low if t.width_by_pressure else LINE_LOW
            pr = np.clip(need / max(half, 1e-6), 0.1, 1.0) * taper(u, low, st.length, size, seed)
    else:
        pr = np.ones(len(st.path))
    return Op(tool, color, size, st.path, pr, kind)


def order_near(groups: list, start=(0.0, 0.0)) -> list:
    """塊（center を持つ物）を、今の位置から近い順に並べる（大きい順に並べると、遠くと近くを行き来した）"""
    left = list(groups)
    out = []
    cur = np.asarray(start, np.float64)
    while left:
        i = min(range(len(left)), key=lambda k: float(np.hypot(*(np.asarray(left[k].center) - cur))))
        g = left.pop(i)
        out.append(g)
        cur = np.asarray(g.center, np.float64)
    return out


PLACE_LINK = 0.06   # 線の真ん中どうしがこれ（絵の対角線に対する割合）より近い線は、同じ場所の線（顔・手・髪の束）とみる（私の推測）
PLACE_SPAN = 0.25   # 1 つの場所の広さの上限（対角線に対する割合）。つながった線で絵全体が 1 つの場所にならないよう、超えたら分ける
PLACE_TILE = 1 / 6  # 広すぎる場所を分ける升の辺（対角線に対する割合）


def places(mids: np.ndarray, size) -> np.ndarray:
    """線の真ん中の点 mids（(N, 2) の x, y）を、場所（線の密集した所）に分け、点ごとの場所の番号を返す。
    近い線どうしをつないだ塊を 1 つの場所にし、広すぎる塊は升で分ける"""
    mids = np.asarray(mids, np.float64).reshape(-1, 2)
    n = len(mids)
    if not n:
        return np.zeros(0, np.int64)
    diag = float(np.hypot(*size))
    link = max(1.0, PLACE_LINK * diag)
    parent = np.arange(n)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    cell = np.floor(mids / link).astype(np.int64)
    bucket: dict = {}
    for i, (cx, cy) in enumerate(cell.tolist()):
        bucket.setdefault((cx, cy), []).append(i)
    for (cx, cy), idx in bucket.items():
        near = [j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in bucket.get((cx + dx, cy + dy), ())]
        near = np.array(near)
        for i in idx:
            close = near[np.hypot(*(mids[near] - mids[i]).T) <= link]
            for j in close.tolist():
                a, b = find(i), find(j)
                if a != b:
                    parent[max(a, b)] = min(a, b)
    root = np.array([find(i) for i in range(n)])
    tile = max(1.0, PLACE_TILE * diag)
    key = {}
    out = np.empty(n, np.int64)
    for r in np.unique(root).tolist():
        sel = np.nonzero(root == r)[0]
        wide = float(np.ptp(mids[sel], axis=0).max()) > PLACE_SPAN * diag
        for i in sel.tolist():
            k = (r,) + (tuple(np.floor(mids[i] / tile).astype(int).tolist()) if wide else ())
            out[i] = key.setdefault(k, len(key))
    return out


def order_by_place(starts, ends, mids, size, start=None) -> list:
    """線（始まり・終わり・真ん中の点）を描く順の添字の表にする。場所（places）の線を全部描き終えてから次の場所へ移り、
    次の場所は今の筆の位置から一番近い線のある場所。場所の中は今の位置から始まりが一番近い線へ順に移る。
    前は線を近い順にだけ並べ、密集した所の線を少し描いては離れ、あとでまた戻ってきた（場所の行き来）"""
    starts = np.asarray(starts, np.float64).reshape(-1, 2)
    ends = np.asarray(ends, np.float64).reshape(-1, 2)
    n = len(starts)
    if n < 2:
        return list(range(n))
    place = places(mids, size)
    left = np.ones(n, bool)
    at = starts[0] if start is None else np.asarray(start, np.float64)
    out = []
    while left.any():
        d = np.where(left, np.hypot(*(starts - at).T), np.inf)
        here = place == place[int(np.argmin(d))]   # 一番近い線のある場所へ移り、その場所を描き終える
        while (left & here).any():
            d = np.where(left & here, np.hypot(*(starts - at).T), np.inf)
            j = int(np.argmin(d))
            left[j] = False
            out.append(j)
            at = ends[j]
    return out

