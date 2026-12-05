"""AI がアプリの道具で描くときの、画材ごとの寸法と運び（鉛筆・色鉛筆・細いペン・G ペン・筆・消しゴム）。

値は実物の寸法と使い方から決める（出典と日付は docs/knowledge/tech/2026-12-06-drawing-tools.md）。
- 絵の長い辺を B5 の原稿の長い辺 257 mm とみて、mm を画素に直す（私の推測。印刷の原稿で多い大きさ）
- 速さは手で描く線の速さの上限。手書きの線は 1 画あたり 10〜100 mm/秒、ふだんの字は 100〜200 mm/秒、
  なぞる線は 35〜51 mm/秒（下の出典）。下描き（鉛筆・色鉛筆）は字の速さ、ペン入れはなぞる速さに近い値にした（私の推測）
- 穂先の太さ: 鉛筆は 0.5 mm の芯、色鉛筆は削った先で 0.8 mm ほど、細いペン（丸ペン・ミリペン）は 0.1〜0.3 mm で筆圧で
  ほぼ変わらない、G ペンは筆圧で 0.1〜1.0 mm（主線は 0.5 mm ほど）、筆は塗る所の広さで替える
- 道具が置く色は 1 つ。鉛筆は芯の色、色鉛筆はその 1 本の色、ペンはインクの色、筆はいま付けている 1 色
道具が置く線の太さは、手本の線の太さ（tool_ops.stroke_to_op）を、この道具の実物の太さの範囲（size_range_px）に収めた物。
手本の線が道具より太ければ、太くせずに何本も並べて引く（細いペンで面をはみ出して太く塗っていたのを止める）。
"""
from __future__ import annotations

import math

PAPER_LONG_MM = 257.0     # 絵の長い辺を B5 の長い辺とみる（私の推測）
TRAVEL_MM_S = 300.0       # 筆を上げて次の所へ移る速さの上限（描く速さより速い。私の推測）
PEN_LIFT_S = 0.05         # 筆を上げて置き直す最短の秒（1 コマ 16 ミリ秒の 3 倍。同じコマで 2 本の線が進まない）
SWITCH_S = 0.35           # 道具・色を持ち替える間の秒（私の推測）
DOT_S = 0.08              # 点を打つ 1 手の秒（私の推測）
PEAK = 1.6                # 1 画の速さの山（真ん中）が平均の何倍か。入りと抜きは平均の 0.73 倍（1 画の速さは山が 1 つ）
EASE = 1.0 - 1.0 / PEAK


class Tool:
    """1 つの画材。tip_mm は穂先の太さ（直径、筆圧が 1 のとき）、low は入り抜き（筆圧の一番弱い所）での太さの割合、
    speed_mm_s は描く速さの上限"""

    def __init__(self, key, name, tip_mm, low, speed_mm_s, width_by_pressure=True):
        self.key, self.name, self.tip_mm, self.low = key, name, tip_mm, low
        self.speed_mm_s, self.width_by_pressure = speed_mm_s, width_by_pressure

    def pressure(self, u: float) -> float:
        """ストロークの進み u（0〜1）での筆圧。入りと抜きで 0、真ん中で 1（太さの割合は low から 1 まで）"""
        return math.sin(math.pi * min(1.0, max(0.0, u))) ** 0.6

    def radius_px(self, u: float, px_mm: float) -> float:
        """進み u での穂先の半径（画素）。筆圧で太さの変わる画材だけが入り抜きで細くなる"""
        k = self.low + (1.0 - self.low) * self.pressure(u) if self.width_by_pressure else 1.0
        return 0.5 * self.tip_mm * px_mm * k

    def speed_px(self, px_mm: float) -> float:
        """描く速さの平均（画素／秒）。入り抜きの山が上限を超えないように、上限を PEAK で割る"""
        return self.speed_mm_s * px_mm / PEAK


