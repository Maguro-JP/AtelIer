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


class AtariBackWatchTest(unittest.TestCase):
    def test_atari_back_watch_weighs_all_shape_flaws_of_the_atari(self):
        """アタリからサムネイルへ戻る見張りには、そのアタリの形・数の崩れ全部の数を渡す。前は戻ると決めた 1 項目の崩れの数を
        渡していたので、崩れの合計が 2 件のまま変わらなくても、戻る項目が「頼んだ物（2 件）」から「人数（1 件）」に替わっただけで
        進んだと数え、ATARI_BACK_PATIENCE 回より多く行き来した。
        土台 3 枚目まで: 描かれていない物が 2 つ。4 枚目から: 描かれていない物が 1 つと人数の違い。どちらも形・数の崩れは 2 件"""
        painter = fb.SeedPainter()
        C = fb.checks_with(painter, set())

        def request(image, prompt):
            k = len(fb.scratch_paints(painter)) - 1
            if k < 3:
                return {"readable": True, "missing": ["hat", "bag"], "extra": [], "people": [], "body": []}
            return {"readable": True, "missing": ["hat"], "extra": [], "people": ["2"], "body": []}
        C.request = staticmethod(request)
        got, said = fb.BrokenBaseTest().draw(painter, C)
        backs = [s for s in said if "アタリからサムネイルへ戻るのは" in s]
        self.assertEqual(len(backs), phases.ATARI_BACK_PATIENCE, backs)
        gave_up = [s for s in said if "サムネイルと土台から" in s and "描き直しても崩れが減らなくなった" in s]
        self.assertTrue(gave_up, said)
        for s in gave_up:   # 言った回数は、実際にアタリから戻った回数と同じ
            self.assertIn(f"サムネイルと土台から {len(backs)} 回描き直しても", s)
        self.assertFalse(got["complete"])


if __name__ == "__main__":
    unittest.main()
