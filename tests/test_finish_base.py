"""土台（頼みの言葉そのままの一発の絵）は 1 回だけ描く。手・足・顔が崩れていたら知らせて、描き直さずに先へ進む。

種を替えて土台を描き直す輪は、崩れの減らない頼みで土台とラフ画を何枚も描き、本物の模型で 1 枚を 42 分から
208〜284 分に延ばした（docs/knowledge/tech/pro-time-restore.md）。土台の崩れはアタリで確かめる物に入れて囲みで直しにいき、
直りきらなければ残った崩れとして未完成で出す。偽の描き手は種ごとに違う絵を描き、偽の検品は「どの種で描いた土台か」で
手の崩れを決める（本物の検品と同じく、同じ絵には同じ答えを返す）"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai.engine import Stopped  # noqa: E402
from tests import test_phases as tp  # noqa: E402

PROMPT = "1girl, red scarf"
SEED = 5


class SeedPainter(tp.Painter):
    """ゼロから描いた絵（土台）が種ごとに違う描き手。どの種の土台かを覚えておき、偽の検品がそれで手の崩れを決める"""

    def __init__(self):
        super().__init__()
        self.base_seed = None
        self.prompts = []

    def paint(self, prompt, seed, on_step=None, **kw):
        scratch = kw.get("base") is None
        if scratch:
            self.base_seed = seed
            self.prompts.append(prompt)
        im = super().paint(prompt, seed, on_step=on_step, **kw)
        if scratch:
            # 種ごとに必ず違う絵にする（元の偽物は、土台の描き直しの種では同じ絵を返す）
            im.putpixel((0, 0), (seed % 251, (seed // 251) % 251, 7))
        return im


def checks_with(painter, bad_seeds, hand=None, calls=None):
    """手の検品だけが、崩れた種の土台（とその土台から作った絵）で崩れを返す検品"""
    C = tp.hand_only_checks(bad_times=0)

    def hands(image, prompt):
        if calls is not None:
            calls.append(painter.base_seed)
        return dict(hand or tp.HAND) if painter.base_seed in bad_seeds else dict(tp.CLEAN_HAND)
    C.hands = staticmethod(hands)
    return C


def scratch_paints(painter):
    return [x for x in painter.log if x[0] == "paint" and not x[3]]


class BrokenBaseTest(unittest.TestCase):
    def draw(self, painter, C, prompt=PROMPT):
        said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(painter, prompt, SEED, (64, 96), Path(d) / "k", checks=C, say=said.append)
        return got, said

    def test_broken_base_is_drawn_once_reported_and_mended_in_atari(self):
        """崩れた土台は描き直さない。崩れを知らせ、アタリで手の直しを試し、直りきらなければ残った崩れとして未完成で出す"""
        painter = SeedPainter()
        got, said = self.draw(painter, checks_with(painter, {SEED}))
        seeds = [x[1] for x in scratch_paints(painter)]
        self.assertEqual(seeds, [SEED], painter.log)   # 土台は 1 枚だけ
        self.assertTrue(any("土台に崩れがあります（手 1: 指が 6 本" in s for s in said), said)
        self.assertFalse([s for s in said if "土台を描き直しています" in s], said)
        self.assertEqual(got["phases"][1]["numbers"]["picked"], SEED)
        self.assertTrue([f for f in got["base"]["flaws"] if "指" in f], got["base"])
        self.assertTrue([m for r in got["history"] for m in r.get("mends", []) if m["item"] == "手" and m["phase"] == "アタリ"])
        self.assertFalse(got["complete"])   # この検品では手が直らないので、黙って完成にしない
        self.assertTrue(any("指が 6 本" in f for f in got["left"]), got["left"])

    def test_unasked_thing_drawn_every_time_is_counted_and_still_moves_on(self):
        """種を替えても描かれ続ける頼んでいない物は、通したことにせず崩れとして数え続ける。
        土台では手・足・顔だけを見て（#106）、頼んだ物はラフ画以降の検品が数える。先へ進めるのは
        数え落としではなく、各段の見張りが「減らなくなったら一番良い物で進む」役目。
        前は 2 枚続けて描かれた物を通し、その回の全工程と最終の確かめでも数えなくなっていた（検品のすり抜け）"""
        painter = SeedPainter()
        painter.avoid = "text"
        C = checks_with(painter, set())
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": ["skirt"], "people": [], "body": []})
        got, said = self.draw(painter, C)
        self.assertIn("頼んでいない: skirt", got["base"]["flaws"])   # 土台の記録にも崩れとして残る
        self.assertTrue(any("頼んでいない: skirt" in f for f in got["left"]), got["left"])   # 最後まで数え続け、残った崩れに残る
        self.assertFalse([x for x in said if "として通します" in x], said)   # 通したことにする知らせは出ない
        self.assertEqual(set(painter.prompts), {PROMPT})   # 頼みの言葉は変えない

    def test_unjudged_unasked_thing_is_counted_not_passed(self):
        """頼みの一部かを思考の模型が判断できなかった物（judged が False）も、突き合わせのまま崩れとして数える。
        判断できなかったことを理由に通すと、判断の模型が落ちた回は頼んでいない物が検品をすり抜ける"""
        painter = SeedPainter()
        C = checks_with(painter, set())
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": ["skirt"], "judged": False,
                                                         "people": [], "body": []})
        got, said = self.draw(painter, C)
        self.assertIn("頼んでいない: skirt", got["base"]["flaws"])
        self.assertTrue(any("頼んでいない: skirt" in f for f in got["left"]), got["left"])
        self.assertFalse([x for x in said if "として通します" in x], said)
        self.assertFalse(any(step.get("kind") == "mend" and "頼んでいない: skirt" in step.get("flaws", [])
                             for step in got["plan"]))
        self.assertEqual(phases._extra({"readable": True, "extra": ["skirt"], "judged": False}), ["頼んでいない: skirt"])
        self.assertEqual(phases._extra({"readable": True, "extra": ["skirt", "bag"]}), ["頼んでいない: skirt", "頼んでいない: bag"])

    def test_base_that_never_gets_better_is_not_redrawn(self):
        """どの種でも崩れる土台でも、描き直さずに 1 枚で先へ進み、最後まで終わる"""
        painter = SeedPainter()
        C = checks_with(painter, {SEED + k * 7919 for k in range(1000)})   # 何枚描いても崩れている
        got, said = self.draw(painter, C)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertEqual(len(got["phases"]), len(phases.PHASES))   # 工程は最後まで進む
        self.assertFalse(got["complete"])

    def test_words_are_not_changed_by_the_redraw(self):
        painter = SeedPainter()
        self.draw(painter, checks_with(painter, {SEED}))
        self.assertEqual(len(painter.prompts), 1)
        self.assertEqual(set(painter.prompts), {PROMPT})   # 頼みの言葉そのまま。直しの言葉も足さない

    def test_stop_ends_the_drawing(self):
        """崩れの残る回でも、利用者が止めたら止まり、止めたあとは 1 枚も描かない"""
        painter = SeedPainter()
        C = checks_with(painter, {SEED + k * 7919 for k in range(1000)})   # 何枚描いても崩れている
        orig = C.hands
        seen = []

        def hands(image, prompt):
            seen.append(1)
            if len(seen) >= 3:
                painter.stop = True   # 3 枚目を確かめた所で、利用者が止める
            return orig(image, prompt)
        C.hands = staticmethod(hands)
        with TemporaryDirectory() as d:
            with self.assertRaises(Stopped):
                phases.draw(painter, PROMPT, SEED, (64, 96), Path(d) / "k", checks=C)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)   # 止めたあとは 1 枚も描かない

    def test_broken_base_keeps_steps(self):
        """土台が崩れていても、描く工程の数は増やさない（増やすと崩れが続くほど 1 枚が遅くなる）"""
        painter = SeedPainter()
        got, said = self.draw(painter, checks_with(painter, {SEED}))
        steps = [x[2] for x in scratch_paints(painter)]
        self.assertEqual(steps, [20], steps)   # 土台は初めの工程数のまま
        self.assertFalse(any("描く工程の数を" in s and "増やします" in s for s in said), said)
        self.assertEqual(painter.steps, 20)   # 土台のあとの工程には持ち越さない

    def test_broken_checker_does_not_redraw(self):
        """手の検品そのものが例外で落ちるときは、絵を替えても読めない。描き直しを続けない"""
        painter = SeedPainter()
        C = tp.hand_only_checks(bad_times=0)

        def hands(image, prompt):
            raise RuntimeError("手の模型がありません")
        C.hands = staticmethod(hands)
        _got, said = self.draw(painter, C)
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)
        self.assertTrue(any("土台の手・足・顔を検品できませんでした" in s for s in said), said)

    def test_unreadable_parts_are_a_flaw(self):
        """検品が動いて読めなかった手・足・顔は崩れとして知らせる（描き直さない。崩れが無いとは扱わない）"""
        painter = SeedPainter()
        C = checks_with(painter, {SEED}, hand={"readable": False, "bad": []})
        got, said = self.draw(painter, C)
        self.assertEqual([x[1] for x in scratch_paints(painter)], [SEED])
        self.assertTrue(any("土台に崩れがあります（検品できませんでした（手・足・顔）" in s for s in said), said)
        self.assertFalse(got["complete"])

    def test_object_subject_is_not_checked_for_hands(self):
        painter = SeedPainter()
        calls = []
        C = checks_with(painter, {SEED}, calls=calls)
        self.draw(painter, C, prompt="red car")
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)   # 物・風景は手・足・顔で土台を描き直さない
        self.assertEqual(calls, [])

    def test_broken_thumbnail_is_not_redrawn(self):
        """崩れの残った土台から抜いたラフ画も描き直さない。崩れはアタリで確かめる物に入れて、アタリで直しにいく"""
        painter = tp.Painter()
        _got, said = self.draw(painter, tp.hand_only_checks(bad_times=2))
        self.assertEqual([x[1] for x in scratch_paints(painter)], [SEED], painter.log)
        self.assertFalse([s for s in said if "ラフ画を描き直します" in s or "土台を描き直しています" in s], said)
        self.assertTrue(any("アタリで確かめる物に入れて" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
