"""サムネイルとアタリの段で、同じ所を回り続けない・進みが数えられること。

偽の描き手は種ごとに違う土台を描き（tests/test_finish_base.py の SeedPainter）、偽の検品は同じ絵には同じ答えを返す。
白紙から描くのはサムネイルの 1 回だけで、崩れはアタリで土台の囲みの中を直す。どの試験も、白紙から描いた回数で、回った回数を数える"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import thinker  # noqa: E402
from tests import test_finish_base as fb  # noqa: E402

BAG = (slice(60, 80), slice(25, 39))   # 部位分けで鞄（16）と読む所（人物の体の中）
BAG_AT = (30, 70)


def seg_of(image):
    """偽の部位分け: 人物の所は上着（4）、その中の一部が鞄（16）"""
    w, h = image.size
    m = np.zeros((h, w), np.uint8)
    m[int(h * 0.25):int(h * 0.95), int(w * 0.35):int(w * 0.65)] = 4
    m[int(h * 0.05):int(h * 0.25), int(w * 0.38):int(w * 0.62)] = 11
    m[BAG] = 16
    return m


class UnaskedThingTest(unittest.TestCase):
    def draw_with(self, thing, label):
        painter = fb.SeedPainter()
        C = fb.hand_checks(painter)
        C.hands = staticmethod(lambda image, prompt: dict(fb.tp.CLEAN_HAND))   # 手は崩れていない（頼んでいない物だけを見る）

        def request(image, prompt):
            first = painter.first
            there = first is not None and image.size == first.size and not pt.line_like(image) \
                and image.convert("RGB").getpixel(BAG_AT) == first.convert("RGB").getpixel(BAG_AT)
            return {"readable": True, "missing": [], "extra": [thing] if there else [], "people": [], "body": []}
        C.request = staticmethod(request)
        with mock.patch.object(pt, "parts", seg_of), \
                mock.patch.object(thinker, "pick_label", lambda prompt, t, labels, model="auto": label):
            got, said = fb.FixBaseInPlaceTest().draw(painter, C)
        return painter, got, said

    def test_unasked_bag_is_fixed_inside_its_part(self):
        """頼んでいない鞄は、部位分けの鞄の札の画素を広げた囲みの中だけで直る（種を替えて土台を描き直さない）。
        前は種を替えても描かれ続けた物を「頼みと一緒に描かれる物」として通し、直さずに残していた"""
        painter, got, said = self.draw_with("bag", 16)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)
        edits = [e for e in got["edits"] if e["item"] == "頼んでいない物"]
        self.assertEqual(len(edits), 1, got["edits"])
        x0, y0, x1, y1 = edits[0]["box"]
        self.assertTrue(x0 >= BAG[1].start - 11 and x1 <= BAG[1].stop + 11 and y0 >= BAG[0].start - 11 and y1 <= BAG[0].stop + 11,
                        edits[0]["box"])
        self.assertTrue(got["complete"], got["left"])

    def test_unasked_thing_on_clothes_is_not_erased(self):
        """服の札（上着）に当たる頼んでいない物は消さない（消すと体が出て物が変わる）。手の無い崩れとしてアタリで止めて聞く"""
        painter, got, said = self.draw_with("jacket", 4)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)
        self.assertFalse([e for e in got["edits"] if e["item"] == "頼んでいない物"], got["edits"])
        self.assertFalse([r for r in painter.redraws], [r[0] for r in painter.redraws])
        self.assertEqual((got["asked"] or {}).get("phase"), "アタリ")
        self.assertTrue(any("jacket" in f for f in got["asked"]["left"]), got["asked"])


class HopelessRequestCheckTest(unittest.TestCase):
    def test_request_check_without_parts_does_not_redraw_thumbs(self):
        """頼んだ物の検品が部品を持たず「部品がありません」と読めないとき、絵を替えても読めるようにはならない。
        サムネイルを描き直さず、1 枚目のままアタリで測る物に入れる"""
        painter = fb.SeedPainter()
        C = fb.hand_checks(painter)
        C.request = staticmethod(lambda image, prompt: {"readable": False, "missing": [], "extra": [],
                                                         "reason": "頼んだ物の検品の部品がありません（tagger）"})
        got, said = fb.FixBaseInPlaceTest().draw(painter, C)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)
        self.assertFalse([s for s in said if "サムネイルを描き直します" in s], said)
        self.assertTrue(any("部品が無くて読めていません" in s for s in said), said)
        self.assertFalse(got["complete"])   # 読めない検品は通ったことにしない

    def test_hand_check_without_parts_does_not_redraw_the_base(self):
        """手の検品が部品を持たず、例外ではなく「検品の部品がありません」と返すとき（手の模型の無い PC）、
        土台を描き直さず、囲みの直しもしない（絵を直しても読めない）。未検品として残す"""
        painter = fb.SeedPainter()
        C = fb.hand_checks(painter)
        C.hands = staticmethod(lambda image, prompt: {"readable": False, "bad": [], "hands": [],
                                                       "reason": "検品の部品がありません（mediapipe）"})
        got, said = fb.FixBaseInPlaceTest().draw(painter, C)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)
        self.assertFalse(painter.redraws, [r[0] for r in painter.redraws])
        self.assertTrue(any("検品の部品がありません（mediapipe）" in s and "絵を直しても直らない" in s for s in said), said)
        self.assertFalse(got["complete"])


class AtariNoBackTest(unittest.TestCase):
    def test_shape_flaws_that_do_not_go_away_do_not_go_back_to_thumbs(self):
        """アタリで直りきらない形・数の崩れがあっても、サムネイルと土台へ戻って種を替えて描き直さない（くじの引き直しにしない）。
        前はアタリからサムネイルへ戻る見張り（ATARI_BACK_PATIENCE）が止めるまで土台を描き直していた。
        今は白紙から描くのはサムネイルの 1 回だけで、手を全部試しても直らなければアタリで止めて聞き、残った崩れを渡す。
        どの土台にも描かれていない物が 2 つあり、人数も違う（形・数の崩れが減らない）"""
        painter = fb.SeedPainter()
        C = fb.hand_checks(painter)
        C.hands = staticmethod(lambda image, prompt: dict(fb.tp.CLEAN_HAND))
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": ["hat", "bag"], "extra": [],
                                                         "people": ["2"], "body": []})
        got, said = fb.FixBaseInPlaceTest().draw(painter, C)
        self.assertEqual(len(fb.scratch_paints(painter)), 1, painter.log)   # 白紙から描いたのはサムネイルの 1 回だけ
        self.assertFalse([s for s in said if "サムネイルへ戻る" in s or "サムネイルと土台から描き直します" in s], said)
        self.assertFalse(got["complete"])
        self.assertEqual((got["asked"] or {}).get("phase"), "アタリ", got.get("asked"))
        self.assertTrue(any("hat" in f for f in got["asked"]["left"]), got["asked"])


if __name__ == "__main__":
    unittest.main()
