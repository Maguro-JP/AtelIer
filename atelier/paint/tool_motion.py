"""AI がアプリの道具で描くときの、画材ごとの寸法と運び（鉛筆・色鉛筆・細いペン・G ペン・筆・消しゴム）。

値は実物の寸法と使い方から決める（出典と日付は docs/knowledge/tech/2026-12-06-drawing-tools.md）。
- 絵の長い辺を B5 の原稿の長い辺 257 mm とみて、mm を画素に直す（私の推測。印刷の原稿で多い大きさ）
- 速さは手で描く線の速さの上限。手書きの線は 1 画あたり 10〜100 mm/秒、ふだんの字は 100〜200 mm/秒、
  なぞる線は 35〜51 mm/秒（下の出典）。下描き（鉛筆・色鉛筆）は字の速さ、ペン入れはなぞる速さに近い値にした（私の推測）
- 穂先の太さ: 鉛筆は 0.5 mm の芯、色鉛筆は削った先で 0.8 mm ほど、細いペン（丸ペン）は筆圧で 0.1〜0.3 mm、G ペンは筆圧で 0.1〜1.0 mm（主線は 0.5 mm ほど）、筆は塗る所の広さで替える
- 道具が置く色は 1 つ。鉛筆は芯の色、色鉛筆はその 1 本の色、ペンはインクの色、筆はいま付けている 1 色
道具が置く線の太さは、手本の線の太さ（tool_ops.stroke_to_op）を、この道具の実物の太さの範囲（size_range_px）に収めた物。
手本の線が道具より太ければ、太くせずに何本も並べて引く（細いペンで面をはみ出して太く塗っていたのを止める）。
"""
from __future__ import annotations

import math
import os

PAPER_LONG_MM = 257.0     # 絵の長い辺を B5 の長い辺とみる（私の推測）
TRAVEL_MM_S = 300.0       # 筆を上げて次の所へ移る速さの上限（描く速さより速い。私の推測）
PEN_LIFT_S = 0.05         # 筆を上げて置き直す最短の秒（1 コマ 16 ミリ秒の 3 倍。同じコマで 2 本の線が進まない）
SWITCH_S = 0.35           # 道具・色を持ち替える間の秒（私の推測）
DOT_S = 0.08              # 点を打つ 1 手の秒（私の推測）
# 1 画の速さの山（真ん中）が平均の何倍か。1.0 で 1 画の始めから終わりまで同じ速さ（2026-12-13、利用者の指摘「途中で急加速しない、
# 一定の速さで」）。前の 1.6 では入りと抜きが平均の 0.73 倍、真ん中が 1.6 倍で、1 本の途中で 2.2 倍に速まって見えた
PEAK = 1.0
EASE = 1.0 - 1.0 / PEAK
# Pro で描く様子の一番遅い速さ。上の道具ごとの速さ（人の手の速さ）の何倍か。Pro の工程（線の工程の ToolPlayer の pace の下限と、
# 色の工程の replay_job.ReplayJob の筆）はこれより遅く見せない。置く画素・ストロークの形と数・工程は変えず、1 コマに進む道のり（歩幅）
# だけを大きくする。0.1.318 の色の工程の 2 倍と、線の工程の 1 倍（人の手の速さ）では、1 コマに数画素ずつしか進まず、
# 実寸の清書が 150 秒ほどかかって時間がかかりすぎた。値は私の推測で、速さを変えるときはここだけを直す
PRO_SPEED = 4.0
# Plus で描く様子の筆の速さ。上の道具ごとの速さ（人の手の速さ）の何倍か。Plus の再生（plus_reveal の InkTraceReplay・ColorReplay）は
# 工程ごとに 1 コマに進む区切りの大きさが違い、1 コマに 1 区切りでは線の工程が速すぎ、塗りの工程が遅すぎた。どの工程もこの速さの
# 筆の道のりで進める（brush_reveal.Player._paced_step）。前の速さは工程によって人の手の 0.5〜3.9 倍とそろわず、一番速かった線画
# （3.9 倍）に Pro の一番遅い速さ（PRO_SPEED）を合わせた。Plus は生成した絵をなぞる分だけ Pro より筆の本数が少ないので、同じ倍率でも
# 全体の時間は Pro より短い。値は私の推測
PLUS_SPEED = PRO_SPEED
# 描く様子の速さの表（人の手の速さの何倍か）。Pro と Plus で別の表にし、初回の速さだけを持つ。直しは、回を重ねるごとに 2 倍ずつ速くする。
# 直しは、同じ工程の絵がその絵の中でもう一度届いた回（Pro は検品のあとの描き直し・崩れの直し・「（直し）」のレイヤー、
# Plus は補修となぞり直し）。直しは回数が多くなるので回を重ねるほど速く見せ、初回の魅せる所に時間を回す。
# 前は直しの 2 回目から 8 倍のままで、直しの多い絵では同じ速さの直しがいつまでも続いて見えた（F216）。上限は見え方には置かない。
# 速さを変えるときは、この表だけを直す。工程ごとに変えたいときは *_STAGE_SPEEDS に {レイヤーの種類: 初回の速さ} を足す（既定では使わない）。
# Pro の線の工程（ToolPlayer の線）も同じ表の値を、人の手の速さ（ToolPlayer.LINE_SPEED）に掛けて使う（line_ratio。前は #418 で
# 人の手の速さのままだったが、2026-12-20 の利用者の指定で線の工程も例外にしない）
PRO_FIRST = 2.0
PLUS_FIRST = 4.0
ROUND_RATIO = 2.0   # 直しの 1 回ごとに掛ける速さ
PRO_STAGE_SPEEDS: dict = {}
PLUS_STAGE_SPEEDS: dict = {}
# 高速モード（設定のデバッグの「高速モード」。atelier/app/settings.apply_debug が入れる）。オンなら Pro・Plus のどの工程も直しも
# FAST_SPEED 倍か、それより速い直しの速さで描く。筆を上げて移る・1 コマに 1 本・置く画素は変えない。16 倍は私の推測（試すときに待たない速さ）
# 環境変数 ATELIER_FAST=1 でも入る（窓の経路で描かせる試験を 16 倍で流すため。tests/fast_mode.py。速さそのものを測る試験は外して流す）
FAST = os.environ.get("ATELIER_FAST") == "1"
FAST_SPEED = 16.0


