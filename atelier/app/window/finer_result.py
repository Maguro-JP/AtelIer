"""描き終えた Pro の絵の画素を増やして、キャンバスとライブラリーに置く（計算は atelier/ai/finer_picture.py）"""
from __future__ import annotations

import json
from pathlib import Path

from atelier.app.window.image_convert import qimage_from_pil, qimage_to_pil

LAYER = "高画質"   # 増やした画素を置くレイヤー。下の工程のレイヤーは描いたまま残す


def front_times(began: float, log) -> list:
    """回の始め（began）から、工程ごとに、筆が描く前に止まっていた秒（stopped）と、描いていた秒（moved）の並び"""
    rows, last = [], began
    for x in log:
        start, end = x.get("began"), x.get("ended")
        if start is None or end is None or start < began:
            continue
        rows.append({"name": x["name"], "stopped": round(max(0.0, start - last), 1), "moved": round(end - start, 1)})
        last = max(last, end)
    return rows


class FinerResultMixin:
    def finer_later(self, target: str, folder: str):
        """筆が描き終えた絵（キャンバスの見え方）を覚え、描く仕事が無くなったら画素を増やす。
        2 枚目を描いている間に始めると、絵の模型とメモリを取り合う"""
        self._keep_front_times(folder)
        if not hasattr(self, "_finer_due"):
            self._finer_due, self._finer_now = [], False
        self._finer_due.append((target, folder, self.canvas.document_epoch, qimage_to_pil(self.canvas.flatten())))
        self.finer_next()

    def _keep_front_times(self, folder: str):
        """筆が動いた秒と止まっていた秒を、途中の置き場の front.json に残す。残さないと、遅い回で、どの工程の前に何分
        止まったのかを誰も答えられない（B-900）。画面には出さない"""
        began = self.activity.began_at
        queue = getattr(self, "_pro_tool_queue", None)
        if not began or queue is None or not folder or not Path(folder).is_dir():
            return
        rows = front_times(began, queue.log)
        if rows:
            (Path(folder) / "front.json").write_text(json.dumps({
                "moved": round(sum(r["moved"] for r in rows), 1), "stopped": round(sum(r["stopped"] for r in rows), 1),
                "steps": rows}, ensure_ascii=False, indent=1), encoding="utf-8")

    def finer_next(self):
        if not getattr(self, "_finer_due", None) or self._finer_now or self.thread is not None or getattr(self, "closing_checked", False):
            return
        from atelier.ai import finer_picture
        target, folder, epoch, picture = self._finer_due.pop(0)
        self._finer_now = True

        def done(got):
            self._finer_now = False
            if isinstance(got, BaseException):
                self.say(f"画素を増やせなかったので、{picture.width}×{picture.height} のまま置きました（{got}）")
            elif got is not None and not getattr(self, "closing_checked", False):
                self._put_finer(target, epoch, picture, got)
            self.finer_next()
        self.in_background(lambda: finer_picture.finer(picture, folder), done, "仕上げの高画質")

    def _put_finer(self, target: str, epoch: int, before, picture):
        """増やした絵を置く。計算の間に利用者が描いた・別の絵を開いた・次を描き始めたときは、キャンバスに触らず、ライブラリーの絵だけを替える"""
        canvas = self.canvas
        size = f"{picture.width}×{picture.height}"
        still = (self.thread is None and canvas.document_epoch == epoch and canvas.size_px() == before.size
                 and getattr(canvas, "buffer", None) is None and qimage_to_pil(canvas.flatten()).tobytes() == before.tobytes())
        if still:
            self._grow_layers(picture)
            self.library_keep_layers(str(self._placed))
        else:
            self.say(f"ライブラリーの絵を {size} にしました。キャンバスは作業中なので、大きさを変えていません")
        write = self._canvas_picture_writer(target, qimage_from_pil(picture))

        def written(got):
            if isinstance(got, BaseException):
                self.say(f"ライブラリーの絵を {size} にできませんでした（{got}）")
            elif got and getattr(self, "library_panel", None) is not None:
                self.library_panel.reicon(target)
        if write is not None:
            self.run_io(write, written, "ライブラリーの絵")

    def _grow_layers(self, picture):
        """工程のレイヤーを全部同じ大きさに広げ、増やした絵を一番上の新しいレイヤーに置く（元に戻すで、前の大きさに戻る）"""
        import numpy as np
        from PIL import Image
        from PySide6.QtCore import Qt
        from atelier.paint.canvas import Layer
        canvas = self.canvas
        canvas.snapshot_all(whole=True)
        canvas._clear_marks()   # 前の大きさの赤ペンの枠と選択は、広げた絵では場所がずれる
        canvas.set_selection(None)
        for layer in canvas.layers:
            layer.image = layer.image.scaled(*picture.size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            if layer.mask is not None:
                layer.mask = layer.mask.scaled(*picture.size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            if layer.tone and isinstance(layer.tone.get("region"), np.ndarray):
                region = Image.fromarray(layer.tone["region"].astype(np.uint8) * 255).resize(picture.size, Image.NEAREST)
                layer.tone = dict(layer.tone, region=np.asarray(region) > 0)
            if layer.tone and isinstance(layer.tone.get("shade"), np.ndarray):
                layer.tone = dict(layer.tone, shade=np.asarray(Image.fromarray(layer.tone["shade"]).resize(picture.size, Image.NEAREST)))
        top = Layer(LAYER, qimage_from_pil(picture.convert("RGBA")))
        canvas.layers.append(top)
        canvas.current = len(canvas.layers) - 1
        canvas.rebuild()
        canvas.fit()
        if hasattr(self, "_refresh_layers"):
            self._refresh_layers()
