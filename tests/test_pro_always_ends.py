"""Pro は、検品がどう揺れても必ず描き終える（atelier/ai/phases.py の again・recover_phase・queue_fix）。

仕上げの無限ループは、終わる条件を「崩れが前と同じ」で見ていたために、直すたびに別の形で戻ってきた。本物の絵の検品は、
同じ絵でも数字が揺れ、見つける物が入れ替わり、読めたり読めなかったりする。前の試験は、毎回まったく同じ答えを返す偽の検品
だけだったので見逃した。同じ絵の検品は覚えた答えを使い回すので、ここでは回るたびに絵も 1 画素だけ変える（本物の直しと同じく、
絵が変わるたびに検品が新しい答えを返す）。揺れ方を替えて最後まで流し、止めのボタンを押さずに終わること、直っていない崩れを
隠さないことを見る。直しの工程や戻る経路を足すときは、その経路の崩れの揺れ方をここに足す"""
import random
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from atelier.ai import phase_dirt, phases, phase_tools as pt
from atelier.files import pause_keep
from tests.test_phase_tools import CLEAN_HAND, Clean, Rec

MOST_ROUNDS = 12   # 終わらないときに試験を止めるためだけの、仕上げを足した回数。届いたら「止める」を押し、試験は落ちる（描く側の上限ではない）


class ProAlwaysEndsTest(TestCase):
    def finish(self, key, request=None, line=None, hands=None):
        """検品の答えを、呼んだ回数 k の関数で替えて Pro を最後まで流し、(返り値, 知らせ) を返す"""
        calls = {"request": 0, "line": 0, "hands": 0}

        def count(name):
            calls[name] += 1
            return calls[name]

        class Checks(Clean):
            @staticmethod
            def request(image, prompt):
                return request(count("request")) if request else Clean.request(image, prompt)

            @staticmethod
            def hands(image, prompt):
                return hands(count("hands")) if hands else dict(CLEAN_HAND)

        painter = Rec()
        painter.stop = False
        said, rounds, moved = [], [], [0]

        def say(message):
            said.append(message)
            if "直しの工程を足して続けます" in message:
                rounds.append(message)
                painter.stop = len(rounds) >= MOST_ROUNDS

        def restore(_line, after):
            moved[0] += 1
            out = after.copy()
            out.putpixel((0, 0), (moved[0] % 251, 19, 131))
            return out, 1

        patches = [patch.object(pt, "restore_missing_lines", side_effect=restore),
                   patch.object(phase_dirt, "admit", side_effect=lambda _before, after, **_: (after, [], {}))]
        # 線の途切れを残しておくと、回るたびに途切れの引き直し（restore）が絵を変え、ほかの検品も測り直される
        line = line or (lambda _k: {"readable": True, "gap": .9, "max_gap": .9})
        patches.append(patch.object(pt, "lines", side_effect=lambda _im: line(count("line"))))
        with TemporaryDirectory() as work, patch.object(pause_keep, "ROOT", Path(work) / "paused"):
            for p in patches:
                p.start()
            try:
                got = phases.draw(painter, "1girl, manga, red scarf", 7, (64, 96), Path(work) / "work", say=say,
                                  checks=Checks, prefer_quality=True, pause_key=key)
            except Exception as e:   # noqa: BLE001  止めのボタンで止まったかを、例外の名前で見る
                if type(e).__name__ != "Stopped":
                    raise
                self.fail(f"描き終えずに直しを続けた（{len(rounds)} 回）: {rounds[-3:]}")
            finally:
                for p in patches:
                    p.stop()
        self.assertIsNotNone(got["image"])
        self.assertGreaterEqual(len(rounds), 1, "仕上げへ戻る道を 1 度も通っていない（試験の組み立て）")
        return got, said

    @staticmethod
    def missing(*names):
        return {"readable": True, "missing": list(names), "extra": [], "read": {}}

    def test_two_flaws_take_turns(self):
        """1 つの崩れが消えると別の崩れが出て、交互に続く"""
        self.finish("turns", request=lambda k: self.missing("scarf" if k % 2 else "girl"))

    def test_a_new_name_every_time(self):
        """見つける物の名前が毎回違う（崩れの文が 2 度と同じにならない）"""
        got, _said = self.finish("names", request=lambda k: self.missing(f"thing{chr(97 + k % 26)}{chr(97 + k // 26 % 26)}"))
        self.assertFalse(got["complete"])

    def test_the_number_of_flaws_goes_up_and_down(self):
        """崩れの数が増えたり減ったりする（減った回を、いつまでも進みに数えない）"""
        names = ["scarf", "girl", "hat", "bag"]
        got, _said = self.finish("waves", request=lambda k: self.missing(*names[:random.Random(k).randint(1, 4)]))
        self.assertFalse(got["complete"])

    def test_a_check_that_reads_only_sometimes(self):
        """検品が、読めたり読めなかったりする"""
        self.finish("blink", request=lambda k: self.missing("scarf") if k % 2 else {"readable": False, "reason": "試験"},
                    hands=lambda k: dict(CLEAN_HAND) if k % 3 else {"readable": False, "reason": "試験"})

    def test_a_line_gap_that_jumps(self):
        """線の途切れが、測るたびに大きく跳ねる"""
        def jump(k):
            v = round(random.Random(k).uniform(.3, .9), 3)
            return {"readable": True, "gap": v, "max_gap": v}

        got, _said = self.finish("jump", line=jump)
        self.assertFalse(got["complete"])
        self.assertTrue(got["left"])
