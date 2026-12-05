"""AI モード（1 つの模型で一発に描く Studio.draw）の合否に、手・足・顔の検品と、ぼかし・色だけの検品が入ること。

指（手・足）は毎回数え、読めない手・足・顔と検品できなかった絵は「崩れが無い」ではなく崩れとして扱い、
通らないまま「出来た」として渡さない（CLAUDE.md の「ユーザーの決めたこと」）。描けない所をぼかしや色だけで
ごまかした絵も崩れとして扱い、完成として渡さない。AI モードは一発なので、崩れが残っても描き直しはしない。
前は手・足・顔の検品が保存のあとに 1 回走るだけで合否に入らず、6 本指の絵とぼかしだけの絵が passed=True で保存され、
担当編集者が「仕上げ — 通った絵を保存して渡す」と知らせていた。
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import ImageFilter

from atelier.ai import engine, finishers
from atelier.ai.engine import Studio
from tests.test_draw import FakePainter, FakeWords

SIX = "手 1: 指が多い（親指の外に 5 本。4 本のはず）"
BLUR = "絵になっていない: 線と形が無い（色を塗っただけ・ぼかしだけ）"
CLEAN_HANDS = {"readable": True, "bad": [], "hands": [{"box": [0, 0, 4, 4], "bad": [], "seen": True}], "feet": [], "faces": []}


class BlurPainter(FakePainter):
    """線と塗りのある絵を、強くぼかして返す偽の模型（描けない所をぼかしでごまかした絵）"""

    def paint(self, prompt, seed, on_step=None, **kw):
        from tests.test_director import good_picture
        self.calls.append((prompt, seed))
        if on_step:
            on_step(1, 1)
        return good_picture().filter(ImageFilter.GaussianBlur(12))


class AiModePassRuleTest(unittest.TestCase):
    def setUp(self):
        engine.STOP.clear()   # 前の試験が止める旗を残していても、描く前に止まらないようにする
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": home.name})   # 記録をリポジトリの .cache に書かない
        env.start()
        self.addCleanup(env.stop)

    def draw(self, hand_res, slack_bad=(), painter=None, real_slack=False):
        """頼んだ物と体の検品は崩れなしにして、手・足・顔の検品とぼかしの検品だけを変えて 1 枚描く"""
        painter = painter or FakePainter()
        said, learned = [], []
        with tempfile.TemporaryDirectory() as d:
            studio = Studio(FakeWords(), painter, Path(d))
            studio.way = "one"
            patches = [
                mock.patch("atelier.qc.request_check.check",
                           return_value={"readable": True, "missing": [], "extra": [], "people": [], "body": [], "read": {}}),
                mock.patch("atelier.qc.request_check.summary", return_value="検品: 頼んだ物はすべて描かれていました"),
                mock.patch("atelier.qc.sanity.check", return_value={"readable": True, "bad": [], "avoid": []}),
                mock.patch("atelier.qc.sanity.summary", return_value="体: 崩れなし"),
                mock.patch("atelier.words.learning.record", side_effect=lambda *a, **k: learned.append(a)),
            ]
            if not real_slack:
                patches.append(mock.patch("atelier.ai.director.slack", return_value={"bad": list(slack_bad)}))
            hand = mock.patch("atelier.qc.hand_check.check", return_value=hand_res)
            for p in patches:
                p.start()
            hc = hand.start()
            try:
                _prompt, path = studio.draw("a girl", 1, on_status=said.append)
            finally:
                hand.stop()
                for p in reversed(patches):
                    p.stop()
            meta = finishers.sidecar(path)
        return {"meta": meta, "said": said, "learned": learned, "hand_calls": hc.call_count,
                "paints": len(painter.calls), "last_check": studio.last_check}

    def assert_not_passed(self, got, flaw):
        meta, said = got["meta"], got["said"]
        self.assertFalse(meta["passed"], "崩れの残った絵が合格で保存された")
        self.assertIn(flaw, meta["redraws"][0]["bad"], "崩れが残った崩れとして記録されていない")
        self.assertTrue(any("（途中）" in s for s in said), "通らなかった絵に「途中」と知らせていない")
        self.assertFalse(any("通った絵を保存して渡す" in s for s in said), "通らなかった絵を「通った絵」と知らせた")
        self.assertTrue(got["learned"] and got["learned"][-1][5] is False, "学びの記録に合格として渡した")
        self.assertEqual(got["paints"], 1, "AI モードは一発。崩れがあっても描き直さない")

    def test_six_fingers_are_counted_in_the_verdict(self):
        """指を数えた結果（6 本指）は合否に入り、その絵を通った絵にしない"""
        got = self.draw({"readable": True, "bad": [SIX], "hands": [{"box": [0, 0, 4, 4], "bad": ["指が多い"], "seen": True}],
                         "feet": [], "faces": []})
        self.assert_not_passed(got, SIX)
        self.assertEqual(got["hand_calls"], 1, "同じ絵の手を 2 度測った（描く流れで測った結果を、保存のあとの検品でも使う）")
        self.assertIn(SIX, got["last_check"]["bad"], "検品の記録（check.json）に手の崩れが残っていない")

    def test_unreadable_hand_is_a_flaw(self):
        """形の読めない手は「崩れが無い」ではなく崩れ"""
        unread = "手 1: 手の形が読めない（指がくっついたか、ぼやけている）"
        got = self.draw({"readable": False, "bad": [unread], "hands": [], "feet": [], "faces": []})
        self.assert_not_passed(got, unread)

    def test_unchecked_hands_do_not_pass(self):
        """手・足・顔を検品できなかった絵（部品が無い、手を読めなかった）は、通ったことにしない"""
        for name, res in {"部品が無い": {"readable": False, "bad": [], "hands": [], "reason": "検品の部品がありません（試験）"},
                          "手を読めなかった": {"readable": False, "bad": [], "hands": [], "feet": [], "faces": []}}.items():
            with self.subTest(name):
                got = self.draw(res)
                self.assertFalse(got["meta"]["passed"], "検品できなかった絵が合格で保存された")
                self.assertTrue(any("検品できなかった" in s and "（途中）" in s for s in got["said"]))
                self.assertFalse(any("通った絵を保存して渡す" in s for s in got["said"]))
                self.assertIs(got["learned"][-1][5], False)

    def test_blur_only_picture_is_a_flaw(self):
        """担当編集者が「ぼかしだけ・色を塗っただけ」と見た絵は崩れとして扱い、完成として渡さない"""
        got = self.draw(CLEAN_HANDS, slack_bad=[BLUR])
        self.assert_not_passed(got, BLUR)

    def test_real_blur_check_on_blurred_picture(self):
        """偽の検品ではなく本物の担当編集者の検品に、ぼかしただけの絵を渡しても通った絵にしない"""
        got = self.draw(CLEAN_HANDS, painter=BlurPainter(), real_slack=True)
        self.assert_not_passed(got, BLUR)

    def test_clean_picture_still_passes(self):
        """頼んだ物・体・手・足・顔・ぼかしのどれにも崩れが無い絵は、今までどおり通った絵として保存する"""
        got = self.draw(CLEAN_HANDS)
        self.assertTrue(got["meta"]["passed"])
        self.assertEqual(got["meta"]["redraws"][0]["bad"], [])
        self.assertFalse(any("（途中）" in s for s in got["said"]))
        self.assertIn("担当編集者: 仕上げ — 保存しました", got["said"])
        self.assertIs(got["learned"][-1][5], True)
        self.assertEqual(got["hand_calls"], 1)


class OmakaseBlurTest(unittest.TestCase):
    """おまかせ（AI モードの既定の模型選び）の検品も、ぼかしただけの絵を崩れとして数える"""

    def test_blurred_picture_is_counted(self):
        from tests.test_director import good_picture
        from atelier.ai import omakase
        from atelier.qc import hand_check, original_qc, request_check, sanity
        im = good_picture().filter(ImageFilter.GaussianBlur(12))
        with mock.patch.object(hand_check, "check", return_value={"readable": True, "bad": []}), \
                mock.patch.object(hand_check, "bad_regions", return_value=[]), \
                mock.patch.object(hand_check, "detail_regions", return_value=[]), \
                mock.patch.object(request_check, "check", return_value={"readable": True, "missing": [], "people": []}), \
                mock.patch.object(original_qc, "check", return_value={"readable": True, "measured": True, "bad": [], "regions": [], "notes": []}), \
                mock.patch.object(sanity, "check", return_value={"readable": True, "bad": [], "avoid": []}):
            res = omakase._default_check(im, "1girl")
            clean = omakase._default_check(good_picture(), "1girl")
        self.assertIn(BLUR, res["bad"])
        self.assertEqual(clean["bad"], [], "線と塗りのある絵まで崩れにした")


if __name__ == "__main__":
    unittest.main()
