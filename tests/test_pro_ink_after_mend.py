"""線画の一部を直したあとの清書が、直していない所の線を落とさない（B-518）。

線画の手の囲み 1 つを描き直しただけで、清書は絵の全部を画素からなぞり直していた。なぞり直しは並んだ線と短い線を捨てるので、
直していない顔の目・口・前髪の線が消えた。清書は線の太さと色だけを変える工程なので、線画にある線は清書にもある。

人物の絵（tests/fixtures）を手本に、線画の囲み 1 つを描き直す回を最後の線まで描き、線画の線のうち清書の線に覆われた割合を測る。
影の斜線は清書で引かない決まりなので数えない。"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("ATELIER_CHECK", "off")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from scipy import ndimage  # noqa: E402

from atelier.ai import figure_ink, ink_splice  # noqa: E402
from atelier.files import pause_keep  # noqa: E402
from tests import pro_stop  # noqa: E402
from tests.test_phase_tools import Clean, Rec  # noqa: E402
from tests.test_phases import CLEAN_HAND  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
PICTURE = "people/anime-ideal-female.png"


def covered(line, ink, where):
    """line の墨（where の中）のうち、ink の墨から 3 画素の内にある割合"""
    a, b = (np.asarray(im.convert("L")) < 150 for im in (line, ink))
    a &= where
    return float((a & (ndimage.distance_transform_edt(~b) <= 3)).sum() / max(1, a.sum()))


class InkAfterMendTest(unittest.TestCase):
    def draw(self, mended):
        """線画の囲みを直した回（mended）の (線画, 直した線画, 清書, 直した囲み)"""
        raw = Image.open(FIXTURES / PICTURE).convert("RGB")
        raw.thumbnail((640, 640))
        raw = raw.crop((0, 0, raw.width // 16 * 16, raw.height // 16 * 16))
        w, h = raw.size
        box, masks = [round(w * .4), round(h * .55), round(w * .6), round(h * .7)], []
        stage = []

        class Painter(Rec):
            def paint(self, *a, **kw):
                super().paint(*a, **kw)
                return raw.copy()

            def refine(self, *a, **kw):
                return raw.copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                masks.append(mask)
                if len(masks) > 1:
                    return image   # 手のほかの直し（線の途切れなど）は、何も変えない
                new = image.convert("RGB")
                draw = ImageDraw.Draw(new)
                for k in range(4):   # 袖口のように並んだ線
                    y = box[1] + 12 + 9 * k
                    draw.line([(box[0] + 8, y), (box[2] - 8, y)], fill=(20, 20, 20), width=3)
                return Image.composite(new, image.convert("RGB"), mask.convert("L"))

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                if mended and stage and not masks:
                    return {**CLEAN_HAND, "bad": ["手 1: 指が 6 本"], "hands": [{"box": box, "bad": ["指が 6 本"], "seen": True}]}
                return dict(CLEAN_HAND)

        painter = Painter()

        def say(message):
            if "「線画／描く」" in message:
                stage.append(message)
            if "「清書／確かめる" in message:
                painter.stop = True

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            pro_stop.draw(painter, "1girl, solo", 7, raw.size, Path(d) / "s", checks=Checks, prefer_quality=True, say=say)
            files = [f for f in sorted((Path(d) / "s").glob("*.png")) if "layer" not in f.name and "確かめ" not in f.name]
            # 直しの有無は線の絵の数で見る。線画の締めに斜線を足した絵（B-720）は、直しではないので外す
            lines = [Image.open(f).convert("RGB") for f in files if "線画" in f.name and "影の斜線" not in f.name]
            ink = Image.open([f for f in files if "清書" in f.name][0]).convert("RGB")
        self.assertEqual(mended, len(lines) > 1, "線画の直しの有無が、試験の形と違う")
        return lines[0], lines[-1], ink, masks

    def test_lines_away_from_the_mend_stay_and_the_mended_lines_are_all_inked(self):
        _line, _same, plain, _ = self.draw(False)
        line, mended, ink, masks = self.draw(True)
        self.assertTrue(masks, "手の囲みを描き直していない")
        inside = ndimage.binary_dilation(np.asarray(masks[0].convert("L")) > 0, iterations=12)
        share = covered(plain, ink, ~inside)   # 直さなかった回の清書の線が、直した回にも全部ある
        core = np.asarray(masks[0].convert("L")) > 0
        kept = covered(mended, ink, core)
        self.assertGreater(share, 0.99, "直していない所の線を落とした")
        self.assertGreater(kept, 0.95, "直した所の並んだ線を落とした")


    def test_a_face_mended_in_the_line_art_is_drawn_with_the_pen(self):
        """線画で顔を描き直すと、模型の細かく切れた画素がそのまま線画に貼られ、髪も口も点線になった（B-882）。
        直した所はペンの線で引き直し、囲みの外は 1 画素も変えない"""
        raw = Image.open(FIXTURES / PICTURE).convert("RGB")
        raw.thumbnail((640, 640))
        raw = raw.crop((0, 0, raw.width // 16 * 16, raw.height // 16 * 16))
        w, h = raw.size
        box, masks, stage, before = [round(w * .3), round(h * .08), round(w * .7), round(h * .3)], [], [], []

        class Painter(Rec):
            def paint(self, *a, **kw):
                super().paint(*a, **kw)
                return raw.copy()

            def refine(self, *a, **kw):
                return raw.copy()

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if not stage or masks:
                    return image
                masks.append(mask)
                before.append(image.convert("RGB"))
                new = np.asarray(image.convert("RGB")).copy()
                gap = (np.add(*np.indices((h, w))) % 8 >= 5) & (new.min(axis=2) < 228)
                new[gap] = 228   # ある線を、薄い灰の残る切れ目で細かく切る
                new = Image.fromarray(new)
                return Image.composite(new, image.convert("RGB"), mask.convert("L"))

        class Checks(Clean):
            @staticmethod
            def hands(image, prompt):
                if stage and not masks:
                    return {**CLEAN_HAND, "bad": ["顔: 右の目に瞳が無い"],
                            "faces": [{"box": box, "bad": ["顔: 右の目に瞳が無い"], "seen": True}]}
                return dict(CLEAN_HAND)

        painter = Painter()

        def say(message):
            if "「線画／描く」" in message:
                stage.append(message)
            if "「清書／描く" in message:
                painter.stop = True

        with TemporaryDirectory() as d, patch.object(pause_keep, "ROOT", Path(d) / "paused"):
            pro_stop.draw(painter, "1girl, solo", 7, raw.size, Path(d) / "s", checks=Checks, prefer_quality=True, say=say)
            lines = [Image.open(f).convert("RGB") for f in sorted((Path(d) / "s").glob("*.png"))
                     if "線画-直し" in f.name and "layer" not in f.name]
        self.assertTrue(masks, "顔の囲みを描き直していない")
        self.assertTrue(lines, "線画の直しが残っていない")
        got = np.asarray(lines[0].convert("L")).astype(int)
        core = np.asarray(masks[0].convert("L")) > 0

        def pieces(gray):
            return ndimage.label((gray < 150) & core, np.ones((3, 3)))[1]

        was = np.asarray(before[0].convert("L")).astype(int)
        cut = np.where((np.add(*np.indices((h, w))) % 8 >= 5) & core, 255, was)
        self.assertLess(pieces(got), pieces(cut) / 3, "直した線が点線のまま")
        far = ~ndimage.binary_dilation(np.asarray(masks[0].convert("L")) > 0, iterations=24)
        self.assertTrue((got == was)[far].all(), "囲みの外の線が変わった")


class SpliceTest(unittest.TestCase):
    def test_a_line_crossing_the_region_is_joined_into_one(self):
        inside = np.zeros((60, 100), bool)
        inside[:, 40:60] = True
        old = [[(5.0, 30.0), (95.0, 30.0)], [(5.0, 5.0), (30.0, 5.0)], [(45.0, 50.0), (55.0, 50.0)]]
        new = [[(30.0, 31.0), (70.0, 31.0)], [(5.0, 6.0), (30.0, 6.0)]]
        paths, major = ink_splice.splice(old, 1, new, 0, inside)
        self.assertEqual((2, 1), (len(paths), major))   # 横切る線は 1 本に、囲みの外の線はそのまま、囲みの中の古い線は消える
        self.assertEqual({5, 95}, {round(p[0]) for p in (paths[0][0], paths[0][-1])})
        self.assertIs(old[1], paths[1])

    def test_specks_of_the_new_trace_are_not_inked(self):
        """直した所をなぞった道のうち、太いペンでは点に見える短い切れ端は引かない。短くても線に見える道と、
        直していない所の短い線は残す（B-523）"""
        inside = np.zeros((40, 40), bool)
        inside[:, 20:] = True
        kept, dot, line = [(5.0, 5.0), (8.0, 5.0)], [(30.0, 10.0), (33.0, 11.0)], [(30.0, 20.0), (36.0, 20.0)]
        paths, _major = ink_splice.splice([kept], 0, [dot, line], 0, inside)
        self.assertEqual(sorted(paths), sorted([kept, line]))

    def test_no_line_of_the_drawn_art_is_left_out(self):
        art = Image.new("RGB", (400, 400), "white")
        draw = ImageDraw.Draw(art)
        for k in range(5):
            draw.line([(150, 100 + 7 * k), (190, 100 + 7 * k)], fill=(120, 120, 120) if k % 2 else (20, 20, 20), width=2)
        self.assertEqual(5, len(figure_ink.every_line(art)))

    def test_a_dotted_line_of_the_model_becomes_one_pen_line(self):
        """模型が描き直した線画は、細かく切れた点線と薄い灰の線になる。ペンの道は、点線を 1 本につなぎ、薄い線を落とさず、
        どの線にも触れない切れ端を引かない（B-882）"""
        art = Image.new("RGB", (240, 160), "white")
        draw = ImageDraw.Draw(art)
        for x in range(20, 200, 8):   # 5 画素の墨と、薄い灰が残った切れ目
            draw.line([(x, 40), (x + 7, 40)], fill=(230, 230, 230), width=2)
            draw.line([(x, 40), (x + 4, 40)], fill=(30, 30, 30), width=2)
        draw.line([(60, 90), (120, 90)], fill=(205, 205, 205), width=2)   # 小さい顔の口のように薄い線
        draw.line([(200, 130), (203, 130)], fill=(40, 40, 40), width=2)   # 切れ端
        paths = figure_ink.mended_paths(art)
        self.assertEqual(2, len(paths), [(p[0], p[-1]) for p in paths])
        spans = sorted(round(abs(p[-1][0] - p[0][0])) for p in paths)
        self.assertGreater(spans[0], 50, "薄い線が途中で切れた")
        self.assertGreater(spans[1], 165, "点線がつながっていない")


if __name__ == "__main__":
    unittest.main()
