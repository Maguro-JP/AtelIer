"""Pro の色の工程（塗り・影・明暗・ハイライト・仕上げ）を、人の塗り方の筆の運び（atelier/paint/human_paint.py）で塗る頼み。

前は Plus の塗り（plus_reveal.ColorReplay）の運びをそのまま使い、色ごと・形ごとに 1 つの区画を縁から内へ帯で埋め切ってから
次へ移り、最後に 1 画素の筆で残りを拾った（区画を順に埋めるプリンターのような動き）。いまは太い筆から細い筆へ、
形の流れに沿ったストロークを絵全体に重ねて塗る。最後のコマは手本と 1 画素も違わない（細い筆でも残った小さな差だけを、
筆を上げてから一度に置く）。描くのは工程のレイヤーだけで、下のレイヤーには触らない。

筆の運びの計算（手本を作る layer_target と、ストロークの通り道）は、画面のスレッドでなく裏のスレッドで先に進めておき、
画面のコマは出来た通り道を一定の速さ（1 コマに一番太い筆の半径の SPEED_R 倍の道のり）でたどるだけにする。
前は 1 コマに筆の 1 区切りを進めたので、縁をなぞる 1 画素の区切りではのろのろ這い（ナメクジ）、長い区切りでは急に速くなった
（1 コマの筆の移りの変動係数 0.76〜1.15）。また手本を作る layer_target（832×1216 で 1 秒ほど）を画面のスレッドで計算し、
その間は窓が止まった。
ToolPlayer が start で受け取り、コマごとに advance を呼ぶ（tool_player.ToolPlayer の replay の段）。
"""
from __future__ import annotations

import math
import threading

import numpy as np


