"""AI がアプリの道具で描く様子を、1 本ずつ時間をかけて実行する（Pro モードで描いている回の工程に使う）。

手本（模型が描いた工程の絵）は、どこに・どの道具で・何色で描くかを読むためだけに使い、キャンバスには貼らない。
レイヤーの画素を置くのは、人が筆で描くときと同じ Canvas の道具の経路（tool_stroke_begin → tool_stroke_to → tool_stroke_end。
中は begin_stroke → _paint → brush.stamp → end_stroke）だけ。

- 操作（tool_ops.Op）を 1 つずつ実行する。1 本は始めから終わりまで続けて引き、操作の間は道具を上げて移る。
  人の手の速さで描く回は、1 コマで進むストロークは 1 本まで（ストロークを描き終えたコマでは次のストロークを始めない）。
  速めた回（下の pace）は、コマの予算の分だけ何本も進む。ただし紙に付けて線を引く速さは、どの回も、線の工程（ラフ画・アタリ・
  線画・清書）は道具ごとの人の手の速さ（LINE_SPEED 倍）、ほかは tool_motion.PRO_SPEED 倍を超えない（pace で縮めるのは、
  上げて移る・間を置く・持ち替える・点を打つ時間だけ。_paper_seconds）
- 速さは道具ごとの上限（tool_motion）の中。1 本の中は入りと抜きが遅く、真ん中が速い。上げて移るときは描くより速く、
  道具か色を替えるときは持ち替えの間を置く
- 1 回描き終えたら、描いたレイヤーと手本を比べ（refine_ops）、はみ出した所を消しゴムで消してから足りない所を細い道具で
  描き足す。誤りが減らなくなるまで繰り返す。回数と秒では切らない。止めるのは進みが止まったときと、stop が呼ばれたときだけ
- 道具の先（筆の印）は画面に出さない。描いた線だけが見える。先の位置は tip_state で数えるためだけに持つ
- 速さは描く量で決める（pace）。1 工程の道具の時間の目安（PHASE_SECONDS）を決め、工程の初めの回の操作が届いたら、その操作を
  人の手の速さで描く秒を見積もり、目安に収まらなければ、全部の操作を同じ倍率で速める。ストローク・工程・レイヤーは 1 本も捨てず、
  描く途中で止めない（実寸の絵は手本の線と面が多く、人の手の速さのままだと 1 工程に数分かかり、描けない・終わらないに見えた）。
  決めた倍率は、その工程の最後（描き足し・色ごとの整え・画素合わせ）まで変えない。前は描き足しの回ごとに「目安の残り」から
  決め直し、目安を使い切ったあとの回を ROUND_SECONDS（2 秒）に詰めたので、実寸のラフ画で筆が途中から 10〜80 倍に速まり、
  急に早送りに見えた。時間を理由に後半を速めない（回数と秒では切らない）
- 塗りの工程は、1 色（fill_ops.shape_ops の group）を塗り終えたら、次の色へ移る前に、その色の所だけを比べて整える
  （ToolJob.refine_group。進みが止まるまで）。全部の色を塗ってから絵全体を直すと、直すたびに全部の色へ戻って点を打った
- 塗りの工程は、描き足しの進みが止まったら、仕上げの画素合わせ（refine_ops.finish_pixels）で、手本（ならす前の模型の絵）と
  FINISH_TOL より違う画素を 1 つずつ拾い、その工程の筆の細い先でその画素だけを塗る。1 色の整えの最後と、工程の最後の 2 か所で行う。
  比べの物差し（COLOR_TOL 24）と小さい外れを直さない決まり（SPECK）の下で、縁の 1 画素の薄い所や紙のまま残った角が残った
- 工程 1 つぶん（初めの描き込みと描き足しの全部）を元に戻すの 1 手にまとめる（私の推測。人の 1 本ずつでは戻す手が多すぎる）
重い計算（手本から操作を作る、比べて描き足しを作る）は別のスレッドで行い、画面のスレッドは止めない。
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque

import numpy as np

from atelier.paint import tool_motion
from atelier.paint.fill_ops import fill_ops
from atelier.paint.line_ops import line_ops
from atelier.paint.refine_ops import (composite, finish_pixels, pixels_stalled, progressed, refine_fill, refine_lines,
                                      region_of, score_colors, score_lines)
from atelier.paint.tool_ops import rgb_on_white


class ToolJob:
    """1 つの工程を道具で描く頼み。kind は line（線の工程）か fill（塗りの工程）、tool は工程の画材（tool_motion.TOOLS の鍵）、
    sample は手本、below は塗りの工程で下に見えている絵（RGB）、color は線の道具の 1 色の指定（無ければ手本のインクの色）。
    parts は線の工程で道具を使い分けるときの [(道具, 受け持ちの画素の bool の配列), ...]（清書の G ペンと細いペン）。
    並びの順に描く。無ければ全部を tool で描く。求めるのが重いときは、その並びを返す関数で渡す（裏のスレッドで呼ぶ）。工程の目安の秒と丁寧さは tool（工程の画材）で決める"""

    def __init__(self, sample, kind: str, tool: str, below=None, color=None, existing=None, aim=None, erase: bool = True, parts=None,
                 plan=None, pace_x=None):
        # pace_x は描く様子の速さ（人の手の何倍か。tool_motion.stage_speed の工程と回数の表から窓が入れる）。無ければ PRO_SPEED
        self.pace_x = pace_x
        self.aim_line = None   # 線の 1 本ごとに画素の濃さの上限を決める物（line_aim.LineAim）。窓が入れる
        self.on_stroke = None   # 1 本引き終えるたびに、その操作を受け取る口（下の線を薄くする under_fade）。窓が入れる
        self.owed = None   # 線の工程の終わりに描き足す画素を返す関数（under_fade.UnderFade.owed）。窓が入れる
        self._owed_drawn = False   # その描き足しは 1 回だけ（残った点を追う回を重ねると、清書の時間が 1.5 倍になった）
        self.weave = None   # 初めの操作の間に、下の線を消す 1 本ずつを入れる関数（under_fade.UnderFade.weave）。窓が入れる
        self.line_x = None   # 線の工程で人の手の速さ（LINE_SPEED）に掛ける倍率（tool_motion.line_ratio）。窓が入れる。無ければ 1
        # plan は描く側のストロークから作った初めの操作（pro_layers.stroke_ops）。あれば手本の絵をなぞり直さず、その順に引く
        self.plan = list(plan) if plan else None
        # 作るのは画面のスレッド（工程を描き始めるとき）なので、ここでは軽い写しだけをする。塗りの手本をならす・塗る所を決める
        # 重い計算（1200×1600 で 1 秒ほど）は、裏のスレッドで動く first_ops の始めに行う（_prepare）。前はここで行い、
        # 塗りの工程を描き始めるたびに画面が 1 秒ほど止まった
        self.sample = rgb_on_white(sample)
        self.raw = self.sample
        self.kind, self.tool, self.color = kind, tool, color
        # 消しゴムを使うか。ラフ画は鉛筆で描き重ねるだけで、消しゴムで消して直さない
        self.erase = erase
        # 受け持ちを返す関数でもよい（pro_layers.tool_parts は印の線を全部描いて決め、実寸で 1.5 秒かかる。裏の _prepare で呼ぶ。B-552）
        self._make_parts = parts if callable(parts) and kind == "line" else None
        self.parts = None if self._make_parts else self._parts_of(parts)
        h, w = self.sample.shape[:2]
        self.below = rgb_on_white(below) if below is not None else np.full((h, w, 3), 255, np.uint8)
        self.region = None
        self._prepared = kind != "fill"
        # 描くレイヤーに先に描いてある物（同じ工程の描き直し、描き終わりの絵を前の工程のレイヤーにそろえるとき）。
        # あれば、初めから全部を描き直さず、比べて違う所だけを消して描き足す（全部を描き直すと、同じ線や色をもう一度なぞった）
        self.existing = existing if existing is not None and np.asarray(existing)[..., 3].any() else None
        # 描き始める前からレイヤーにあった画素（前の工程・前の回が描いた物）。消しゴムはここに掛けない（refine_ops._own）
        self.protect = None if self.existing is None else np.asarray(self.existing)[..., 3] > 0
        self.gmap = None   # 塗りの画素ごとの色の順（fill_ops.shape_ops）。色ごとの描き足し（refine_group）に使う
        # 塗りの工程で、工程の絵からこのレイヤーの手本を作る関数（(手本の RGB, 下の見え方の RGB) → RGB）。重いので _prepare で呼ぶ。
        # 塗りのレイヤーは固有色だけ、影は暗い所だけを持たせる（atelier/paint/pro_layers.py の layer_target）
        self.aim = aim

    def _parts_of(self, parts):
        return [(t, np.asarray(m, bool)) for t, m in parts] if parts and self.kind == "line" else None

    def _prepare(self):
        """重い用意を裏のスレッドで 1 回だけ行う。線の工程は、道具ごとの受け持ち（関数で渡された parts）を求める。
        塗りの手本を、筆で出せない 1〜2 画素のざらつきをならした物にし（fill_ops.smooth_colors）、塗る所を決める。近さもこの手本で測る
        （ならさずに追うと、ざらつきの 1 画素ごとに別の色で点を打ち、何千色も持ち替えた）"""
        if self._make_parts is not None:
            self.parts, self._make_parts = self._parts_of(self._make_parts()), None
        if self._prepared:
            return
        from atelier.paint.fill_ops import smooth_colors
        if self.aim is not None:
            self.raw = rgb_on_white(np.asarray(self.aim(self.raw, self.below)))
        self.sample = smooth_colors(self.raw)
        self.region = region_of(self.sample, self.below)
        self._prepared = True

    def first_ops(self, start=(0.0, 0.0)) -> list:
        self._prepare()
        if self.existing is not None:
            return self.refine(self.existing, 0, start)
        if self.plan and self.kind == "line":
            return list(self.plan)
        if self.kind == "fill":
            out: dict = {}
            ops = fill_ops(self.sample, self.below, self.tool, start=start, plan_out=out)
            self.gmap = out.get("gmap")
            # 塗りの工程では消しゴムを出さない（下のレイヤーの線は消せず、消しゴムだけが絵の上に出た）
            return [op for op in ops if op.kind != "erase"]
        if self.parts:
            ops = []
            for tool, mine in self.parts:
                got = line_ops(self.sample, tool, color=self.color, start=start, only=mine)
                if got:
                    start = tuple(got[-1].points[-1][:2])
                ops += got
            return ops
        return line_ops(self.sample, self.tool, color=self.color, start=start)

    def score(self, layer_rgba: np.ndarray) -> dict:
        self._prepare()
        if self.kind == "fill":
            return score_colors(composite(self.below, layer_rgba), self.sample, self.region)
        return score_lines(layer_rgba, self.sample)

    def refine(self, layer_rgba: np.ndarray, round_no: int, start=(0.0, 0.0)) -> list:
        self._prepare()
        if self.kind == "fill":
            ops = refine_fill(layer_rgba, self.below, self.sample, self.tool, round_no, start)
            for op in ops:
                op.group = None   # 全部の色を塗ったあとの直し。色ごとの整えはしない
            return ops
        if self.parts:
            ops = []
            for k, (tool, mine) in enumerate(self.parts):
                got = refine_lines(layer_rgba, self.sample, tool, self.color, round_no, start, protect=self.protect,
                                   only=mine, erase=self.erase and k == 0)
                if got:
                    start = tuple(got[-1].points[-1][:2])
                ops += got
            return ops
        ops = refine_lines(layer_rgba, self.sample, self.tool, self.color, round_no, start, protect=self.protect)
        return ops if self.erase else [op for op in ops if op.kind != "erase"]

    def refine_group(self, layer_rgba: np.ndarray, group, round_no: int, start=(0.0, 0.0), pixels: bool = False):
        """1 色（group）を塗り終えたところで、その色の所（と縁の 1 画素）だけを手本と比べ、近さと直す操作を返す。
        人は 1 つの色の所を塗り終えてから、その縁と塗り残しを細い筆で整え、次の色へ移る。前は全部の色を塗ってから
        絵全体を比べて直し、直すたびに全部の色へ戻って点を打った（塗り方が汚く見えた）"""
        from atelier.paint.stroke_marks import dilate
        self._prepare()
        own = dilate(self.gmap == group, 1)
        if pixels:
            # 描き足しの進みが止まったあと、その色の所の画素を手本（ならす前）の色に合わせる（refine_ops.finish_pixels）。
            # 全部の色を塗ってから合わせると、色ごとに戻って点を打ち、筆が絵じゅうを飛んだ
            # 見るのは、その色の所と、その色の穂先が掛かってよい境目の幅（fill_ops.BLEED）の、前に塗った色の所と塗らない所。
            # 境目で前の色に掛かった筆の縁を、ここで直す（全部の色のあとに直すと、前の色へ戻った）。あとで塗る色の所は見ない
            from atelier.paint.fill_ops import BLEED
            mine = dilate(self.gmap == group, BLEED + 1) & (self.gmap <= group)
            sc = score_colors(composite(self.below, layer_rgba), self.raw, region_of(self.raw, self.below) & own)
            px, ops = finish_pixels(layer_rgba, self.below, self.raw, self.tool, start, groups=self.gmap, only=mine)
            sc["pixels"] = px["pixels"]
            for op in ops:
                op.group = None
                op.touch = group   # 前の色の所の画素も、整えている色の筆として数える（その色の筆の縁を直す筆）
            return sc, ops
        sc = score_colors(composite(self.below, layer_rgba), self.sample, self.region & own)
        # 直しの 1 回目から、初めの塗りより細い筆にする（round_no + 1。初めの太さでは、縁の細い塗り残しを広く塗り直した）
        ops = refine_fill(layer_rgba, self.below, self.sample, self.tool, round_no + 1, start, only=own)
        for op in ops:
            op.group = None
            op.touch = group   # 整えている色（測る台が、どの色の所の筆かを数えるのに使う）
        return sc, ops


    def finish(self, layer_rgba: np.ndarray, start=(0.0, 0.0)):
        """仕上げの画素合わせ（refine_ops.finish_pixels）。描き足しの進みが止まったあとに、手本と違う画素を 1 つずつ拾って直す。
        比べる手本はならす前の手本（模型の絵そのもの）。線の工程は線の道具の質（紙の目・筆圧の濃さ）を残すので行わない（None）"""
        if self.kind != "fill":
            if self.owed is None:
                return None
            # 下の工程の線が描けていて、この工程の線がまだ届いていない画素。下の線を薄くする前に、細い線で描き足す（B-820）
            from atelier.paint.line_mend_job import mask_strokes
            left = self.owed(layer_rgba)
            if self._owed_drawn:
                return {**self.score(layer_rgba), "pixels": int(left.sum())}, []
            self._owed_drawn = True
            # 切れ目より太い線で 1 回で埋める。手本の濃さで止まる（aim_line）ので、まわりの線は太らない
            if self.aim_line is not None:
                self.aim_line.both = True
            return ({**self.score(layer_rgba), "pixels": int(left.sum())},
                    mask_strokes(left, self.tool, self.color or (0, 0, 0), 2.0, fine=True) if left.any() else [])
        self._prepare()
        px, ops = finish_pixels(layer_rgba, self.below, self.raw, self.tool, start, groups=self.gmap)
        # 回ごとの近さ（scores）の形は描き足しの回と同じにし、残った画素の数を足す。近さはならす前の手本で測る（ならした手本で
        # 測ると、手本そのものに合わせた仕上げの工程の近さが 42% と出た）
        sc = score_colors(composite(self.below, layer_rgba), self.raw, region_of(self.raw, self.below))
        sc["pixels"] = px["pixels"]
        return sc, ops


def near_text(scores: list) -> str:
    """回ごとの近さ（refine_ops の score）の最後を、人に見せる 1 つの数にする。線は手本の線を覆った割合、塗りは色の合った割合"""
    if not scores:
        return ""
    last = scores[-1]
    v = last.get("cover", last.get("close"))
    return "" if v is None else f"{round(100 * float(v))}%"


def layer_rgba(canvas, index: int) -> np.ndarray:
    """キャンバスのレイヤーの画素（前乗算でない RGBA の uint8）"""
    from atelier.app.window.image_convert import qimage_to_pil_rgba
    return np.asarray(qimage_to_pil_rgba(canvas.layers[index].image))


PIXEL_CENTER = 0.5   # 操作の点は画素の番号（画素の真ん中）。キャンバスの座標では画素 i は i〜i+1 なので、真ん中は i+0.5


class ToolPlayer:
    """canvas（atelier/paint/canvas.py の Canvas）の 1 枚のレイヤーに、ToolJob を道具で描く。
    start で始め、画面のスレッドのタイマー（TICK_MS）で進む。試験は threaded=False にして step(dt) で進められる"""

    TICK_MS = 16
    MAX_LAG = 0.25    # 1 コマで進める実の秒の上限（画面が長く止まったあと、道具が一気に進まないように）
    PHASE_SECONDS = 20.0   # 1 工程の道具の時間の目安（実の秒。私の推測）。超えそうなら速める（止めない・捨てない）
    # 工程全体（描き足しの回を含む）の人の手の速さでの秒は、実寸の鉛筆のラフ画で初めの回の 22〜23 倍だった（折れ線 13 本と 52 本、
    # 2026-12-13 に測定）。工程全体の長さは目安の SPAN 倍ほどにする（前の回ごとに詰める速め方でのラフ画の 1 工程が 46〜54 秒）。どちらも私の推測
    WORK_FACTOR = 20.0
    SPAN = 3.0
    # 線画（細いペン）と清書（G ペン）は 1 本ずつ丁寧に引く工程。ラフ画・アタリと同じ 20 秒に収めると、実寸の線画（約 14,000 画素の線）を
    # 人の手の 4 倍ほどの速さで引き、適当に速く描いて見えた（2026-12-12）。目安を長くし、線と線の間に少し間を置く（どちらも私の推測）
    CAREFUL_TOOLS = ("pen", "gpen")
    CAREFUL_SECONDS = 75.0   # 線画・清書の道具の時間の目安（実の秒）。下の TOOL_SECONDS が工程ごとに配り直す
    # 工程ごとの配り直し（2026-12-13、利用者の指摘「線画はペンだけだから細部まで確り描く必要は無い。時間を取られるよりは、清書以降に
    # 時間をあげてほしい」）。線画（細いペン）の目安を 30 秒縮め、その分を清書（G ペン）に 20 秒、塗りから仕上げまでの 5 工程に 2 秒ずつ回す。
    # 合計は変えない。どれも目安で、超えそうなら速めるだけ（止めない・捨てない）。秒の配り方は私の推測
    TOOL_SECONDS = {"pen": CAREFUL_SECONDS - 30.0, "gpen": CAREFUL_SECONDS + 20.0}
    COLOR_SECONDS = PHASE_SECONDS + 2.0   # 塗りから仕上げまで（筆で面を塗る工程）の目安
    # 線の工程（ラフ画・アタリ・線画・清書）で紙に付けて線を引く速さ。道具ごとの人の手の速さ（tool_motion.TOOLS）の何倍か。
    # 前は色の工程と同じ PRO_SPEED（4 倍）で、鉛筆が 600 mm/秒、ペンが 240 mm/秒で走り、1 本ずつ線が伸びる様子を追えなかった（#418）。
    # Pro は速さより質（#453）なので、線は人の手の速さで引く。上げて移る・間・点を縮めるのは前と同じ（pace）
    LINE_SPEED = 1.0
    CAREFUL_REST = (0.08, 0.2)   # 線画・清書で、1 本引き終えてから次の線を引き始めるまでに置く間（実の秒。線ごとに少し違う間）

    def __init__(self, canvas, threaded: bool = True):
        from PySide6.QtCore import QObject, Qt, QTimer
        self.canvas = canvas
        self.threaded = threaded
        self.timer = QTimer(canvas if isinstance(canvas, QObject) else None)
        # 既定の CoarseTimer は Windows では普通の Windows のタイマー（Qt の文書）で、16 ミリ秒を頼んでもコマの間が
        # 揃わない。コマの間が揃わないと、1 コマで線の伸びる長さも揃わず、ペンの線がカクカク伸びて見えた
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(self.TICK_MS)
        self.timer.timeout.connect(self._tick)
        self._dt_avg = self.TICK_MS / 1000.0   # コマの間の均し（_paced_dt）
        self._dt_debt = 0.0                     # 経ったが、まだ筆に渡していない実の秒（負なら先に進めた秒）
        self.job: ToolJob | None = None
        self.layer = -1
        self.rate = 1.0          # 全体の速さの倍率（全部の操作を同じ倍率で速める・遅くする。操作は捨てない）
        self.paced = False       # 工程の目安（PHASE_SECONDS）に収める速め方をするか。窓の順番待ち（ToolQueue）が入れる。
        #                          道具だけを動かす所（試験の台など）は人の手の速さのまま
        self.on_done = None      # 描き終えたとき（止めたときも）に scores を受け取る口
        self.reset()

    def reset(self):
        self.ops: deque = deque()
        self.op = None
        self.last_op = None      # 最後に持った操作（比べている間も、その道具の先を見せる）
        self.phase = "idle"      # idle・wait（計算待ち）・travel（上げて移る）・draw（紙に付けて描く）・done
        self.t = 0.0
        self.dur = 0.0
        self.pos = (0.0, 0.0)
        self.rest_t = 0.0
        self.from_pos = (0.0, 0.0)
        self.s_prev = 0.0
        self.last_brush = None
        self.round = 0
        self.scores: list = []   # 回ごとの近さ（refine_ops の score。初めの描き込みのあとから）
        self.errors: list = []
        self.error = None        # 止まった理由（描いていたレイヤーが無くなった、計算が落ちたなど）。描き終えたときは None
        self.strokes_done = 0
        self.plan_seconds: list = []   # 操作を作るのにかかった秒（回ごと）
        self.pace = 1.0          # この回の操作を目安に収める速さの倍率（paced のときは _paper_speed より小さくしない）
        self.paces: list = []    # 回ごとの pace
        self.spent = 0.0         # この工程で、移る・描くに使った実の秒（rate と pace で割った秒）
        self.ops_given = 0       # この工程で受け取った操作の数（描いたストロークの数と比べ、捨てていないかを見る）
        self._local = None        # いま整えている色（group）。整えている間は、その色の残りの操作を _held に預ける
        self._held: deque = deque()
        self._local_errors: list = []
        self._local_done: set = set()
        self._local_px = False       # いま整えている色で、画素合わせ（ToolJob.refine_group の pixels）に入ったか
        self._local_left: list = []  # その色の画素合わせの回ごとの、残った画素の数
        self.local_rounds = 0     # 色ごとに整えた回の数（全部の色の合計）
        self._pixels = False      # 仕上げの画素合わせ（ToolJob.finish）の回に入ったか
        self._pixel_left: list = []   # 画素合わせの回ごとの、手本と違って残った画素の数
        self._ready: deque = deque(maxlen=1)
        self._token = 0
        self._last = None
        self.stopped = False   # 描き終える前に止めたか
        self.paused = False

    # ---- 始める・止める ----
    def start(self, job: ToolJob, layer: int | None = None, record: bool = True):
        """layer のレイヤーに job を描き始める。record を外すと、元に戻すには積まない（呼び手が工程の前に並びの丸ごとを積むとき）"""
        self.stop()
        self.reset()
        self.job = job
        self.canvas.tool_work_begin(layer, record=record)
        self.layer = self.canvas.tool_work_layer()   # 描く先は作業のレイヤー（利用者の選んだレイヤーは動かさない）
        if getattr(job, "replay_job", False):
            # Pro の色の工程は、色を選んで 1 色ずつ筆で塗る運び（atelier/paint/replay_job.py）。ストロークの計算と描き足しの回は無い
            job.begin()
            self.phase = "replay"
            if self.threaded:
                self._last = None
                self.timer.start()
            return
        px = tool_motion.px_per_mm(self.canvas.size_px())
        self.px_mm = px
        weave = getattr(job, "weave", None)
        self._compute(lambda: weave(job.first_ops(self.pos)) if callable(weave) else job.first_ops(self.pos))
        self.phase = "wait"
        if self.threaded:
            self._last = None
            self.timer.start()

    def active(self) -> bool:
        return self.phase not in ("idle", "done")

    def pause(self):
        """一時停止。描いている途中のストロークはそこで道具を上げる（再開すると同じ所から続きを引く）"""
        if not self.active() or self.paused:
            return
        self.paused = True
        self.timer.stop()
        if self.phase == "draw":
            self.canvas.tool_stroke_end()

    def resume(self):
        if not self.paused:
            return
        self.paused = False
        if self.phase == "draw" and self.op is not None:
            x, y, p = self.op.at(self.s_prev)
            self.canvas.tool_stroke_begin(x + PIXEL_CENTER, y + PIXEL_CENTER, self.op.brush, self.op.color, self.op.size, p)
        if self.threaded:
            self._last = None
            self.timer.start()

    def stop(self):
        """止める。描いた所までを残し、元に戻すの 1 手にまとめる"""
        if self.phase in ("idle", "done"):
            return
        self.timer.stop()
        self._token += 1
        self.stopped = True
        self._finish()

    def _finish(self):
        self.timer.stop()
        close = getattr(self.job, "close", None)
        if callable(close):
            close()   # 止めた色の工程の裏の計算を終わらせる（運びの上限で待ったまま、絵と運びを持ち続けない）
        try:
            self.canvas.tool_stroke_end()
            self.canvas.tool_work_end()
        finally:
            self.canvas.hide_tool_tip()
            self.canvas.hide_detail()
            self.phase = "done"
        if callable(self.on_done):
            self.on_done(self.scores)

    # ---- 裏の計算 ----
    def _compute(self, fn):
        self._token += 1
        tok = self._token
        box = self._ready = deque(maxlen=1)

        def work():
            t0 = time.perf_counter()
            try:
                out = fn()
            except Exception as e:   # noqa: BLE001  計算の失敗は理由を残して止める（黙って描いたことにしない）
                out = e
            if tok == self._token:
                box.append((out, time.perf_counter() - t0))
        if self.threaded:
            threading.Thread(target=work, daemon=True).start()
        else:
            work()

    def _ask_refine(self):
        """描いたレイヤーを手本と比べ、近さを残し、描き足し・消しを裏で作る"""
        i = self.canvas.tool_work_layer()   # 並びが変わっても（隠したレイヤーを下に足したなど）描いているレイヤーの実物を見る
        if i < 0:
            self.error = "描いていたレイヤーが無くなりました"
            self._finish()
            return
        self.layer = i
        img = layer_rgba(self.canvas, i)
        job, rnd, start = self.job, self.round, self.pos

        def fn():
            sc = job.score(img)
            return sc, job.refine(img, rnd, start)
        self._compute(fn)
        self.phase = "wait"

    def _take(self) -> bool:
        """裏の計算が届いていれば受け取って次へ進む。届いていなければ False"""
        if not self._ready:
            return False
        out, secs = self._ready.pop()
        self.plan_seconds.append(round(secs, 3))
        if isinstance(out, Exception):
            self.error = f"{type(out).__name__}: {out}"
            self._finish()
            return True
        if isinstance(out, tuple) and len(out) == 3 and out[0] == "pixels":
            _, sc, ops = out
            self._pixel_left.append(sc["pixels"])
            self.scores.append(sc)
            if not ops or pixels_stalled(self._pixel_left):
                self._finish()
                return True
            self.ops = deque(ops)
            self.ops_given += len(self.ops)
            self._set_pace(self.ops)
            self._next()
            return True
        if isinstance(out, tuple) and len(out) == 3:
            _, sc, ops = out
            self.local_rounds += 1
            if "pixels" in sc:
                self._local_left.append(sc["pixels"])
                if not ops or pixels_stalled(self._local_left):
                    self._end_local()
                    return True
            else:
                self._local_errors.append(sc["error"])
                if not ops or not progressed(self._local_errors):
                    # 描き足しの進みが止まったら、その色の所の画素合わせへ移る（_ask_local の pixels）
                    self._local_px = True
                    self._ask_local()
                    return True
            self.ops = deque(ops)
            self.ops_given += len(self.ops)
            self._set_pace(self.ops)
            self._next()
            return True
        if isinstance(out, tuple):
            sc, ops = out
            self.scores.append(sc)
            self.errors.append(sc["error"])
            self.round += 1
            if not ops or not progressed(self.errors):
                if not self._ask_pixels():
                    self._finish()
                return True
        else:
            ops = out
        self.ops = deque(ops)
        if not self.ops:
            self._ask_refine()
            return True
        self.ops_given += len(self.ops)
        self._set_pace(self.ops)
        self._next()
        return True

    def careful(self) -> bool:
        """今の工程が、1 本ずつ丁寧に引く線の工程（線画・清書）か"""
        job = self.job
        return job is not None and job.kind == "line" and job.tool in self.CAREFUL_TOOLS

    def phase_seconds(self) -> float:
        """今の工程の道具の時間の目安（実の秒）"""
        if self.careful():
            return self.TOOL_SECONDS.get(self.job.tool, self.CAREFUL_SECONDS)
        return self.COLOR_SECONDS if self.job is not None and self.job.kind == "fill" else self.PHASE_SECONDS

    def _rest(self, n: int) -> float:
        """n 本目の線の前に置く間（実の秒）。丁寧に引く工程だけ。毎回同じ再生になるよう、線の番号で決める"""
        if not self.careful() or n <= 0:
            return 0.0
        lo, hi = self.CAREFUL_REST
        return lo + (hi - lo) * ((n * 7919) % 13) / 12.0

    def ops_seconds(self, ops) -> float:
        """ops を人の手の速さ（pace 1）で描く秒の見積もり。移る・持ち替える・描くを _next と _draw_seconds と同じ決まりで足す"""
        pos, last, total = self.pos, self.last_brush, 0.0
        for k, op in enumerate(ops):
            x0, y0 = op.points[0]
            total += max(tool_motion.PEN_LIFT_S, float(np.hypot(x0 - pos[0], y0 - pos[1])) / (tool_motion.TRAVEL_MM_S * self.px_mm))
            total += self._rest(self.strokes_done + k)
            key = (op.brush, op.color)
            if last is not None and key != last:
                total += tool_motion.SWITCH_S
            last = key
            total += self._draw_seconds(op)
            pos = tuple(op.points[-1][:2])
        return total

    def _set_pace(self, ops):
        """工程の速さの倍率を決める（窓の順番待ちの回は _paper_speed 以上）。操作の数も道のりも変えない。
        2 回目からは（描き足し・色ごとの整え・画素合わせ）初めの回の倍率をそのまま使い、筆の速さを工程の終わりまで一定に保つ。
        回ごとに目安の残りで決め直すと、残りの少ない後半の回ほど速くなり、途中から急に早送りに見えた"""
        if not self.paced:
            self.pace = 1.0
            return
        if not self.paces:
            # 紙に付けて線を引く速さは _paper_speed（線の工程は人の手の速さ、#418）を超えない（_paper_seconds。2026-12-15、利用者の
            # 「速すぎるのも直せよ」）。線の工程の 4 倍は、1 本ずつ線が伸びる様子を追えなかったので、人の手の速さに下げた（#418）。
            # 線の工程だけは、上げて移る・間を置く・点を打つ時間を、工程の目安に収まるよう縮める（0.1.349 の形）。
            # 0.1.355 で pace を PRO_SPEED に固定したら、ラフ画の描き足しの回（短い印 1,236 本、うち 3 画素より短い点の
            # ような印 799 本）が 1 コマに 1 つずつ 90 秒ほど続き、線を引き終えたあとに点を並べて描いているように見えた（利用者の「また点で描いてる」）
            self.pace = self._paper_speed()
            if getattr(self.job, "kind", None) == "line":
                need = self.ops_seconds(ops) / max(self.rate, 1e-9)   # rate で既に速めた分を引いた実の秒
                self.pace = max(self.pace, need * self.WORK_FACTOR / (self.phase_seconds() * self.SPAN))
        self.paces.append(round(self.pace, 2))

    # ---- 進める ----
    DT_FOLLOW = 0.1   # コマの間の均しが、新しいコマの間へ寄る割合
    DT_CATCH = 0.15   # 均した秒と実際に経った秒の差のうち、1 コマで取り戻す割合

    def _paced_dt(self, raw: float) -> float:
        """実際に経った秒 raw から、このコマで筆を進める秒を決める。コマの間の均しを基に、経った秒との差は少しずつ取り戻す。
        経った秒をそのまま使うと、コマの間が 16 と 31 ミリ秒で入れ替わる・時々 80 ミリ秒止まるたびに、線の伸びが 2〜5 倍に
        跳ねてカクカクして見えた。均すのは進める時刻の配り方だけで、合計はほぼ経った秒のまま（全体の長さを延ばさない）。
        ストロークの点と道のりは変えない（描き上がる絵は、コマの区切り方による 1 画素未満の端数の違いを除いて同じ）"""
        tick = self.TICK_MS / 1000.0
        raw = min(self.MAX_LAG, max(0.0, raw))
        self._dt_avg += (raw - self._dt_avg) * self.DT_FOLLOW
        self._dt_debt = min(self.MAX_LAG, self._dt_debt + raw)
        use = max(0.0, self._dt_avg + (self._dt_debt - self._dt_avg) * self.DT_CATCH)
        self._dt_debt = max(-tick, self._dt_debt - use)
        return use

    def _tick(self):
        now = time.monotonic()
        if self._last is None:
            # 始め・再開の初めのコマ。止まっていた間の秒は数えない
            self._dt_avg, self._dt_debt = self.TICK_MS / 1000.0, 0.0
            dt = self.TICK_MS / 1000.0
        elif self.phase == "replay":
            # 色の工程は、画面が止まったあとに溜まった秒を取り戻さない（コマの間の均しの借りを返す所で、止まっては高速で
            # 描くのを繰り返して見えた。2026-12-15）。1 回のコマに進めるのは REPLAY_CATCH コマ分の秒までで、それより遅れた秒は
            # 捨てる（筆の運びと置く画素は捨てない。遅れるだけで、人の筆の PRO_SPEED 倍より速くはならない）
            dt = min(max(0.0, now - self._last), self.REPLAY_CATCH / self.REPLAY_FPS)
        else:
            dt = self._paced_dt(now - self._last)
        self._last = now
        try:
            self.step(dt)
        except Exception as e:   # noqa: BLE001  画面のタイマーの中で落とさない。理由を残して止める（描いた所までは残す）
            self.error = f"{type(e).__name__}: {e}"
            self._finish()

    def _local_due(self) -> bool:
        """1 色（group）の操作を描き終えた（次の操作が別の色か、操作が尽きた）なら、次の色へ移る前に、その色の所だけを比べて
        整える回を始める。始めたら True"""
        if self._local is not None or self.job is None or getattr(self.job, "gmap", None) is None:
            return False
        g = getattr(self.last_op, "group", None)
        if g is None or g in self._local_done:
            return False
        if self.ops and getattr(self.ops[0], "group", None) == g:
            return False
        self._local, self._held, self._local_errors = g, self.ops, []
        self._local_px, self._local_left = False, []
        self.ops = deque()
        self._ask_local()
        return True

    def _ask_local(self):
        i = self.canvas.tool_work_layer()
        if i < 0:
            self.error = "描いていたレイヤーが無くなりました"
            self._finish()
            return
        self.layer = i
        img = layer_rgba(self.canvas, i)
        job, g, rnd, start, px = self.job, self._local, len(self._local_errors), self.pos, self._local_px

        def fn():
            sc, ops = job.refine_group(img, g, rnd, start, pixels=True) if px else job.refine_group(img, g, rnd, start)
            return ("local", sc, ops)
        self._compute(fn)
        self.phase = "wait"

    def _ask_pixels(self) -> bool:
        """描き足しの進みが止まったら、仕上げの画素合わせの回を裏で作る（ToolJob.finish が None を返す工程は行わない）。
        始めたら True"""
        job = self.job
        if job is None or not hasattr(job, "finish") or (
                not self._pixels and getattr(job, "kind", None) != "fill" and getattr(job, "owed", None) is None):
            return False
        i = self.canvas.tool_work_layer()
        if i < 0:
            return False
        self._pixels = True
        self.layer = i
        img = layer_rgba(self.canvas, i)
        start = self.pos

        def fn():
            sc, ops = job.finish(img, start)
            return ("pixels", sc, ops)
        self._compute(fn)
        self.phase = "wait"
        return True

    def _end_local(self):
        """整える回を終え、預けておいた残りの色の操作へ戻る"""
        self._local_done.add(self._local)
        self._local = None
        self.ops, self._held = self._held, deque()
        self.op = None
        if self.ops:
            self._set_pace(self.ops)   # 工程の初めに決めた速さのまま（_set_pace は 2 回目から決め直さない）
        self._next()

    def _next(self):
        """次の操作へ。道具を上げて移る時間を決める（道具か色を替えるときは持ち替えの間を足す）"""
        if self._local is None and self._local_due():
            self.op = None
            return
        if not self.ops:
            self.op = None
            if self._local is not None:
                self._ask_local()
                return
            if self._pixels:
                self._ask_pixels()
                return
            self._ask_refine()
            return
        self.op = self.ops.popleft()
        self.last_op = self.op
        from atelier.ai import progress_watch
        progress_watch.beat()   # 道具の 1 筆は進み（言葉の模型やメモリを待つ見張りも数え直す）
        self.from_pos = self.pos
        x0, y0 = self.op.points[0]
        dist = float(np.hypot(x0 - self.pos[0], y0 - self.pos[1]))
        self.rest_t = self._rest(self.strokes_done)   # 移る前に、引き終えた所で道具を止めておく秒
        d = max(tool_motion.PEN_LIFT_S, dist / (tool_motion.TRAVEL_MM_S * self.px_mm)) + self.rest_t
        key = (self.op.brush, self.op.color)
        if self.last_brush is not None and key != self.last_brush:
            d += tool_motion.SWITCH_S
        self.last_brush = key
        self.phase, self.t, self.dur = "travel", 0.0, d

    def _draw_seconds(self, op) -> float:
        if op.length <= 0:
            return tool_motion.DOT_S
        t = tool_motion.TOOLS.get(op.tool, tool_motion.TOOLS["pen"])
        return op.length / t.speed_px(self.px_mm)

    def _paper_speed(self) -> float:
        """紙に付けて線を引く速さの上限（人の手の何倍か）。線の工程は LINE_SPEED、ほかは tool_motion.PRO_SPEED。
        頼みに速さの表の値があれば、色の工程はその値（job.pace_x）、線の工程は LINE_SPEED × job.line_x（tool_motion.line_ratio。
        Pro の表の 2・4・8 倍、高速モードは 16 倍）"""
        # 窓が速さを入れていない頼み（描き終わりの絵をそろえる回、道具だけを動かす所）は、高速モードなら FAST_SPEED、ほかは前のまま
        fast = tool_motion.FAST_SPEED if tool_motion.FAST else None
        if getattr(self.job, "kind", None) == "line":
            return self.LINE_SPEED * float(getattr(self.job, "line_x", None) or fast or 1.0)
        x = getattr(self.job, "pace_x", None)
        return float(x) if x is not None else fast or tool_motion.PRO_SPEED

    def _paper_seconds(self, op) -> float:
        """op を紙に付けて引く時間を、このコマの予算の単位（人の手の秒 × pace）で返す。線を引く速さは、pace がいくら大きくても
        人の手の _paper_speed 倍（線の工程は LINE_SPEED）を超えない（pace がそれより大きい分だけ、引く時間を伸ばして打ち消す）。
        pace で縮めるのは、紙から上げて移る・間を置く・持ち替える・点を打つ（道のりの無い）時間だけ。
        前は pace を全部の時間に掛け、実寸の swordswoman-front.png ではラフ画の pace が 60.7、線画が 17.2 になり、ラフ画の線が
        1 コマに最大 413 画素（人の手の 61 倍）伸びて、描く様子が見えず一瞬で線が出た"""
        secs = self._draw_seconds(op)
        cap = self._paper_speed()
        if op.length > 0 and self.pace > cap:
            secs *= self.pace / cap
        return secs

    def step(self, dt: float):
        """dt 秒（実の秒）だけ進める"""
        if self.paused or not self.active():
            return
        if self.phase == "replay":
            self._replay_step(dt)
            return
        pace = self.pace
        budget = dt * self.rate * pace
        try:
            self._advance(budget)
        finally:
            # 進めた分（人の手の速さでの秒）を、実の秒に直して足す。途中で次の回の pace に替わっても、
            # このコマの予算はこのコマの初めの pace と rate で作ったので、それで割る
            self.spent += (budget - self._left) / (pace * self.rate) if self.rate > 0 else 0.0
        self._show_tip()

    REPLAY_FPS = 60.0   # Plus の塗りと同じく、1 コマ（画面の 1/60 秒）に筆の 1 区切りを進める（rate 倍）
    REPLAY_CATCH = 2.0  # 色の工程で、画面の 1 回のコマに進める筆のコマの上限（画面のコマが 1/30 秒より遅れた分は取り戻さない。私の推測）

    def _replay_step(self, dt: float):
        """Plus の塗りの筆を進め、工程のレイヤーに、筆が通った所までの画素を置く。描き終えたら近さを測って終える"""
        from atelier.app.window.image_convert import qimage_from_pil
        from PIL import Image
        job = self.job
        i = self.canvas.tool_work_layer()
        if i < 0:
            self.error = "描いていたレイヤーが無くなりました"
            self._finish()
            return
        # 経った秒の分だけ筆のコマ（1/REPLAY_FPS 秒）を進め、端数は次の画面のコマへ持ち越す。前は 1 回の呼び出しで
        # 少なくとも 1 コマ進め、画面のコマが 1/60 秒より短い・端数が出るたびに筆が人の筆の PRO_SPEED 倍より速く走った（B-213）
        # 塗る順を作っている間（描き始める前）の秒は持ち越さない（描き始めのコマで筆が跳ばない）。描き始めのコマは 1 コマ進める
        due = getattr(job, "_due", 0.0) + dt * self.rate * self.REPLAY_FPS
        if not getattr(job, "_started", True):
            due = max(1.0, due)
        n = int(due + 1e-9)
        job._due = due - n if getattr(job, "_started", True) else 0.0
        if n > 0:
            tip = job.advance(n)
        else:
            job.dabs = []
            tip = getattr(job, "tip", None)
        self.spent += dt
        self.strokes_done = job.strokes
        self.ops_given = job.strokes
        # 筆が画素を置いたコマだけ、レイヤーの絵を写し直す。塗る順を作っている間と筆を上げて運ぶ間は画素が変わらないので写さない。
        # 前は毎コマ、絵全体（1024×1536 で 6 MB）を 3 回写し、裏の計算と重なると画面のスレッドが 0.5 秒を超えて止まった（B-204）
        # 写すのは、筆が画素を置いた所を囲む四角だけ（take_box）。絵全体を写すと 540×1952 で 1 コマ 11 ミリ秒ほどかかり、
        # 画面のコマが 25〜33 ミリ秒に延びて、筆が止まっては数コマ分まとめて進んで見えた
        target = self.canvas.layers[i]
        got = job.take_box() if hasattr(job, "take_box") and getattr(job, "_layer", None) is not None else None
        # 途中のコマの四角は画面に見せるための物で、半透明の画素は Qt の変換で 1 段ずれることがある。描き終えたコマは
        # 下の絵全体の写し（replay_paint）で置き直すので、出来上がりの画素は前と同じ
        if got is not None and not job.done and (target.image.width(), target.image.height()) == job._layer.shape[1::-1]:
            from PySide6.QtCore import QRectF
            from atelier.paint import pro_guard
            (y0, y1, x0, x1), sub = got
            pro_guard.replay_paint_rect(self.canvas, target, qimage_from_pil(Image.fromarray(sub, "RGBA")), x0, y0)
            job.dirty = False
            self.canvas.items[i].update(QRectF(x0, y0, x1 - x0, y1 - y0))
        if getattr(job, "dirty", True) or job.done:
            layer = job.layer_rgba()
            job.dirty = False
            from atelier.paint import pro_guard
            pro_guard.replay_paint(self.canvas, self.canvas.layers[i], qimage_from_pil(Image.fromarray(layer, "RGBA")))
            self.canvas.items[i].update()
        if tip is not None:
            self.pos = (float(tip[0]), float(tip[1]))
        self._show_replay_tip()
        if job.done:
            self.scores.append(job.score(layer))
            self._finish()

    NEAR_X = 2.0   # 1 コマに続けて引いてよい次の線の始めの近さ（道具の太さの倍。これより離れた線は次のコマから。私の推測）

    def _near(self, op) -> float:
        return max(2.0, float(getattr(op, "size", 1.0) or 1.0) * self.NEAR_X)

    def _advance(self, budget: float):
        self._left = budget
        self._tick_end = None   # このコマで引き終えた線の終わり（離れた所の次の線をこのコマで始めない）
        while self.active():
            if self.phase == "wait":
                if not self._take():
                    break
                continue
            if self.phase == "travel":
                adv = min(budget, self.dur - self.t)
                self.t += adv
                budget -= adv
                self._left = budget
                rest = self.rest_t
                k = 1.0 if self.dur <= rest else min(1.0, max(0.0, (self.t - rest) / (self.dur - rest)))
                x0, y0 = self.op.points[0]
                self.pos = (self.from_pos[0] + (x0 - self.from_pos[0]) * k, self.from_pos[1] + (y0 - self.from_pos[1]) * k)
                if self.t < self.dur - 1e-12:
                    break
                x, y, p = self.op.at(0.0)
                end = self._tick_end
                if end is not None and math.dist(end, (x, y)) > self._near(self.op):
                    # 筆は 1 本で、画面の 1 コマには 1 か所しか描かない。このコマで引き終えた線から離れた所の線は、次のコマから引く
                    # （運びはこのコマで終えてある。前は速めた回で、同じコマに離れた 2 か所の線が出た）
                    break
                aim = getattr(self.op, "aim", None) or getattr(self.job, "aim_line", None)
                self.canvas.tool_stroke_begin(x + PIXEL_CENTER, y + PIXEL_CENTER, self.op.brush, self.op.color, self.op.size, p,
                                              lead=self.op.lead, **({"aim": aim} if aim is not None else {}))
                self.phase, self.t, self.dur, self.s_prev = "draw", 0.0, self._paper_seconds(self.op), 0.0
                self.pos = (x, y)
                continue
            if self.phase == "draw":
                adv = min(budget, self.dur - self.t)
                self.t += adv
                budget -= adv
                self._left = budget
                tau = 1.0 if self.dur <= 0 else self.t / self.dur
                u = float(np.interp(tau, *tool_motion.ease_table())) if self.op.length > 0 else 1.0
                self._feed(u * self.op.length)
                if self.t < self.dur - 1e-12:
                    break
                self.canvas.tool_stroke_end()
                self.strokes_done += 1
                passed = getattr(self.job, "on_stroke", None)
                if callable(passed):
                    passed(self.op)
                self._tick_end = self.pos
                self._next()
                # 速さの表で速めた回（直し・アタリ）も、その速さまでは 1 コマに 1 本のまま（跳ばない）
                if self.pace <= max(tool_motion.PRO_SPEED, self._paper_speed()) and not (self.phase == "travel" and self.rest_t >= budget > 0):
                    break   # 1 コマで進むストロークは 1 本まで（Pro の一番遅い速さ PRO_SPEED までは）。次のストロークは次のコマから
                # 線画・清書の線の間の間（rest_t）がこのコマの残りより長いときは、残りを間に使う（道具は引き終えた所で止まったままで、
                # 次の線はこのコマでは始まらない）。残りを捨てると、コマの間の揺れで捨てる秒が変わり、再生の長さが 4% 揺れた。
                # 間の中で道具を動かすと、引いたコマの先が次の線の方へ跳び、描く速さが 60 mm/秒を超えて見えた
                # 速めた回（pace > 1）は、このコマの予算が残る間は次のストロークへ進む。1 コマ 1 本のままだと、ストロークの
                # 数 × 16 ミリ秒より速くは描けず、ストロークの多い実寸の工程が目安に収まらなかった（1 本ずつ道具で引くのは同じ）
                continue

    def _feed(self, s: float):
        """道のり s_prev から s までを、通り道の折れ目ごとに道具で引く"""
        op = self.op
        if s <= self.s_prev and op.length > 0:
            return
        if op.length > 0:
            inner = op.arc[(op.arc > self.s_prev) & (op.arc < s)]
            for v in list(inner) + [s]:
                x, y, p = op.at(float(v))
                self.canvas.tool_stroke_to(x + PIXEL_CENTER, y + PIXEL_CENTER, p)
            self.pos = (x, y)
        self.s_prev = s

    def tip_state(self):
        """いまの道具の先 (x, y, 半径, 色, 道具, 紙に付いているか)。見せる物が無ければ None"""
        if self.phase == "replay":
            # 筆先は、塗りの運びの見えている位置（画素を置かずに運んでいるコマも見せる。上げている・待っているときは出さない）
            job = self.job
            tip = getattr(job, "tip", None)
            if tip is None:
                return None
            x, y, r = tip
            return (float(x), float(y), r, job.color or (0, 0, 0), job.tool, bool(getattr(job, "touching", True)))
        if self.phase == "wait" and self.last_op is not None:
            # 比べて次の描き足しを考えている間も、道具は紙の上で止まって見える（上げた形）。隠すと先が消えて見えた
            op = self.last_op
            return (self.pos[0], self.pos[1], op.size / 2.0, op.color, op.tool, False)
        if self.op is None or self.phase not in ("travel", "draw"):
            return None
        drawing = self.phase == "draw"
        p = self.op.at(self.s_prev)[2] if drawing else 1.0
        brush = self.canvas.brushes.get(self.op.brush)
        from atelier.paint.brush import pressure_width
        k = pressure_width(brush, p) if brush is not None else 1.0   # 太さの式は描く筆と同じ 1 か所（丸ペンの曲がりを含む）
        return (self.pos[0], self.pos[1], self.op.size * k / 2.0, self.op.color, self.op.tool, drawing)

    def _show_replay_tip(self):
        """色の工程も線の工程と同じく、筆の印（穂先の丸と柄、brush_tip.TipView）は出さず、細かい所の枠と筆の大きさの円だけを渡す。
        0.1.311 で色の工程のコマに筆の印を出したら、出さないと決めたペンの絵の印が Pro の描く様子に戻った。
        0.1.355 でも筆の印を出し、F103（2026-12-12）のデグレになった（利用者の「また筆のマーク出てるじゃん」）"""
        self._show_tip()

    def _show_tip(self):
        # Pro の描く様子には筆の印（先の丸と柄）を重ねない（F103）。前は描いている間ずっと出していたが、絵の上に乗って邪魔だった
        self.canvas.hide_tool_tip()
        # 細かい所を描いている間だけ、枠と筆の大きさの円と拡大の小窓を出す（F104。筆の印ではない。太い筆の間は Canvas の側が出さない）
        st = self.tip_state() if self.active() and not self.paused else None
        if st is None:
            self.canvas.hide_detail()
        else:
            # 円の輪と筆の中央の点は今のストロークの色で出す（F143）。消しゴムは色を渡さず、前と同じ見え方にする
            color = None if st[4] == "eraser" or st[3] is None else st[3]
            self.canvas.show_detail(st[0] + PIXEL_CENTER, st[1] + PIXEL_CENTER, st[2], st[5], color=color, stroke=self.strokes_done)
