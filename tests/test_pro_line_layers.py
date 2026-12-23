"""Pro の線画・清書のレイヤーが、ゴミ（切れ端・点・二重線・補助線）を描かず、形の線だけを描くこと。

利用者の指摘（2026-12-12）: 「線画はゴミを描く工程ではない」「清書はゴミだけを描く工程ではない」
「構図ラフで毎回真ん中に線を引き、それがあとの工程でゴミとして邪魔をしている」。
library/samples の本物の絵を土台にして Pro を 1 回流し（模型は呼ばない）、窓へ渡る工程の絵を数で測る。
上限は main の値（線画の切れ端 6、二重線 30）から、直した後の値（0、0）へ寄せた所に置いた（担当の推測）。
測り方は tests/line_layer_measure.py。"""
import math
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import stroke_shapes  # noqa: E402
from tests import line_layer_measure as lm  # noqa: E402
from tests.test_phase_tools import Clean  # noqa: E402

SAMPLE = ROOT / "library" / "samples" / "people" / "anime-ideal-female.png"


class _Enough(Exception):
    pass


def run_pro(last="下塗り", size=None):
    ref = Image.open(SAMPLE).convert("RGB")
    ref = ImageOps.fit(ref, size, Image.LANCZOS) if size else ref.resize((384, round(ref.height * 384 / ref.width)))

    class Painter:
        model = "fake"

        def paint(self, *_a, **_k):
            return ref.copy()

    shown = {}

    def preview(img):
        tag = img.info.get(phases.PHASE_TAG) or {}
        shown.setdefault(tag.get("layer"), (img.copy(), list(tag.get("strokes") or [])))
        if tag.get("phase") == last:
            raise _Enough

    with TemporaryDirectory() as folder:
        try:
            phases.draw(Painter(), "a girl standing, full body", 7, ref.size, Path(folder), checks=Clean, only_draw=True,
                        prefer_quality=True, original_request="a girl standing, full body", on_preview=preview)
        except _Enough:
            pass
    return ref, shown


def shading(strokes, size) -> np.ndarray:
    """線画の影・明暗のペンの斜線（what が「線で入れる影」。atelier/ai/ink_shadow.py）が描く画素"""
    from atelier.paint.stroke_render import render

    marks = [s for s in strokes if s.get("what") == "線で入れる影"]
    if not marks:
        return np.zeros(size[::-1], bool)
    return np.asarray(render(marks, size).convert("L")) < 250


