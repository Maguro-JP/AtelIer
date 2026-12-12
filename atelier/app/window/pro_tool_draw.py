"""Pro モードの工程を、アプリの道具（鉛筆・色鉛筆・細いペン・G ペン・筆）で工程のレイヤーに 1 本ずつ描く窓の口。

模型の工程の絵は手本としてだけ受け取り、レイヤーの画素は人が筆で描くときと同じ道具の経路（Canvas.tool_stroke_*）が置く。
完成した絵を透かしてなぞって見せる演出（brush_reveal）は使わない。届いた工程は届いた順に全部描き、捨てない・まとめない
（atelier/paint/tool_queue.py）。工程ごとに別のレイヤーを立て、下の工程は薄くする（pro_layers.FADE）。
線画の前に白で塗りつぶさない（線のレイヤーは透明のまま）。
"""
from __future__ import annotations

# 道具で描く工程。Plus と、レイヤーへ直に直す回（draw_on_layer）は今までの経路のまま
TOOL_KINDS = ("ラフ画", "アタリ", "線画", "清書", "塗り")


class ProToolDrawMixin:
    PRO_TOOL_DRAW = True       # Pro モードの工程を道具で描く。False で前の見せ方（brush_reveal）に戻す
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
        return queue

    def _tool_drawing(self) -> bool:
        queue = getattr(self, "_pro_tool_queue", None)
        return queue is not None and queue.active()

    def _wants_tool_draw(self, tag: dict) -> bool:
        from atelier.paint import pro_layers as pro
        tag = tag or {}
        if not self.PRO_TOOL_DRAW or tag.get("plus_trace") or tag.get("draw_on_layer"):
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

    def _tool_idle(self):
        if self.thread is None:
            self.stop_button.setEnabled(False)
        queue = getattr(self, "_pro_tool_queue", None)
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
        src[kind] = img.copy()
        sample = img.copy()
        self._pro_tool_used = True
        self._tool_queue().add(kind, lambda: self._tool_prepare(sample, kind, tool))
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
        for name, value in pro.FADE.get(kind, {}).items():
            if name in live:
                live[name].opacity = value
        for name in pro.hide_for(kind, live):
            if name in live:
                live[name].visible = False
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

    def _tool_prepare(self, img, kind: str, tool: str, live: dict | None = None):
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
        layer = self._tool_layer(kind, live)
        layer.visible = True
        index = next(i for i, x in enumerate(canvas.layers) if x is layer)
        canvas.current = index
        canvas.rebuild()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
        sample = pro.fit(img, canvas.size_px())
        existing = np.asarray(qimage_to_pil_rgba(layer.image))
        if kind in pro.LINE_KINDS:
            color = PENCIL_COLOR if tool == "pencil" else None   # 鉛筆は芯の 1 色。色鉛筆・ペンは手本の線の色で 1 色ずつ
            return index, ToolJob(sample, "line", tool, color=color, existing=existing)
        was = layer.visible
        layer.visible = False
        below = qimage_to_pil(canvas.flatten())
        layer.visible = was
        return index, ToolJob(sample, "fill", tool, below=below, existing=existing)

    def tool_draw_final(self, path: str, reveal: bool = True) -> bool:
        """描き終わりの絵も手本としてだけ使い、前の工程を描き終えてから、見えている絵を道具でその絵に近づける。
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
        if "塗り" in live or any(k == "塗り" for k, _p in queue.items) or not pro.is_line_picture(final):
            queue.add("塗り", lambda: self._tool_prepare(final, "塗り", pro.TOOL_OF["塗り"]))
        else:
            def top():
                live = self._run_layers()
                kind = pro.top_line(live)
                for k in pro.hide_for("塗り", live):
                    if k in live and k != kind:
                        live[k].visible = False
                return self._tool_prepare(final, kind, pro.TOOL_OF[kind])
            queue.add(pro.top_line(live), top)
        self.stop_button.setEnabled(True)
        return True
