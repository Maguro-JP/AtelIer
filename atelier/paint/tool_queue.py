"""Pro モードで届いた工程を、届いた順に 1 つずつ、アプリの道具で描く（窓が 1 つ持つ）。

模型の工程の絵は次々届くが、道具で描くのは人の手の速さなので、描く方が遅れる。遅れても工程を捨てず、まとめず、
届いた順に全部描く。1 つの工程は ToolPlayer（atelier/paint/tool_player.py）が描き、描き終えたら次の工程へ移る。

工程ごとの用意（レイヤーを立てる、下を薄くする、手本を作る）は、その工程を描き始めるときに行う（prepare）。
届いたときに用意すると、まだ描いていない工程のレイヤーが先に立ち、前の工程を描いている途中に隠れて描けなくなった。
止める（finish）と、描いている所で道具を上げ、残りの工程は描かない。描いた所までは残る（絵をまとめて出さない）。
"""
from __future__ import annotations

import time
from collections import deque


class ToolQueue:
    """canvas に、工程を届いた順に道具で描く。add で工程を足し、画面のタイマー（threaded）か step(dt) で進む"""

    def __init__(self, canvas, threaded: bool = True):
        from PySide6.QtCore import QObject, QTimer
        from atelier.paint.tool_player import ToolPlayer
        self.canvas = canvas
        self.threaded = threaded
        from atelier.paint import pro_guard
        self.player = ToolPlayer(canvas, threaded=threaded)
        # 窓で描く工程は、描く量によらず 1 工程が目安の秒（ToolPlayer.PHASE_SECONDS）ほどで描き終わるよう、速さだけを上げる。
        # 実寸の絵を人の手の速さのまま描くと 1 回が 15 分を超え、描けない・終わらないに見えた（ストロークは捨てない）
        self.player.paced = True
        self.player.on_done = self._done
        # 道具の筆が進む間（画面のタイマーからも、試験の step からも）は Pro が描いている間。設計に反する操作を例外にする
        player_step = self.player.step

        def guarded_step(dt):
            with pro_guard.drawing(canvas):
                got = player_step(dt * self._unhurried(dt))
            # 筆が進んだコマを知らせる（ナビゲーターは間引いて作り直す）。canvas.changed だけだと、ナビゲーターの待ち（400ms）が
            # 筆の 1 コマごとに延び、道具で描いている間ずっと描く前の縮小図のままだった
            frame = getattr(canvas, "replay_frame_changed", None)
            if frame is not None:
                frame.emit()
            self._tell_wait()
            self._tell_progress()
            return got
        self.player.step = guarded_step
        self.items: deque = deque()
        self.current = None        # いま描いている工程の名前
        self.paused = False
        self.back_left = None      # 裏の計算が終わるまでの秒と、その間は色の工程へ進めないかを答える口（分からないときは None）
        self.later = (0, 0)        # 順番待ちの後ろに、まだ届いていない線の工程と色の工程がいくつ続くか
        self.slow = 1.0            # 裏の計算を待つ間に落としている速さ（1 は落としていない）
        self.on_change = None      # 工程を描き始めた・描き終えたときに呼ぶ口（窓が進みを出す）
        self.on_idle = None        # 全部描き終えた・止めたときに呼ぶ口
        self.on_fail = None        # 工程を用意できなかったときに理由を受け取る口
        self.on_wait = None        # 筆が止まった・動き出したときに、止まっている理由（動き出したら None）を受け取る口
        self.on_progress = None    # 色の工程の筆の進みが変わったときに (工程の名前, 何回目か, 百分率) を受け取る口
        self._waiting = None
        self._told = None
        self.log: list = []        # 描いた工程ごとの {name, strokes, scores, plan_seconds, error}
        self.failures: list = []   # 描けなかった理由（用意できなかった・描く途中で止まった）。待つ側が自分の工程の分を読む
        self._kick = QTimer(canvas if isinstance(canvas, QObject) else None)
        self._kick.setSingleShot(True)
        self._kick.setInterval(0)
        self._kick.timeout.connect(self._start_next)

    # ---- 窓の口 ----
    def add(self, name: str, prepare):
        """工程を 1 つ足す。prepare() は描き始めるときに呼び、(レイヤーの番号, ToolJob) を返す（描く物が無ければ None）"""
        self.items.append((name, prepare))
        if self.current is None and not self.paused:
            if self.threaded:
                self._kick.start()
            else:
                self._start_next()

    def active(self) -> bool:
        return self.current is not None or bool(self.items)

    def waiting(self) -> int:
        """まだ描き始めていない工程の数"""
        return len(self.items)

    @property
    def rate(self) -> float:
        return self.player.rate

    @rate.setter
    def rate(self, v: float):
        """全体の速さの倍率。全部の操作を同じ倍率で速める・遅くするだけで、操作は捨てない"""
        self.player.rate = float(v)

    # 裏の計算を待つ間は、残りの線と塗りをその間に配って、ゆっくり描き続ける。急いで描き終えて止まると、利用者は止まった
    # 画面を何分も見ることになる（本物の模型の回で、原画の直しに 890 秒、高画質の描き込みに 636 秒かかった）
    EACH_S = 30.0      # 順番待ちの 1 工程を描く秒の見込み
    LATER_S = 40.0     # まだ届いていない 1 工程の、計算と描く秒の見込み（私の推測）
    SLOW_LEAST = 0.12  # これより遅くしない（線が伸びているのが見て分かる速さ。私の推測）

    def _front_left(self, lines_only: bool) -> float:
        """筆に残っている仕事を、いつもの速さで描く秒。lines_only なら、まだ始められない色の工程は数えない"""
        p = self.player
        whole = p.phase_seconds()
        read = getattr(p.job, "progress", None)
        at = read() if callable(read) else None
        now = whole * (1.0 - at[1]) if at else whole - p.spent
        waiting = sum(not name.endswith(("の確かめ", "を隠す")) for name, _prepare in self.items)
        return max(1.0, now) + self.EACH_S * waiting + self.LATER_S * (self.later[0] if lines_only else sum(self.later))

    def _unhurried(self, dt: float) -> float:
        """このコマの速さの倍率。裏の計算が筆より長く続く間だけ 1 より小さい"""
        left = self.back_left() if callable(self.back_left) else None
        want = 1.0 if not left or not left[0] or self.current is None else \
            min(1.0, max(self.SLOW_LEAST, self._front_left(left[1]) / left[0]))
        self.slow += (want - self.slow) * min(1.0, dt * 2.0)   # 急に速さを変えない
        return self.slow

    def step(self, dt: float):
        """dt 秒だけ進める（試験と、タイマーを使わないとき）"""
        from atelier.paint import pro_guard
        with pro_guard.drawing(self.canvas):
            self._step(dt)

    def _step(self, dt: float):
        if self.paused:
            return
        if self.current is None and self.items:
            # 工程の用意（レイヤーを立てる・下を薄くする）をしたコマでは描かない。用意で見え方が変わるのと道具の線が
            # 同じコマに入ると、道具の先の外で見え方が変わったことになる（人も下書きを薄くしてから描き始める）
            self._start_next()
            return
        self.player.step(dt)

    def pause(self):
        self.paused = True
        self.player.pause()

    def resume(self):
        if not self.paused:
            return
        self.paused = False
        if self.player.active():
            self.player.resume()
        elif self.current is None and self.items:
            self._start_next()

    def finish(self):
        """止める。描いている所で道具を上げ、残りの工程は描かない（描いた所までは残る）"""
        self.items.clear()
        self.paused = False
        self._kick.stop()
        if self.player.active():
            self.player.stop()   # _done を通る
        else:
            self._idle()

    # 前の窓の筆（brush_reveal.Player）を前提に呼ぶ所が残っていても落ちないようにする（見せる物は無い）
    shown = None

    def wait_reason(self):
        """いま筆が止まっている理由。動いているとき・描いていないときは None"""
        p = self.player
        if self.current is None or self.paused:
            return None
        if p.phase == "replay":
            # 色の工程は、裏で塗る順を作り終えるまで筆を出さない（replay_job.ReplayJob の描き始め）
            return None if getattr(p.job, "_started", True) else "手本から塗る順を作っています"
        if p.phase != "wait":
            return None
        return "描いた所を手本と比べて、次に描き足す線を考えています" if p.round or p.scores or p._local is not None \
            else "手本から描く線を作っています"

    WAIT_TELL_S = 1.0   # 筆が止まってからこの秒を過ぎたら理由を出す（描き足しの回の間の 0.3〜0.6 秒の比べのたびに帯を書き換えると、ちらつく。秒は私の推測）

    def _tell_wait(self):
        import time
        why = self.wait_reason()
        if why is None:
            self._wait_since = None
        else:
            since = getattr(self, "_wait_since", None)
            if since is None:
                self._wait_since = since = time.monotonic()
            if time.monotonic() - since < self.WAIT_TELL_S:
                why = self._waiting   # まだ短い止まりは知らせない（前の知らせのまま）
        if why != self._waiting:
            self._waiting = why
            if callable(self.on_wait):
                self.on_wait(why)

    def _tell_progress(self):
        """色の工程の筆の進みを、百分率が変わったときだけ知らせる。実寸の仕上げは 1 時間を超え、その間ずっと知らせの文が変わらず、
        止まったのか塗っているのかを見分けられなかった（B-580）"""
        if self.current is None or not callable(self.on_progress):
            return
        read = getattr(self.player.job, "progress", None)
        at = read() if callable(read) else None
        if at is None:
            return
        told = (self.current, at[0], int(at[1] * 100))
        if told != self._told:
            self._told = told
            self.on_progress(*told)

    # ---- 中 ----
    def _start_next(self):
        """次の工程を用意して描き始める。用意（レイヤーを立てる・下を薄くする）も Pro が描いている間として見張る"""
        from atelier.paint import pro_guard
        with pro_guard.drawing(self.canvas):
            self._start_next_guarded()

    def _start_next_guarded(self):
        while self.items and not self.paused and not self.player.active():
            name, prepare = self.items.popleft()
            try:
                got = prepare()
            except Exception as e:   # noqa: BLE001  1 つの工程を用意できなくても、次の工程は描く（理由は知らせる）
                self._fail(f"{name}: {type(e).__name__}: {e}")
                continue
            if got is None:
                continue
            index, job = got
            self.current, self._began = name, time.time()
            try:
                self.player.start(job, index, record=False)
            except Exception as e:   # noqa: BLE001
                self.current = None
                self._fail(f"{name}: {type(e).__name__}: {e}")
                continue
            if callable(self.on_change):
                self.on_change(name)
            return
        if not self.items and self.current is None and not self.player.active():
            self._idle()

    def _done(self, scores):
        p = self.player
        self.log.append({"name": self.current, "strokes": p.strokes_done, "scores": list(scores),
                         "plan_seconds": list(p.plan_seconds), "error": p.error,
                         "paces": list(p.paces), "seconds": round(p.spent, 2), "ops": p.ops_given,
                         "target": p.phase_seconds(), "began": getattr(self, "_began", None), "ended": time.time()})
        if p.error:
            self._fail(f"{self.current}: {p.error}")
        self.current = None
        if callable(self.on_change):
            self.on_change(None)
        if self.items:
            # 次の工程は次のコマから始める（この呼び出しは描いている途中の step の中から来るので、ここで始めると
            # 同じコマの中で前の工程の後片付けと次の工程の描き始めが混ざる）。タイマーを使わないときは次の step が始める
            if self.threaded:
                self._kick.start()
        else:
            self._idle()

    def _idle(self):
        if callable(self.on_idle):
            self.on_idle()

    def _fail(self, why: str):
        self.failures.append(why)
        if callable(self.on_fail):
            self.on_fail(why)
