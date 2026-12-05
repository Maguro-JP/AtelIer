"""Pro モードの仕上げで、検品できなかった項目を「崩れが無い」と扱わず、残った崩れにして完成にしない。

仕上げの項目（透け・目の色）が、測る物はあるのに絵から読めなかったとき（片目だけ瞳が見える、脚の縁の両側を
測れない）、または頼んだ物のうちタガーの知らない物を検出器が無くて確かめられなかったとき（unknown_unverified）に、
偽の描き手と偽の検品で Pro モードを最後まで流し、完成にならないこと、読めなかった理由が残った崩れと知らせに出ることを見る。
測る物が絵に無い回（脚の写らない絵、閉じた目）と部位分けの部品が無い回は、tests/test_finish_nothing_to_measure.py が
完成にできることを見る。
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
# 測る物はあるのに読めなかった答え（absent・missing_part が無い）。片目だけ瞳が見える目、縁の両側を測れない脚
EYE_UNREAD = {"readable": False, "reason": "目の点が瞳に乗っていません"}
SEE_UNREAD = {"readable": False, "reason": "脚の縁の両側を測れません"}


def run(eye, see, request=None, prompt="1girl, red scarf", **kw):
    """偽の描き手と、手・体・頼んだ物は通る偽の検品で Pro モードを流す。目の色と透けの検品の答えを差し替える。
    kw（ask など）は phases.draw にそのまま渡す"""
    said = []
    C = tp.hand_only_checks(bad_times=0)
    if request is not None:
        C.request = staticmethod(request)
    with mock.patch.object(phases, "THUMB_SHAPE", False), \
            mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
            mock.patch.object(pf, "eye_colors", lambda _im, _pts: dict(eye)), \
            mock.patch.object(pf, "see_through", lambda _im, _parts: dict(see)), \
            TemporaryDirectory() as d:
        got = phases.draw(tp.Painter(), prompt, 5, (64, 96), Path(d) / "k", checks=C, say=said.append, **kw)
    return got, said


def unverified_request(image, prompt):
    """頼んだ物は読めたが、タガーの知らない頼んだ物（glimmerwing）を検出器が無くて確かめられなかった検品"""
    return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
            "fictional": [], "unknown_unverified": ["glimmerwing"], "read": {}}


def fictional_and_unverified_request(image, prompt):
    """架空の物のうち 1 つ（moonfox）は検出器が探して見つからず、もう 1 つ（glimmerwing）は検出器が無くて確かめられなかった検品"""
    return {"readable": True, "missing": [], "extra": [], "people": [], "body": [],
            "fictional": ["moonfox"], "unknown_unverified": ["glimmerwing"], "read": {}}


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
        self.assertIn("仕上げ: 検品できませんでした（目の色: 目の点が瞳に乗っていません）", got["left"])
        self.assertIn("仕上げ: 検品できませんでした（透け: 脚の縁の両側を測れません）", got["left"])
        # 崩れが無いとは言わず、読めなかったことを利用者に知らせる
        self.assertTrue(any("読めませんでした（目の点が瞳に乗っていません）" in s for s in said), said)
        self.assertFalse(any("全部の工程" in s for s in said))

    def test_unread_eye_color_alone_is_left(self):
        """目の色だけが読めなかった回も、完成にしない（項目ごとに残す）"""
        got, _said = run(EYE_UNREAD, SEE_READ)
        self.assertFalse(got["complete"])
        self.assertEqual(got["left"], ["仕上げ: 検品できませんでした（目の色: 目の点が瞳に乗っていません）"])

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

    def test_unverified_beside_a_fictional_flaw_is_told_and_left(self):
        """同じ回に、描かれていない架空の物（崩れ）と、検出器が無くて確かめられなかった物が並んでも、
        確かめられなかった物を崩れの陰に落とさず、知らせと残った崩れの両方に出す。
        描かれていない架空の物はアタリで直しきれないので、アタリで止めて聞く。利用者が「このまま進む」を選んだ回で、仕上げまで見る"""
        got, said = run(EYE_READ, SEE_READ, request=fictional_and_unverified_request,
                        prompt="1girl, moonfox, glimmerwing", ask=lambda *a: phases.GO_ON)
        self.assertFalse(got["complete"])
        left = [f for f in got["left"] if "架空の物" in f]
        self.assertTrue(any("moonfox" in f for f in left), got["left"])
        self.assertTrue(any("glimmerwing" in f and "検出器が無く確かめられていません" in f for f in left), got["left"])
        finish = [s for s in said if s.startswith("「仕上げ」の検品")]
        self.assertTrue(any("glimmerwing" in s for s in finish), finish)


if __name__ == "__main__":
    unittest.main()