def first_speed(kind=None, plus: bool = False) -> float:
    """工程 kind（レイヤーの種類）の初回の速さ。plus は Plus の表"""
    stages, first = (PLUS_STAGE_SPEEDS, PLUS_FIRST) if plus else (PRO_STAGE_SPEEDS, PRO_FIRST)
    return float(stages.get(kind, first))


def round_ratio(rounds: int = 0) -> float:
    """rounds 回目の速さが、初回の何倍か（初回 1、直しの 1 回目 2、2 回目 4、3 回目 8）"""
    return ROUND_RATIO ** min(30, max(0, int(rounds or 0)))   # 30 回目で 10 億倍。それより先は数があふれるだけで、見え方は変わらない


def line_ratio(kind=None, rounds: int = 0) -> float:
    """Pro の線の工程で、紙に付けて引く速さ（人の手の速さ、ToolPlayer.LINE_SPEED）に掛ける倍率。ほかの工程と同じ Pro の表の値
    （初回 2 倍、直しは 1 回ごとに 2 倍ずつ。利用者の指定で線の工程も例外にしない）。高速モードなら FAST_SPEED 以上"""
    return stage_speed(kind, rounds)


def stage_speed(kind=None, rounds: int = 0, plus: bool = False) -> float:
    """工程 kind の rounds 回目の描く様子の速さ（人の手の何倍か）。rounds は 0 が初回、n が直しの n 回目。
    plus は Plus の表、外すと Pro の表。高速モード（FAST）なら、FAST_SPEED より遅くしない"""
    x = first_speed(kind, plus) * round_ratio(rounds)
    return max(x, FAST_SPEED) if FAST else x


class Tool:
    """1 つの画材。tip_mm は穂先の太さ（直径、筆圧が 1 のとき）、low は入り抜き（筆圧の一番弱い所）での太さの割合、
    speed_mm_s は描く速さの上限"""

    def __init__(self, key, name, tip_mm, low, speed_mm_s, width_by_pressure=True):
        self.key, self.name, self.tip_mm, self.low = key, name, tip_mm, low
        self.speed_mm_s, self.width_by_pressure = speed_mm_s, width_by_pressure

    def pressure(self, u: float) -> float:
        """ストロークの進み u（0〜1）での筆圧。入りと抜きで 0、真ん中で 1（太さの割合は low から 1 まで）"""
        return math.sin(math.pi * min(1.0, max(0.0, u))) ** 0.6

    def speed_px(self, px_mm: float) -> float:
        """描く速さの平均（画素／秒）。入り抜きの山が上限を超えないように、上限を PEAK で割る"""
        return self.speed_mm_s * px_mm / PEAK


