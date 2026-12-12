"""下塗りを点で打たない。色ごとに、中を幅のある筆の長いストロークで埋める（塗るための枠線は見せない）。

前は Plus の塗り（plus_reveal.ColorReplay）も Pro の塗り（fill_ops）も、1 本の筆が筆の幅より短いかけらに切れ、
下塗りを点描のように打っているように見えた。1 本のストロークの長さを、筆の幅と比べて確かめる。
"""
import math
import unittest

import numpy as np
from PIL import Image, ImageDraw

from atelier.paint.fill_ops import fill_ops
from atelier.paint.plus_reveal import ColorReplay


def underpaint(w=240, h=180):
    """平らな色の下塗り（背景、顔、髪、服、脚、持ち物）"""
    im = Image.new("RGB", (w, h), (206, 214, 226))
    d = ImageDraw.Draw(im)
    d.ellipse((95, 14, 145, 64), fill=(240, 206, 180))
    d.pieslice((85, 8, 155, 58), 180, 360, fill=(92, 60, 44))
    d.polygon([(90, 64), (150, 64), (165, 150), (75, 150)], fill=(176, 42, 58))
    d.rectangle((88, 150, 108, 176), fill=(60, 60, 72))
    d.rectangle((132, 150, 152, 176), fill=(60, 60, 72))
    d.ellipse((150, 80, 200, 130), fill=(250, 220, 60))
    return im


class UnderpaintStrokeTest(unittest.TestCase):
    def test_plus_underpaint_strokes_are_many_brush_widths_long(self):
        art = underpaint()
        replay = ColorReplay(Image.new("RGB", art.size, "white"), art)
        runs, run, last, color = [], 0.0, None, None
        for tip in replay.steps:
            # 1 本のストロークは、筆を上げる（None）か色を替えるまでの筆先の道のり
            if tip is None or (color is not None and replay.color != color):
                if last is not None:
                    runs.append(run)
                run, last = 0.0, None
                if tip is None:
                    continue
            color = replay.color
            if last is not None:
                run += math.dist(last[:2], tip[:2])
            last = tip
        if last is not None:
            runs.append(run)
        runs = np.array(runs)
        width = 2 * replay.radius
        # 筆の太さは形の幅に合わせ、形の縁は細い筆でなぞる。前は筆の幅の 4 倍を求めていたが、それは形の幅によらない極太の
        # 筆の数字だった（形からはみ出して塗った）。細い所の筆は短くなるので、真ん中の長さは上限の筆の幅の 1.5 倍、
        # 1 回置いただけの点のような筆（上限の筆の幅の 5 分の 1 より短い）は 15% までにする
        self.assertGreaterEqual(float(np.median(runs)), 1.5 * width, (runs / width).round(1).tolist())
        self.assertLessEqual(int((runs < 0.2 * width).sum()), 0.15 * len(runs), (runs / width).round(1).tolist())
        np.testing.assert_array_equal(np.asarray(replay.current), np.asarray(art))

    def test_pro_underpaint_strokes_are_many_brush_widths_long(self):
        art = np.asarray(underpaint())
        ops = fill_ops(art, np.full_like(art, 255), "brush")
        length = np.array([op.length for op in ops])
        size = np.array([op.size for op in ops])
        self.assertGreaterEqual(float(np.median(length / size)), 3.0)
        # 筆の幅より短い（点のような）ストロークは 1 割台まで
        self.assertLessEqual(int((length < size).sum()), 0.15 * len(ops), len(ops))
        # 1 本が置く色は 1 色で、色ごとに続けて塗る（前の色に戻らない）
        seq = [op.color for op in ops]
        switches = [c for i, c in enumerate(seq) if i == 0 or seq[i - 1] != c]
        self.assertEqual(len(switches), len(set(switches)))


if __name__ == "__main__":
    unittest.main()
