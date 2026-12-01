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


class FakeHands:
    """いつまでも同じ崩れを返す検品"""
    def __init__(self):
        self.calls = 0

    def check(self, image, asked=""):
        self.calls += 1
        return {"bad": ["指が 6 本"], "readable": True}

    @staticmethod
    def bad_regions(res):
        return [((0, 0, 8, 8), "hand")]

    @staticmethod
    def detail_regions(res):
        return []


class FixHandsEndsTest(unittest.TestCase):
    def test_fix_hands_with_endless_flaw_terminates(self):
        from unittest import mock
        from PIL import Image
        from atelier.ai import engine
        from atelier.qc import hand_check
        from atelier.ai import phase_tools

        class Painter:
            model, stop, redraws = "x", False, 0

            def redraw(self, prompt, seed, image, mask, strength=0.5):
                self.redraws += 1
                return image

        studio = engine.Studio.__new__(engine.Studio)
        studio.painter = Painter()
        fake = FakeHands()
        img = Image.new("RGB", (16, 16))
        with mock.patch.object(hand_check, "check", fake.check), \
                mock.patch.object(hand_check, "bad_regions", fake.bad_regions), \
                mock.patch.object(hand_check, "detail_regions", fake.detail_regions), \
                mock.patch.object(phase_tools, "on_subject_regions", lambda im, r: r), \
                mock.patch("atelier.models.catalog.family", lambda f: type("F", (), {"inpaint": True})()), \
                mock.patch("atelier.models.catalog.image_model", lambda m: type("M", (), {"family": "sdxl"})()), \
                mock.patch.dict("os.environ", {"ATELIER_CHECK": "on"}):   # 試験の流し役（scripts/run_tests.py）は検品を切って流すので、ここだけ戻す
            studio._fix_hands(img, "1girl", 1, lambda m: None)
        # 崩れが減らないので、STALL 回の直しのあとに止まる（回数の上限ではなく、進みが止まったことで止まる）
        self.assertEqual(studio.painter.redraws, engine.Studio.STALL)


if __name__ == "__main__":
    unittest.main()
