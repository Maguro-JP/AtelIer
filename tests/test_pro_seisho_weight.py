"""清書で見つけた線の強弱の崩れを、清書の中で直しきり、清書の出口に残さないこと。

前は清書の確かめに線の強弱があるのに、清書の検品が測っている項目（covers）に線の強弱が入っていなかった。
確かめ直しで直ったと分かっても持ち越した崩れが外れず、清書の出口で「残った崩れ」になり、そのあと誰も測らないまま
最後の結果から黙って消えた。描き手と検品の流れは本物の Pro の道を通す（偽の描き手の細い線は、清書で線の強弱を求められる）"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atelier.ai import phases
from atelier.files import pause_keep
from tests.test_phase_tools import Clean, Rec
from tests import pro_stop


class BagInThickLines(Clean):
    """線が太った線の絵でだけ、頼みの一部か判断できない物（bag）を読む検品。本物のタガーの読みの揺れと同じ形"""

    @staticmethod
    def request(image, prompt):
        from atelier.ai import phase_tools as pt
        jitter = pt.line_like(image) and pt.outline_strong(image)
        return {"readable": True, "missing": [], "extra": ["bag"] if jitter else [], "read": [], "judged": False}


class ProSeishoWeightTest(unittest.TestCase):
    def test_reading_jitter_does_not_throw_away_thicker_lines(self):
        """線を太らせただけの直しは、タガーが新しい物を読んでも捨てない。読まれた物は残った崩れのまま数える（B-750）"""
        log = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                                   checks=BagInThickLines, prefer_quality=True, say=log.append, pause_key="weight")
        row = next(r for r in result["phases"] if r["phase"] == "清書")
        steps = [s for s in result["plan"] if s["phase"] == phases.NAMES.index("清書") and s.get("item") == "線の強弱"]
        self.assertTrue(any(s["kind"] == "mend" and s.get("changed") for s in steps), steps)   # 太らせた回を確かめている
        self.assertFalse([s for s in steps if s.get("reverted")], [m for m in log if "壊れた" in m])
        self.assertFalse([f for f in row.get("after") or [] if "線の強弱" in f], row)
        counted = [str(f) for f in list(row.get("after") or []) + list(row.get("deferred") or [])]
        self.assertTrue(any("頼んでいない: bag" in f for f in counted), row)   # 見つけた物は数えたまま

    def test_only_thicker_lines_are_told_from_changed_shapes(self):
        """線の太さだけが変わった絵と、物が増えた・指の間が埋まった・白い所が埋まった・線が消えた絵を分ける（B-750）"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt

        def hand(width=3, gap=9, eye=True, bag=False, mouth=True):
            im = Image.new("RGB", (400, 600), "white")
            d = ImageDraw.Draw(im)
            for k in range(4):   # 並んだ指。指と指の間は gap 画素
                x = 60 + k * (30 + gap)
                d.rectangle((x, 60, x + 30, 260), outline="black", width=width)
            d.ellipse((260, 60, 380, 200), outline="black", width=width)
            if eye:
                d.ellipse((300, 110, 312, 122), outline="black", width=3)   # 瞳の中の白い光
            else:
                d.ellipse((300, 110, 312, 122), fill="black")
            if mouth:
                d.line((300, 170, 340, 170), fill="black", width=2)
            if bag:
                d.rectangle((250, 350, 350, 450), outline="black", width=width)
            return im

        def grown(im, r):
            from PIL import ImageFilter
            return im.filter(ImageFilter.MinFilter(2 * r + 1))
        base = hand()
        self.assertTrue(pt.only_thicker(base, grown(base, 1)))
        self.assertTrue(pt.only_thicker(base, base))
        self.assertFalse(pt.only_thicker(base, hand(bag=True)))      # 物が増えた
        self.assertFalse(pt.only_thicker(base, hand(eye=False)))     # 目の中の白がつぶれた
        self.assertFalse(pt.only_thicker(base, hand(mouth=False)))   # 線が消えた
        narrow = hand(gap=3)
        self.assertFalse(pt.only_thicker(narrow, grown(narrow, 1)))  # 指の間が埋まった
        self.assertFalse(pt.only_thicker(base, Image.new("RGB", (400, 600), "gray")))   # 線の絵でない

    def test_line_weight_is_fixed_inside_seisho(self):
        log = []
        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            result = pro_stop.draw(Rec(), "red apple", 7, (64, 96), Path(d) / "k",
                                   checks=Clean, prefer_quality=True, say=log.append, pause_key="weight")
        row = next(r for r in result["phases"] if r["phase"] == "清書")
        self.assertTrue(any("線の強弱" in f for f in row.get("found") or []), row)   # 清書で線の強弱を見つける回を確かめている
        self.assertEqual(row.get("after"), [], row)        # 清書の中で直しきった（出口に残った崩れが無い）
        self.assertEqual(row.get("deferred") or [], [], row)   # 後ろの工程へ回していない
        self.assertFalse([m for m in log if "「清書」の検品: 残った崩れ" in m])
        self.assertTrue(result.get("complete"), result.get("left"))

    def test_background_lines_do_not_make_a_thick_outline_thin(self):
        """背景の線がある絵で、太く引いた外の輪郭を「線の強弱が無い」と数えず、細いままの輪郭は無いと数える（B-503）"""
        from PIL import Image, ImageDraw
        from atelier.ai import phase_tools as pt

        def scene(width):
            im = Image.new("RGB", (832, 1216), "white")
            d = ImageDraw.Draw(im)
            d.ellipse((300, 80, 520, 330), outline="black", width=width)
            d.rectangle((320, 330, 500, 1100), outline="black", width=width)
            for y in range(280, 1180, 110):   # 人物の左右に続く、床と柵の線
                d.line((0, y, 230, y + 6), fill="black", width=2)
                d.line((590, y + 40, 831, y + 30), fill="black", width=2)
            for x in (20, 60, 100, 700, 760):
                d.line((x, 300, x, 1000), fill="black", width=2)
            return im
        thick, thin = scene(5), scene(2)
        self.assertLess(pt.outline_weight(thick), pt.LINE_WEIGHT_LEAST)   # 割合だけでは、太い輪郭も足りないと出る絵で確かめている
        self.assertTrue(pt.lines(thick)["strong"])
        self.assertTrue(pt.outline_strong(thick))
        self.assertFalse(pt.lines(thin)["strong"])
        self.assertFalse(pt.outline_strong(thin))


if __name__ == "__main__":
    unittest.main()
