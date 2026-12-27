"""工程の絵（stages.build の Stage）を、窓の筆でキャンバスに 1 回で描ききる。

窓の道具の順番待ち（ToolQueue）に、構図ラフから仕上げまでを順に積む。工程を 1 つ描き終えるたびにキャンバスと行き先を画素で比べ、
目に見える違いの残った所だけを、同じ道具で 1 回だけ描き足してから次へ進む。前の工程へは戻らない。消しゴムは使わない。
描き足しても違いが残った所は、数と場所を Run.report に残し、描き終わりの知らせに出す。
描いているレイヤーをロックされたら、その場で筆を上げる。描ききれなかった工程は Run.short に覚え、続きを描くときに描く。

- 線の工程は Stage のストロークをそのままの順に引く。ストロークの無い線の絵は、道具が線をなぞる（tool_player.ToolJob）
- 色の工程は coats が 1 色ずつの所に分け、carry が筆の運びにする。筆は 1 本に 1 色で、濃さ（筆圧・にじみ）だけが場所で変わる
- 紙の色・線の有無・下塗りの濃さは決めつけない。どの工程も、今のキャンバスの見え方と、その上に工程の絵を重ねた見え方だけから塗る
"""
from __future__ import annotations

import threading
import time

import numpy as np
from PIL import Image

from atelier.dev.pro_flow import carry, coats, tone_stage
from atelier.paint.replay_job import ReplayJob

FAR = 16           # 描き足す所: 行き先との色の差がこれを超える画素（0〜255。私の推測）
EARLY = 1.5        # 仕上げより前の工程で塗る所とみる違いの倍率（小さい違いは、次の工程が一緒に合わせる。同じ所を工程ごとに塗り直さない）
SPOT = 12          # 残った所をまとめて 1 か所と数える近さ（画素）
ROUTE = "dev"      # 工程の絵の印の route。この印の絵だけを窓がここへ渡す


class PatchJob(ReplayJob):
    """色の工程 1 つを、1 本に 1 色・濃さは筆圧で変わる筆で塗る頼み。画面でのたどり方と速さは ReplayJob のまま"""

    def __init__(self, below, goal, existing, way, pace_x=None, least=1.0, core=None):
        super().__init__(coats_seen(below, existing), goal, existing, below=below, pace_x=pace_x)
        self.way, self.least, self.core = way, least, core
        self._patch = None
        self._whole = 0        # 塗る画素の数の見込み
        self._fresh = {}       # 塗っている途中の所の、まだ置いていない画素

    def _plan(self):
        try:
            w, h = self.before.size
            self.radius = max(2, round(min(w, h) / 15))
            below, goal = np.asarray(self.below), np.asarray(self.after)
            flows = {}

            def flow(r):
                key = round(float(r), 1)
                if key not in flows:
                    from atelier.paint import human_paint as hp
                    flows[key] = hp._flow(hp._blur(goal.astype(np.float32), max(1, int(round(r)))), r)[:2]
                return flows[key]

            def stop():
                if self._closed:
                    raise _Closed
            pos = last = None
            self._whole = w * h * (1.3 if self.way == "cover" else 0.0)
            for group in coats.plan(self.way, below, self.existing.copy(), goal, stop, self.least, self.core):
                if len(group) > 1 or self.way != "cover":
                    self._whole += sum(int((p.power > 0).sum()) for p in group)
                group[:] = carry.in_turn(group, pos)   # 次の膜は、この順で塗ったあとの見え方から求める
                for patch in group:
                    for event in carry.strokes(patch, (w, h), pos, last, flow, stop):
                        with self._room:
                            while not self._closed and len(self._events) - self._at >= self.AHEAD_MAX:
                                self._room.wait(1.0)
                            stop()
                            self._events.append(event)
                        if event[0] == "move":
                            pos, last = event[1][:2], patch.color
        except _Closed:
            pass
        except Exception as error:   # noqa: BLE001  画面のスレッドの advance で、同じ失敗として出し直す
            self._error = error
        finally:
            self._planned = True

    def _take_color(self, color):
        super()._take_color(color)
        if color[4] is not self._patch:
            self._patch = color[4]
            self._fresh = self._patch.power > 0

    def _put(self, idx):
        """idx の画素に、いまのストロークの 1 色を、その所の濃さで重ねる。同じ所の中で 1 つの画素に 2 度は置かない"""
        p = self._patch
        idx = np.asarray(idx, np.int64)
        ys, xs = np.divmod(idx, self._layer.shape[1])
        y, x = ys - p.top, xs - p.left
        on = self._fresh[y, x]
        self._placed.reshape(-1)[idx] = True
        if not on.any():
            return
        idx, ys, xs, y, x = idx[on], ys[on], xs[on], y[on], x[on]
        self._fresh[y, x] = False
        coats.lay(self._layer.reshape(-1, 4), idx, p.color, p.power[y, x])
        self._laid += len(idx)
        self.dirty = True
        self._shown_value = tuple(int(v) for v in self._value)
        box = (int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1)
        b = self._box
        self._box = box if b is None else (min(b[0], box[0]), max(b[1], box[1]), min(b[2], box[2]), max(b[3], box[3]))

    def progress(self):
        """筆の進み。塗る所の数が決まりきる前に 100% と出さない"""
        if not self._laid or not self._whole:
            return None
        return 1, min(1.0 if self.done else 0.99, self._laid / self._whole)