TOOLS = {
    "pencil": Tool("pencil", "鉛筆", 0.5, 0.8, 150.0),                       # 芯 0.5 mm。筆圧は濃さに出て太さはあまり変わらない
    "color_pencil": Tool("color_pencil", "色鉛筆", 0.8, 0.7, 150.0),         # 削った先 0.8 mm ほど
    "pen": Tool("pen", "細いペン", 0.3, 0.3, 60.0),   # 丸ペン。筆圧で 0.1〜0.3 mm（ペン先が開く）
    "gpen": Tool("gpen", "G ペン", 1.0, 0.1, 60.0),                           # 筆圧で 0.1〜1.0 mm
    "brush": Tool("brush", "筆", 4.0, 0.6, 120.0),                            # 太さは塗る所で替える（下の BRUSH_MM）
    "watercolor": Tool("watercolor", "水彩の筆", 4.0, 0.6, 120.0),
    "eraser": Tool("eraser", "消しゴム", 5.0, 1.0, 120.0, width_by_pressure=False),   # 練り消しの先 5 mm ほどでなぞる
    "blend": Tool("blend", "馴染ませ", 6.0, 0.6, 120.0),   # 色を置かずに境目の色を混ぜる筆。塗りの筆より少し太い（私の推測）
    # 足した画材。寸法はどれも私の推測（確かめていない）
    "hard_pencil": Tool("hard_pencil", "鉛筆（H）", 0.5, 0.85, 150.0),   # 芯 0.5 mm。硬いので筆圧で太さはほとんど変わらない
    "charcoal": Tool("charcoal", "木炭", 4.0, 0.5, 120.0),               # 細い棒の先の角で引く
    "pastel": Tool("pastel", "パステル", 6.0, 0.6, 120.0),               # 角柱の棒の角から面まで
    "brush_pen": Tool("brush_pen", "筆ペン", 2.0, 0.08, 80.0),           # 柔らかい穂先。入りは髪の毛ほど
    "kneaded_eraser": Tool("kneaded_eraser", "練り消し", 5.0, 1.0, 120.0, width_by_pressure=False),
}
BRUSH_MM = (2.0, 20.0)    # 面を塗る筆の太さ（直径）の下限と上限。細い面は細い丸筆、広い面は平筆（私の推測）
# 消しゴムの先の太さ（直径）の下限と上限。細い所はペン型の消しゴム（丸い芯 2.3 mm）、広い所は練り消し 5 mm ほど（私の推測）
ERASER_MM = (2.3, 5.0)
MIN_PX = 1.0              # 小さい絵では実物の太さが 1 画素より細くなる。そのときも 1 画素の線にする（見えない線を引かない）
LINE_TOOL = "pen"         # 画材の指定の無い移り（途中の絵・描き終わりの絵）の線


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


def ease(u):
    """ストロークの道のりの進み u（0〜1）を、時刻の割合へ写す。dτ/du = 1 + EASE·cos(2πu) なので、
    入りと抜き（u が 0 と 1 の近く）はゆっくり、真ん中は速い。単調に増え、ease(0)=0、ease(1)=1"""
    import numpy as np
    u = np.clip(u, 0.0, 1.0)
    return u + EASE * np.sin(2 * np.pi * u) / (2 * np.pi)


_EASE_TABLES: dict = {}


def ease_table(n: int = 1025):
    """ease の逆（時刻の割合 → 道のりの進み）を引くための表 (時刻の割合, 進み)。
    道具の筆はコマごとに引くので、表は n ごとに 1 回だけ作って使い回す（書き換えられないようにして渡す）"""
    got = _EASE_TABLES.get(n)
    if got is None:
        import numpy as np
        u = np.linspace(0.0, 1.0, n)
        t = ease(u)
        u.flags.writeable = False
        t.flags.writeable = False
        got = _EASE_TABLES[n] = (t, u)
    return got


def plus_pace_px_s(key: str, size, kind=None, rounds: int = 0) -> float:
    """Plus の工程の筆の速さ（絵の画素／秒）。工程の画材 key の人の手の速さ × Plus の速さの表（stage_speed、工程 kind の rounds 回目）。
    kind の無い頼みは PLUS_SPEED。知らない画材は線の道具の速さ"""
    t = TOOLS.get(key, TOOLS[LINE_TOOL])
    x = PLUS_SPEED if kind is None else stage_speed(kind, rounds, plus=True)
    return t.speed_mm_s * x * px_per_mm(size)


def plus_travel_px_s(size, kind=None, rounds: int = 0) -> float:
    """Plus の再生で、筆を上げて次の所へ移る速さ（絵の画素／秒）。人の手の移る速さ（TRAVEL_MM_S）× 描く速さと同じ倍率
    （描く速さだけを上げて、上げて移る筆が描く筆より遅くならないように）"""
    x = PLUS_SPEED if kind is None else stage_speed(kind, rounds, plus=True)
    return TRAVEL_MM_S * x * px_per_mm(size)
