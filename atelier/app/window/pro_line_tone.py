"""Pro の清書のあと、下塗りの前に、漫画のように面ごとのトーンを貼る（窓の側。ProToolDrawMixin と一緒に使う）。

- 貼る所は、いま見えている清書の線だけから決める（line_gaps、tone_shade）。濃さは元の絵の明るさから読む
- トーンは線で囲まれた面に貼るので、線の切れと段差は、面の漏れとして見つかる。見つけた所にかかるトーンは後に回し、ほかを貼ったあとで、
  間違いの線だけを清書のレイヤーで 1 本ずつ直してから、残りのトーンを貼る
- トーンのレイヤーは清書の線のすぐ下に立てる。色の絵では、上の下塗りが不透明に覆って見えなくなる（隠しも消しもしない）。
  下塗りの手本は、トーンを外した見え方から決める（点の色を絵の具に混ぜない。_tool_prepare）
- 貼っている間に、描く側は下塗りを計算する。筆が下塗りを待って止まる時間が減る
"""
from __future__ import annotations

import numpy as np

from atelier.paint.tone_layer import NAME, UNDER_LINES as LAYER

# NAME はレイヤーの名前（欄で柄と濃さを変えられる）。LAYER はこの回のレイヤーの覚えの鍵。頼みの網点のレイヤー（pro_layers.SPLITS の
# 「トーン」）は塗りの上に置く物なので、鍵を分ける
MEND = "トーンの前の線の直し"
NEAR = 3                    # 直す所のまわりの、後に回すトーンを決める近さ（画素）


def wanted(tag: dict) -> bool:
    return (tag or {}).get("layer") == LAYER


def waiting(gaps, kind):
    """直す所にかかるトーンの 1 枚（bool）。線を直してから貼る"""
    from scipy import ndimage
    from atelier.paint import line_gaps
    out = np.zeros(kind.shape, bool)
    if not gaps:
        return out
    near = np.zeros(kind.shape, bool)
    for g in gaps:
        line_gaps.draw_on(near, g.path, g.width + 2 * NEAR)
    for k in np.unique(kind[near & (kind > 0)]):
        lab, _n = ndimage.label(kind == k)
        out |= np.isin(lab, np.unique(lab[near & (kind == k)]))
    return out


