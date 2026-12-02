"""サムネイルとアタリの段で、同じ所を回り続けない・進みが数えられること。

偽の描き手は種ごとに違う土台を描き（tests/test_finish_base.py の SeedPainter）、偽の検品は同じ絵には同じ答えを返す。
どの試験も、描き直した土台の枚数（白紙から描いた回数）で、回った回数を数える"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from tests import test_finish_base as fb  # noqa: E402


class UnaskedThingAcrossThumbsTest(unittest.TestCase):
    def test_unasked_thing_drawn_on_every_thumb_is_let_through(self):
        """手・足・顔の崩れの無い土台に、種を替えても同じ頼んでいない物（bag）が描かれ続けるとき、
        EXTRA_SAME_MOST 枚で頼みと一緒に描かれる物として通し、サムネイルとアタリを行き来し続けない。
        前は数える所が土台の手の描き直し（sound_base）の中だけで、手が崩れていない土台では数えず、
        サムネイルを 3 枚、アタリから 2 回戻って 5 枚描き、最後は「頼んでいない: bag」で未完成になった"""
        painter = fb.SeedPainter()
        C = fb.checks_with(painter, set())
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": ["bag"],
                                                         "people": [], "body": []})
        got, said = fb.BrokenBaseTest().draw(painter, C)
        self.assertEqual(len(fb.scratch_paints(painter)), phases.EXTRA_SAME_MOST, painter.log)
        self.assertTrue(any("「bag」は種を替えても" in s and "一緒に描かれる物として通します" in s for s in said), said)
        self.assertFalse([s for s in said if "アタリからサムネイルへ戻る" in s], said)
        self.assertTrue(got["complete"], got["left"])


if __name__ == "__main__":
    unittest.main()
