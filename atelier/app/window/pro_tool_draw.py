"""Pro モードの工程を、アプリの道具（鉛筆・色鉛筆・細いペン・G ペン・筆）で工程のレイヤーに 1 本ずつ描く窓の口。

模型の工程の絵は手本としてだけ受け取り、レイヤーの画素は人が筆で描くときと同じ道具の経路（Canvas.tool_stroke_*）が置く。
完成した絵を透かしてなぞって見せる演出（brush_reveal）は使わない。届いた工程は届いた順に全部描き、捨てない・まとめない
（atelier/paint/tool_queue.py）。工程ごとに別のレイヤーを立て、下の工程は薄くする（pro_layers.FADE）。
線画の前に白で塗りつぶさない（線のレイヤーは透明のまま）。
"""
from __future__ import annotations

from atelier.paint.pro_layers import KINDS as TOOL_KINDS   # 道具で描く工程（設計の表の工程のレイヤー全部）。Plus は今までの経路のまま


class ProToolDrawMixin:
    PRO_TOOL_DRAW = True       # Pro モードの工程を道具で描く（設計。brush_reveal でなぞって見せる経路は Plus のための物）
    PRO_TOOL_THREADED = True   # 道具の計算を別のスレッドで行い、画面のタイマーで進める（試験は False にして step で進める）

    def _tool_queue(self):
        """工程を道具で描く順番待ち（ToolQueue）。窓に 1 つ"""
        queue = getattr(self, "_pro_tool_queue", None)
        if queue is None:
            from atelier.paint.tool_queue import ToolQueue
            queue = self._pro_tool_queue = ToolQueue(self.canvas, threaded=self.PRO_TOOL_THREADED)
            queue.on_fail = self._tool_failed
            queue.on_change = self._tool_progress
            queue.on_idle = self._tool_idle
            queue.on_wait = self._tool_wait
        return queue

    def _pro_tool_way(self) -> bool:
        """今の回が、工程を道具で描く Pro の回か（Plus と AI モードは違う）"""
        from atelier.app.settings import PLUS
        return (bool(self.PRO_TOOL_DRAW) and self._pro_drawing()
                and getattr(self, "settings", None) is not None and self.settings.get("draw_way") != PLUS)

    def _wants_tool_draw(self, tag: dict) -> bool:
        from atelier.paint import pro_layers as pro
        tag = tag or {}
        # Pro はレイヤーへ直に描く回（draw_on_layer。精度優先の既定）も道具で描く。前はこの回だけ出来た絵を筆の形で写し
        # （brush_reveal の paint_into）、レイヤーの絵を差し替え、確かめる間にレイヤーを隠して出していた（利用者の設計に反する）
        if not self.PRO_TOOL_DRAW or tag.get("plus_trace"):
            return False
        return pro.kind_of(tag) in TOOL_KINDS

    def _tool_failed(self, why: str):
        key = (id(getattr(self, "job", None)), why)
        if getattr(self, "_tool_told", None) == key:
            return
        self._tool_told = key
        self.say(f"道具で描けなかった所があります（{why}）")

    def _tool_progress(self, name):
        """道具で描いている工程を状態の帯に出す（いま描いている工程と、まだ描いていない工程の数）"""
        queue = getattr(self, "_pro_tool_queue", None)
        if name is None or queue is None:
            return
        from atelier.paint import tool_motion
        left = queue.waiting()
        job = getattr(queue.player, "job", None)
        tool = tool_motion.TOOLS.get(getattr(job, "tool", ""), None)
        self.statusBar().showMessage(f"「{name}」を{tool.name if tool else '道具'}で描いています"
                                     + (f"（あと {left} 工程）" if left else ""), 0)
        self.stop_button.setEnabled(True)

    def _tool_wait(self, why):
        """筆が止まっている間は、止まっている理由を状態の帯に出す（黙って止まると、止まった・壊れたに見えた）。動き出したら戻す"""
        queue = getattr(self, "_pro_tool_queue", None)
        if queue is None or queue.current is None:
            return
        if why is None:
            self._tool_progress(queue.current)
            return
        self.statusBar().showMessage(f"「{queue.current}」: {why}（その間、筆は止まっています）", 0)

    def _tool_drawing(self) -> bool:
        """道具の順番待ちに、描いている工程か描き始めていない工程が残っているか（描き手はこれが False になるまで待つ）"""
        queue = getattr(self, "_pro_tool_queue", None)
        return queue is not None and queue.active()

    def _tool_idle(self):
        if self.thread is None:
            self.stop_button.setEnabled(False)
        queue = getattr(self, "_pro_tool_queue", None)
        if queue is not None and queue.log and self.thread is not None:
            # 描き手（模型）がまだ次の工程の絵を描いている。届くまで筆は止まるので、その理由を出す
            self.statusBar().showMessage(f"「{queue.log[-1].get('name')}」を描き終えました。次の工程の絵を模型が描いています"
                                         "（届くまで筆は止まっています）", 0)
            return
        if queue is not None and queue.log:
            from atelier.paint.tool_player import near_text
            near = near_text(queue.log[-1].get("scores") or [])
            self.statusBar().showMessage("道具で描き終えました" + (f"（手本との近さ {near}）" if near else ""), 6000)

    def tool_draw_phase(self, img, tag: dict):
        """工程の絵を手本にして、工程の道具で描く順番待ちに入れる。レイヤーを立てるのは描き始めるとき"""
        from atelier.paint import pro_layers as pro
        kind, tool = pro.kind_of(tag), pro.tool_of(tag)
        live = self._pro_live()
        self._pro_layers = live
        src = getattr(self, "_pro_src", None)
        if src is None:
            src = self._pro_src = {}
        if kind == "清書" and src.get("線画") is not None:
            # 清書の手本は線画をなぞった線だけ。ラフ画・アタリにだけある線が手本に入っていたら、道具で描く前に止める
            # （描く側の見張り atelier/ai/ink_source.py と同じ物差し。窓には元絵が無いので、線画の線を元の線にする）
            from atelier.ai import ink_source
            ink_source.check(img, guides=[src.get("ラフ画"), src.get("アタリ")], what="清書の手本",
                             allowed=ink_source.ink(src["線画"], img.size))
        if kind in pro.COLOR_KINDS and kind in self._run_layers() and src.get(kind) is not None:
            # 確かめの工程が同じ色の工程の絵を描き直して送ってきても、塗った物を塗り直さない（前は手本が丸ごと替わり、
            # 塗った色を上から全部塗り直して、塗りを消して描き直したように見えた。描いた物は消さない・壊さない）
            self.statusBar().showMessage(f"「{kind}」は描いた物を残します（確かめの描き直しで塗り直しません）", 6000)
            self.recorder.add(img)
            return
        src[kind] = img.copy()
        if kind == "塗り":
            self._pro_keep_ink = bool(tag.get("keep_ink", False))   # 線を強調する画風の回か。線の重ねのレイヤーを置くかを決める
        if "keep_ink" in tag:
            # 線を強調する画風の頼み（phases.wants_strong_lines）だけ、色の工程が清書の線の芯を塗らない（利用者の決まり:
            # 線は下絵として扱い色で消えてよい。線を残すのは漫画やイラストなど線を強調する画風のときだけ）
            self._pro_keep_lines = bool(tag["keep_ink"])
        sample = img.copy()
        self._pro_tool_used = True
        if tag.get("draw_on_layer"):
            self._pro_draw_on_layer = True   # 工程のレイヤーに描いた物がこの回の結果（描き終わりの絵で描き直さない。_put_pro_final）
        parts_tag = tag if kind in pro.LINE_KINDS else None   # 線の工程は印のストロークの道具で受け持ちを分ける（pro.tool_parts）
        last = kind == pro.KINDS[-1]   # 最後の色の工程（仕上げ）。絵の線の色も清書の下に塗り、描き終えたら清書を下絵にする
        self._tool_queue().add(kind, lambda: self._tool_prepare(sample, kind, tool, parts_tag=parts_tag, last=last))
        if last:
            self._tool_queue().add("線を下絵にする", self._tool_lines_to_sketch)
        self.stop_button.setEnabled(True)
        self.recorder.add(img)

    def _tool_first(self, img_size, live: dict):
        """この回の初めの工程の紙。白いだけのキャンバスはそのまま紙にし、前の絵があれば白い紙を 1 枚足す（前の絵には触らない）"""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        canvas = self.canvas
        if pro.is_blank(qimage_to_pil_rgba(canvas.flatten())):
            if getattr(getattr(self, "mode", None), "currentIndex", lambda: 0)() == 0 and canvas.size_px() != tuple(img_size):
                for layer in canvas.layers:
                    layer.image = layer.image.scaled(img_size[0], img_size[1], Qt.IgnoreAspectRatio, Qt.FastTransformation)
                canvas.rebuild()
                canvas.fit()
        else:
            w, h = canvas.size_px()
            live[pro.PAPER] = Layer(pro.PAPER, blank(w, h, QColor("white")))
            canvas.layers.append(live[pro.PAPER])

    def _tool_layer(self, kind: str, live: dict):
        """kind のレイヤー（無ければ透明で立て、下の工程を薄くする）"""
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        canvas = self.canvas
        layer = live.get(kind)
        if layer is not None:
            return layer
        earlier = pro.KINDS[:pro.KINDS.index(kind)]
        for name, value in pro.FADE.get(kind, {}).items():
            # 前の工程で薄くしたままの濃さのときだけ薄くする。利用者がレイヤーの欄で変えた濃さは残す（_pro_put と同じ決まり）
            previous = 1.0
            for stage in earlier:
                if stage in live:
                    previous = pro.FADE.get(stage, {}).get(name, previous)
            if name in live and live[name].opacity == previous:
                live[name].opacity = value
        # ラフ画とアタリは線画までの物。清書から後の工程に移るときに 1 回だけ隠す（消さない。確かめる間に隠して出すことはしない）
        from atelier.paint import pro_guard
        pro_guard.retire_sketches(live, kind)
        layer = Layer(kind, blank(*canvas.size_px()))
        rank = pro.KINDS.index(kind)
        above = [live[k] for k in pro.KINDS[rank + 1:] if k in live]
        if above:
            at = next(i for i, x in enumerate(canvas.layers) if any(x is a for a in above))
            canvas.layers.insert(at, layer)
        else:
            canvas.layers.append(layer)
        live[kind] = layer
        return layer

    def _run_layers(self) -> dict:
        """この回の工程のレイヤー（種類 → レイヤー）。描き始めるときに読み直し、窓に持たせた 1 つの dict に書き足す。
        順番待ちに入れたときの dict を持ち回ると、_pro_live が毎回新しい dict を返すので、先の工程が立てたレイヤーが
        後の工程から見えず、影が「塗り」をもう 1 枚立てていた"""
        live = self._pro_live()
        self._pro_layers = live
        return live

    def _tool_prepare(self, img, kind: str, tool: str, live: dict | None = None, parts_tag: dict | None = None,
                      last: bool = False):
        """ToolQueue の prepare。レイヤーを立て、手本から道具の頼み（ToolJob）を作る。返りは (レイヤーの番号, ToolJob)"""
        if live is None:
            live = self._run_layers()
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from atelier.paint.tool_ops import PENCIL_COLOR
        from atelier.paint.tool_player import ToolJob
        canvas = self.canvas
        if not canvas.layers:
            canvas.new_canvas(*img.size)
        canvas.snapshot_all()
        if not live:
            self._tool_first(img.size, live)
        # 道具で清書を描き始める前に、ラフ画とアタリを隠す（なぞる元は手本の清書の絵だけ。見えているラフ画とアタリを下地に入れない）
        self._retire_sketches(kind, live)
        hidden = live.get(kind)
        if hidden is not None and not hidden.visible and not hidden.locked:
            # 2 枚描く回の 2 枚目は 1 枚目の工程のレイヤーを使い回す。1 枚目の塗りの工程で隠した線画には道具で描けずに止まり、
            # 表示を出し直すと Pro の見張り（pro_guard）が設計に反すると止めた。隠したレイヤーには触らず、新しいレイヤーを立てて描く
            live.pop(kind)
        fresh = kind not in live
        layer = self._tool_layer(kind, live)
        if fresh:
            layer.visible = True   # 描き直しの工程では、利用者がレイヤーの欄で隠したレイヤーを勝手に出さない
        index = next(i for i, x in enumerate(canvas.layers) if x is layer)
        # 選択は動かさない。道具は index のレイヤーを指して描く（tool_work_begin）。前はここで工程のレイヤーを選び、
        # 利用者の選んだレイヤーが工程ごとに勝手に替わった
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        sample = pro.fit(img, canvas.size_px())
        existing = np.asarray(qimage_to_pil_rgba(layer.image))
        if kind in pro.LINE_KINDS:
            color = PENCIL_COLOR if tool == "pencil" else None   # 鉛筆は芯の 1 色。色鉛筆・ペンは手本の線の色で 1 色ずつ
            parts = pro.tool_parts(parts_tag, img.size, canvas.size_px()) if parts_tag else None
            # 描く側のストローク（人の描く順の、形に沿った長い線）があれば、その順に引く。無ければ手本の絵からなぞり直す
            plan = pro.stroke_ops(parts_tag, img.size, canvas.size_px(), tool, color=color) if parts_tag else None
            # ラフ画は消しゴムを使わない（描き重ねるだけ）
            return index, ToolJob(sample, "line", tool, color=color, existing=existing, erase=False, parts=parts,
                                  plan=plan)
        # 線の扱い（線は下絵。線を残し強めるのは線を強調する画風のときだけ）:
        # - 清書（無ければ線画）のレイヤーは、色のレイヤーより上に置く。色のレイヤーは線の下も面として塗り、線の形の穴を開けない
        # - 色の手本の線の芯は、周りの面の色で埋める（pro.fill_under_lines）。色の筆が線をなぞって線を消しに行く動きを無くす
        # - 線を強調しない画風では、最後の色の工程（last、描き終わりの絵に合わせる工程）だけは線の芯を埋めずに、絵の線の色を
        #   清書の下に筆で塗っておき、描き終えてから線画と清書を隠して下絵にする（_tool_lines_to_sketch）。前は塗りの次の工程の
        #   初めに隠したので、描き終わりの見え方から絵の線が消え、重ねた見え方が最後の工程の絵と 948 画素違った
        ink = self._ink_core()
        self._ink_on_top(live)
        sketch = []   # 描き終えたら隠す線のレイヤー。最後の色の工程では、隠したあとの見え方（これらを除いた見え方）で塗る
        if last and not getattr(self, "_pro_keep_lines", False):
            ink = None
            sketch = [x for x in (self._run_layers().get("線画"), self._run_layers().get("清書")) if x is not None]
        index = next(i for i, x in enumerate(canvas.layers) if x is layer)
        # 下の見え方は、レイヤーの表示を切り替えずに、このレイヤーと上のレイヤー（色のレイヤーの上に置いた清書）を除いて重ねて計算する。
        # 塗りの運びが見る「今の見え方」も上のレイヤーを除く（清書の線の下も、このレイヤーの面として塗る）
        above = canvas.layers[index + 1:]
        hide = [*above, *(x for x in sketch if not any(x is a for a in above))]   # 線画（0.3）が下に重なっていると、隠したときに線の縁が紙の白に戻った
        below = qimage_to_pil(canvas.flatten(without=[layer, *hide]))
        # 塗りは固有色だけ、影は暗い所だけ、明暗は塗りの工程の絵のハイライトを除いた所を手本にする（pro.layer_target）。
        # 固有色を求めるのは重い（832×1216 で 1 秒ほど）ので、画面のスレッドでなく、塗りの運びを作る裏のスレッドで行う
        # （replay_job.ReplayJob は手本を返す関数を受け取る）。前はここで計算し、工程の移り目に窓が 1 秒ほど止まった
        src = getattr(self, "_pro_src", None) or {}
        fill = pro.fit(src["塗り"], canvas.size_px()) if src.get("塗り") is not None else None
        from atelier.paint.replay_job import ReplayJob
        below_rgb = below.convert("RGB")
        sample_rgb = sample.convert("RGB")

        def target():
            got = pro.layer_target(kind, sample_rgb, below_rgb, fill).convert("RGB")
            if ink is not None and ink[0].shape == (got.height, got.width):
                got = pro.fill_under_lines(got, *ink)
            return got
        before = qimage_to_pil(canvas.flatten(without=hide)).convert("RGB")
        return index, ReplayJob(before, target, existing, below=below_rgb, tool=tool)

    def _tool_lines_to_sketch(self):
        """順番待ちの最後の 1 つ。前は線画と清書を隠していたが、描いた物を消す動きになるのでやめた"""
        # 描いた線は消さない・隠さない（人は描いた物を消して整えない）。線は色の下絵として、色のレイヤーの上にそのまま残す
        return None

    INK_KEEP = 128   # 線の芯とみる線のレイヤーの濃さ（alpha、0〜255。私の推測）

    def _ink_layer(self, live):
        """色のレイヤーの上に置く線のレイヤー（清書。無ければ線画）。無ければ None"""
        return live.get("清書") or live.get("線画")

    def _ink_core(self):
        """線のレイヤー（清書。無ければ線画）の線の芯を 1 画素広げた所（bool の配列）と、そこの線の色。無ければ None。
        隠したあとの工程でも同じ所を面の色で埋める（色の筆が線をなぞらない）"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        line = self._ink_layer(self._run_layers())
        if line is None:
            return None
        rgba = np.asarray(qimage_to_pil_rgba(line.image))
        m = rgba[..., 3] >= self.INK_KEEP
        if not m.any():
            return None
        grown = m.copy()   # 線の縁のぼけ（半透明の画素）も線とみる
        grown[1:] |= m[:-1]
        grown[:-1] |= m[1:]
        grown[:, 1:] |= m[:, :-1]
        grown[:, :-1] |= m[:, 1:]
        # 線の色は芯の色を縁へ広げる（縁の半透明の画素の色は薄い）
        rgb = rgba[..., :3].astype(np.int16).copy()
        for sl_to, sl_from in (((slice(1, None),), (slice(None, -1),)), ((slice(None, -1),), (slice(1, None),))):
            fill = grown[sl_to] & ~m[sl_to] & m[sl_from]
            rgb[sl_to][fill] = rgba[..., :3][sl_from][fill]
        return grown, rgb

    def _ink_on_top(self, live):
        """線のレイヤーを、色のレイヤー（塗り・影・明暗・ハイライト・仕上げ）より上に動かす。利用者の選んだレイヤーは選んだまま"""
        from atelier.paint import pro_layers as pro
        canvas = self.canvas
        line = self._ink_layer(live)
        colors = [live[k] for k in pro.COLOR_KINDS if k in live]
        if line is None or not colors:
            return
        at = [i for i, x in enumerate(canvas.layers) if any(x is c for c in colors)]
        here = next((i for i, x in enumerate(canvas.layers) if x is line), None)
        if here is None or here > max(at):
            return
        selected = canvas.layers[canvas.current] if 0 <= canvas.current < len(canvas.layers) else None
        canvas.layers.pop(here)
        top = max(i for i, x in enumerate(canvas.layers) if any(x is c for c in colors))
        canvas.layers.insert(top + 1, line)
        if selected is not None:
            canvas.current = next(i for i, x in enumerate(canvas.layers) if x is selected)
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()

    def _tool_replace(self):
        """新しく描いた回の描き終わり（ToolQueue の prepare。道具は描かない）。前の絵のレイヤーを外し、紙と工程のレイヤーだけにする。
        並びの丸ごとを 1 手で積むので、元に戻すで前の絵に戻る。前の工程を描き終えてから行う（描いている途中にレイヤーの番号を変えない）。
        白いだけのキャンバスから描いた回も同じ形（紙と工程のレイヤー）にそろえる"""
        from PySide6.QtGui import QColor
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        live = self._run_layers()
        canvas = self.canvas
        kinds = [live[k] for k in pro.KINDS + (pro.OVERLAY,) if k in live]
        if not kinds:
            return None
        canvas.snapshot_all(whole=True)
        canvas._clear_marks()   # 前の絵の赤ペンの枠を新しい絵の上に残さない（place_result の置き換えと同じ）
        paper = live.get(pro.PAPER) or Layer(pro.PAPER, blank(*canvas.size_px(), QColor("white")))
        selected = canvas.layers[canvas.current] if 0 <= canvas.current < len(canvas.layers) else None
        canvas.layers = [paper] + kinds
        live[pro.PAPER] = paper
        canvas.set_selection(None)
        canvas.current = next((i for i, x in enumerate(canvas.layers) if x is selected), len(canvas.layers) - 1)
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        return None

    def _tool_note(self, note: str):
        """描き終わりのあと（ToolQueue の prepare。道具は描かない）。検品を通っていない絵は、見えている一番上の工程のレイヤーの名前に
        note を足して見分けられるようにする（_put_pro_final と同じ決まり）"""
        from atelier.paint import pro_layers as pro
        live = self._run_layers()
        canvas = self.canvas
        tops = [i for i, x in enumerate(canvas.layers) if x.visible and any(x is live[k] for k in pro.KINDS if k in live)]
        if tops and not canvas.layers[tops[-1]].name.endswith(note):
            canvas.layers[tops[-1]].name += note
            if hasattr(self, "_refresh_layers"):
                self._refresh_layers()
        return None

    def tool_draw_final(self, path: str, reveal: bool = True, replace: bool = False, note: str = "") -> bool:
        """描き終わりの絵も手本としてだけ使い、前の工程を描き終えてから、見えている絵を道具でその絵に近づける。
        replace（新しく描いた回）は、描き終えたあとに前の絵のレイヤーを外して紙と工程のレイヤーだけにする（_tool_replace）。
        止めた回（reveal を外す）は何も描き足さない（描いた所までが残る）。模型の絵はレイヤーに貼らない"""
        if not reveal:
            return True
        from PIL import Image
        from atelier.paint import pro_layers as pro
        with Image.open(path) as f:
            final = f.convert("RGB")
        live = self._pro_live()
        self._pro_layers = live
        queue = self._tool_queue()
        colors = [k for k in pro.KINDS[len(pro.LINE_KINDS):] if k in live or any(k == q for q, _p in queue.items)]
        if colors or not pro.is_line_picture(final):
            # 色の工程のあと: 描き終わりの絵との違いは pro.final_kind と同じレイヤーに筆で描く。影・明暗・ハイライトのあとは
            # 最後の工程の「仕上げ」のレイヤー（工程ごとに別のレイヤー）。前は一番上の色の工程（ハイライトなど）に描き足していた。
            # 順番待ちの工程もまだレイヤーが無いので、名前だけで数える
            kind = pro.final_kind(colors)
            queue.add(kind, lambda: self._tool_prepare(final, kind, pro.TOOL_OF[kind], last=True))
            # 線を強調する画風の回は、描き終えたあとに清書の線を色トレスした「線の重ね」を一番上に置く（道具は描かない）
            queue.add(pro.OVERLAY, lambda: self._pro_line_overlay())
            queue.add("線を下絵にする", self._tool_lines_to_sketch)
        else:
            def top():
                from atelier.ai import pro_design
                from atelier.paint import pro_guard
                live = self._run_layers()
                kind = pro.top_line(live)
                pro_guard.retire_sketches(live, pro_design.CLEAN)   # 線で終わる頼みの最後の線も、清書から後の線
                return self._tool_prepare(final, kind, pro.TOOL_OF[kind])
            queue.add(pro.top_line(live), top)
        if replace:
            queue.add("前の絵を外す", self._tool_replace)
        if note:
            queue.add("名前", lambda: self._tool_note(note))
        self.stop_button.setEnabled(True)
        return True