def _labels_on(parts, size):
    """部位の番号の配列を、絵と同じ置き方（縦横比を保って真ん中）でキャンバスに合わせた物。番号なので、間の値を作らない"""
    if parts is None or parts.shape == (size[1], size[0]):
        return parts
    from PIL import Image
    h, w = parts.shape
    k = min(size[0] / w, size[1] / h)
    small = Image.fromarray(np.uint8(parts)).resize((max(1, round(w * k)), max(1, round(h * k))), Image.NEAREST)
    out = Image.new("L", size, 0)
    out.paste(small, ((size[0] - small.width) // 2, (size[1] - small.height) // 2))
    return np.asarray(out)


class ProLineToneMixin:
    def line_tone_phase(self, img, tag: dict):
        """元の絵 img から、トーンの工程を順番待ちに足す。下塗りがもうある回（塗り直し）は貼らない"""
        if "塗り" in self._pro_live():
            return
        picture, state = img.convert("RGB"), {"gaps": [], "target": None, "parts": tag.get("parts"), "held": tag.get("held")}
        queue = self._tool_queue()
        queue.later = tag.get("later", (0, 0))
        queue.add(NAME, lambda: self._tone_lay(picture, state))
        if state["held"] is None:   # 線がまだそろっていない回は、切れを直さない（直している所の線は、あとから届く）
            queue.add(MEND, lambda: self._tone_mend(state))
            queue.add(NAME, lambda: self._tone_rest(state))
        self.stop_button.setEnabled(True)

    def _seen_lines(self, live: dict):
        """いま見えている清書の線（直しのレイヤーも重ねた物）。黒の RGBA で、不透明度が線の濃さ"""
        from PIL import Image
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import pro_layers as pro
        seen = Image.new("RGBA", tuple(self.canvas.size_px()), "white")
        for name in sorted((k for k in live if k == "清書" or k.startswith("清書（直し")), key=pro.rank):
            if live[name].visible:
                seen.alpha_composite(qimage_to_pil_rgba(live[name].image))
        out = np.zeros((seen.height, seen.width, 4), np.uint8)
        out[..., 3] = 255 - np.asarray(seen.convert("L"))
        return out

    def _tone_lay(self, picture, state):
        """トーンを貼る頼み。線が無い・下塗りが先にある・利用者がトーンのレイヤーを隠したかロックした回は貼らない"""
        from PIL import Image
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import line_gaps, pro_layers as pro, tone_layer, tone_shade, tool_motion
        from atelier.paint.canvas import Layer, blank
        from atelier.paint.tone_rub_job import RubJob
        canvas, live = self.canvas, self._run_layers()
        clean = live.get("清書")
        if clean is None or not clean.visible or "塗り" in live:
            return None
        layer = live.get(LAYER)
        if layer is None:
            canvas.snapshot_all()
            layer = live[LAYER] = Layer(NAME, blank(*canvas.size_px()))
            pro.insert_layer(canvas, next(i for i, x in enumerate(canvas.layers) if x is clean), layer)
            canvas.rebuild()
            if hasattr(self, "_refresh_layers"):
                self._refresh_layers()
        elif layer.locked or not layer.visible:
            return None
        size = tuple(canvas.size_px())
        paper = Image.new("RGBA", size, "white")
        paper.alpha_composite(pro.fit(picture.convert("RGBA"), size))
        lines = self._seen_lines(live)
        state["layer"] = layer
        parts, held = _labels_on(state["parts"], size), _labels_on(state["held"], size)

        def work():
            from scipy import ndimage
            gaps = line_gaps.find(lines)
            dense, kind = tone_shade.shade(paper.convert("RGB"), line_gaps.with_mends(lines[..., 3], gaps), parts)
            if held is not None:
                empty = ndimage.binary_dilation(held > 0, iterations=max(2, min(size) // 90))
                dense, kind = np.where(empty, 0, dense), np.where(empty, 0, kind)
            target = tone_layer.screen(dense)
            state.update(gaps=gaps, dense=dense, kind=kind, target=target)
            return target, np.where(waiting(gaps, kind), 0, kind), dense
        index = next(i for i, x in enumerate(canvas.layers) if x is layer)
        return index, RubJob(size, np.asarray(qimage_to_pil_rgba(layer.image)), work, tool_motion.stage_speed(LAYER, 0))

    def _tone_mend(self, state):
        """切れと段差の線だけを、清書のレイヤーで 1 本ずつ直す頼み。直す所が無ければ None"""
        from PIL import Image
        from atelier.paint import line_gaps, tool_motion
        from atelier.paint.draft_line_job import DraftLineJob
        clean = self._run_layers().get("清書")
        index = next((i for i, x in enumerate(self.canvas.layers) if x is clean), None)
        if not state["gaps"] or index is None or clean.locked or not clean.visible:
            return None
        ops = [op for g in state["gaps"] for op in line_gaps.ops(g)]
        job = DraftLineJob(Image.new("RGB", tuple(self.canvas.size_px()), "white"), "line", "gpen", plan=ops, erase=True,
                           pace_x=tool_motion.stage_speed("清書", 0))
        job.line_x = tool_motion.line_ratio("清書", 0)
        return index, job

    def _tone_rest(self, state):
        """直した線にかかる残りのトーンを貼る頼み。濃さをレイヤーに持たせ、描いたあとに欄で変えられるようにする"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint import tool_motion
        from atelier.paint.tone_rub_job import RubJob
        layer = state.get("layer")
        index = next((i for i, x in enumerate(self.canvas.layers) if x is layer), None)
        if index is None or state["target"] is None or layer.locked or not layer.visible:
            return None
        layer.tone = {"pattern": "halftone", "amount": 100, "shade": state["dense"]}
        have = np.asarray(qimage_to_pil_rgba(layer.image))
        if not (np.abs(state["target"][..., 3].astype(int) - have[..., 3]) > 2).any():
            return None
        return index, RubJob(have.shape[1::-1], have, lambda: (state["target"], state["kind"], state["dense"]),
                             tool_motion.stage_speed(LAYER, 0))