class ReplayJob:
    """工程のレイヤーを、before（いまの見え方）の上で after（工程の手本の見え方）になるまで、Plus の筆の運びで塗る。
    after は絵か、絵を返す関数（裏のスレッドで呼ぶ。重い手本の計算を画面のスレッドでしない）。
    existing はレイヤーに前からある画素（RGBA）。筆が置いた画素だけを、手本の色の不透明な画素にする"""

    replay_job = True
    kind = "fill"
    SPEED_R = 1.2      # 1 コマ（1/60 秒）に筆先が進む道のり（一番太い筆の半径の倍数。太い筆でざっくり塗る速さ。私の推測）
    LIFT_FRAMES = 1    # 筆を上げて次の所へ置き直すコマの数（ストロークが多いので 1 コマ。私の推測）
    LEAD_FRAMES = 60   # 裏の計算がこれだけのコマの道のりを先に作るまで、描き始めない（途中で追いついて止まらないように）

    def __init__(self, before, after, existing, sample=None, below=None, tool: str = "brush"):
        self.tool = tool
        self.before = before.convert("RGB")
        self._make = after if callable(after) else None
        self.after = None if callable(after) else after.convert("RGB")
        self.existing = np.array(existing, np.uint8)
        self.sample = sample
        self.below = below
        self.radius = None        # 一番太い筆の半径（裏の計算が手本の大きさから決める）
        self.final_pixels = 0     # 筆のあとに一度に置いた残りの画素の数
        self.strokes = 0
        self.frames = 0
        self.done = False
        self.dabs: list = []   # 直前の advance で筆が画素を置いた区切り (始め, 終わり, 半径)。描く様子を測る試験が、変わった画素が筆の丸の中かを見る
        self.color = None      # いま塗っている色（筆先の色）
        self.wait_frames = 0   # 裏の計算を待って筆が止まったコマの数（描き始めの前を除く）
        self._events: list = []   # 裏の計算が作った筆の運び。("lift",) か ("move", (x, y, r), 置いた画素の番号, 区切り, 色)
        self._planned = False     # 裏の計算が終わったか
        self._error = None
        self._lock = threading.Lock()
        self._at = 0              # 次にたどる運びの番号
        self._pos = None          # 見えている筆先 (x, y, r)。上げているときは None
        self._budget = 0.0        # このコマに残っている道のり（画素）
        self._lifting = 0         # 筆を上げて置き直している残りのコマ
        self._started = False
        self._layer = None
        self.speed = None         # 1 コマの道のり（画素）。描き始めに決め、工程の終わりまで変えない

    # ---- 裏のスレッド: 筆の運びを先に作る ----
    def begin(self):
        self._layer = self.existing.copy()
        self._placed = np.zeros(self._layer.shape[:2], bool)
        threading.Thread(target=self._plan, daemon=True).start()

    def _plan(self):
        try:
            from PIL import Image
            from atelier.paint import human_paint
            after = self.after
            if after is None:
                after = self._make()
                after = (after if isinstance(after, Image.Image) else Image.fromarray(np.asarray(after, np.uint8))).convert("RGB")
            with self._lock:
                self.after = after
            self.radius = max(2, round(min(after.size) / 15))   # Plus の筆と同じ太さを、一番太い筆にする
            for event in human_paint.plan(self.before, after, self.radius):
                with self._lock:
                    self._events.append(event)
        except Exception as error:   # noqa: BLE001  画面のスレッドの advance で、同じ失敗として出し直す
            self._error = error
        finally:
            self._planned = True

    # ---- 画面のスレッド: 出来た運びを一定の速さでたどる ----
    def _path_ahead(self) -> float:
        """まだたどっていない、出来ている運びの道のり（画素）"""
        with self._lock:
            events = self._events[self._at:]
        total, prev = 0.0, self._pos
        for e in events:
            if e[0] != "move":
                prev = None if e[0] == "lift" else prev
                continue
            if prev is not None:
                total += math.dist(prev[:2], e[1][:2])
            prev = e[1]
        return total

    def _start_speed(self):
        r = float(self.radius or 4)
        from atelier.paint import tool_motion
        px_mm = tool_motion.px_per_mm(self.before.size)
        least = tool_motion.TOOLS["brush"].speed_px(px_mm) / 60.0
        self.speed = max(least, self.SPEED_R * r)

    def advance(self, n: int):
        """筆を n コマ進める。返すのは最後のコマの筆の先 (x, y, 半径) か None（上げている・待っている）"""
        if self._error is not None:
            raise self._error
        self.dabs = []
        if not self._started:
            # 先に十分な道のりが出来るか、計算が終わるまで待つ（描き始めてから追いついて止まらないように）
            if self.radius is None or self.after is None:
                return None
            if self.speed is None:
                self._start_speed()
            if not self._planned and self._path_ahead() < self.speed * self.LEAD_FRAMES:
                return None
            self._started = True
        for _ in range(max(1, int(n))):
            self._budget = min(self._budget, 0.0) + self.speed
            self.frames += 1
            moved = False
            while True:
                if self._lifting:
                    self._lifting -= 1
                    self._budget = 0.0
                    break
                with self._lock:
                    event = self._events[self._at] if self._at < len(self._events) else None
                if event is None:
                    if self._planned:
                        self._finish()
                        return None
                    if not moved:
                        self.wait_frames += 1   # 裏の計算に追いついた（めったに無い。数えて試験で見る）
                    break
                if self._budget <= 0.0:
                    break
                if event[0] == "move" and self._pos is not None:
                    gap = math.dist(self._pos[:2], event[1][:2])
                    if gap > self._budget:
                        # 長い区切り（筆を浮かせて運ぶ所など）は、このコマの道のりの分だけ筆先を進め、画素は区切りの終わりで置く。
                        # 1 コマで区切りの終わりまで跳ぶと、そのコマだけ速く見えた
                        k = self._budget / gap
                        x, y, r = self._pos
                        self._pos = (x + (event[1][0] - x) * k, y + (event[1][1] - y) * k, event[1][2])
                        self._budget = 0.0
                        moved = True
                        break
                self._at += 1
                if event[0] == "final":
                    # 細い筆でも残った、手本との小さな差（refine_ops.FINISH_TOL より小さい差が主）を、筆を上げてから一度に置く
                    self._put(event[1], None)
                    self.final_pixels += int(len(event[1]))
                    continue
                if event[0] == "lift":
                    if self._pos is not None:
                        self._pos = None
                        self._lifting = self.LIFT_FRAMES - 1
                        self._budget = 0.0
                        break
                    continue
                _kind, tip, idx, capsules, color = event
                if self._pos is None:
                    self.strokes += 1   # 筆を紙に付けた回数（Plus のストロークの数え方）
                    step = 0.0
                else:
                    step = math.dist(self._pos[:2], tip[:2])
                self._budget -= step
                self._pos = tip
                moved = True
                if color is not None:
                    self.color = color
                if len(idx):
                    self._put(idx, color)
                    self.dabs.extend(capsules)
        return self._pos

    def _put(self, idx, color):
        """idx の画素に筆の色（None なら手本の色）を不透明に置く"""
        flat = self._layer.reshape(-1, 4)
        if color is None:
            flat[idx, :3] = np.asarray(self.after, np.uint8).reshape(-1, 3)[idx]
        else:
            flat[idx, :3] = color
        flat[idx, 3] = 255
        self._placed.reshape(-1)[idx] = True

    def _finish(self):
        self.done = True
        self._pos = None

    @property
    def tip(self):
        """見えている筆先 (x, y, 半径)。上げている・待っているときは None"""
        return self._pos

    def layer_rgba(self) -> np.ndarray:
        """いまのコマのレイヤーの画素。筆が置いた所は、手本の色の不透明な画素"""
        return (self._layer if self._layer is not None else self.existing).copy()

    def score(self, layer_rgba: np.ndarray) -> dict:
        from atelier.paint.refine_ops import composite, region_of, score_colors
        goal = np.asarray(self.after, np.uint8)
        below = np.asarray(self.below if self.below is not None else self.before, np.uint8)[..., :3]
        region = region_of(goal, below)
        if not region.any():
            # 見え方が初めから手本どおり（塗る所が無い）。筆を出さずに終える
            return {"mean_diff": 0.0, "close": 1.0, "outside": 0.0, "error": 0.0}
        return score_colors(composite(below, layer_rgba), goal, region)
