"""土台（頼みの言葉そのままの一発の絵）の手・足・顔が崩れていたら、土台を描き直してから工程を進める。

下塗りは線画ではなく土台の色の絵に描き重ねて作るので、土台の手の指が初めから 4 本だと、線画でいくら直しても色の絵には伝わらず、
囲みの直しが空振りして未完成で終わった。偽の描き手は種ごとに違う絵を描き、偽の検品は「どの種で描いた土台か」で手の崩れを決める
（本物の検品と同じく、同じ絵には同じ答えを返す）"""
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

    def test_broken_base_is_redrawn_and_the_sound_base_is_used(self):
        painter = SeedPainter()
        with tp.silhouette_ink_off():   # Painter の清書は線でなく塗りつぶしの影なので、下塗りで色の上に乗せない（tests/test_phases.py の silhouette_ink_off）
            got, said = self.draw(painter, checks_with(painter, {SEED}))
        seeds = [x[1] for x in scratch_paints(painter)]
        self.assertEqual(seeds, [SEED, SEED + phases.BASE_RESEED], painter.log)   # 崩れた土台の次に、種を替えた土台を 1 枚
        self.assertTrue(any("土台を描き直しています（2 枚目、理由: 手 1: 指が 6 本" in s for s in said), said)
        self.assertTrue(any("崩れが無い土台が描けました" in s for s in said), said)
        # 崩れの無い土台で先へ進む: サムネイルの種は描き直した土台の種、土台の崩れに手の崩れが無い、アタリで手を直していない
        self.assertEqual(got["phases"][1]["numbers"]["picked"], SEED + phases.BASE_RESEED)
        self.assertFalse([f for f in got["base"]["flaws"] if "指" in f], got["base"])
        self.assertFalse([m for r in got["history"] for m in r.get("mends", []) if m["item"] == "手"])
        self.assertTrue(got["complete"], got["left"])

    def test_unasked_thing_drawn_every_time_is_counted_and_still_moves_on(self):
        """種を替えても描かれ続ける頼んでいない物は、通したことにせず崩れとして数え続ける。
        土台では手・足・顔だけを見て（#106）、頼んだ物はサムネイル以降の検品が数える。先へ進めるのは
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
        self.assertEqual(phases._extra({"readable": True, "extra": ["skirt"], "judged": False}), ["頼んでいない: skirt"])
        self.assertEqual(phases._extra({"readable": True, "extra": ["skirt", "bag"]}), ["頼んでいない: skirt", "頼んでいない: bag"])

    def test_base_that_never_gets_better_moves_on_with_the_best_one(self):
        """どの種でも同じ崩れが残る（減らない）土台で、描き直し続けない。BASE_PATIENCE 回続けて減らなければ、
        一番崩れの少ない土台で先へ進む（前はサムネイルから先へ進めなかった）"""
        painter = SeedPainter()
        C = checks_with(painter, {SEED + k * phases.BASE_RESEED for k in range(1000)})   # 何枚描いても崩れている
        got, said = self.draw(painter, C)
        self.assertLessEqual(len(scratch_paints(painter)), phases.BASE_PATIENCE + 2, painter.log)
        self.assertTrue(any("崩れが減らなくなったので、一番崩れの少ない土台" in x for x in said), said)

    def test_words_are_not_changed_by_the_redraw(self):
        painter = SeedPainter()
        bad = {SEED, SEED + phases.BASE_RESEED, SEED + 2 * phases.BASE_RESEED}
        self.draw(painter, checks_with(painter, bad))
        self.assertEqual(len(painter.prompts), 4)
        self.assertEqual(set(painter.prompts), {PROMPT})   # 頼みの言葉そのまま。直しの言葉も足さない

    def test_stop_ends_the_redraw(self):
        painter = SeedPainter()
        C = checks_with(painter, {SEED + k * phases.BASE_RESEED for k in range(1000)})   # 何枚描いても崩れている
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
        self.assertEqual(len(scratch_paints(painter)), 3, painter.log)   # 止めたあとは 1 枚も描かない

    def test_same_flaw_in_a_row_keeps_steps_and_changes_seed_only(self):
        """同じ崩れが続いても、替えるのは種だけ。描く工程の数は増やさない
        （増やすと崩れが続くほど 1 枚が遅くなる。速さの直しは tests/test_base_speed.py が見る）"""
        painter = SeedPainter()
        bad = {SEED + k * phases.BASE_RESEED for k in range(3 + 1)}
        with tp.silhouette_ink_off():   # Painter の清書は線でなく塗りつぶしの影なので、下塗りで色の上に乗せない（tests/test_phases.py の silhouette_ink_off）
            got, said = self.draw(painter, checks_with(painter, bad))
        steps = [x[2] for x in scratch_paints(painter)]
        self.assertEqual(steps, [20] * len(steps), steps)   # どの土台も初めの工程数のまま
        self.assertFalse(any("描く工程の数を" in s and "増やします" in s for s in said), said)
        self.assertTrue(any("替える物: 種。" in s for s in said), said)
        self.assertEqual(painter.steps, 20)   # 土台のあとの工程には持ち越さない
        self.assertTrue(got["complete"], got["left"])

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
        """検品が動いて読めなかった手・足・顔は崩れとして扱い、描き直す"""
        painter = SeedPainter()
        C = checks_with(painter, {SEED}, hand={"readable": False, "bad": []})
        _got, said = self.draw(painter, C)
        self.assertEqual([x[1] for x in scratch_paints(painter)], [SEED, SEED + phases.BASE_RESEED])
        self.assertTrue(any("理由: 検品できませんでした（手・足・顔）" in s for s in said), said)

    def test_object_subject_is_not_checked_for_hands(self):
        painter = SeedPainter()
        calls = []
        C = checks_with(painter, {SEED}, calls=calls)
        self.draw(painter, C, prompt="red car")
        self.assertEqual(len(scratch_paints(painter)), 1, painter.log)   # 物・風景は手・足・顔で土台を描き直さない
        self.assertEqual(calls, [])

    def test_model_that_ignores_the_seed_stops_after_one_redraw(self):
        """種を替えても 1 画素も違わない絵しか描けない模型では、描き直しても変わらない。1 枚で止めて、後の工程の直しへ進む"""
        painter = tp.Painter()   # 土台の描き直しの種では同じ絵を返す偽物
        _got, said = self.draw(painter, tp.hand_only_checks(bad_times=2))
        self.assertEqual([x[1] for x in scratch_paints(painter)][:2], [SEED, SEED + phases.BASE_RESEED], painter.log)
        self.assertTrue(any("種を替えても前と同じ絵が描かれた" in s for s in said), said)
        # 土台の描き直しは 1 枚で止まる。崩れの残った土台から抜いたサムネイルは、サムネイルの確かめが崩れを見つけ、
        # サムネイル（土台）を別の種で描き直す（F64。崩れたサムネイルのままアタリへ進まない）
        self.assertTrue(any("サムネイルを描き直します" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
