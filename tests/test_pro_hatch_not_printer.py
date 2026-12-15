"""Pro の線画の影の斜線（ink_shadow、「線で入れる影」）を、プリンターの印字のように面の端から 1 行ずつ順に引かないことを止める試験。

0.1.352 で線画に斜線を戻したとき、斜線は面ごとに平行線を端から端へ順に並べたので、窓では斜線が上から（端から）1 行ずつ
現れた（偽の模型の人物の頭の影で、引いた斜線が上から下へ順に並んだ。利用者の「またプリンター」）。
引く本数と線は変えず、引く順だけを「影の一番暗い線から、引いた線から一番離れた線へ」（粗く置いてから間を埋める）にした。
数えるのは、続けて引いた斜線が隣の平行線へ同じ向きに 1 本ずつ進んだ（印字の次の行）長さの一番長い所（sweep）。
直す前は 球の影 26 本で 25、剣士の絵 172 本で 15。直した後は 球 3、剣士 1（上限は 4）。
"""
import math
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageOps  # noqa: E402

SHEET = ROOT / "library/feedback/settei/2026-10-18/swordswoman/swordswoman-1-main.jpg"


def longest_sweep(marks) -> int:
    """続けて引いた斜線が、同じ向きの平行線の隣（法線方向に 0.5〜1.6 間隔）へ、同じ側に進み続けた本数の一番長い所"""
    mids = [np.mean([p[:2] for p in m["points"]], axis=0) for m in marks]
    angs = [math.atan2(m["points"][-1][1] - m["points"][0][1], m["points"][-1][0] - m["points"][0][0]) for m in marks]
    best = run = 0
    side = 0.0
    spacing = None
    for i in range(1, len(marks)):
        if abs(angs[i] - angs[i - 1]) > 0.05:
            run, side = 0, 0.0
            continue
        u = np.array([math.cos(angs[i]), math.sin(angs[i])])
        v = np.array([-u[1], u[0]])
        dv = float((mids[i] - mids[i - 1]) @ v)
        if spacing is None or abs(dv) < spacing and abs(dv) > 1.0:
            spacing = abs(dv) if abs(dv) > 1.0 else spacing
        step = spacing is not None and 0.5 * spacing <= abs(dv) <= 1.6 * spacing
        if step and (side == 0.0 or dv * side > 0):
            run += 1
        else:
            run = 1 if step else 0
        side = dv if step else 0.0
        best = max(best, run)
    return best


def ball():
    im = Image.new("RGB", (300, 300), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((40, 40, 260, 260), fill=(90, 140, 200))
    d.pieslice((40, 40, 260, 260), 0, 180, fill=(40, 70, 120))
    return im, Image.new("RGB", im.size, "white")


def swordswoman():
    fig = Image.open(SHEET).convert("RGB").crop((964, 216, 1504, 2168))
    g = ImageOps.grayscale(fig)
    ink = ImageOps.invert(g.filter(ImageFilter.FIND_EDGES).point(lambda p: 255 if p > 40 else 0)).convert("RGB")
    return fig, ink


class HatchNotPrinterTest(unittest.TestCase):
    def check(self, ref, ink, least):
        from atelier.ai import ink_shadow
        marks = ink_shadow.plan_any(ref, ink, None)
        self.assertGreaterEqual(len(marks), least, "斜線が描かれていない（試せていない）")
        sweep = longest_sweep(marks)
        self.assertLessEqual(sweep, 4, f"斜線を隣の行へ {sweep} 本続けて順に引いた（プリンターの印字の動き）")
        return marks

    def test_ball_shadow_is_not_hatched_row_by_row(self):
        self.check(*ball(), least=20)

    def test_model_figure_shadow_is_not_hatched_row_by_row(self):
        self.check(*swordswoman(), least=100)

    def test_order_only_changes_not_the_lines(self):
        """引く順だけを変え、引く斜線（本数・位置・筆圧）は前と同じ（並べ替えると同じ集まり）"""
        from atelier.ai import ink_shadow
        ref, ink = ball()
        marks = ink_shadow.plan_any(ref, ink, None)
        real = ink_shadow._core_out
        try:
            ink_shadow._core_out = lambda rows: [s for _d, row in rows for s in row]   # 前の順（端から順）
            before = ink_shadow.plan_any(ref, ink, None)
        finally:
            ink_shadow._core_out = real
        key = lambda m: tuple(round(c, 3) for p in m["points"] for c in p)  # noqa: E731
        self.assertEqual(sorted(map(key, before)), sorted(map(key, marks)))
        self.assertGreater(longest_sweep(before), 10, "前の順で印字の動きが測れていない（試験の物差しが効いていない）")


if __name__ == "__main__":
    unittest.main()
