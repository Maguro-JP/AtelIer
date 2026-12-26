"""次の線の工程を描くとき、下の工程の線を、ペンが通った所から薄くする。

人は下の線をなぞりながら清書し、なぞり終えた所から新しい線に目を移す。前は、清書を描き始める 1 コマで線画のレイヤーを丸ごと薄くし、
描けていた線（768×1152 の Pro で 30,885 画素のうち 29,605、768×768 の Plus で 71,084 画素）がまとめて消えたように見えた（B-820）。
薄くしないまま描き終わりまで残すと、新しい線と少しずれて 2 本に見える（前にあった崩れ）。そこで、ペンが通った所のまわりだけを薄くする。
まだ描いていない線の画素は、ペンのそばでも残す（薄くすると、描けていた正しい線が、次の線が来るまで消える）。

薄くする量はレイヤーのマスク（隠す量）に置き、線の画素には触らない。描き終えたら呼ぶ側がマスクを外し、レイヤーの不透明度に置き換える。
"""
from __future__ import annotations

import numpy as np

REACH = 0.02   # ペンの通った所からこの幅（絵の短い辺の割合。768 で 15 画素）までの下の線を薄くする（ずれた線が 2 本に見えない幅。私の推測）


class UnderFade:
    """layers は [(レイヤー, 描き終わりに残す濃さの割合 0〜1)]。needed は、下の線を残した方が描き終わりの絵に近い画素（bool）。
    goal は手本の明るさ（stroke を使うときだけ）"""

    def __init__(self, canvas, layers: list, needed, goal=None):
        from atelier.paint import layer_mask
        self.canvas = canvas
        self.needed = np.asarray(needed, bool)
        self.goal = goal
        h, w = self.needed.shape
        self.reach = max(2, round(REACH * min(w, h)))
        self.items = []
        for layer, keep in layers:
            if (layer.image.width(), layer.image.height()) != (w, h):
                continue
            was = layer.mask
            # 覚えた絵（元に戻すの控え）と中身を分ける。書き込むのはこの写しだけ
            layer.mask = was.convertToFormat(layer_mask.FORMAT).copy() if was is not None else layer_mask.reveal_all(w, h)
            self.items.append((layer, was, layer.mask, max(0.0, min(1.0, float(keep)))))

    def passed(self, near, drawn, box):
        """四角 box（y0, y1, x0, x1）の中で、ペンのそば（near。bool）の下の線を薄くする。drawn は新しい線が描けた画素（bool）"""
        from PySide6.QtCore import QRectF
        y0, y1, x0, x1 = box
        hide = near & (drawn | ~self.needed[y0:y1, x0:x1])
        if not hide.any():
            return
        for layer, _was, mask, keep in self.items:
            if layer.mask is not mask or not layer.visible:
                continue   # 利用者がマスクを替えた・レイヤーを隠した
            i = next((k for k, x in enumerate(self.canvas.layers) if x is layer), None)
            if i is None:
                continue
            px = np.frombuffer(mask.bits(), np.uint8).reshape(mask.height(), mask.bytesPerLine())[y0:y1, x0 * 4:x1 * 4]
            a = px.reshape(y1 - y0, x1 - x0, 4)[..., 3]
            a[...] = np.where(hide, np.maximum(a, round(255 * (1.0 - keep))), a)
            self.canvas.items[i].update(QRectF(x0, y0, x1 - x0, y1 - y0))

    def stroke(self, op, layer_rgba_of):
        """道具の 1 本 op を引き終えた。layer_rgba_of(box) は、描いているレイヤーのその四角の画素（RGBA）"""
        from PIL import Image, ImageDraw
        from atelier.paint.line_aim import seen
        h, w = self.needed.shape
        r = op.size / 2.0 + self.reach
        pts = np.asarray(op.points, np.float64)[:, :2]
        x0, y0 = (int(max(0, v)) for v in np.floor(pts.min(axis=0) - r))
        x1, y1 = (int(v) for v in np.minimum((w, h), np.ceil(pts.max(axis=0) + r) + 1))
        if x1 <= x0 or y1 <= y0:
            return
        near = Image.new("1", (x1 - x0, y1 - y0))
        draw = ImageDraw.Draw(near)
        line = [(float(x - x0), float(y - y0)) for x, y in pts]
        if len(line) > 1:
            draw.line(line, fill=1, width=int(2 * r), joint="curve")
        for x, y in (line[0], line[-1]):
            draw.ellipse((x - r, y - r, x + r, y + r), fill=1)
        box = (y0, y1, x0, x1)
        # 薄い灰色の補足の線が載っただけの画素は、まだ手本の濃さに描けていない
        self.passed(np.asarray(near), seen(layer_rgba_of(box)) - self.goal[y0:y1, x0:x1] <= DRAWN_TOL, box)

    def owed(self, layer_rgba) -> np.ndarray:
        """下の線が描けているのに、新しい線がまだ描けていない画素（bool）。このまま下の線を薄くすると、描けていた線が消えて見える"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint.line_aim import seen
        under = np.full(self.needed.shape, 255.0, np.float32)
        after = under
        for layer, _was, _mask, keep in self.items:
            if layer.visible:
                pixels = np.array(qimage_to_pil_rgba(layer.image), np.float32)
                pixels[..., 3] *= layer.opacity
                under = seen(pixels, under)
                pixels[..., 3] *= keep
                after = seen(pixels, after)
        # 今（下の線が濃いまま）は描けて見え、下の線を薄くすると手本から離れる所
        return ((self.goal < INK) & (seen(layer_rgba, under) < INK) & (seen(layer_rgba, after) - self.goal > DRAWN_TOL))

    def restore(self):
        """マスクを、始める前の物に戻す（利用者が替えた物には触らない）"""
        for layer, was, mask, _keep in self.items:
            if layer.mask is mask:
                layer.mask = was
        self.items = []


INK = 128        # 手本と下の線のこれより暗い画素を、線が描けている画素とみる（明るさ 0〜255）
DRAWN_TOL = 40   # 新しい線の明るさが手本とこれ以内なら、描けたとみる（0〜255。私の推測）
