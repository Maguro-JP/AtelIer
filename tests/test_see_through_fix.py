"""透けた脚（脚の輪郭が背景に溶けている）の直し方を見る。

前は直す手が無く（phases.REPORT_ONLY）、見つけても「知らせて残します」で残った崩れになり、
その描画は完成にならなかった。検品には必ず効く直しを用意する、という利用者の決まりに反していた。
直し方は頼みの画風で分ける（帳簿 B-147）。
- 線を強調する画風の頼みでは、模型で脚を描き直さず、部位分けをぼかした境をなぞって滑らかな輪郭線を戻す
  純粋な操作（phase_tools.outline_legs）にする。枠の外は 1 画素も変えない。
- 線を強調しない画風の頼みでは、輪郭線を描き足さず（outline_legs は使わない）、透けた所の囲みの中を
  描き直す（mask boxes）。線は下絵で、塗りの絵に黒い線を描き足すと絵を壊したため。
直しが尽きたら（部位分けが読めない等で直しが絵を変えられないとき）、工程は止まらずに
一番良い候補のまま最後まで進むことも確かめる。
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from atelier.ai import phase_tools as pt
from atelier.ai import phases
from atelier.qc import picture_flaws as pf
from tests.test_phases import ScenePainter


def scene(size=(512, 768), ghost=True):
    """人物の場面と部位分け。ghost のときは脚の下半分を輪郭なしで背景に溶かす（透け）"""
    w, h = size
    im = Image.new("RGB", size, (196, 170, 140))
    d = ImageDraw.Draw(im)
    d.rectangle([0, int(h * 0.9), w, h], fill=(150, 120, 95))
    pm = Image.new("L", size, 0)
    pd = ImageDraw.Draw(pm)
    body = [w * 0.38, h * 0.2, w * 0.62, h * 0.55]
    d.rectangle(body, fill=(30, 35, 60), outline=(10, 10, 10), width=2)
    pd.rectangle(body, fill=4)
    leg_w = max(int(w * 0.16), 10)
    for x0 in (int(w * 0.36), int(w * 0.54)):
        leg = [x0, int(h * 0.55), x0 + leg_w, int(h * 0.88)]
        d.rectangle(leg, fill=(240, 205, 190), outline=(60, 40, 40), width=2)
        pd.rectangle(leg, fill=12)
    if ghost:
        for x0 in (int(w * 0.36), int(w * 0.54)):
            d.rectangle([x0 - 2, int(h * 0.72), x0 + leg_w + 2, int(h * 0.88)], fill=(205, 178, 150))
    return im, np.asarray(pm)


class OutlineLegsTest(unittest.TestCase):
    def test_check_finds_ghost(self):
        im, parts = scene()
        self.assertTrue(pf.see_through(im, parts)["bad"])

    def test_outline_restores_contour(self):
        im, parts = scene()
        box = pf.see_through(im, parts)["box"]
        fixed, n = pt.outline_legs(im, [box], parts)
        self.assertGreater(n, 0)
        self.assertFalse(pf.see_through(fixed, parts)["bad"])

    def test_nothing_outside_the_box_changes(self):
        im, parts = scene()
        box = pf.see_through(im, parts)["box"]
        fixed, _n = pt.outline_legs(im, [box], parts)
        a, b = np.asarray(im).astype(int), np.asarray(fixed).astype(int)
        x0, y0, x1, y1 = box
        outside = np.ones(a.shape[:2], bool)
        outside[y0:y1, x0:x1] = False
        self.assertTrue((a[outside] == b[outside]).all())

    def test_outlined_legs_stay_clean(self):
        im, parts = scene(ghost=False)
        self.assertFalse(pf.see_through(im, parts)["bad"])
        box = [int(im.width * 0.3), int(im.height * 0.5), int(im.width * 0.75), int(im.height * 0.95)]
        fixed, _n = pt.outline_legs(im, [box], parts)
        self.assertFalse(pf.see_through(fixed, parts)["bad"])

    def test_no_parts_returns_unchanged(self):
        im, _parts = scene()
        fixed, n = pt.outline_legs(im, [[0, 0, 100, 100]], None)
        self.assertEqual(n, 0)
        self.assertEqual(list(fixed.getdata()), list(im.getdata()))


class RegistrationTest(unittest.TestCase):
    def test_see_through_has_a_mend(self):
        self.assertNotIn("透け", phases.REPORT_ONLY)   # 「直す手はまだありません」ではない
        self.assertIn("see_through", phases.PURE_OPS)


def make_checks():
    class C:
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt):
            return {"readable": True, "extra_limbs": 0, "missing_limbs": 0, "bad_anatomy": 0}

        @staticmethod
        def hands(image, prompt):
            return {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}

        @staticmethod
        def points(image):
            return {"readable": True, "points": {
                "nose": (32, 30), "left_eye": (28, 26), "right_eye": (36, 26),
                "left_ear": (24, 30), "right_ear": (40, 30), "left_shoulder": (22, 44), "right_shoulder": (42, 44),
                "left_elbow": (16, 62), "right_elbow": (48, 62), "left_wrist": (14, 80), "right_wrist": (50, 80),
                "left_hip": (26, 66), "right_hip": (38, 66), "left_knee": (26, 84), "right_knee": (38, 84),
                "left_ankle": (26, 94), "right_ankle": (38, 94)}}

        @staticmethod
        def pose(image, prompt):
            return {"readable": True, "missing": [], "extra": [], "problems": []}
    return C


_THUMB = mock.patch.object(phases, "THUMB_SHAPE", False)


def setUpModule():
    _THUMB.start()   # サムネイルの土台の形の試験は他所で見る。ここでは仕上げの直しだけを見る


def tearDownModule():
    _THUMB.stop()


def run_flow(ghost=True, prompt="1girl, red scarf"):
    class P(ScenePainter):
        pass
    P.scene = staticmethod(lambda size: scene(size, ghost=ghost)[0])
    _img, parts = scene((64, 96), ghost=ghost)
    with tempfile.TemporaryDirectory() as d, \
            mock.patch.object(pt, "lines", return_value={"readable": True, "gap": 0.0}), \
            mock.patch.object(pt, "parts", side_effect=lambda image: scene(image.size, ghost=ghost)[1]):
        got = phases.draw(P(), prompt, 5, (64, 96), Path(d) / "k",
                          say=lambda m: None, checks=make_checks())
    return got


class SeeThroughFlowTest(unittest.TestCase):
    def test_see_through_is_mended_and_flow_completes(self):
        # 輪郭線を戻す直し（outline_legs）は線を強調する画風の頼みで使う（帳簿 B-147）。その直しで透けが消えて完走する
        got = run_flow(prompt="1girl, red scarf, manga")
        self.assertEqual(len(got["phases"]), len(phases.PHASES))   # 完走した
        mended = [m for row in got["history"] for m in row["mends"] if m["item"] == "透け"]
        self.assertTrue(mended, "仕上げで透けの直しが走っていない")
        self.assertFalse(any("透け" in x for x in got["left"]), f"透けが残った崩れに残っている: {got['left']}")

    def test_painted_style_redraw_that_keeps_the_ghost_is_not_called_clean(self):
        # 線を強調しない画風では、輪郭線を描き足さずに囲みの中を描き直す（帳簿 B-147）。この偽の描き手は描き直しても
        # 同じ透けた脚を描くので、透けは直らない。直らなかった透けは残った崩れとして出し、完成にしない
        got = run_flow()
        self.assertEqual(len(got["phases"]), len(phases.PHASES))
        self.assertTrue([m for row in got["history"] for m in row["mends"] if m["item"] == "透け"])
        self.assertTrue(any("透け" in x for x in got["left"]), got["left"])
        self.assertFalse(got["complete"])

    def test_unfixable_see_through_still_finishes(self):
        # 直しが絵を変えられない（尽きた）ときも、工程は止まらず最後まで進み、崩れは知らせて残る。
        # 輪郭線を戻す直し（outline_legs）は線を強調する画風のときだけ使うので、その画風の頼みで見る（帳簿 B-147）
        with mock.patch.object(pt, "outline_legs", side_effect=lambda image, boxes, parts_arr=None: (image, 0)):
            got = run_flow(prompt="1girl, red scarf, manga")
        self.assertEqual(len(got["phases"]), len(phases.PHASES))
        self.assertTrue(any("透け" in x for x in got["left"]))
        self.assertFalse(got["complete"])


if __name__ == "__main__":
    unittest.main()
