"""Pro の色の工程（塗り・影・明暗・ハイライト・仕上げ）を、Plus の塗りと同じ仕組み（plus_reveal.ColorReplay）で塗る頼み。

前は Pro の色の工程を、本物の「筆」（柔らかい縁・流量 0.5）のストロークで塗り、手本に合わない縁の画素を細い筆で何千回も
合わせ（ナメクジの跡のような動き）、最後に 32 画素のかけらごとの画素合わせで埋めた（四角く塗った跡）。Plus の 59 本ほどに対し、
320×240 の下塗りで 3,400 本ほどかかり、塗り方が Plus より悪く見えた。
いまは Plus と同じく、工程のレイヤーの手本（pro_layers.layer_target）の画素を、色ごと・形ごとに筆の形で置く。最後のコマは
手本と 1 画素も違わない。描くのは工程のレイヤーだけで、下のレイヤーには触らない。
ToolPlayer が start で受け取り、コマごとに advance を呼ぶ（tool_player.ToolPlayer の replay の段）。
"""
from __future__ import annotations

import numpy as np


class ReplayJob:
    """工程のレイヤーを、below（このレイヤーを除いた見え方）の上で after（工程の手本の見え方）になるまで、Plus の筆で塗る。
    existing はレイヤーに前からある画素（RGBA）。筆が通って見え方が変わった画素だけを、手本の色の不透明な画素にする"""

    replay_job = True
    kind = "fill"

    def __init__(self, before, after, existing, sample=None, below=None, tool: str = "brush"):
        self.tool = tool
        self.before = before.convert("RGB")
        self.after = after.convert("RGB")
        self.existing = np.array(existing, np.uint8)
        self.sample = sample
        self.below = below
        self.replay = None
        self.strokes = 0
        self.frames = 0
        self._down = False
        self.done = False
        self.dabs: list = []   # 直前の advance で筆が画素を置いた区切り (始め, 終わり, 半径)。描く様子を測る試験が、変わった画素が筆の丸の中かを見る

    def begin(self):
        from atelier.paint.plus_reveal import ColorReplay
        self.replay = ColorReplay(self.before, self.after)
        self._base = np.asarray(self.before, np.uint8)
        dab = self.replay._dab

        def counted(start, end, radius, *a, **k):
            put = dab(start, end, radius, *a, **k)
            if put:
                self.dabs.append((tuple(start), tuple(end), float(radius)))
            return put
        self.replay._dab = counted

    def advance(self, n: int):
        """筆を n コマ進める。返すのは最後のコマの筆の先 (x, y, 半径) か None（上げている・待っている）"""
        tip = None
        self.dabs = []
        for _ in range(max(1, int(n))):
            try:
                tip = next(self.replay.steps)
            except StopIteration:
                self.done = True
                tip = None
                break
            self.frames += 1
            down = tip is not None
            if down and not self._down:
                self.strokes += 1   # 筆を紙に付けた回数（Plus のストロークの数え方）
            self._down = down
        return tip

    def layer_rgba(self) -> np.ndarray:
        """いまのコマのレイヤーの画素。筆が通って見え方が変わった所は、そのコマの色の不透明な画素"""
        now = self.replay._now
        out = self.existing.copy()
        changed = (now != self._base).any(axis=2)
        out[changed, :3] = now[changed]
        out[changed, 3] = 255
        return out

    def score(self, layer_rgba: np.ndarray) -> dict:
        from atelier.paint.refine_ops import composite, region_of, score_colors
        goal = np.asarray(self.after, np.uint8)
        below = np.asarray(self.below if self.below is not None else self.before, np.uint8)[..., :3]
        region = region_of(goal, below)
        if not region.any():
            # 見え方が初めから手本どおり（塗る所が無い）。筆を出さずに終える
            return {"mean_diff": 0.0, "close": 1.0, "outside": 0.0, "error": 0.0}
        return score_colors(composite(below, layer_rgba), goal, region)
