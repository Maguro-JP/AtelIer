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

    def test_base_with_wrong_request_is_redrawn_not_the_thumbnail(self):
        """頼んだ物（頼んでいない物・描かれていない物）が崩れた土台は、土台を選ぶときに描き直す。前は手だけで土台を選び、
        手の通った土台がサムネイルの「頼んだ物」で落ちて土台を選び直していた（本物の回: 土台 81 枚、約 190 分）"""
        painter = SeedPainter()
        C = checks_with(painter, set())

        def request(image, prompt):
            wrong = painter.base_seed == SEED
            return {"readable": True, "missing": ["waving"] if wrong else [], "extra": ["bag 0.8"] if wrong else [],
                    "people": [], "body": []}
        C.request = staticmethod(request)
        calls = []
        orig = C.hands

        def hands(image, prompt):
            calls.append(painter.base_seed)
            return orig(image, prompt)
        C.hands = staticmethod(hands)
        got, said = self.draw(painter, C)
        seeds = [x[1] for x in scratch_paints(painter)]
        self.assertEqual(seeds[:2], [SEED, SEED + phases.BASE_RESEED], painter.log)
        self.assertTrue(any("土台を描き直しています（2 枚目、理由:" in s and "頼んでいない: bag" in s for s in said), said)
        self.assertFalse([s for s in said if "サムネイルを描き直します" in s], said)
        self.assertNotIn(SEED, calls)   # 頼んだ物で落ちた土台は、手の検品をしない
        self.assertEqual(got["phases"][1]["numbers"]["picked"], SEED + phases.BASE_RESEED)

    def test_base_with_detached_piece_is_redrawn_not_the_thumbnail(self):
        """ラフで体から離れた物が出る土台は、土台を選ぶときに描き直す。前はサムネイルで落ち、土台探しからやり直していた
        （本物の回: 土台 38 枚・85 分で選んだ土台が、サムネイルの位置ずれで捨てられた）"""
        painter = SeedPainter()
        C = checks_with(painter, set())
        def detached(image):
            return {"readable": True, "count": 2 if painter.base_seed == SEED else 0, "regions": []}
        with mock.patch.object(pt, "detached", detached):
            got, said = self.draw(painter, C)
        seeds = [x[1] for x in scratch_paints(painter)]
        self.assertEqual(seeds[:2], [SEED, SEED + phases.BASE_RESEED], painter.log)
        self.assertTrue(any("土台を描き直しています（2 枚目、理由: 体から離れている物がある（2 個）" in s for s in said), said)
        self.assertFalse([s for s in said if "サムネイルを描き直します" in s], said)
        self.assertEqual(got["phases"][1]["numbers"]["picked"], SEED + phases.BASE_RESEED)

    def test_base_with_bad_body_shape_is_redrawn_not_the_thumbnail(self):
        """手の通った土台でも、骨組みの比が崩れていれば土台を選ぶときに描き直す（サムネイルで落とすと土台探しからやり直す）"""
        painter = SeedPainter()
        C = checks_with(painter, set())

        def pose(image):
            return {"readable": True, "bad": ["腕の長さが左右で違う"] if painter.base_seed == SEED else []}
        C.pose = staticmethod(pose)
        got, said = self.draw(painter, C)
        seeds = [x[1] for x in scratch_paints(painter)]
        self.assertEqual(seeds[:2], [SEED, SEED + phases.BASE_RESEED], painter.log)
        self.assertTrue(any("土台を描き直しています（2 枚目、理由: 腕の長さが左右で違う" in s for s in said), said)
        self.assertFalse([s for s in said if "サムネイルを描き直します" in s], said)

    def test_unasked_thing_is_avoided_on_the_next_base_and_restored(self):
        """頼んでいない物で落ちた土台のあと、次の土台ではその物を描かない物として渡し、描き終えたら元に戻す。
        頼みの言葉には足さない（利用者の頼みは変えない）"""
        painter = SeedPainter()
        painter.avoid = "text"
        C = checks_with(painter, set())
        seen = {}

        def request(image, prompt):
            seen.setdefault(painter.base_seed, painter.avoid)   # 土台を選ぶときの 1 回目の読み
            wrong = painter.base_seed == SEED
            return {"readable": True, "missing": [], "extra": ["bag"] if wrong else [], "people": [], "body": []}
        C.request = staticmethod(request)
        got, said = self.draw(painter, C)
        self.assertEqual(seen[SEED], "text")
        self.assertEqual(seen[SEED + phases.BASE_RESEED], "text, bag")
        self.assertEqual(painter.avoid, "text")   # 描き終えたら元の禁止ワードに戻す
        self.assertEqual(set(painter.prompts), {PROMPT})   # 頼みの言葉は変えない

    def test_unasked_thing_drawn_every_time_is_tolerated_not_redrawn_forever(self):
        """種を替えても描かれ続ける頼んでいない物（制服のスカートなど）で、土台を落とし続けない。
        前は本物の回で土台を 40 枚以上描き直し続け、サムネイルから先へ進めなかった"""
        painter = SeedPainter()
        painter.avoid = "text"
        C = checks_with(painter, set())
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": ["skirt"], "people": [], "body": []})
        got, said = self.draw(painter, C)
        bases = [x for x in scratch_paints(painter)]
        self.assertLessEqual(len(bases), phases.BASE_SAME_MOST + 1, painter.log)   # 3 枚で通し、描き直し続けない
        self.assertTrue(any("「skirt」は種を替えても" in x for x in said), said)
        self.assertEqual(set(painter.prompts), {PROMPT})   # 頼みの言葉は変えない

    def test_unjudged_unasked_thing_does_not_fail_the_base(self):
        """頼みの一部かを思考の模型が判断できなかった物（judged が False）は、土台を落とす理由にしない"""
        painter = SeedPainter()
        C = checks_with(painter, set())
        C.request = staticmethod(lambda image, prompt: {"readable": True, "missing": [], "extra": ["skirt"], "judged": False,
                                                         "people": [], "body": []})
        got, said = self.draw(painter, C)
        self.assertFalse([x for x in said if "土台を描き直しています" in x], said)
        self.assertEqual(phases._extra({"readable": True, "extra": ["skirt"], "judged": False}), [])
        self.assertEqual(phases._extra({"readable": True, "extra": ["skirt", "bag"]}, {"skirt"}), ["頼んでいない: bag"])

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

    def test_same_flaw_in_a_row_changes_steps_and_says_so(self):
        painter = SeedPainter()
        bad = {SEED + k * phases.BASE_RESEED for k in range(phases.BASE_SAME_MOST + 1)}
        got, said = self.draw(painter, checks_with(painter, bad))
        steps = [x[2] for x in scratch_paints(painter)]
        self.assertEqual(steps[:phases.BASE_SAME_MOST], [20] * phases.BASE_SAME_MOST, steps)
        self.assertGreater(steps[phases.BASE_SAME_MOST], 20, steps)   # 同じ崩れが続いたら、種に加えて描く工程の数を増やす
        self.assertTrue(any("同じ崩れが" in s and "描く工程の数を 20→" in s for s in said), said)
        self.assertTrue(any("替える物: 種と描く工程の数" in s for s in said), said)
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


