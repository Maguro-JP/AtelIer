"""Pro モードの工程を、アプリの道具（鉛筆・色鉛筆・細いペン・G ペン・筆）で工程のレイヤーに 1 本ずつ描く窓の口。

模型の工程の絵は手本としてだけ受け取り、レイヤーの画素は人が筆で描くときと同じ道具の経路（Canvas.tool_stroke_*）が置く。
完成した絵を透かしてなぞって見せる演出（brush_reveal）は使わない。届いた工程は届いた順に全部描き、捨てない・まとめない
（atelier/paint/tool_queue.py）。工程ごとに別のレイヤーを立て、下の工程は薄くする（pro_layers.FADE）。
線画の前に白で塗りつぶさない（線のレイヤーは透明のまま）。
"""
from __future__ import annotations

from atelier.app.window.pro_atari_lines import ProAtariLinesMixin
from atelier.paint.pro_layers import KINDS as TOOL_KINDS   # 道具で描く工程（設計の表の工程のレイヤー全部）。Plus は今までの経路のまま


class ProToolDrawMixin(ProAtariLinesMixin):
    PRO_TOOL_DRAW = True       # Pro モードの工程を道具で描く（設計。brush_reveal でなぞって見せる経路は Plus のための物）
    PRO_TOOL_THREADED = True   # 道具の計算を別のスレッドで行い、画面のタイマーで進める（試験は False にして step で進める）

    def _tool_queue(self):
        """工程を道具で描く順番待ち（ToolQueue）。窓に 1 つ"""
        queue = getattr(self, "_pro_tool_queue", None)
        if queue is None:
            from atelier.paint.tool_queue import ToolQueue
            queue = self._pro_tool_queue = ToolQueue(self.canvas, threaded=self.PRO_TOOL_THREADED)
            queue.on_fail = self._tool_failed
            queue.on_change = self._tool_phase_changed
            queue.on_idle = self._tool_idle
            queue.on_wait = self._tool_wait
            queue.on_progress = self._tool_painted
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

    def _tool_phase_changed(self, name):
        """工程を描き始めた（name）・描き終えたか止めた（None）。描き終えたときのキャンバスをタイムラプスに残す。
        前は工程の手本が届いた時点で手本を記録し、筆で描く前の絵がタイムラプスに入っていた"""
        if name is None:
            player = self._pro_tool_queue.player
            if player.stopped or player.error:
                self._under_drop()
            else:
                self._under_end()
            from atelier.app.window.image_convert import qimage_to_pil
            self.recorder.add_presented(qimage_to_pil(self.canvas.flatten()))
        self._tool_progress(name)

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

    PAINT_SAY_S = 60.0   # 筆の進みを進み具合の欄の「知らせ」に残す間（秒）。帯には 1% ごとに出す（私の推測）

    def _tool_painted(self, name: str, turn: int, percent: int):
        """色の工程の筆が何割まで塗ったかを、状態の帯に 1% ごとに出し、進み具合の欄の知らせには間を空けて残す"""
        import time
        if name.endswith("の確かめ"):
            return   # 確かめの塗り直しは小さく、すぐ終わる
        text = f"「{name}」を筆で塗っています: " + (f"全体の {percent}% を塗りました" if turn == 1 else
                                           f"全体を塗り終え、手本と違う所を合わせています（{turn - 1} 回目の {percent}%）")
        left = self._pro_tool_queue.waiting()
        text += f"（あと {left} 工程）" if left else ""
        now = time.monotonic()
        last = getattr(self, "_paint_said", None)
        if last is None or last[0] != name:
            last = self._paint_said = (name, now)   # 短い工程は知らせに残さない
        if now - last[1] >= self.PAINT_SAY_S:
            self._paint_said = (name, now)
            self.say(text)
        self.statusBar().showMessage(text, 0)

    def _tool_wait(self, why):
        """筆が止まっている間は、止まっている理由を状態の帯に出す（黙って止まると、止まった・壊れたに見えた）。動き出したら戻す"""
        queue = getattr(self, "_pro_tool_queue", None)
        if queue is None or queue.current is None:
            return
        if why is None:
            self._tool_progress(queue.current)
            return
        self.statusBar().showMessage(f"「{queue.current}」: {why}", 0)

    def _tool_drawing(self) -> bool:
        """道具の順番待ちに、描いている工程か描き始めていない工程が残っているか（描き手はこれが False になるまで待つ）"""
        queue = getattr(self, "_pro_tool_queue", None)
        return queue is not None and queue.active()

    def _tool_behind(self, text: str):
        """裏の描き直しの進みを状態の帯に出す。筆が動いている間は、筆の知らせを残す（動いているのは見れば分かる）"""
        if self.thread is not None and not self._tool_drawing():
            self.statusBar().showMessage(text, 0)

    def _tool_idle(self):
        self._drop_empty_mends()   # 確かめの途中で止めた回に、立てただけの直しのレイヤーを残さない
        self.sync_library_picture()   # 描き終えた絵をライブラリーに入れた絵にそろえる（待っている絵があれば）
        if self.thread is None:
            self.stop_button.setEnabled(False)
        queue = getattr(self, "_pro_tool_queue", None)
        behind = getattr(self.activity, "behind", None)
        if self.thread is not None and behind:
            from atelier.ui.phase_display import plain
            self.statusBar().showMessage(plain(behind), 0)
            return
        if queue is not None and queue.log and self.thread is not None:
            # 描き手（模型）がまだ次の工程の絵を描いている。届くまで筆は動かないので、していることを出す
            self.statusBar().showMessage(f"「{queue.log[-1].get('name')}」を描き終えました。次の工程を描いています", 0)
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
            # 清書の手本は線画をなぞった線だけ。構図ラフ・アタリ・描き込みラフにだけある線が手本に入っていたら、道具で描く前に止める
            # （描く側の見張り atelier/ai/ink_source.py と同じ物差し。窓には元絵が無いので、線画の線を元の線にする）。
            # 描き込みラフの線は、前の版では 1 枚のラフ画の中にあり、同じく目安の線として見ていた
            from atelier.ai import ink_source
            from atelier.paint.pro_layers import SKETCH_KINDS
            # 締めに足した影の斜線（印の added）は、描く側が元絵から測った線なので、足す前の線だけを見る
            ink_source.check(tag.get("added") or img, guides=[src.get(name) for name in SKETCH_KINDS], what="清書の手本",
                             allowed=ink_source.ink(src["線画"], img.size))
        if tag.get("back") and kind in pro.COLOR_KINDS:
            # 見張りが捨てた工程の出力の代わりに、工程の入り口の絵が届いた。描いた所は消さず、レイヤーも外さず、入り口の絵の色へも
            # 塗り戻さない。塗り戻すと、そのあと届く直した絵をもう一度塗るので、塗って消す動きに見えた（B-512、B-532）。
            # src には筆が塗った絵を残し、次に届く絵との違う所だけを上から塗る（下塗りは _tool_prepare の mend、影から後は _tool_over）
            # 下塗りは、見張りの読み違いと分かって採り直すことがある（phases の misread）ので、順番待ちから外さない
            if kind != "塗り":
                self._tool_drop_rejected(kind)
                self._pro_left = {**(getattr(self, "_pro_left", None) or {}), kind: img.copy()}
            self._tool_confirm_log(f"「{'下塗り' if kind == '塗り' else kind}」に崩れが見つかったので、塗った所は残し、"
                                   "次に届く絵と違う所だけを上から塗ります")
            self.stop_button.setEnabled(True)
            return
        previous = src.get(kind)   # 同じ工程の前の絵（確かめのあとの直しの絵なら、直した所を前の絵との違いで知る）
        # この回で同じ工程の絵が届いた数（0 が初回、1 が直しの 1 回目、2 から直しの n 回目）。描く様子の速さを工程と回数の表
        # （tool_motion.stage_speed）から決める。直しは回数が多くなるので、回を重ねるほど速く見せる
        rounds = getattr(self, "_pro_rounds", None)
        if rounds is None:
            rounds = self._pro_rounds = {}
        n = rounds.get(kind, 0)
        rounds[kind] = n + (tag.get("added") is None)   # 線画の締めの影の斜線は、直しの回に数えない
        drawn = getattr(self, "_pro_drawn", None)
        if drawn is None:
            drawn = self._pro_drawn = set()
        own = kind in drawn   # この絵でもう描いた工程か（rounds は止めて再開した回と途中の絵を置いた回に 0 へ戻るので使えない）
        drawn.add(kind)
        src[kind] = img.copy()
        self._pro_last_target = (kind, src[kind])   # 一番新しい工程の手本（hires-bench がキャンバスと塊ごとに比べる）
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
        last = kind == pro.FINAL   # 最後の色の工程（仕上げ。KINDS の最後は仕上げから分けたトーン）。描き終えたあとの線の扱い（_tool_lines_to_sketch。線は隠さない）を後ろに積む

        atari = kind == "アタリ" and any(x.get("points") for x in tag.get("strokes") or ())

        def draw():
            if atari:   # 引き終えていない線だけを引く（pro_atari_lines）
                return self._atari_draw(sample, tool, tag, previous=previous, rounds=n, own=own)
            return self._tool_prepare(sample, kind, tool, parts_tag=parts_tag, last=last, previous=previous, rounds=n, own=own)
        from atelier.paint import tool_motion
        over = self._take_left(kind, tag, sample)
        # 捨てた工程の上を塗るのは、その工程の直し。速さは、その工程の直しの回数で決める（後の工程の初回の速さにしない）
        speeds = {k: tool_motion.stage_speed(k, n if k == kind else rounds.get(k, 1)) for k in over}
        where = {}   # 捨てた工程の上に塗ったときの、確かめる工程のレイヤー（分けたレイヤーの上に塗った回は、分けたレイヤー）
        failed = len(self._tool_queue().failures)
        self._tool_queue().add(kind, (lambda: self._tool_over(kind, speeds, sample, draw, where)) if over else draw)
        if atari:
            self._tool_queue().add("アタリの前の線を隠す", lambda: self._atari_hide_old(sample, tag, failed))
        if kind in pro.COLOR_KINDS:
            # 筆が工程を描き終えたら、キャンバスの見え方を工程の手本と塊ごとに比べ、違う所はこの工程の中で塗り直す（canvas_confirm）
            self._tool_queue().add(f"{kind}の確かめ", lambda: self._tool_confirm(where.get("kind", kind), sample))
        if last:
            self._tool_queue().add("線を下絵にする", self._tool_lines_to_sketch)
        self.stop_button.setEnabled(True)

    def _tell_unknown_phase(self, phase, kind: str):
        """描くレイヤーの種類の引けない工程の絵が届いた。絵は捨てずに kind のレイヤーに描き、黙って別の工程のレイヤーに
        置いたことにしないよう、1 回の描画で工程ごとに 1 度だけ知らせる"""
        job = id(getattr(self, "job", None))
        told = getattr(self, "_tool_unknown_told", None)
        if told is None or told[0] != job:
            told = self._tool_unknown_told = (job, set())
        if phase in told[1]:
            return
        told[1].add(phase)
        self.say(f"工程「{phase}」のレイヤーの種類が分からないので、「{kind}」のレイヤーに描きます")

    def _tool_first(self, img_size, live: dict):
        """この回の初めの工程の紙。白いだけのキャンバスはそのまま紙にし、前の絵があれば白い紙を 1 枚足す（前の絵には触らない）"""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import hand_ink, pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        canvas = self.canvas
        self._pro_know_prior()
        if pro.is_blank(qimage_to_pil_rgba(canvas.flatten())):
            if getattr(getattr(self, "mode", None), "currentIndex", lambda: 0)() == 0 and canvas.size_px() != tuple(img_size):
                for layer in canvas.layers:
                    hand_ink.reshape(layer, lambda image: image.scaled(img_size[0], img_size[1], Qt.IgnoreAspectRatio, Qt.FastTransformation))
                canvas.rebuild()
                canvas.fit()
        else:
            w, h = canvas.size_px()
            live[pro.PAPER] = Layer(pro.PAPER, blank(w, h, QColor("white")))
            canvas.layers.append(live[pro.PAPER])

    def _tool_layer(self, kind: str, live: dict):
        """kind のレイヤー（無ければ透明で立てる。下の工程は、描きながら _under_begin が薄くする）"""
        from atelier.paint import hand_ink
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        canvas = self.canvas
        layer = live.get(kind)
        if layer is not None:
            return layer
        # ラフ画とアタリは線画までの物。清書から後の工程に移るときに 1 回だけ隠す（消さない。確かめる間に隠して出すことはしない）
        from atelier.paint import pro_guard
        pro_guard.retire_sketches(live, kind)
        layer = Layer(kind, blank(*canvas.size_px()))
        if kind == "アタリ":
            hand_ink.start(layer)   # あとの直しで前の線を隠すとき、利用者が描き足した物を隠さないため（pro_atari_lines）
        # 順は pro.rank の 1 か所で決める（上の工程・直し・線の重ねが先にあれば、その下に差し込む）
        pro.insert_layer(canvas, pro.insert_at(canvas.layers, live, kind), layer)
        live[kind] = layer
        return layer

    def _under_begin(self, kind: str, live: dict, layer, sample, job):
        """kind を描く間、下の線の工程（pro.FADE）を、ペンの通った所のまわりから薄くする（under_fade）。レイヤーの不透明度を下げるのは、
        描き終えたとき（_under_end）。前は描き始める 1 コマで丸ごと薄くし、描けていた線がまとめて消えたように見えた（B-820）"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from atelier.paint.line_aim import lum
        from atelier.paint.refine_ops import target_ink
        from atelier.paint.under_fade import UnderFade
        held = getattr(self, "_pro_under", None)
        if held is not None and held[1] is not layer:
            self._under_drop()   # 描き終えなかった工程の分
            held = None
        if held is None:
            if kind not in pro.FADE:
                return
            earlier = pro.KINDS[:pro.KINDS.index(kind)]   # 分けたレイヤー（落ち影・トーン）も KINDS にある
            low = []   # [(工程の名前, レイヤー, 前の濃さ, 描き終わりの濃さ)]
            for name, value in pro.FADE[kind].items():
                # 前の工程で薄くしたままの濃さのときだけ薄くする。利用者がレイヤーの欄で変えた濃さは残す（_pro_put と同じ決まり）
                previous = 1.0
                for stage in earlier:
                    if stage in live:
                        previous = pro.FADE.get(stage, {}).get(name, previous)
                if name in live and live[name].opacity == previous:
                    # 線の直しと、隠した前のレイヤーも一緒に薄くする
                    low += [(name, live[k], previous, value) for k in live
                            if (k == name or k.startswith((f"{name}（直し", f"{name}（前"))) and live[k].opacity == previous
                            and kind not in getattr(live[k], "under_done", ())]   # 1 つの工程が 1 枚を薄くするのは 1 回だけ（利用者が出し直した線画を、清書の直しの回に隠さない）
            if not low:
                return
            # 清書の元の線画は、清書を描き終えたら隠す（_under_end）。筆が通った所も、同じ所まで薄くしておく
            fade = UnderFade(self.canvas, [(x, 0.0 if name == "線画" else value / previous) for name, x, previous, value in low], target_ink(sample),
                             goal=lum(sample.convert("RGB")))
            held = self._pro_under = (kind, layer, low, fade)
        from PySide6.QtCore import QRect

        def pixels(box):
            import numpy as np
            y0, y1, x0, x1 = box
            return np.asarray(qimage_to_pil_rgba(layer.image.copy(QRect(x0, y0, x1 - x0, y1 - y0))))
        if kind == "清書":
            job.owed, job.weave = held[3].owed, lambda ops, fade=held[3]: fade.weave(ops, job.tool)
        job.on_stroke = lambda op, fade=held[3]: fade.stroke(op, pixels)

    def _under_drop(self):
        """工程を描き終えずに止めた・失敗した・次の回に入った。描いている間の薄めを外し、下の線の工程を描き始める前の見え方に戻す
        （濃さと表示は変えない）。再開した回は、また筆の通った所から薄くする。前は途中の薄めがレイヤーのマスクに残り、再開した回が
        それを元からのマスクと覚えて、描き終えた線画が穴だらけになった"""
        held, self._pro_under = getattr(self, "_pro_under", None), None
        if held is not None:
            held[3].restore()
            for item in self.canvas.items:
                item.update()

    def _under_end(self):
        """工程を描き終えた。下の線の工程のレイヤーを、決まりの濃さにする（描いている間の薄めは外す）。清書の元の線画は隠す（濃さは
        決まりの値にしておき、利用者が出したときに見える）。前は塗りに入る 1 コマで隠していた。塗り以降は、隠す・薄くする動きをしない（B-822）"""
        held, self._pro_under = getattr(self, "_pro_under", None), None
        if held is None:
            return
        kind, _layer, low, fade = held
        fade.restore()
        live = self._run_layers()
        done = []
        for name, x, previous, value in low:
            x.under_done = (*getattr(x, "under_done", ()), kind)
            if x.opacity == previous:   # 描いている間に利用者が変えた濃さは残す
                x.opacity = value
                if name == "線画":
                    done.append(x)
        from atelier.paint import pro_guard
        pro_guard.retire_line_art(done)
        for name in dict.fromkeys(name for name, *_ in low):
            if name in live:
                self._hold_mended(name, live)
        self.canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()

    @staticmethod
    def _hold_mended(name: str, live: dict):
        """線の工程 name を薄くするとき、直しのレイヤーが隠していた下の線を、薄くしたあとも隠したままにする（レイヤーマスク。線の画素は
        残り、マスクを外せば戻る）。直しのレイヤーの紙の色の覆いも一緒に薄くなるので、マスクが無いと、直して覆った間違いの線が
        覆いの下から透けて、清書の上にもう一度見えた（B-531）"""
        from PySide6.QtGui import QPainter
        from atelier.paint import layer_mask
        from atelier.paint import pro_layers as pro
        stack = sorted((k for k in live if k == name or k.startswith(f"{name}（直し")), key=pro.rank)
        for i, low in enumerate(stack[:-1]):
            layer = live[low]
            hide = layer.mask.copy() if layer.mask is not None else layer_mask.reveal_all(layer.image.width(), layer.image.height())
            p = QPainter(hide)
            for up in stack[i + 1:]:
                p.drawImage(0, 0, live[up].image)   # マスクが見るのは透明度だけ（隠していた濃さと同じだけ隠す）
            p.end()
            layer.mask = hide

    MEND_DIFF = 12   # _mend_box: 直しの絵と前の絵の、ならした色の差がこれを超える所を直した所とみる（0〜255。模型の粒より大きく。私の推測）
    MEND_GROW = 3    # _mend_box: 直した所を広げる幅（画素。この 2 倍まで丸く広げる。直した所の縁のにじみ。私の推測）

    def _mend_box(self, previous, now, size):
        """確かめのあとの直しの絵 now が、同じ工程の前の絵 previous と違う所（bool の配列）。前の絵が無ければ None（囲めない）"""
        import numpy as np
        from atelier.paint import canvas_confirm
        from atelier.paint import pro_layers as pro
        from atelier.paint.human_paint import _blur
        if previous is None:
            return None
        a = np.asarray(pro.fit(previous, size).convert("RGB"), np.float32)
        b = np.asarray(now.convert("RGB"), np.float32)
        if a.shape != b.shape:
            return None
        box = np.abs(_blur(a, 1) - _blur(b, 1)).max(axis=2) > self.MEND_DIFF
        # 前はならし（一辺 2×MEND_GROW+1 の四角い窓を 2 回）が届く所まで広げ、小さな直し（目のハイライトの点）の囲みが、そのまま
        # 四角になった（832×1216 で 15×15 画素。B-610）。届く幅は同じ 2 回ぶんのまま、丸く広げる
        return canvas_confirm._near(box, 2 * self.MEND_GROW)

    LINE_MEND_GROW = 3   # _line_mend_area: 線の違う所を広げる幅（画素。線の縁の揺れ。私の推測）

    def _line_mend_area(self, kind: str, previous, sample, existing):
        """線画・清書の直しの回で、消しゴムを使ってよい所（bool の配列）。前の手本と今の手本で線の有無が違う所を少し広げた所。
        線画・清書でない、前の手本が無い、レイヤーにまだ何も描いていない、違う所が無いときは None（今までどおり消さない）"""
        from atelier.paint import pro_layers as pro
        from atelier.paint.refine_ops import target_ink
        from atelier.paint.stroke_marks import dilate
        if kind not in ("線画", "清書") or previous is None or existing is None or not (existing[..., 3] > 0).any():
            return None
        a = target_ink(pro.fit(previous, sample.size))   # 透明の余りは白い紙として読む（rgb_on_white）
        b = target_ink(sample)
        if a.shape != b.shape or a.shape != existing.shape[:2]:
            return None
        diff = a ^ b
        if not diff.any():
            return None
        return dilate(diff, self.LINE_MEND_GROW)

    def _added_onto(self, kind: str, live: dict, index: int, sample, plain, existing):
        """足す線（影の斜線）を描くレイヤーの番号と、同じ工程の見えている線（RGBA）。描くのは工程のレイヤー。直しのレイヤーの紙の色の
        覆いが足す線を隠す回だけ、一番上の直しのレイヤーに描く"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from atelier.paint.refine_ops import target_ink
        new = target_ink(sample) & ~target_ink(plain)
        seen, hidden = np.array(existing, copy=True), False
        mends = sorted((k for k in live if k.startswith(f"{kind}（直し")), key=pro.rank)
        for name in mends:
            px = np.asarray(qimage_to_pil_rgba(live[name].image))
            cover = (px[..., 3] > 0) & (px[..., :3].min(axis=2) >= 250)
            hidden = hidden or bool((cover & new).any())
            seen[..., 3] = np.where(cover, 0, np.maximum(seen[..., 3], px[..., 3]))
        if hidden:
            index = next(i for i, x in enumerate(self.canvas.layers) if x is live[mends[-1]])
        return index, seen

    @staticmethod
    def _painted(layer) -> bool:
        """レイヤーに描いた画素（透明でない画素）があるか"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        return bool((np.asarray(qimage_to_pil_rgba(layer.image))[..., 3] > 0).any())

    def _tool_mend_layer(self, kind: str, live: dict):
        """kind の直しを重ねるレイヤー（「塗り（直し）」「塗り（直し2）」…）。kind のレイヤーと前の直しのレイヤーのすぐ上に立てる"""
        from atelier.paint import hand_ink
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        canvas = self.canvas
        # 番号は、残っている直しのうち一番大きい番号の次。枚数で決めると、途中の 1 枚が外れたあと（利用者が消した、下のレイヤーが
        # 無い）に今ある直しと同じ名前になり、覚えが上書きされて、前の直しのレイヤーが追跡から外れた
        # キャンバスにある同じ名前の物も数える（覚えに無い直しのレイヤーがあっても、名前を重ねない。#704 の 20）
        n = max([pro.mend_no(k) for k in [*live, *(x.name for x in canvas.layers)] if k.startswith(f"{kind}（直し")], default=0) + 1
        name = f"{kind}（直し）" if n == 1 else f"{kind}（直し{n}）"
        layer = Layer(name, blank(*canvas.size_px()))
        base = live.get(kind)
        layer.mend_of = base.uid if base is not None else 0
        if kind == "アタリ":
            hand_ink.start(layer)
        pro.insert_layer(canvas, pro.insert_at(canvas.layers, live, name), layer)
        live[name] = layer
        return layer

    def _drop_layer(self, layer):
        """Pro が立てて何も描かなかったレイヤーを、覚えとキャンバスから外す。選んでいるレイヤーは変えない"""
        live = self._run_layers()
        for name in [k for k, v in live.items() if v is layer]:
            live.pop(name)
        canvas = self.canvas
        selected = canvas.layers[canvas.current] if 0 <= canvas.current < len(canvas.layers) else None
        canvas.layers[:] = [x for x in canvas.layers if x is not layer]
        canvas.current = next((i for i, x in enumerate(canvas.layers) if x is selected),
                              min(canvas.current, len(canvas.layers) - 1))
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()

    def _drop_empty_mends(self, kind: str = ""):
        """筆が何も置かなかった直しのレイヤー（kind の物。空なら全部の工程の物）を外す。直す所が無かった直しの絵と、
        確かめの途中で止めた回が、中身の無い「（直し）」を残していた"""
        for name, layer in list(self._run_layers().items()):
            if name.startswith(f"{kind}（直し" if kind else "") and "（直し" in name and not self._painted(layer):
                self._drop_layer(layer)

    def _run_layers(self) -> dict:
        """この回の工程のレイヤー（種類 → レイヤー）。描き始めるときに読み直し、窓に持たせた 1 つの dict に書き足す。
        順番待ちに入れたときの dict を持ち回ると、_pro_live が毎回新しい dict を返すので、先の工程が立てたレイヤーが
        後の工程から見えず、影が「塗り」をもう 1 枚立てていた"""
        live = self._pro_live()
        self._pro_layers = live
        return live

    def _tool_prepare(self, img, kind: str, tool: str, live: dict | None = None, parts_tag: dict | None = None,
                      last: bool = False, previous=None, rounds=None, own: bool = True):
        """ToolQueue の prepare。レイヤーを立て、手本から道具の頼み（ToolJob）を作る。返りは (レイヤーの番号, ToolJob)。
        previous は同じ工程の前の絵（確かめのあとの直しの絵が来たとき、直した囲みを前の絵との違いで決める）。
        rounds はこの絵で同じ工程を描いた回数（0 が初回、1 が直しの 1 回目、2 から直しの n 回目）。描く様子の速さを工程と回数の表
        （tool_motion.stage_speed）から決める。順番待ちに入れたときでなく描き始める今読むので、描いている途中で高速モードを
        切り替えても次の工程から効く。None（描き終わりの絵をそろえる回）は前と同じ PRO_SPEED。
        own は、この絵でもう描いた工程か（隠した工程のレイヤーを、この絵の物として追跡に残すか）"""
        from atelier.paint import tool_motion
        added = (parts_tag or {}).get("added")   # 引き終えた線の上へ足す線（影の斜線）の、足す前の絵
        speed_round = 0 if added is not None and rounds is not None else rounds   # 足す線は直しではない。工程の初回と同じ速さで引く
        pace_x = None if rounds is None else tool_motion.stage_speed(kind, speed_round)
        if live is None:
            live = self._run_layers()
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil, qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from PIL import Image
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
            # 同じ名前のレイヤーを 2 枚にしない。隠した方の名前だけを変え、この絵の工程の物なら追跡に残す（残さないと、描き終わりの
            # 置き換え _tool_replace が捨てた）。前の絵の工程の物（この絵では初めて描く工程）は、前の絵のレイヤーなので残さない
            taken = set(live) | {x.name for x in canvas.layers}
            n = 1
            while (name := f"{kind}（前）" if n == 1 else f"{kind}（前{n}）") in taken:
                n += 1
            hidden.name = hidden.stage_key = name
            if own:
                live[name] = hidden
                if previous is not None:
                    # 前の物の手本も持たせる。元に戻すで前の物が「塗り」に戻ったとき、次に届く直しの絵との違いをこれで決める
                    self._pro_src[name] = previous
        fresh = kind not in live
        layer = self._tool_layer(kind, live)
        if fresh:
            layer.visible = True   # 描き直しの工程では、利用者がレイヤーの欄で隠したレイヤーを勝手に出さない
        mend = not fresh and kind in pro.COLOR_KINDS and self._painted(layer)
        if mend:
            # 確かめる工程のあとに同じ工程の絵がもう一度来た（直しの絵）。描いたレイヤーには触らず（消さない・置き換えない）、
            # すぐ上の新しいレイヤーに、直す所だけを下の見え方を残す半透明の画素で重ねて塗る。前は描いたレイヤーを使い回して
            # 新しい手本に塗り替え、確かめのあとで下塗りの色が消えたり変わったりした
            layer = self._tool_mend_layer(kind, live)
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
            # 受け持ちは印の線を全部描いて決めるので、裏のスレッドで求める。前はここで求め、清書を描き始めるときに画面が
            # 1.5 秒止まった（B-552）
            canvas_px = tuple(canvas.size_px())
            parts = (lambda: pro.tool_parts(parts_tag, img.size, canvas_px)) if parts_tag else None
            # 描く側のストローク（人の描く順の、形に沿った長い線）があれば、その順に引く。無ければ手本の絵からなぞり直す
            plan = pro.stroke_ops(parts_tag, img.size, canvas.size_px(), tool, color=color) if parts_tag else None
            # ラフ画は消しゴムを使わない（描き重ねるだけ）。あとに清書が来る線画（印の draft_line）は初めの描き込みだけで終え、
            # 手本に合わせる描き足しの回は清書に任せる（draft_line_job。線画で清書しない）
            changed = self._line_mend_area(kind, previous, sample, existing) if not fresh and added is None else None
            gone = None
            if changed is not None:
                from atelier.paint.line_aim import lum, seen
                from atelier.paint.line_mend_job import COVER_TOL, to_cover
                # 今見えている線（工程のレイヤーと前の直しのレイヤー）の明るさ。直しのレイヤーの下に見える物
                under = seen(existing)
                for name in sorted((k for k in live if k.startswith(f"{kind}（直し") and live[k].visible), key=pro.rank):
                    under = seen(np.asarray(qimage_to_pil_rgba(live[name].image)), under)
                # 覆うのは、直した所の中で今見えている線が今の手本より暗い所のうち、手本の方が明るくなった所と、手本に線の無い所
                # （手本の差だけで覆うと、筆の線の縁と端の 1〜2 画素が手本より太く、覆い残しが見えた）。手本が変わらない線の、筆の
                # 縁の太りだけの所は直しではないので入れない（線を足しただけの直しで、直しのレイヤーを増やさない）
                goal, was = lum(sample), lum(pro.fit(previous, sample.size).convert("RGB"))
                dark = changed & (goal - under > COVER_TOL)
                gone = to_cover(dark & (goal - was > COVER_TOL))
                if gone.any():
                    gone = to_cover(dark)
            if gone is not None and gone.any():
                # 線画・清書の直しの絵（崩れた手の囲みを描き直した線画、線画の形へ戻した清書）が届いた。描いたレイヤーの画素には
                # 触らない（消しゴムが消してよいのは同じ工程がいま置いた誤りだけ。前の回の線を消すと出来ていた絵を壊した）。
                # 色の工程の直しと同じく、すぐ上に直しのレイヤーを立て、手本から消えた線（6 本目の指など）を紙の色の線で覆い、
                # 直した所の中だけ今の手本の線を引く。前は消しゴムで線画のレイヤーの前の工程の線まで消していた
                # 手本から消えた線があるときだけ直しのレイヤーを立てる。描き足すだけの描き直し（線が太くなった清書など）は、前のとおり
                # 工程のレイヤーを使い回し、描いた画素は消さずに描き足す（レイヤーを増やさない。tests/test_pro_tool_layers.py）
                from atelier.paint.line_mend_job import LineMendJob
                base = layer
                layer = self._tool_mend_layer(kind, live)
                layer.opacity = base.opacity   # 線の直しは下の線と同じ濃さで見せる（工程が進んで線画を薄くするときも一緒に薄くする）
                index = next(i for i, x in enumerate(canvas.layers) if x is layer)
                canvas.rebuild()
                if hasattr(self, "_refresh_layers"):
                    self._refresh_layers()
                # 線は描く側のストローク（plan）で引き、清書の直しは見えている線が手本に足りない所を描き足す。あとに清書が来る
                # 線画の直しは描き足さない（線画で清書しない。draft_line_job と同じ決まり）
                job = LineMendJob(sample, tool, changed, gone, color=color, pace_x=pace_x, plan=plan, parts=parts, under=under,
                                  topup=not (parts_tag or {}).get("draft_line"))
            elif added is not None:
                from atelier.paint.added_line_job import AddedLineJob
                plain = pro.fit(added, canvas.size_px())
                index, seen = self._added_onto(kind, live, index, sample, plain, existing)
                job = AddedLineJob(sample, tool, plain, plan, seen, color=color, pace_x=pace_x)
            else:
                make = ToolJob
                if (parts_tag or {}).get("draft_line"):
                    from atelier.paint.draft_line_job import DraftLineJob as make
                job = make(sample, "line", tool, color=color, existing=existing, erase=False, parts=parts, plan=plan, pace_x=pace_x)
            if job.aim_line is None and kind in ("線画", "清書"):
                # 薄い灰色の補足の線や、手本の紙の色の線が、描けている濃い線の上を通っても削らない（B-820）
                from atelier.paint.line_aim import LineAim
                job.aim_line = LineAim(sample.convert("RGB"))
            self._under_begin(kind, live, live.get(kind, layer), sample, job)
            job.line_x = None if rounds is None else tool_motion.line_ratio(kind, speed_round)
            return index, job
        # 清書を描き終える前に止めた・失敗した回の線画は、描き始める前の見え方のまま残す（塗り以降は、下の線を薄くしない・隠さない。上から塗る）
        self._under_drop()
        # 線の扱い（線は下絵。線を残し強めるのは線を強調する画風のときだけ）:
        # - レイヤーの順は設計の表の順（下から ラフ画・アタリ・線画・清書・塗り・影・明暗・ハイライト・仕上げ。decisions.md
        #   2026-12-05）。清書は色のレイヤーの下に置き、色で消えてよい。線を強調する画風は、描き終えたあとに一番上の
        #   「線の重ね」が線を受け持つ。0.1.306 から色の工程のたびに清書を一番上の色のレイヤーの上へ動かしていたため、
        #   影・明暗・ハイライトを立てるたびに清書が色のレイヤーの間を行き来し、レイヤーの順が工程ごとに入れ替わった
        # - 色のレイヤーは線の下も面として塗り、線の形の穴を開けない
        # - 色の手本の線の芯は、周りの面の色で埋める（pro.fill_under_lines）。色の筆が線をなぞって線を消しに行く動きを無くす
        # - 描いた線は最後まで隠さない（0.1.308）。最後の色の工程（仕上げ）だけは、線の芯を埋めずに模型の絵のままの手本で塗る
        #   （清書は不透明な塗りの下で見えないので、絵の線は仕上げが描く。B-401）
        # 線の芯を求める計算（1024×1536 で CPU 0.1 秒。工程の用意の半分）も、手本と同じく裏のスレッドで行う。ここでは線の
        # レイヤーの画素を写すだけにする（B-552）
        from functools import cache
        line_px = self._ink_pixels()
        ink_of = cache(lambda: None if line_px is None else pro.ink_core(line_px, self.INK_KEEP))
        # 下の見え方は、レイヤーの表示を切り替えずに、このレイヤーと上のレイヤー（工程を戻ったときの上の色のレイヤー）を除いて
        # 重ねて計算する。塗りの運びが見る「今の見え方」も上のレイヤーを除く（清書の線の下も、このレイヤーの面として塗る）
        above = canvas.layers[index + 1:]
        hide = list(above)
        below = qimage_to_pil(canvas.flatten(without=[layer, *hide]))
        # 塗りは固有色だけ、影は暗い所だけ、明暗は塗りの工程の絵のハイライトを除いた所を手本にする（pro.layer_target）。
        # 固有色を求めるのは重い（832×1216 で 1 秒ほど）ので、画面のスレッドでなく、塗りの運びを作る裏のスレッドで行う
        # （replay_job.ReplayJob は手本を返す関数を受け取る）。前はここで計算し、工程の移り目に窓が 1 秒ほど止まった
        src = getattr(self, "_pro_src", None) or {}
        fill = pro.fit(src["塗り"], canvas.size_px()) if src.get("塗り") is not None else None
        from atelier.paint.replay_job import ReplayJob
        below_rgb = below.convert("RGB")
        sample_rgb = sample.convert("RGB")

        # 直しのレイヤーは立てたばかりで透明なので、今の見え方は下の見え方と同じ（重ね直さない。下の base_below の重ねの分を
        # 画面のスレッドで増やさない。B-204 の「応答なし」）
        before = below_rgb if mend else qimage_to_pil(canvas.flatten(without=hide)).convert("RGB")
        size = canvas.size_px()
        # 塗りの直しの手本は、初めの塗りと同じ下の見え方（塗りと前の直しのレイヤーを除いた、線と紙の見え方）で求める。
        # 塗りの手本の決まり（B-363・B-369）は「下の見え方が紙か」で、外の縁と面の間の紙のぼけを面の色で埋めるかや、線の下を
        # 何で埋めるかを分ける。下塗りの色を含めた見え方で求めると、そこが紙の白や紙と面の混ざった色のまま手本に残り、
        # 半透明の直しのレイヤーが塗った色の境に白い膜を置いた（白い線。B-402）
        base_below = below_rgb
        if mend and kind == "塗り":
            own = [x for x in canvas.layers if any(x is v for k, v in live.items() if k == kind or k.startswith(f"{kind}（直し"))]
            base_below = qimage_to_pil(canvas.flatten(without=[layer, *hide, *own])).convert("RGB")

        # 塗りの面を分ける線は、清書を描き終えたときに隠した線画（_under_end）も重ねた見え方で決める。清書の細い線と線の縁の半透明の
        # 画素（明るさ 130〜170）は、下に薄い線画があって初めて線（INK_CORE より暗い画素）とみなせる。見えている清書だけで分けると、
        # 線とみる画素が 1,165 減り（768×1152）、面の分かれ方が変わって、下塗りの手本の 17,850 画素が変わった（工程の絵との差の平均
        # 5.87 → 7.39。B-822）。使うのは面を分ける手がかりだけで、線画の表示も、塗りの下の見え方も変えない
        walls = None
        if kind == "塗り":
            old = [x for k, x in live.items() if (k == "線画" or k.startswith("線画（直し")) and not x.visible
                   and x.opacity == pro.FADE["清書"]["線画"]]
            if old:
                skip = [layer, *hide, *(own if mend else ())]
                walls = qimage_to_pil(canvas.flatten(without=skip, also=old)).convert("RGB")

        # 影から後の明度の膜（影・明暗）とハイライトは、線の芯を、下の見え方が同じ面の色の隣からだけ埋める（pro.fill_under_lines の
        # under）。工程の絵が人物の外の紙を灰色に暗くした所から埋めると、外の線の所に白い膜が乗り、白い線になった（B-457）
        face_under = np.asarray(base_below) if kind in pro.SHADE_KINDS else None

        def target():
            got = pro.layer_target(kind, sample_rgb, base_below, fill, ink=walls).convert("RGB")
            ink = ink_of()
            # 仕上げは描き終わりの絵（模型の絵）に見分けられない所まで合わせるので、線の芯を面の色で埋めない。清書の線は不透明な
            # 塗りの下にあり見えないので、仕上げの手本で線の芯を埋めると、清書の線と重なる所だけ絵の外の線が消え、描き終わりで
            # 外の線が途切れた（剣士 570×700 で、仕上げの絵と 60 より違う画素 159）
            if kind != "仕上げ" and ink is not None and ink[0].shape == (got.height, got.width):
                kept = (np.asarray(got) == np.asarray(base_below)).all(axis=2) if kind == "細部" else None
                got = pro.fill_under_lines(got, *ink, under=face_under)
                if kept is not None and kept.any():
                    # 細部は描き足した所だけを持つ（pro.layer_target）。描き足していない所（下の見え方のまま残した所）の線の芯まで
                    # 面の色で埋めると、細部の工程が 1 画素も変えていない回でも、細部のレイヤーが線の上に面の色を置いた
                    # （試験の流れの 64×96 で 49 画素。B-413）
                    got = Image.fromarray(np.where(kept[..., None], np.asarray(base_below), np.asarray(got)).astype(np.uint8))
            if mend and base_below is not below_rgb:
                # 初めの塗りなら塗らずに下の見え方のまま残す画素（手本が線と紙の見え方と同じ所）は、直しでも今の見え方のまま残す
                # （下塗りが塗った色の上に、線や紙の色を置かない）
                g, b0 = np.asarray(got), np.asarray(base_below)
                got = Image.fromarray(np.where((g == b0).all(axis=2)[..., None], np.asarray(before), g).astype(np.uint8))
            if mend:
                # 直した囲みも裏のスレッドで求める（ならしを絵全体に 3 回かけ、1024×1536 で 1 秒ほどかかる）。
                # 前は画面のスレッドで求め、直しの工程の移り目に窓が 1.5 秒ほど止まった（応答なし。B-204）
                box = self._mend_box(previous, sample_rgb, size)
                # 直しは囲み（直しの絵が前の絵と違う所）の中だけ。囲みの外は今の見え方のまま（筆は何も置かない）
                keep = np.asarray(before) if box is None else np.where(box[..., None], np.asarray(got), np.asarray(before))
                got = Image.fromarray(keep.astype(np.uint8))
            return got
        # 塗り（下塗り）は不透明な固有色、影から後は下の見え方を残す半透明の画素で重ねる（replay_job._layer_values）。
        # 影と明暗は明度の効果だけ（黒か白の膜の濃さ。#449）。どの工程も筆は 1 本のストロークに 1 色だけを置く（#432）。
        # 紙の白を色の上に置けるのは、ハイライトの白い光と、最後の仕上げだけ（ほかの工程で白を置くと、描いた色を消すのと同じになる）。
        # 仕上げは手本と見分けられない所まで合わせる工程で、白い紙の上にはみ出した清書の線の外側の縁（人物の輪郭の外の灰色の縁）を
        # 白で塗って手本に戻す。前は仕上げでも白を置かず、白い背景の絵では輪郭の外に線の縁が残った（160×240 の試験で 592 画素）
        # 線の下と縁のにじみ（線の芯を UNDER_GROW 画素広げた所）は、隣の面を塗る筆が一緒に塗る（human_paint.plan の under）
        def under():
            ink = ink_of()
            if ink is None:
                return None
            got = ink[0].copy()
            for _ in range(self.UNDER_GROW):
                g = got.copy()
                g[1:] |= got[:-1]
                g[:-1] |= got[1:]
                g[:, 1:] |= got[:, :-1]
                g[:, :-1] |= got[:, 1:]
                got = g
            return got
        job = ReplayJob(before, target, existing, below=below_rgb, tool=tool, opaque=(kind == "塗り" and not mend),
                        allow_white=(kind in ("ハイライト", "仕上げ")), under=under,
                        exact=(kind == "仕上げ"), light=(kind in ("影", "落ち影", "明暗")), pace_x=pace_x,
                        broad=(kind in ("影", "落ち影", "明暗")))
        stage_jobs = getattr(self, "_pro_stage_jobs", None)
        if stage_jobs is None:
            stage_jobs = self._pro_stage_jobs = {}
        stage_jobs[kind] = job   # 描き終えたあとの確かめ（_tool_confirm）が、この筆の目指した見え方（job.after）と比べる
        return index, job

    UNDER_GROW = 2   # 線の芯の外の、線の縁のにじみとみる幅（画素。手本の絵の線のぼけ。私の推測）

    def _seen_under(self, index: int):
        """index のレイヤーから上を除いた見え方（RGB の絵）。確かめと捨てた工程の上の塗りは、直しのレイヤーを、同じ工程から分けた
        レイヤー（影の上の落ち影、仕上げの上のトーン）や後の工程のレイヤーの下に差し込む。上のレイヤーを含む見え方を工程の手本と
        比べると、描き終えた落ち影が「手本に無い暗い所」に見え、その下を明るく塗って落ち影を薄くした（B-530）"""
        from atelier.app.window.image_convert import qimage_to_pil
        return qimage_to_pil(self.canvas.flatten(without=self.canvas.layers[index:])).convert("RGB")

    def _tool_drop_rejected(self, kind: str):
        """見張りが捨てた工程 kind の、まだ筆が描き始めていない頼みを順番待ちから外す（捨てたと分かっている絵を描いてから
        塗り直さない）。描いている途中の工程は描き終える（途中で止めると、塗りかけの所が残る）"""
        queue = self._tool_queue()
        names = (kind, f"{kind}の確かめ")
        for item in [x for x in queue.items if x[0] in names]:
            queue.items.remove(item)

    def _take_left(self, kind: str, tag: dict, sample) -> list:
        """見張りが捨てて、まだ上から塗っていない工程のうち、工程 kind の絵 sample の筆が受け持つ物を取り出す"""
        from atelier.paint import pro_layers as pro
        left = getattr(self, "_pro_left", None) or {}
        if not left or kind not in pro.COLOR_KINDS:
            return []
        # 分けたレイヤー（落ち影・トーン）の絵が続けて届くときだけ、分けたレイヤーは次の絵に任せる。続かない回は、捨てた落ち影が
        # 残らないように、工程の絵そのものである sample で一緒に塗る
        top = pro.rank(kind if tag.get("split") else pro.SPLITS.get(kind, kind))
        over = [k for k in left if pro.rank(k) <= top]
        self._pro_left = {k: v for k, v in left.items() if k not in over}
        for name in over:
            self._pro_src[name] = sample   # 次にこの工程を描くときは、この絵との違いだけを塗る
        return over

    def _tool_over(self, kind: str, over: dict, sample, draw, where: dict):
        """ToolQueue の prepare。見張りが捨てた工程 over を描いたキャンバスを、工程 kind の新しい絵 sample の見え方へ、上から 1 回で塗る
        筆の頼みを返す。捨てた工程のうち一番上のレイヤーのすぐ上の直しのレイヤーに、色味も戻せる筆で塗る（影・明暗の明るさの膜では、
        捨てた色が下に残る。赤いマフラーが茶色のまま。B-455）。over は 工程 → 筆の速さ。捨てた工程をまだ描いていなければ、いつもの描き方（draw）で描く"""
        from atelier.paint import pro_layers as pro
        live = self._run_layers()
        drawn = [k for k in over if k in live and self._painted(live[k])]
        if not drawn or (kind == pro.FINAL and kind not in live):
            return draw()   # 仕上げの初めの筆は、色味も戻せる筆で工程の絵そのものへ塗るので、捨てた工程の上もそのまま受け持つ
        top = max(drawn, key=pro.rank)
        if pro.parent_of(top) == pro.parent_of(kind):
            where["kind"] = top
        else:
            # 後の工程の絵が届いた。違う所を塗ったあとで、その工程のレイヤーを描く
            self._tool_queue().items.appendleft((kind, draw))
        return self._tool_over_paint(top, sample, over[top], live)

    def _tool_over_paint(self, kind: str, picture, pace_x, live: dict, seen: bool = False):
        """工程 kind のすぐ上の直しのレイヤーに、picture と今の見え方の違う所だけを塗る頼み（レイヤーの番号, ReplayJob）。
        seen は、見て分かる違い（_mend_box と、1 画素で SHADE_EDGE より離れた所）の所だけを塗る"""
        import numpy as np
        from PIL import Image
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        from atelier.paint.replay_job import ReplayJob
        canvas = self.canvas
        size = canvas.size_px()

        def target():
            placed = pro.fit(picture, size)
            inside = np.asarray(placed)[..., 3:4] > 0
            if seen:
                rgb = placed.convert("RGB")
                far = np.abs(np.asarray(flat, np.int16) - np.asarray(rgb, np.int16)).max(axis=2) > pro.SHADE_EDGE
                inside = inside & (self._mend_box(flat, rgb, size) | far)[..., None]
            # 絵が置かれていない所（キャンバスの余り）は今の見え方のまま
            return Image.fromarray(np.where(inside, np.asarray(placed.convert("RGB")), np.asarray(flat)).astype(np.uint8))
        canvas.snapshot_all()
        layer = self._tool_mend_layer(kind, live)
        index = next(i for i, x in enumerate(canvas.layers) if x is layer)
        flat = self._seen_under(index)
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        existing = np.asarray(qimage_to_pil_rgba(layer.image))
        # 色味も戻せる半透明の画素で塗る（明るさの膜だけでは下の色が違う所を戻せない）。白も置いてよい（_tool_confirm と同じ筆）
        job = ReplayJob(flat, target, existing, below=flat, tool="brush", allow_white=True, light=False, pace_x=pace_x,
                        edge=True)
        stage_jobs = getattr(self, "_pro_stage_jobs", None)
        if stage_jobs is None:
            stage_jobs = self._pro_stage_jobs = {}
        stage_jobs[kind] = job   # 確かめが、捨てた絵ではなく、この筆の目指した見え方と比べる
        # 塗り終えたら、筆が 1 本も置かなかった直しのレイヤー（見え方が同じだった回）を外す（_tool_confirm_next の後始末）
        self._tool_queue().items.appendleft((f"{kind}の後始末", lambda: self._tool_confirm_next(kind, None, {}, layer, None, None)))
        return index, job

    def _tool_settle_left(self):
        """回の終わり。最後の工程を見張りが捨てたまま、次の絵が届かずに終わる回だけ、採った絵（工程の入り口の絵）と見て分かるほど
        違う所（_mend_box）だけを上から塗る。塗らないと、消えた線など、捨てた訳の崩れが描き終わりに残る。見分けられない差の所は
        塗り戻さない。捨てた仕上げを描き始めていなければ、採った絵を仕上げの手本にして描く。
        覚え（_pro_left）は残し、再開した回に次の絵が届いたら、その絵で上から塗る"""
        from atelier.paint import pro_layers as pro
        left = dict(getattr(self, "_pro_left", None) or {})
        if not left:
            return
        kind = max(left, key=pro.rank)
        picture = left[kind]

        def settle():
            live = self._run_layers()
            drawn = [k for k in left if k in live and self._painted(live[k])]
            if drawn:
                return self._tool_over_paint(max(drawn, key=pro.rank), picture, None, live, seen=True)
            return self._tool_prepare(picture, pro.FINAL, pro.TOOL_OF[pro.FINAL], last=True) if pro.FINAL in left else None
        self._tool_queue().add(f"{kind}の直し", settle)

    def _tool_confirm_log(self, text: str, found: dict | None = None):
        log = getattr(self, "_pro_confirm", None)
        if log is None:
            log = self._pro_confirm = []
        log.append({"say": text, **({k: v for k, v in found.items() if k in ("regions", "px")} if found else {})})
        try:
            self.statusBar().showMessage(text, 8000)
        except Exception:   # noqa: BLE001  帯が無い窓（試験）でも記録は残す
            pass

    def _tool_confirm(self, kind: str, sample, last=None, aimed=None):
        """ToolQueue の prepare。筆が kind の工程を描き終えたキャンバスの見え方を、工程の手本と塊ごとに比べ（canvas_confirm.inspect）、
        違う塊だけを手本の見え方へ塗り直す筆の頼みを返す。比べるのは重い（1024×1536 で 3 秒ほど）ので、画面のスレッドでは比べず、
        塗りの頼み（ReplayJob）の手本を作る裏のスレッドで比べる。違う塊が無ければ手本は今の見え方そのままで、筆は何も置かない。
        塗り終えたら _tool_confirm_next が結果を読み、直しが進んでいれば（canvas_confirm.progressed）同じ基準でもう一度確かめる。
        回数や秒では切らない。塗り直しても違う画素が減らなくなったら（進みが止まったら）、残った所を知らせて次の工程へ進む"""
        import numpy as np
        from PIL import Image
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import canvas_confirm
        from atelier.paint import pro_layers as pro
        from atelier.paint.replay_job import ReplayJob
        # 直す所の無かった直しの絵が立てたレイヤーを先に外す。live を読んだあとに外すと、_run_layers が新しい dict に替わり、
        # このあと立てる直しのレイヤーが追跡に入らない
        self._drop_empty_mends(kind)
        live = self._run_layers()
        if kind not in live:
            return None
        drawn = next((x for x in reversed(self._tool_queue().log) if x.get("name") == kind), None)
        if drawn is not None and drawn.get("error"):
            # 筆が工程の途中で落ちた。工程は描き終わっていないので比べない（再開した筆が描き終えたあとの確かめが見る）
            return None
        canvas = self.canvas
        size = canvas.size_px()
        if aimed is None:
            job = (getattr(self, "_pro_stage_jobs", None) or {}).get(kind)
            aimed = getattr(job, "after", None)
            if aimed is not None and aimed.size != tuple(size):
                aimed = None
        holder = {}

        def target():
            placed = pro.fit(sample, size)
            found = canvas_confirm.inspect(kind, flat, aimed, placed.convert("RGB"), np.asarray(placed)[..., 3] > 0)
            holder["found"] = found
            return Image.fromarray(found["target"])
        # 元に戻すには積まない。確かめと塗り直しは工程の一部で、元に戻すは工程 1 つぶんが 1 手（工程の用意で積んだ 1 手で戻る）
        layer = self._tool_mend_layer(kind, live)
        index = next(i for i, x in enumerate(canvas.layers) if x is layer)
        flat = self._seen_under(index)
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        existing = np.asarray(qimage_to_pil_rgba(layer.image))
        # 直しは色の差も直せる半透明の画素で塗る（明るさの膜だけでは、下の色が違う所を手本の色に戻せない）。白も置いてよい
        # （違う塊の外は今の見え方のままなので、筆は何も置かない）
        job = ReplayJob(flat, target, existing, below=flat, tool="brush", allow_white=True, light=False)
        self._tool_queue().items.appendleft((f"{kind}の確かめ", lambda: self._tool_confirm_next(kind, sample, holder, layer, last, aimed)))
        return index, job

    def _tool_confirm_next(self, kind, sample, holder, layer, last, aimed):
        """ToolQueue の prepare。_tool_confirm の塗り直しが終わったあと。違う塊が無かった回は、立てた直しのレイヤー（空）を外す"""
        from atelier.paint import canvas_confirm
        found = holder.get("found")
        if not self._painted(layer):
            self._drop_layer(layer)
        if found is None or not found["regions"]:
            queue = self._tool_queue()
            if queue.log and queue.log[-1].get("name") == f"{kind}の確かめ" and not queue.log[-1].get("strokes"):
                # 違う塊が無く、筆が 1 本も置かなかった確かめは、描いた工程の記録に入れない（描いた物が無い）
                queue.log.pop()
            return None
        if last is not None and not canvas_confirm.progressed(last, found):
            self._tool_confirm_log(canvas_confirm.say(kind, found, left=True), found)
            return None
        self._tool_confirm_log(canvas_confirm.say(kind, found), found)
        return self._tool_confirm(kind, sample, found["px"], aimed)

    def _tool_lines_to_sketch(self):
        """順番待ちの最後の 1 つ。前は線画と清書を隠していたが、描いた物を消す動きになるのでやめた"""
        # 描いた線は消さない・隠さない（人は描いた物を消して整えない）。線は色の下絵として、色のレイヤーの下にそのまま残す
        return None

    INK_KEEP = 128   # 線の芯とみる線のレイヤーの濃さ（alpha、0〜255。私の推測）

    def _ink_layer(self, live):
        """色の工程が下に敷く線のレイヤー（清書。無ければ線画）。無ければ None"""
        return live.get("清書") or live.get("線画")

    def _ink_pixels(self):
        """線のレイヤー（清書。無ければ線画）の今の画素の写し（RGBA の配列）。無ければ None"""
        import numpy as np
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        line = self._ink_layer(self._run_layers())
        return None if line is None else np.asarray(qimage_to_pil_rgba(line.image))

    def _ink_core(self):
        """線のレイヤー（清書。無ければ線画）の線の芯を 1 画素広げた所（bool の配列）と、そこの線の色。無ければ None。
        隠したあとの工程でも同じ所を面の色で埋める（色の筆が線をなぞらない）"""
        px = self._ink_pixels()
        if px is None:
            return None
        from atelier.paint import pro_layers as pro
        # 線の色は芯の色を縁へ、上下左右のどの向きにも広げる（縁の半透明の画素の色は薄い。#440）
        return pro.ink_core(px, self.INK_KEEP)

    def _tool_replace(self):
        """新しく描いた回の描き終わり（ToolQueue の prepare。道具は描かない）。前の絵のレイヤーを外し、紙と工程のレイヤーと、
        描いている間に利用者が足した・描き足した物（_pro_added）だけにする。並びは描いていたときのまま（見え方を変えない）。
        並びの丸ごとを 1 手で積むので、元に戻すで前の絵に戻る。前の工程を描き終えてから行う（描いている途中にレイヤーの番号を変えない）。
        白いだけのキャンバスから描いた回も同じ形（紙と工程のレイヤー）にそろえる"""
        from PySide6.QtGui import QColor
        from atelier.paint import pro_layers as pro
        from atelier.paint.canvas import Layer, blank
        live = self._run_layers()
        canvas = self.canvas
        # 工程のレイヤーは、いまの並びのまま残す（工程の表の順。直しのレイヤーは直した工程のすぐ上、線の重ねは一番上）
        if not any(x is v for k, v in live.items() if k != pro.PAPER for x in canvas.layers):
            return None
        canvas.snapshot_all(whole=True)
        added = self._pro_only_drawn(self._pro_added(live))   # 選んでいたレイヤーも、描き足した分だけの物に替わっていることがある
        kept = [x for x in canvas.layers if any(x is v for v in [*live.values(), *(y for y, _under in added)])]
        canvas._clear_marks()   # 前の絵の赤ペンの枠を新しい絵の上に残さない（place_result の置き換えと同じ）
        paper = live.get(pro.PAPER) or Layer(pro.PAPER, blank(*canvas.size_px(), QColor("white")))
        selected = canvas.layers[canvas.current] if 0 <= canvas.current < len(canvas.layers) else None
        canvas.layers = kept if pro.PAPER in live else [paper] + kept   # 紙より下にあった物は、紙の下のまま
        if self._pro_prior is not None:   # 残した物は、次の絵の描き終わりでも外さない
            self._pro_prior -= {x.uid for x, _under in added}
        live[pro.PAPER] = paper
        canvas.set_selection(None)
        # 選んでいたレイヤーが外れたときは、一番上の色の工程のレイヤーを選ぶ（一番上は線の重ねのことがある）
        colors = [i for i, x in enumerate(canvas.layers) if any(x is live[k] for k in pro.COLOR_KINDS if k in live)]
        fallback = colors[-1] if colors else len(canvas.layers) - 1
        canvas.current = next((i for i, x in enumerate(canvas.layers) if x is selected), fallback)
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
            had = []

            def draw_final():
                had.append(kind in self._run_layers())
                return self._tool_prepare(final, kind, pro.TOOL_OF[kind], last=True)

            def drop_empty():
                # 描き終わりの絵との違いを置くために立てたレイヤーに、違いが無くて何も描かなかった回は、レイヤーを残さない
                layer = self._run_layers().get(kind)
                if had == [False] and layer is not None and not self._painted(layer):
                    self._drop_layer(layer)
            queue.add(kind, draw_final)
            queue.add(f"{kind}の後始末", drop_empty)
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