class LineLayersHaveNoLitter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref, cls.shown = run_pro()
        for name in ("構図ラフ", "線画", "清書"):
            assert name in cls.shown, (name, list(cls.shown))

    def measure(self, name):
        img, strokes = self.shown[name]
        return {**lm.pieces(img), "doubled": lm.doubled(strokes, img.size), "off": lm.off_contour(img, self.ref)}

    def test_line_art_has_only_shape_lines(self):
        """線画: 切れ端 2 まで、点 0、二重線 2 まで、元の絵の縁から離れた墨 5% まで"""
        got = self.measure("線画")
        self.assertLessEqual(got["fragments"], 2, got)
        self.assertEqual(got["dots"], 0, got)
        self.assertLessEqual(got["doubled"], 2, got)
        self.assertLessEqual(got["off"], 0.05, got)

    def test_clean_lines_trace_the_whole_line_art(self):
        """清書: 線画の墨の 85% 以上をなぞり、線画のある升目の 90% 以上に行き渡り、切れ端 2・点 0・二重線 2 まで"""
        got = self.measure("清書")
        line_art, clean = self.shown["線画"][0], self.shown["清書"][0]
        got.update(covered=lm.covered(line_art, clean), spread=lm.spread(line_art, clean))
        self.assertGreaterEqual(got["covered"], 0.85, got)
        self.assertGreaterEqual(got["spread"], 0.90, got)
        self.assertLessEqual(got["fragments"], 2, got)
        self.assertEqual(got["dots"], 0, got)
        self.assertLessEqual(got["doubled"], 2, got)

    def test_clean_lines_follow_every_line_art_stroke(self):
        """清書は線画の道を 1 本ずつ G ペンでなぞる。線画の墨を測り直して短い線と近くの線を落とすと、
        顔の縁と髪の縁のように並ぶ線が消えた（なぞった割合 0.889）。線画の線（影を除く）の 1 本ずつに、端の合う清書の線があること。
        清書は線画をなぞるだけで終わらず、線画の道が落とした元絵の線をそのあとに足す（利用者の指摘「構図ラフから清書まで線の量が少なくて
        情報量が少なく、描きたい絵がわからない」）ので、清書の線は線画より多くてよい"""
        def contours(name):
            return [s for s in self.shown[name][1] if s.get("what") in ("輪郭", "形の補足")]

        line_art, clean = contours("線画"), contours("清書")
        self.assertTrue(line_art)
        self.assertGreaterEqual(len(clean), len(line_art), (len(line_art), len(clean)))
        # 線画が清書に回した髪の 1 本 1 本は清書の並びの途中に入るので、並びの位置ではなく、端の合う清書の線があるかで見る。
        # 線は人が描く順（ink_order）で近い方の端から引くので、線画と清書で向きが逆の線もある。向きは問わない
        ends = [(b["points"][0][:2], b["points"][-1][:2]) for b in clean]
        ends += [(e1, e0) for e0, e1 in ends]
        for a in line_art:
            s0, s1 = a["points"][0][:2], a["points"][-1][:2]
            self.assertTrue(any(math.dist(s0, e0) <= 2.0 and math.dist(s1, e1) <= 2.0 for e0, e1 in ends), (s0, s1))

    def test_guide_lines_stay_in_the_rough_and_atari_layers(self):
        """構図ラフ・アタリの中心線や軸の線（目安だけの線）は、線画から後のレイヤーに 1 画素も写らない。
        元の絵の縁から離れた所（縁の上は本物の形の線と重なるので除く）で、目安の線の上に墨が無いこと"""
        from scipy.ndimage import distance_transform_edt
        from skimage.feature import canny

        guides = [s for name in ("構図ラフ", "アタリ") for s in (self.shown.get(name) or (None, []))[1]
                  if stroke_shapes.is_guide(s.get("what"))]
        self.assertTrue(guides, "構図ラフとアタリに目安の線がありません（測る物が無い）")
        ref = np.asarray(self.ref.convert("RGB"), np.float32) / 255.0
        edges = np.logical_or.reduce([canny(ref[..., c], sigma=1.5) for c in range(3)])
        free = distance_transform_edt(~edges) > 0.02 * min(self.ref.size)
        w, h = self.ref.size
        on = np.zeros((h, w), bool)
        for s in guides:
            pts = [(float(p[0]), float(p[1])) for p in s["points"]]
            for a, b in zip(pts, pts[1:]):
                n = max(1, int(math.dist(a, b)))
                for t in range(n + 1):
                    x, y = round(a[0] + (b[0] - a[0]) * t / n), round(a[1] + (b[1] - a[1]) * t / n)
                    if 0 <= x < w and 0 <= y < h:
                        on[y, x] = True
        on &= free
        self.assertGreater(on.sum(), 20)
        for name in ("線画", "清書"):
            img, strokes = self.shown[name]
            img = img.resize((w, h))
            # 線画の影・明暗のペンの斜線（0.1.352 で戻した「線で入れる影」）は、元の絵の暗い面に引く線で、目安の線の写しではない。
            # 暗い面を目安の線が横切ると斜線の墨が目安の線の上に乗るので、斜線の画素は数えない（library/samples の人物の絵で、目安の線の上の墨 41 画素が全部斜線だった）
            self.assertEqual(int((lm.ink(img) & on & ~shading(strokes, img.size)).sum()), 0, name)
        if "塗り" in self.shown:
            paint = np.asarray(self.shown["塗り"][0].convert("L").resize((w, h)), np.float32)
            raw = np.asarray(self.ref.convert("L"), np.float32)
            self.assertLess(float((raw[on] - paint[on]).mean()), 10.0, "塗りに目安の線の暗さが残っています")


class RealSizeLineLayersHaveNoLitter(unittest.TestCase):
    """実寸の絵でも、線画と清書に二重の線と切れ端が出ないこと（B-202）。384 画素では目が小さくて上まぶただけを引くので、
    瞳の輪と下まぶたが上まぶたの線の中を走る二重の線は、実寸でだけ出た（832×1216 で線画 5・清書 6、1024×1536 で 4・4）。
    二重の線を外すときに、墨の外に見えるまつ毛まで消さないことも見る（清書のまつ毛が 4 → 0 本、6 → 1 本になった）"""

    def check(self, size, lashes):
        _ref, shown = run_pro(size=size)
        for name in ("線画", "清書"):
            img, strokes = shown[name]
            got = {**lm.pieces(img), "doubled": lm.doubled(strokes, img.size)}
            with self.subTest(size=size, layer=name):
                self.assertEqual(img.size, size)
                self.assertLessEqual(got["fragments"], 2, got)
                self.assertEqual(got["dots"], 0, got)
                self.assertLessEqual(got["doubled"], 2, got)
                # 二重の線を外すときも、両目の瞳の輪は残る（色の境の線として片目の瞳だけが捨てられていた）
                self.assertEqual(sum(s.get("what") == "目・瞳" for s in strokes), 2, name)
                # まつ毛は両目に同じ本数だけ残り、根元から先へ筆圧が抜ける（まぶたの墨の中の根元は引かないので、墨から出た所の値から始まる）。
                # 目の間は、2 本の上まぶたの真ん中
                lids = [np.mean([p[0] for p in s["points"]]) for s in strokes if s.get("what") == "目・上まぶた"]
                mine = [s["points"] for s in strokes if s.get("what") == "目・まつ毛"]
                left = sum(p[0][0] < np.mean(lids) for p in mine)
                self.assertEqual((left, len(mine) - left), (lashes, lashes), name)
                for p in mine:
                    self.assertGreater(abs(p[0][2] - p[-1][2]), 0.1, name)
                    self.assertAlmostEqual(min(p[0][2], p[-1][2]), 0.2, delta=0.05, msg=name)

    def test_832x1216(self):
        self.check((832, 1216), 2)

    def test_1024x1536(self):
        self.check((1024, 1536), 3)


if __name__ == "__main__":
    unittest.main()
