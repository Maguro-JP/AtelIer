"""仕上げの透け・目の色で、測る物が絵に無い回と、絵から読めなかった回を分ける。

脚の写らない絵（胸から上・顔の寄り）には透けを測る脚の縁が無く、閉じた目・後ろ姿の絵には色を比べる瞳が無い。
これは絵から読めなかったのではなく、測る物が無いので、残った崩れにせず完成にできる（目の光の検品が、両目とも瞳の無い
絵を崩れにしないのと同じ）。部位分けの部品が無くて測れない回も、絵の崩れではないので残った崩れにせず、知らせだけ出す。
どちらも前と同じく「読めなかった検品」として利用者に知らせる。
片目だけ瞳が見える・脚の縁の両側を測れない、のように測る物があるのに読めなかった回は、tests/test_finish_unread.py が
残った崩れになることを見る"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.qc import picture_flaws as pf  # noqa: E402
from tests import test_phases as tp  # noqa: E402

EYES = {"left_eye": (70, 80), "right_eye": (130, 80)}


def face(left_open, right_open):
    """肌の上に両目を置いた顔。開いた目は色の付いた瞳、閉じた目は弧の線だけ（瞳が無い）"""
    im = Image.new("RGB", (200, 160), (240, 215, 200))
    d = ImageDraw.Draw(im)
    for (x, y), is_open in (((70, 80), left_open), ((130, 80), right_open)):
        if is_open:
            d.ellipse([x - 10, y - 12, x + 10, y + 12], fill=(150, 70, 30))
            d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(20, 15, 15))
        else:
            d.arc([x - 12, y - 6, x + 12, y + 6], 20, 160, fill=(70, 50, 45), width=2)
    return im


def upper_body(w=120, h=160):
    """胸から上の絵と、その部位分け（背景・体・顔だけで、脚の部位が無い）"""
    im = Image.new("RGB", (w, h), (90, 140, 200))
    d = ImageDraw.Draw(im)
    d.rectangle([30, 80, 90, h], fill=(200, 60, 60))
    d.ellipse([40, 20, 80, 80], fill=(240, 210, 190))
    parts = np.zeros((h, w), np.uint8)
    parts[80:, 30:91] = 5
    parts[20:80, 40:81] = 1
    return im, parts


class SeeThroughNothingToMeasureTest(unittest.TestCase):
    def test_no_legs_in_the_picture_is_nothing_to_measure(self):
        """胸から上の絵は、透けを測る脚の縁が無い。読めないとは返すが、測る物が無い（absent）と分かる形にする"""
        im, parts = upper_body()
        got = pf.see_through(im, parts)
        self.assertFalse(got["readable"])
        self.assertTrue(got.get("absent"), got)

    def test_missing_parts_model_is_a_missing_part(self):
        """部位分けの部品が無いときは、絵の中身ではなく部品が無くて測れない（missing_part）と分かる形にする"""
        im, _parts = upper_body()
        got = pf.see_through(im, None)
        self.assertFalse(got["readable"])
        self.assertTrue(got.get("missing_part"), got)
        self.assertFalse(got.get("absent"), got)

    def test_unreadable_is_not_nothing_to_measure(self):
        """部位分けが絵と合わず測れないのは、測る物が無いのではない（残った崩れになる読めなさのまま）"""
        im, parts = upper_body()
        got = pf.see_through(im, parts[:100])
        self.assertFalse(got["readable"])
        self.assertFalse(got.get("absent"), got)
        self.assertFalse(got.get("missing_part"), got)


class EyeColorNothingToMeasureTest(unittest.TestCase):
    def test_closed_eyes_are_nothing_to_measure(self):
        """両目とも閉じた絵は、色を比べる瞳が無い（目の光の検品が両目とも瞳の無い絵を崩れにしないのと同じ）"""
        got = pf.eye_colors(face(False, False), EYES)
        self.assertFalse(got["readable"])
        self.assertTrue(got.get("absent"), got)

    def test_no_eye_points_is_nothing_to_measure(self):
        """後ろ姿のように目の点が無い絵も、比べる目が無い"""
        got = pf.eye_colors(face(True, True), {"left_shoulder": (60, 150), "right_shoulder": (140, 150)})
        self.assertFalse(got["readable"])
        self.assertTrue(got.get("absent"), got)

    def test_one_visible_eye_is_unreadable_not_absent(self):
        """片目だけ瞳が見えてもう片目が読めない絵は、比べる物があるのに読めなかった（absent にしない）"""
        got = pf.eye_colors(face(True, False), EYES)
        self.assertFalse(got["readable"])
        self.assertFalse(got.get("absent"), got)

    def test_open_eyes_are_read(self):
        """対照: 両目とも瞳の見える絵は読めて、色をそろえて比べる"""
        got = pf.eye_colors(face(True, True), EYES)
        self.assertTrue(got["readable"], got)
        self.assertFalse(got["bad"], got)


def run(eye, see):
    """偽の描き手と、手・体・頼んだ物は通る偽の検品で Pro モードを流す。目の色と透けの検品の答えを差し替える"""
    said = []
    with mock.patch.object(phases, "THUMB_SHAPE", False), \
            mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
            mock.patch.object(pf, "eye_colors", lambda _im, _pts, **_kw: dict(eye)), \
            mock.patch.object(pf, "see_through", lambda _im, _parts: dict(see)), \
            TemporaryDirectory() as d:
        got = phases.draw(tp.Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k",
                          checks=tp.hand_only_checks(bad_times=0), say=said.append)
    return got, said


EYE_READ = {"readable": True, "diff": 0.0, "bad": False, "boxes": []}
EYE_CLOSED = {"readable": False, "absent": True, "reason": "目の点が瞳に乗っていません"}
SEE_NO_LEGS = {"readable": False, "absent": True, "reason": "背景に接する脚の縁が短く、透けを測れません"}
SEE_NO_PARTS = {"readable": False, "missing_part": True, "reason": "部位分けが無く、脚の所が分かりません"}


class FinishNothingToMeasureTest(unittest.TestCase):
    def test_no_legs_and_closed_eyes_finish_and_are_told(self):
        """脚の写らない・目を閉じた絵は、透け・目の色を残った崩れにせず完成にする。測れなかったことは知らせに出す"""
        got, said = run(EYE_CLOSED, SEE_NO_LEGS)
        self.assertTrue(got["complete"], got["left"])
        self.assertEqual(got["left"], [])
        finish = [s for s in said if s.startswith("「仕上げ」の検品")]
        self.assertTrue(any("透け（背景に接する脚の縁が短く" in s and "目の色（目の点が瞳に乗っていません）" in s
                            for s in finish), finish)

    def test_missing_parts_model_finishes_and_is_told(self):
        """部位分けの部品が無くて透けを測れない回は、絵の崩れではないので完成にし、部品が無いことを知らせに出す"""
        got, said = run(EYE_READ, SEE_NO_PARTS)
        self.assertTrue(got["complete"], got["left"])
        finish = [s for s in said if s.startswith("「仕上げ」の検品")]
        self.assertTrue(any("透け（部位分けが無く、脚の所が分かりません）" in s for s in finish), finish)


if __name__ == "__main__":
    unittest.main()
