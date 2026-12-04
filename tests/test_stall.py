"""回数ではなく進みで止める見張り（atelier/ai/stall.py）と、それを使う直しの流れが、
進んでいる間は止まらず、進みが止まれば必ず終わることを、偽の画家で確かめる。"""
import unittest

from atelier.ai.stall import Stall


def run(weights, patience=3):
    """重さの列を順に渡し、止まるまでに見た回の数を返す。列が尽きたら最後の重さを繰り返す（終わらない画家）"""
    w = Stall(patience)
    i = 0
    while True:
        x = weights[min(i, len(weights) - 1)]
        i += 1
        if not w.step(x):
            return i
        if i > 100000:
            raise AssertionError("止まりませんでした")


class StallTest(unittest.TestCase):
    def test_keeps_going_while_progressing(self):
        # 6 回を超えても、崩れが減り続ける間は止めない（前は FIX_ROUNDS = 6 で切っていた）
        self.assertEqual(run(list(range(20, -1, -1))), 21)

    def test_stops_when_same_flaws_repeat(self):
        # 同じ崩れが同じ重さで続く画家は、patience 回で止まる
        self.assertEqual(run([5]), 4)

    def test_oscillation_ends(self):
        # 下がっては戻る揺れを進みと数えない（一番軽い所より下がったときだけ数え直す）
        self.assertLess(run([5, 4, 5, 4, 5, 4]), 10)

    def test_unchanged_image_counts_as_stall(self):
        w = Stall(2)
        w.step(5)
        self.assertTrue(w.step(1, changed=False))
        self.assertFalse(w.step(0.5, changed=False))

    def test_tiny_drops_still_end(self):
        # わずかずつ下がる画家も、min_drop より小さい下がりは進みと数えないので終わる
        self.assertLess(run([10 - 0.01 * k for k in range(1000)]), 10)


class MendEndsTest(unittest.TestCase):
    """いつまでも同じ手の崩れを返す検品でも、工程の直しは進みの見張りで終わる。
    AI モード本体（engine の _fix_hands）の輪は tests/test_ai_mode_hand_mends.py が確かめ、
    ここでは工程（phases.draw）で確かめる。回数の上限ではなく、進みが止まったことで止まる"""

    def test_hand_mend_with_endless_flaw_terminates(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest import mock
        from atelier.ai import phase_tools as pt
        from atelier.ai import phases
        from tests.test_phases import HAND, Painter

        class C:
            @staticmethod
            def request(image, prompt):
                return {"readable": True, "missing": [], "extra": [], "people": [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                return {"readable": True, "bad": [], "avoid": []}

            @staticmethod
            def points(image):
                w, h = image.size
                return {"readable": True, "points": {"left_eye": (w * .45, h * .15), "right_eye": (w * .55, h * .15),
                        "nose": (w * .5, h * .18), "left_ear": (w * .4, h * .15), "right_ear": (w * .6, h * .15),
                        "left_shoulder": (w * .4, h * .27), "right_shoulder": (w * .6, h * .27)}}

            @staticmethod
            def pose(image):
                return {"readable": True, "bad": [], "map": image}

            @staticmethod
            def hands(image, prompt):
                return dict(HAND)   # いつまでも同じ崩れ

        painter = Painter()
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, "1girl", 5, (64, 96), Path(d) / "k", say=lambda m: None, checks=C)
        # ここに届くこと自体が、直しが終わる証拠。崩れは合格にせず、残った崩れとして返る
        self.assertFalse(got["complete"])
        self.assertTrue(any("手" in f for f in got["left"]), got["left"])
        redraws = [x for x in painter.log if x[0] == "redraw"]
        self.assertTrue(redraws)              # 直しは試みた
        self.assertLess(len(redraws), 100)    # 見張りで止まる（無制限には回らない）


if __name__ == "__main__":
    unittest.main()