class _Closed(Exception):
    """止めた工程の、裏の計算を終わらせる印"""


def coats_seen(below, layer):
    return Image.fromarray(np.clip(np.round(coats.seen(np.asarray(below), np.asarray(layer))), 0, 255).astype(np.uint8))


class Run:
    """1 枚を描く回。窓に 1 つで、工程のレイヤーと、工程ごとの記録（report）を持つ"""

    def __init__(self, window, stages, on_end=None):
        self.window = window
        self.stages = list(stages)
        self.settled: set = set()   # 記録まで終えた工程の名前（描ききれなかった工程も入る。止めた工程は入らない）
        self.short: dict = {}    # 描ききれなかった工程の {名前: 理由}（レイヤーを隠した・ロックしたなど）
        self.stage = None        # 今の工程
        self.undrawn: dict = {}  # 途中で筆を上げた線の工程の {名前: まだ引いていないストローク}
        self.waiting: list = []  # 描き終わりを待っている印（threading.Event）
        self.live: dict = {}     # 工程のレイヤー（種類 → レイヤー）
        self.report: list = []   # 工程ごとの {name, seconds, strokes, waited, topped, left, spots, mean, most}
        self.on_end = on_end
        self.brought: list = []  # 続きを描く間だけ出した、清書のあとは隠しておく下描きのレイヤーの種類
        self.goal = None         # 今の工程の行き先（RGB）
        self.began = time.monotonic()

    # ---- キャンバス ----
    def _index(self, layer):
        return next((i for i, x in enumerate(self.window.canvas.layers) if layer is not None and x.uid == layer.uid), -1)

    def _follow(self):
        """工程のレイヤーを、キャンバスにある実物に合わせる（元に戻してからやり直すと、同じレイヤーが別の実物になる）"""
        here = {x.uid: x for x in self.window.canvas.layers}
        moved = {k: here[x.uid] for k, x in self.live.items() if x.uid in here and here[x.uid] is not x}
        if moved:
            from atelier.paint import pro_guard
            self.live.update(moved)
            pro_guard.adopt(self.window.canvas, moved.values())   # 続きを描いてよいレイヤーとして、見張りにも覚え直させる

    def _pixels(self, layer):
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        return np.asarray(qimage_to_pil_rgba(layer.image))

    def _look(self, without=()):
        from atelier.app.window.image_convert import qimage_to_pil
        return qimage_to_pil(self.window.canvas.flatten(without=list(without))).convert("RGB")

    # ---- 工程 1 つ ----
    def prepare(self, stage):
        """ToolQueue の prepare。工程のレイヤーを立て、(レイヤーの番号, 道具の頼み) を返す。描く物の無い工程は None"""
        from atelier.paint import pro_layers as pro, tool_motion
        window = self.window
        canvas = window.canvas
        self.began = time.monotonic()
        self._follow()
        window._pro_layers = self.live   # 一時停止・下描きを隠す所など、窓の今の仕組みに工程のレイヤーを知らせる
        if stage.layer == tone_stage.LAYER:
            return tone_stage.prepare(self, stage)
        layer = window._tool_layer(stage.layer, self.live)
        canvas.rebuild()
        if hasattr(window, "_refresh_layers"):
            window._refresh_layers()
        index = self._index(layer)
        image = pro.fit(stage.image, canvas.size_px())
        if not np.asarray(image)[..., 3].any() and stage.layer != pro.FINAL:
            self.goal = None
            return None
        if stage.layer in pro.LINE_KINDS:
            return index, self._line_job(stage, image, self._pixels(layer), self.undrawn.get(stage.name))
        below = self._look(canvas.layers[index:] + tone_stage.under_paint(self, stage))
        under = [x for k, x in self.live.items() if k in pro.COLOR_KINDS and x is not layer]
        whole = any(self._pixels(x)[..., 3].min() == 255 for x in under)
        # 行き先は、今の見え方に工程の絵を重ねた物。仕上げだけは工程の見え方そのままで、前の工程の小さな違いもここで一緒に合わせる
        # （下を覆い終えていない絵で合わせると、透けて見える線まで塗りつぶすので、重ねた物にする）
        last = whole and stage.layer == pro.FINAL
        self.goal = np.asarray(stage.seen.resize(below.size) if last else _over(below, image))
        way = coats.way_of(image)
        if way == "cover" and whole:
            way = "film"   # もう覆い終えた絵の上は、全部を塗り直さず、違う所にだけ重ねる
        if last:
            way = "glaze"
        self.way = way
        ready = tone_stage.take_ready(self, stage, below, self.goal, self._pixels(layer), way)
        if ready is not None:
            return index, ready
        return index, PatchJob(below, Image.fromarray(self.goal), self._pixels(layer), way, tool_motion.stage_speed(stage.layer, 0),
                               least=1.0 if last else EARLY)

    def _line_job(self, stage, image, existing, rest=None):
        """線の工程の頼み。rest（途中で筆を上げたときの残りのストローク）があれば、それだけを引く"""
        from atelier.paint import pro_layers as pro, tool_motion
        from atelier.paint.draft_line_job import DraftLineJob
        from atelier.paint.tool_ops import PENCIL_COLOR
        tag = {"layer": stage.layer, "tool": stage.medium, "strokes": stage.strokes}
        size = tuple(self.window.canvas.size_px())
        color = PENCIL_COLOR if stage.medium == "pencil" else None
        # レイヤーと工程の絵を比べて足りない線を探すと、幅の広い鉛筆の残りが細くかすれた線になるので、止めた所の続きから引く
        plan = rest or pro.stroke_ops(tag, stage.image.size, size, stage.medium, color=color)
        sample = Image.new("RGB", size, "white")
        sample.paste(image, (0, 0), image)
        self.goal = None
        job = DraftLineJob(sample, "line", stage.medium, color=color, existing=None if rest else existing, erase=False,
                           parts=(lambda: pro.tool_parts(tag, stage.image.size, size)) if stage.strokes else None,
                           plan=plan, pace_x=tool_motion.stage_speed(stage.layer, 0))
        job.line_x = tool_motion.line_ratio(stage.layer, 0)
        return job

    def top_up(self, stage):
        """ToolQueue の prepare。描き終えた工程を行き先と比べ、目に見える違いの残った所だけを描き足す頼みを返す。無ければ None"""
        from atelier.paint import pro_layers as pro, tool_motion
        layer = self.live.get(stage.layer)
        index = self._index(layer)
        log = self.window._pro_tool_queue.log
        job = self.window._pro_tool_queue.player.job
        row = {"name": stage.name, "seconds": round(time.monotonic() - self.began, 1), "strokes": 0, "frames": 0, "waited": 0,
               "topped": 0}
        if log and log[-1]["name"] == stage.name:
            row.update(strokes=log[-1]["strokes"], spent=log[-1]["seconds"], frames=getattr(job, "frames", 0),
                       waited=getattr(job, "wait_frames", 0))
        self.report = [x for x in self.report if x["name"] != stage.name] + [row]   # 描き直した工程は、新しい記録だけを残す
        if stage.name not in self.short:   # 描き始めを断られた工程の残りは、次の続きのために持っておく
            self.undrawn.pop(stage.name, None)
        if index < 0:
            return None
        far, _d = self._apart(stage, layer)
        row["topped"] = int(far.sum())
        if not far.any():
            return None
        if stage.layer in pro.LINE_KINDS:
            if stage is not [s for s in self.stages if s.layer in pro.LINE_KINDS][-1]:
                return None   # 終わりの線の工程より前は、上の工程が引き直す下地（線の細りやかすれを、短い線で重ねてなぞらない）
        if self._shut_out(stage, layer):
            return None
        if stage.layer in pro.LINE_KINDS:
            return index, self._line_job(stage, pro.fit(stage.image, self.window.canvas.size_px()), self._pixels(layer))
        # 違う画素を真ん中にして、まわりの小さい違いへ濃さを消しながら塗る（四角く切り取って合わせると、鈍い所の中に四角が見えた）
        return index, PatchJob(self._look(self.window.canvas.layers[index:]), Image.fromarray(self.goal), self._pixels(layer),
                               "light" if self.way == "light" else "film", tool_motion.stage_speed(stage.layer, 0), core=far)

    def _shut_out(self, stage, layer) -> bool:
        """違いが残っているのに、レイヤーがロックされているか隠れていて描き足せないか（描ききれなかった工程に数える）"""
        from atelier.paint import layer_groups as groups
        if groups.held(layer) or not groups.shown(layer):
            self._fell_short(stage, f"レイヤー「{layer.name}」が{'ロックされて' if groups.held(layer) else '隠れて'}いて、描き足せませんでした")
            return True
        return False

    def _fell_short(self, stage, why):
        if stage.name not in self.short:
            self.short[stage.name] = why
            self.window._tool_failed(f"{stage.name}: {why}")

    def _apart(self, stage, layer):
        """行き先と目に見えて違う画素（bool）と、画素ごとの差"""
        from atelier.paint import pro_layers as pro
        if stage.layer in pro.LINE_KINDS:   # 線は、工程の絵に線があるのにレイヤーに無い画素（縁の 1 画素の揺れは数えない）
            from scipy import ndimage
            want = np.asarray(pro.fit(stage.image, self.window.canvas.size_px()))[..., 3]
            have = ndimage.maximum_filter(self._pixels(layer)[..., 3], 3)
            d = np.where(want >= 128, np.maximum(want.astype(int) - have, 0), 0)
            return d >= 128, d
        if self.goal is None:
            return np.zeros(1, bool), np.zeros(1)
        now = np.asarray(self._look(self.window.canvas.layers[self._index(layer) + 1:]), int)
        d = np.abs(now - self.goal).max(2)
        return d > FAR, d

    def settle(self, stage):
        """ToolQueue の prepare（描かない）。描き足したあとの違いを、数と場所で記録する"""
        layer = self.live.get(stage.layer)
        if self._index(layer) < 0 or not self.report:
            return None
        far, d = self._apart(stage, layer)
        self.report[-1].update(left=int(far.sum()), spots=_spots(far), mean=round(float(d.mean()), 2), most=int(d.max()))
        return None

    def rest(self) -> list:
        """まだ描いていない工程と、描ききれなかった工程。色の工程を描き足すと上に重ねた仕上げの色も動くので、仕上げで合わせ直す"""
        from atelier.paint import pro_layers as pro
        got = [s for s in self.stages if s.name not in self.settled or s.name in self.short]
        last = self.stages[-1]
        if last.layer == pro.FINAL and last not in got and any(s.layer not in pro.LINE_KINDS for s in got):
            got.append(last)
        return got

    def begin(self):
        """残っている工程を順番待ちに積む"""
        from atelier.ai.phases import PHASE_TAG
        window = self.window
        queue = window._tool_queue()
        queue.log.clear()
        stages = self.rest()
        self.settled -= {s.name for s in stages}
        self.halted, self.after = False, []
        queue.on_idle, queue.on_change, queue.on_fail = self._idle, self._changed, self._failed
        self._watch(queue.player)
        self._bring_sketches(stages)

        def finish():   # 止めたことを、工程を描き終えたことと見分ける
            self.halted = True
            self._keep_undrawn(queue.player)
            del queue.finish
            queue.finish()
        queue.finish = finish
        for stage in stages:
            image = stage.image.copy()
            image.info[PHASE_TAG] = {"route": ROUTE, "stage": stage}
            window.show_draft_preview(None, image, threading.Event())
        window.stop_button.setEnabled(True)

    def _watch(self, player):
        """筆を進める前に毎回、描いているレイヤーがロックされていないかを見る。線の道具も色の筆も、ここで止まる"""
        from atelier.paint import layer_groups as groups

        def careful(work):
            def go(*args):
                canvas = self.window.canvas
                index = canvas.tool_work_layer()
                if index >= 0 and groups.held(canvas.layers[index]):
                    self._fell_short(self.stage, f"レイヤー「{canvas.layers[index].name}」をロックしたので、筆を止めました")
                    self._keep_undrawn(player)
                    player.stop()
                    return None
                return work(*args)
            return go
        step = player.step
        player.step, player.resume = careful(step), careful(player.resume)   # 一時停止を解いたときも、筆を紙に付ける前に見る

        def unwatch():
            player.step = step
            del player.resume
        self._unwatch = unwatch

    def _keep_undrawn(self, player):
        """線の工程の途中で筆を上げるとき、まだ引いていないストロークを覚える。引いている途中の 1 本は、残りの長さだけにする"""
        if player.phase == "wait" and not player.strokes_done:
            left = list(player.job.plan or [])   # まだ 1 本も受け取っていない
        elif player.phase in ("travel", "draw"):
            left = [_from(player.op, player.s_prev) if player.phase == "draw" else player.op, *player.ops]
        elif player.phase == "wait":
            left = []   # 全部引き終えて、比べている
        else:
            return
        self.undrawn[self.stage.name] = left

    def _bring_sketches(self, stages):
        """描ききれなかった下描きのレイヤーが、清書のあとで隠してあれば、続きを描く間だけ出す（隠れたレイヤーには描けない）"""
        from atelier.paint import pro_layers as pro
        self._follow()
        self.brought = [s.layer for s in stages if s.layer in pro.SKETCH_KINDS and s.layer in self.live
                        and "清書" in self.live and not self.live[s.layer].visible]
        for kind in self.brought:
            self.live[kind].visible = True

    def _put_away(self, kinds):
        """出した下描きのレイヤーを、また隠す"""
        from atelier.paint import pro_guard
        self._follow()
        kinds = [k for k in kinds if k in self.brought]
        if not kinds:
            return
        self.brought = [k for k in self.brought if k not in kinds]
        pro_guard.retire_sketches({k: self.live[k] for k in kinds}, "清書")
        self.window.canvas.rebuild()
        if hasattr(self.window, "_refresh_layers"):
            self.window._refresh_layers()

    def then(self, *steps):
        """今の工程のうち、次にすること（描き足し・記録）。画面の「あと N 工程」に数えないよう、順番待ちには前もって積まない"""
        self.after = list(steps)

    def _next(self):
        if self.after and not self.halted:
            self.window._tool_queue().items.appendleft(self.after.pop(0))

    def _changed(self, name):
        self.window._tool_phase_changed(name)
        if name is None:
            self._next()

    def _failed(self, why):
        """工程を描けなかった（用意が落ちた・描き始めを断られた・途中で止まった）。順番待ちは、描き始められなかった工程の終わりを
        on_change で知らせないので、ここから次（描き足し・記録）へ進める"""
        self.window._tool_failed(why)
        _name, kind, text = (why.split(": ", 2) + ["", ""])[:3]
        self.short.setdefault(self.stage.name, text or kind)
        if self.window._tool_queue().current is None:
            self._next()

    def _idle(self):
        """順番待ちが空になった（描き終えた・止めた）"""
        queue = self.window._tool_queue()
        queue.on_idle, queue.on_change = self.window._tool_idle, self.window._tool_phase_changed
        queue.on_fail = self.window._tool_failed
        self._unwatch()
        tone_stage.drop(self)
        self._put_away(list(self.brought))
        queue.__dict__.pop("finish", None)
        self.window._tool_idle()
        for drawn in self.waiting:   # 止めた工程を待っている側を、待たせたままにしない
            drawn.set()
        self.waiting = []
        if callable(self.on_end):
            self.on_end(self, self.stopped())

    def stopped(self) -> bool:
        """まだ記録まで進んでいない工程があるか（途中で止めた）"""
        return any(s.name not in self.settled for s in self.stages)

    def can_go_on(self) -> bool:
        """止めた所・描ききれなかった所から続けられるか（工程のレイヤーが全部キャンバスに残っている）"""
        self._follow()
        return bool(self.rest()) and not busy(self.window) and all(self._index(x) >= 0 for x in self.live.values())

    def unfinished(self) -> dict:
        """描ききれなかった工程の {名前: 理由}（描く順）"""
        return {s.name: self.short[s.name] for s in self.stages if s.name in self.short}

    def left(self):
        """描き足しても違いの残った工程の (名前, か所の数, 画素の数)"""
        return [(r["name"], len(r["spots"]), r["left"]) for r in self.report if r.get("left")]