class Picked(Exception):
    """土台を選んだ所で止める（この試験はサムネイルより先を見ない）"""


class BaseWeightTest(unittest.TestCase):
    def test_best_base_is_chosen_by_weight_not_by_number_of_lines(self):
        """「体から離れている物がある（6 個）」と「（1 個）」はどちらも 1 文。文の数で比べると、減っても進まなかったと数え、
        同じ数なら先に描いた 6 個の土台を選んでいた（本物の回: 座って読書の頼みで、1 個の土台を捨てて 6 個の土台で進んだ）。
        崩れの重さで比べ、1 個の土台を選ぶ"""
        painter = SeedPainter()
        count = {SEED: 6, SEED + phases.BASE_RESEED: 1}
        said = []

        def detached(_img):
            return {"readable": True, "count": count.get(painter.base_seed, 6)}

        def say(m):
            said.append(m)
            if "一番崩れの少ない土台" in m:
                raise Picked(m)
        C = tp.hand_only_checks(bad_times=0)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "detached", detached), mock.patch.object(phases, "THUMB_SHAPE", True):
            with self.assertRaises(Picked) as got:
                phases.draw(painter, PROMPT, SEED, (64, 96), Path(d) / "k", checks=C, say=say)
        self.assertIn(f"種 {SEED + phases.BASE_RESEED}、", str(got.exception))
        self.assertIn("（1 個）", str(got.exception))


if __name__ == "__main__":
    unittest.main()
