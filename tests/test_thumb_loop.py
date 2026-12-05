"""サムネイルとアタリの段で、同じ所を回り続けない（土台・サムネイルを描き直さず、アタリからも戻らない）こと。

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
    def test_unasked_thing_drawn_on_every_thumb_is_counted_and_the_drawing_ends(self):
        """手・足・顔の崩れの無い土台に、種を替えても同じ頼んでいない物（bag）が描かれ続けても、通したことにはしない
        （2026-12-02 の決定: 描かれ続けた物も崩れとして数える）。描き直さずに描画は終わり、
        bag は残った崩れとして出る（未完成）。サムネイルとアタリの間を行き来しない"""
        painter = fb.SeedPainter()
        C = fb.checks_with(painter, set())
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": ["bag"],
                                                         "people": [], "body": []})
        got, said = fb.BrokenBaseTest().draw(painter, C)
        self.assertFalse([s for s in said if "一緒に描かれる物として通します" in s], said)
        self.assertFalse([s for s in said if "アタリからサムネイルへ戻る" in s], said)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)
        self.assertFalse(got["complete"])
        self.assertTrue(any("bag" in f for f in got["left"]), got["left"])


class HopelessRequestCheckTest(unittest.TestCase):
    def test_request_check_without_parts_does_not_redraw_thumbs(self):
        """頼んだ物の検品が部品を持たず「部品がありません」と読めないとき、絵を替えても読めるようにはならない。
        サムネイルを描き直さず、1 枚目のままアタリで測る物に入れる。前は例外で落ちた検品だけを「読めない訳がある」と
        数えていたので、部品が無いと返す検品ではサムネイルを見張りが止めるまで 3 枚描いていた"""
        painter = fb.SeedPainter()
        C = fb.checks_with(painter, set())
        C.request = staticmethod(lambda image, prompt: {"readable": False, "missing": [], "extra": [],
                                                         "reason": "頼んだ物の検品の部品がありません（tagger）"})
        got, said = fb.BrokenBaseTest().draw(painter, C)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)
        self.assertFalse([s for s in said if "サムネイルを描き直します" in s], said)
        self.assertTrue(any("部品が無くて読めていません" in s for s in said), said)
        self.assertFalse(got["complete"])   # 読めない検品は通ったことにしない

    def test_hand_check_without_parts_does_not_redraw_the_base(self):
        """手の検品が部品を持たず、例外ではなく「検品の部品がありません」と返すとき（手の模型の無い PC）、
        土台を描き直さない。前は例外で落ちたときだけを検品の故障と数え、返された訳は「手・足・顔を検品できませんでした」
        という絵の崩れにして、サムネイル 1 枚ごとに土台を見張りが止めるまで描き直していた"""
        painter = fb.SeedPainter()
        C = fb.checks_with(painter, set())
        C.hands = staticmethod(lambda image, prompt: {"readable": False, "bad": [], "hands": [],
                                                       "reason": "検品の部品がありません（mediapipe）"})
        got, said = fb.BrokenBaseTest().draw(painter, C)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)
        self.assertFalse([s for s in said if "土台を描き直しています" in s], said)
        self.assertTrue(any("土台の手・足・顔を検品できませんでした（検品の部品がありません" in s for s in said), said)


class AtariShapeFlawsTest(unittest.TestCase):
    def test_atari_shape_flaws_are_left_without_going_back(self):
        """アタリの形・数の崩れ（描かれていない物と人数の違い）が直らなくても、サムネイルと土台へ戻って描き直さない。
        残った崩れとして未完成で出し、工程は最後まで進む。前は戻る項目が替わるたびに行き来を続けた"""
        painter = fb.SeedPainter()
        C = fb.checks_with(painter, set())
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": ["hat"], "extra": [], "people": ["2"], "body": []})
        got, said = fb.BrokenBaseTest().draw(painter, C)
        self.assertFalse([s for s in said if "サムネイルへ戻る" in s or "サムネイルを描き直します" in s], said)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)
        self.assertFalse(got["complete"])
        self.assertTrue(any("hat" in f for f in got["left"]), got["left"])
        self.assertEqual(len(got["phases"]), len(phases.PHASES))


if __name__ == "__main__":
    unittest.main()