def _from(op, s):
    """ストローク op の、始めから s 画素進んだ所から先"""
    from atelier.paint.tool_ops import Op
    at = np.concatenate([[s], op.arc[op.arc > s]])
    x, y, power = np.array([op.at(v) for v in at]).T
    return Op(op.tool, op.color, op.size, np.stack([x, y], 1), power, op.kind, lead=op.lead + s)


def _over(below, image):
    got = below.convert("RGBA")
    got.alpha_composite(image)
    return got.convert("RGB")


def _spots(far):
    """違いの残った所を、近い物どうしまとめた囲み [(左, 上, 右, 下, 画素の数)]。多い順"""
    from scipy import ndimage
    if not far.any():
        return []
    lab, _n = ndimage.label(ndimage.binary_dilation(far, np.ones((3, 3), bool), SPOT // 2))
    lab = np.where(far, lab, 0)
    out = [(c[1].start, c[0].start, c[1].stop, c[0].stop, int((lab[c] == i).sum()))
           for i, c in enumerate(ndimage.find_objects(lab), 1) if c is not None]
    return sorted(out, key=lambda b: -b[4])


# ---- 窓の口 ----
def busy(window) -> bool:
    """いま描けないか（AI が描いている・道具が動いている）"""
    queue = getattr(window, "_pro_tool_queue", None)
    return getattr(window, "thread", None) is not None or (queue is not None and queue.active())


def draw(window, stages, on_end=None):
    """stages を窓のキャンバスに描き始める。今の絵の作業を残してから新しい絵にするので、元に戻す 1 回で前の絵に戻る。
    on_end(run, 止めたか) は、描き終えた・止めたときに呼ぶ"""
    if busy(window) or not stages:
        return None
    window.new_blank(*stages[0].image.size)
    window._pro_reset()
    run = window._dev_pro_run = Run(window, stages, on_end)
    run.begin()
    return run


def go_on(window):
    """止めた工程と、描ききれなかった工程を描く。描いてある物は消さず、足りない所だけを描く"""
    run = getattr(window, "_dev_pro_run", None)
    if run is None or not run.can_go_on():
        return None
    run.begin()
    return run


def receive(window, job, image, drawn):
    """窓に届いた route が dev の工程の絵を、順番待ちに積む。工程（描き足しまで）を終えたら drawn を立てる"""
    from atelier.ai.phases import PHASE_TAG
    stage = image.info[PHASE_TAG]["stage"]
    run = getattr(window, "_dev_pro_run", None)
    if run is None or (job is not None and (window.thread is None or job is not window._worker)):
        drawn.set()   # 止めた回の絵が遅れて届いた
        return
    queue = window._tool_queue()
    run.waiting.append(drawn)

    def settled():
        try:
            if stage.layer != tone_stage.LAYER:
                run.settle(stage)
            run._put_away([stage.layer])
        finally:   # 記録に失敗しても、工程の終わりを待っている側を待たせたままにしない
            run.settled.add(stage.name)
            run.waiting.remove(drawn)
            drawn.set()

    def step(work):
        """描く物が無ければ（None）、そのまま次へ進む"""
        def go():
            got = work()
            if got is None:
                run._next()
            return got
        return stage.name, go

    def first():
        run.stage = stage
        run.short.pop(stage.name, None)
        middle = tone_stage.steps(run, stage) if stage.layer == tone_stage.LAYER else [lambda: run.top_up(stage)]
        run.then(*map(step, middle), step(settled))
        return step(lambda: run.prepare(stage))[1]()
    queue.add(stage.name, first)
