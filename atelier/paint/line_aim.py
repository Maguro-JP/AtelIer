"""線画・清書を引く道具の 1 本が、手本を越えて線を薄くしない（直しでは濃くもしない）ように、画素ごとの濃さの上限を決める。

人が修正ペンを使うときに、残す線の上をマスキングしてから塗るのと同じ。前は、間違えた線を覆う紙の色の線と、薄い灰色の補足の線が、
隣の正しい線の上にも掛かり、描けていた線を削ってから引き直していた（B-820）。穂先を細くして避ける形では、隣り合う線の間に覆い残しが
残り、直しの絵の小さな違いを飛ばす形では、線の太さの直しが描かれず、間違えた太い線が残った。
上限は、今の見え方 v・手本 g・道具の色 c の明るさから (g - v) / (c - v)。手本と合っている画素では 0 になり、道具が通っても変わらない。
手本へ近づく分は塗れるので、間違えた線は縁のにじみまで手本どおりに消え、足りない線は手本の濃さまで描ける。
"""
from __future__ import annotations

import numpy as np

WEIGHTS = np.array([0.299, 0.587, 0.114], np.float32)
FLAT = 1.0   # 道具の色と今の見え方の明るさの差がこれ以下なら、塗っても見え方は変わらない


def lum(rgb) -> np.ndarray:
    return np.asarray(rgb)[..., :3].astype(np.float32) @ WEIGHTS


def seen(layer_rgba, under=None) -> np.ndarray:
    """レイヤー（前乗算でない RGBA）を、下の線の見え方 under（明るさ。無ければ白い紙）に重ねた明るさ"""
    layer = np.asarray(layer_rgba)
    a = layer[..., 3].astype(np.float32) / 255.0
    return (255.0 if under is None else under) * (1.0 - a) + lum(layer) * a


class LineAim:
    """goal は手本（RGB）、under は描くレイヤーの下に見えている同じ工程の線の明るさ（無ければ白い紙）。
    both を外すと、線を薄くする向きだけを止める（初めに引く線の濃さと太さは、道具の描き味のまま）"""

    def __init__(self, goal, under=None, both: bool = False):
        self.goal = lum(goal)
        self.under = None if under is None else np.asarray(under, np.float32)
        self.both = both

    def cap(self, box, layer_rgba, color) -> np.ndarray:
        """四角 box（y0, y1, x0, x1）の中の、この色の 1 本が置いてよい濃さ（0〜1）。layer_rgba は引き始める前のレイヤーのその四角"""
        y0, y1, x0, x1 = box
        v = seen(layer_rgba, None if self.under is None else self.under[y0:y1, x0:x1])
        c = float(lum(np.asarray(color, np.float32)))
        d = c - v
        flat = np.abs(d) <= FLAT
        got = np.clip((self.goal[y0:y1, x0:x1] - v) / np.where(flat, 1.0, d), 0.0, 1.0)
        got[flat] = 0.0
        return got if self.both else np.where(d > 0, got, 1.0)

    def hold(self, buffer, layer_image, rect, color):
        """引いている線の下書き buffer（QImage）の、四角 rect の中の濃さを上限までに抑える。何度掛けても同じ"""
        from atelier.app.window.image_convert import qimage_to_pil_rgba
        r = rect.toAlignedRect().intersected(buffer.rect())
        if r.isEmpty():
            return
        x0, y0, w, h = r.x(), r.y(), r.width(), r.height()
        px = np.frombuffer(buffer.bits(), np.uint8).reshape(buffer.height(), buffer.bytesPerLine())[y0:y0 + h, x0 * 4:(x0 + w) * 4]
        px = px.reshape(h, w, 4)
        a = px[..., 3]
        if not a.any():
            return
        most = self.cap((y0, y0 + h, x0, x0 + w), np.asarray(qimage_to_pil_rgba(layer_image.copy(r))), color) * 255.0
        over = a > most
        if not over.any():
            return
        k = np.where(over, most / np.maximum(a, 1), 1.0)[..., None]   # 前乗算なので、色と濃さを同じ割合で薄める
        px[...] = np.floor(px * k + 0.5).astype(np.uint8)
