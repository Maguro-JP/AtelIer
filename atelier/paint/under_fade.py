"""次の線の工程を描くとき、下の工程の線を、ペンが通った所から薄くする。

人は下の線をなぞりながら清書し、なぞり終えた所から新しい線に目を移す。前は、清書を描き始める 1 コマで線画のレイヤーを丸ごと薄くし、
描けていた線（768×1152 の Pro で 30,885 画素のうち 29,605、768×768 の Plus で 71,084 画素）がまとめて消えたように見えた（B-820）。
薄くしないまま描き終わりまで残すと、新しい線と少しずれて 2 本に見える（前にあった崩れ）。そこで、ペンが通った所のまわりだけを薄くする。
まだ描いていない線の画素は、ペンのそばでも残す（薄くすると、描けていた正しい線が、次の線が来るまで消える）。

下の工程にだけあって、どのペンも近くを通らない線（清書で無くした斜線など）は、近くの線を引く直前に、その線の上をなぞって 1 本ずつ消す
（weave）。前は清書を描き終えた 1 コマでまとめて消えた。

薄くする量は、描いている間だけの見え方（Layer.veil）に置き、線の画素とレイヤーマスクには触らない。描き終えたら呼ぶ側が外し、レイヤーの
不透明度に置き換える。止めた・失敗した回は外すだけで、下の線は描き始める前の見え方に戻る。
"""
from __future__ import annotations

import numpy as np

REACH = 0.02   # ペンの通った所からこの幅（絵の短い辺の割合。768 で 15 画素）までの下の線を薄くする（ずれた線が 2 本に見えない幅。私の推測）

WIPE_BESIDE = 2.0   # その 1 本の穂先の外へ、この幅（画素）まで消す（道は 4 画素の升でたどるので、ぴったりの幅だと線の縁が点々に残る。私の推測）
BESIDE = 0.008  # 無くした線を 1 本ずつ消す工程（清書）で、ペンの通った所からこの幅までの下の線を薄くする（768 で 6 画素。ずれた線の分。私の推測）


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
            layer.veil = layer_mask.reveal_all(w, h)
            self.items.append((layer, layer.veil, max(0.0, min(1.0, float(keep)))))

    def passed(self, near, drawn, box):
        """四角 box（y0, y1, x0, x1）の中で、ペンのそば（near。bool）の下の線を薄くする。drawn は新しい線が描けた画素（bool）"""
        from PySide6.QtCore import QRectF
        y0, y1, x0, x1 = box
        hide = near & (drawn | ~self.needed[y0:y1, x0:x1])
        if not hide.any():
            return
        for layer, veil, keep in self.items:
            if layer.veil is not veil or not layer.visible:
                continue   # 利用者が元に戻した・レイヤーを隠した
            i = next((k for k, x in enumerate(self.canvas.layers) if x is layer), None)
            if i is None:
                continue
            px = np.frombuffer(veil.bits(), np.uint8).reshape(veil.height(), veil.bytesPerLine())[y0:y1, x0 * 4:x1 * 4]
            a = px.reshape(y1 - y0, x1 - x0, 4)[..., 3]
            a[...] = np.where(hide, np.maximum(a, round(255 * (1.0 - keep))), a)
            self.canvas.items[i].update(QRectF(x0, y0, x1 - x0, y1 - y0))

    def stroke(self, op, layer_rgba_of):
        """道具の 1 本 op を引き終えた。layer_rgba_of(box) は、描いているレイヤーのその四角の画素（RGBA）"""
        from PIL import Image, ImageDraw
        from atelier.paint.line_aim import seen
        h, w = self.needed.shape
        r = self._radius(op)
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

    def _radius(self, op) -> float:
        """この 1 本が、下の線を薄くする半径。下の線を消すだけの 1 本は、なぞった線だけを消す"""
        return op.size / 2.0 + (WIPE_BESIDE if getattr(op, "wipe", False) else self.reach)

    def _under(self) -> tuple:
        """下の線の、薄くする前の見え方と、描き終わりの見え方（明るさ）"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        from atelier.paint.line_aim import seen
        under = np.full(self.needed.shape, 255.0, np.float32)
        after = under
        for layer, _veil, keep in self.items:
            if layer.visible:
                pixels = np.array(qimage_to_pil_rgba(layer.image), np.float32)
                pixels[..., 3] *= layer.opacity
                under = seen(pixels, under)
                pixels[..., 3] *= keep
                after = seen(pixels, after)
        return under, after

    def weave(self, ops: list, tool: str) -> list:
        """これから引く線 ops のどれも近くを通らない、下の工程にだけある線を消す 1 本ずつを、ops の間に入れる（近くの線を引く直前）。
        清書と同じ道具 tool で（清書は G ペンだけで描く決まり）、紙の色で引くが、line_aim が手本と合う画素を守るので、描いているレイヤーには何も置かない（薄くなるのは下の線だけ）"""
        from atelier.paint.line_aim import LineAim
        from atelier.paint.line_mend_job import PAPER, mask_strokes, swept, to_cover, woven
        shape = self.needed.shape
        # ペンのそばで薄くする幅を狭める。無くした線は 1 本ずつ消すので、広く取ると、隣の斜線が 1 本のペンで何本もまとめて消える
        self.reach = max(2, round(BESIDE * min(shape)))
        under, after = self._under()
        stray = ~self.needed & (self.goal >= INK) & (under < STRAY) & (after - under > DRAWN_TOL)
        if ops and stray.any():
            stray &= ~swept(shape, [(op, self._radius(op)) for op in ops])
        stray = to_cover(stray)
        if not ops or not stray.any():
            return ops
        wipes = mask_strokes(stray, tool, PAPER, WIPE_MARGIN, fine=False)
        aim = LineAim(np.repeat(self.goal[..., None], 3, axis=2), both=True)
        for op in wipes:
            op.wipe, op.aim = True, aim
        return woven(wipes, ops)

    def owed(self, layer_rgba) -> np.ndarray:
        """下の線が描けているのに、新しい線がまだ描けていない画素（bool）。このまま下の線を薄くすると、描けていた線が切れて見える所だけ
        （濃さが足りないだけの縁と、SPECK 未満の点は入れない。入れると、見えない違いのために清書の本数が 2 倍になった）"""
        from atelier.paint.line_aim import seen
        from atelier.paint.line_mend_job import to_cover
        under, after = self._under()
        # 今（下の線が濃いまま）は描けて見え、下の線を薄くすると手本から離れる所
        return to_cover((self.goal < INK) & (seen(layer_rgba, under) < INK) & (seen(layer_rgba, after) >= CUT))

    def restore(self):
        """描いている間の薄めを外す"""
        for layer, veil, _keep in self.items:
            if layer.veil is veil:
                layer.veil = None
        self.items = []


INK = 128        # 手本と下の線のこれより暗い画素を、線が描けている画素とみる（明るさ 0〜255）
CUT = 170        # 手本の線の画素がこれより明るいと、線が切れて見える（私の推測）
STRAY = 200      # 手本に無い下の線を、これより暗い所だけなぞって消す（これより薄い縁は、描き終わりに消えても見えない。私の推測）
WIPE_MARGIN = 2.0   # 下の線を消す 1 本を、その線より太くする幅（直径。縁のにじみまで。私の推測）
DRAWN_TOL = 40   # 新しい線の明るさが手本とこれ以内なら、描けたとみる（0〜255。私の推測）
