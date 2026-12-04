"""Pro モードの仕上げで、検品できなかった項目を「崩れが無い」と扱わず、残った崩れにして完成にしない。

仕上げの項目（透け・目の色）が読めなかったとき、または頼んだ物のうちタガーの知らない物を検出器が無くて
確かめられなかったとき（unknown_unverified）に、偽の描き手と偽の検品で Pro モードを最後まで流し、
完成にならないこと、読めなかった理由が残った崩れと知らせに出ることを見る。
前は、崩れの出た項目にしか確かめる工程を足さず、読めなかっただけの項目は「読めなかった検品」と
知らせの文に足すだけで、完成（全部の工程が検品を通りました）になっていた。
対照として、同じ流れで全部が読めた回は完成になることも見る（落ちた理由が読めなかった項目だけと分かるように）"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.qc import picture_flaws as pf  # noqa: E402
from tests import test_phases as tp  # noqa: E402

EYE_READ = {"readable": True, "diff": 0.0, "bad": False, "boxes": []}
SEE_READ = {"readable": True, "run": 0, "bad": False, "box": None, "share": 0.0}
EYE_UNREAD = {"readable": False, "reason": "目の囲みに瞳が見えません"}
SEE_UNREAD = {"readable": False, "reason": "背景に接する脚の縁が短く、透けを測れません"}


def run(eye, see, request=None, prompt="1girl, red scarf"):
    """偽の描き手と、手・体・頼んだ物は通る偽の検品で Pro モードを流す。目の色と透けの検品の答えを差し替える"""
    said = []
    C = tp.hand_only_checks(bad_times=0)
    if request is not None:
        C.request = staticmethod(request)
    with mock.patch.object(phases, "THUMB_SHAPE", False), \
            mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
            mock.patch.object(pf, "eye_colors", lambda _im, _pts: dict(eye)), \
            mock.patch.object(pf, "see_through", lambda _im, _parts: dict(see)), \
            TemporaryDirectory() as d:
        got = phases.draw(tp.Painter(), prompt, 5, (64, 96), Path(d) / "k", checks=C, say=said.append)
    return got, said


def unverified_request(image, prompt):
    """頼んだ物は読めたが、タガーの知らない頼んだ物（glimmerwing）を検出器が無くて確かめられなかった検品"""
    return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
            "fictional": [], "unknown_unverified": ["glimmerwing"], "read": {}}


class FinishUnreadTest(unittest.TestCase):
    def test_all_read_finishes(self):
        """対照: 目の色・透け・頼んだ物が全部読めた回は完成になる（この流れで完成にできることを先に確かめる）"""
        got, _said = run(EYE_READ, SEE_READ)
        self.assertTrue(got["complete"], got["left"])
        self.assertEqual(got["left"], [])

    def test_unread_eye_color_and_see_through_are_left(self):
        """仕上げの目の色・透けが読めなかった回は、完成にせず、読めなかった理由を残った崩れに出す"""
        got, said = run(EYE_UNREAD, SEE_UNREAD)
        self.assertFalse(got["complete"])
        self.assertIn("仕上げ: 検品できませんでした（目の色: 目の囲みに瞳が見えません）", got["left"])
        self.assertIn("仕上げ: 検品できませんでした（透け: 背景に接する脚の縁が短く、透けを測れません）", got["left"])
        # 崩れが無いとは言わず、読めなかったことを利用者に知らせる
        self.assertTrue(any("読めませんでした（目の囲みに瞳が見えません）" in s for s in said), said)
        self.assertFalse(any("全部の工程" in s for s in said))

    def test_unread_eye_color_alone_is_left(self):
        """目の色だけが読めなかった回も、完成にしない（項目ごとに残す）"""
        got, _said = run(EYE_UNREAD, SEE_READ)
        self.assertFalse(got["complete"])
        self.assertEqual(got["left"], ["仕上げ: 検品できませんでした（目の色: 目の囲みに瞳が見えません）"])

    def test_unverified_fictional_is_told_and_left(self):
        """タガーの知らない頼んだ物を検出器が無くて確かめられなかった回は、描けたことにせず、知らせて完成にしない"""
        got, said = run(EYE_READ, SEE_READ, request=unverified_request, prompt="1girl, glimmerwing")
        self.assertFalse(got["complete"])
        left = [f for f in got["left"] if "架空の物" in f]
        self.assertEqual(len(left), 1, got["left"])
        self.assertIn("glimmerwing", left[0])
        self.assertIn("検出器が無く確かめられていません", left[0])
        told = [s for s in said if "glimmerwing" in s and "検出器" in s]
        self.assertTrue(told, said)


if __name__ == "__main__":
    unittest.main()