TOOLS = {
    "pencil": Tool("pencil", "鉛筆", 0.5, 0.8, 150.0),                       # 芯 0.5 mm。筆圧は濃さに出て太さはあまり変わらない
    "color_pencil": Tool("color_pencil", "色鉛筆", 0.8, 0.7, 150.0),         # 削った先 0.8 mm ほど
    "pen": Tool("pen", "細いペン", 0.3, 1.0, 60.0, width_by_pressure=False),  # 丸ペン・ミリペン。太さは一定
    "gpen": Tool("gpen", "G ペン", 1.0, 0.1, 60.0),                           # 筆圧で 0.1〜1.0 mm
    "brush": Tool("brush", "筆", 4.0, 0.6, 120.0),                            # 太さは塗る所で替える（下の BRUSH_MM）
    "watercolor": Tool("watercolor", "水彩の筆", 4.0, 0.6, 120.0),
    "eraser": Tool("eraser", "消しゴム", 5.0, 1.0, 120.0, width_by_pressure=False),   # 練り消しの先 5 mm ほどでなぞる
}
BRUSH_MM = (2.0, 20.0)    # 面を塗る筆の太さ（直径）の下限と上限。細い面は細い丸筆、広い面は平筆（私の推測）
# 消しゴムの先の太さ（直径）の下限と上限。細い所はペン型の消しゴム（丸い芯 2.3 mm）、広い所は練り消し 5 mm ほど（私の推測）
ERASER_MM = (2.3, 5.0)
MIN_PX = 1.0              # 小さい絵では実物の太さが 1 画素より細くなる。そのときも 1 画素の線にする（見えない線を引かない）
LINE_TOOL = "pen"         # 画材の指定の無い移り（途中の絵・描き終わりの絵）の線
FILL_TOOL = "brush"       # 画材の指定の無い移りの面


def size_range_px(key: str, px_mm: float) -> tuple[float, float]:
    """道具の穂先の太さ（直径、画素）の下限と上限。実物の寸法（上の TOOLS の tip_mm と low、筆は BRUSH_MM、消しゴムは ERASER_MM）
    を画素に直し、1 画素より細くしない"""
    if key in ("brush", "watercolor"):
        lo, hi = BRUSH_MM
    elif key == "eraser":
        lo, hi = ERASER_MM
    else:
        t = TOOLS.get(key, TOOLS[LINE_TOOL])
        hi = t.tip_mm
        lo = t.tip_mm * (t.low if t.width_by_pressure else 1.0)
    return max(MIN_PX, lo * px_mm), max(MIN_PX, hi * px_mm)


def px_per_mm(size) -> float:
    """絵の大きさ（幅, 高さ）から、1 mm が何画素か"""
    return max(size) / PAPER_LONG_MM


def tool_for(name: str | None, kind: str) -> Tool:
    """移りの画材（印の tool）と動きの種類（line・fill・erase）から、使う画材。消すときはいつも消しゴム。
    線の画材（鉛筆・色鉛筆・ペン・G ペン）の工程で面が出たら、その面は同じ画材で塗りつぶす（持ち替えない）"""
    if kind == "erase":
        return TOOLS["eraser"]
    got = TOOLS.get(name or "")
    if got is not None:
        return got
    return TOOLS[LINE_TOOL if kind == "line" else FILL_TOOL]


def ease(u):
    """ストロークの道のりの進み u（0〜1）を、時刻の割合へ写す。dτ/du = 1 + EASE·cos(2πu) なので、
    入りと抜き（u が 0 と 1 の近く）はゆっくり、真ん中は速い。単調に増え、ease(0)=0、ease(1)=1"""
    import numpy as np
    u = np.clip(u, 0.0, 1.0)
    return u + EASE * np.sin(2 * np.pi * u) / (2 * np.pi)


def ease_table(n: int = 1025):
    """ease の逆（時刻の割合 → 道のりの進み）を引くための表 (時刻の割合, 進み)"""
    import numpy as np
    u = np.linspace(0.0, 1.0, n)
    return ease(u), u
