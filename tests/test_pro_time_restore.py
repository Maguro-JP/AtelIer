"""Pro モード（atelier/ai/phases.py）の描き終わるまでの時間を、描き直しと直しの回し方で延ばさないこと。

本物の模型で流した回では、土台・サムネイルを種を替えて描き直す輪、アタリからサムネイルへ戻る描き直し、
絵の変わらない直しを別枠（6 回）で数える数え方が重なり、1 枚が 42 分から 208〜284 分に延びた
（docs/knowledge/tech/pro-time-restore.md）。ここでは、検品がどの工程でも崩れを返し続ける最悪の回を偽の描き手で
最後まで流し、描いた回数と直しの回数を数えて、その 3 つが戻っていないことを確かめる。
"""
import os
import sys
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.ai import phases  # noqa: E402
from atelier.ai import phase_tools as pt  # noqa: E402
from tests.test_atari_first import BasePainter, base_checks, run  # noqa: E402
from tests.test_phases import CLEAN_HAND, HAND, Painter, hand_only_checks  # noqa: E402


def always_broken():
    """どの絵にも同じ崩れを返し続ける検品（手・体・骨組み・頼んだ物）。崩れの重さは下がらないので、どの直しも進まない"""
    class C(base_checks(lambda _im: dict(HAND))):
        @staticmethod
        def request(image, prompt):
            return {"readable": True, "missing": ["red scarf"], "extra": [], "people": [], "body": []}

        @staticmethod
        def body(image, prompt, tags=None):
            return {"readable": True, "bad": ["余分な腕"], "avoid": []}

        @staticmethod
        def pose(image):
            return {"readable": True, "bad": ["骨の長さの比が外れている"], "map": image}
    return C


class StillPainter(BasePainter):
    """囲みの直しで絵を変えない描き手（直しが全部空振りになる最悪の回）"""

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        self.log.append(("redraw", seed, kw.get("strength")))
        return image.convert("RGB").copy()


class WorstCaseTimeTest(unittest.TestCase):
    painter_class = BasePainter

    @classmethod
    def setUpClass(cls):
        cls.painter = cls.painter_class()
        cls.got, cls.said, cls.kept = run(cls.painter, always_broken())

    def draws_of(self, name):
        return [s for s in self.got["plan"] if s.get("kind") == "draw" and s.get("name", "").startswith(name)
                and s.get("status") == "done"]

    def test_base_thumbnail_and_atari_are_drawn_once(self):
        """土台（白紙から描いた絵）・サムネイル・アタリは、崩れが残っても 1 回ずつしか描かない"""
        self.assertEqual(len(self.painter.bases), 1, self.painter.log)
        self.assertEqual(len([m for m in self.said if "サムネイルを直接描きました" in m]), 1)
        self.assertEqual(len(self.draws_of("サムネイル")), 1, self.got["plan"])
        self.assertEqual(len(self.draws_of("アタリ")), 1, self.got["plan"])
        self.assertFalse([m for m in self.said if "土台を描き直しています" in m or "サムネイルを描き直します" in m])

    def test_never_goes_back_to_an_earlier_phase(self):
        """前の工程へ戻らない（利用者の頼んだ描き直しが無いので、戻った回数は 0）"""
        self.assertEqual(self.got["backs"], 0)
        self.assertFalse([m for m in self.said if "アタリからサムネイルへ戻る" in m])

    def test_mends_per_phase_and_item_stop_when_no_progress(self):
        """同じ工程の同じ項目の直しは、進まなかった直し（空振り・採らなかった直し・重さの下がらない直し）が
        NO_PROGRESS 回続いたらやめる。この検品では重さが下がらないので、どの組も確かめ直しは NO_PROGRESS 回以下、
        崩れ 1 つごとの直しも NO_PROGRESS 回以下（崩れが 2 つの項目は、1 回の確かめ直しの前に直しを 2 つ並べる）"""
        rechecks = Counter((s["phase"], s["item"]) for s in self.got["plan"]
                           if s.get("kind") == "recheck" and s.get("status") == "done")
        mends = Counter((m["phase"], m["item"], m.get("visit"), tuple(m.get("found") or ()))
                        for r in self.got["history"] for m in (r.get("mends") or []) if not m.get("pen"))
        self.assertTrue(mends, "直しが 1 度も試されていない（最悪の回になっていない）")
        self.assertFalse({k: v for k, v in rechecks.items() if v > phases.NO_PROGRESS}, rechecks)
        self.assertFalse({k: v for k, v in mends.items() if v > phases.NO_PROGRESS}, mends)

    def test_item_given_up_in_atari_is_tried_once_later(self):
        """アタリで手を替え尽くした項目は、後の工程では 1 回（SPENT_TRIES）だけ試す。パーツ（手）は仕上げで直す決まりなので
        仕上げで 1 回試し、この検品では重さが下がらないので残った崩れにする（仕上げでもう NO_PROGRESS 回直さない）"""
        gave_up = {it for it in ("手", "足", "顔", "骨組みの比", "頼んだ物") if any(f"「アタリ」の「{it}」は直りませんでした" in m for m in self.said)}
        self.assertIn("手", gave_up, self.said)
        later = Counter((s["phase"], s["item"]) for s in self.got["plan"] if s.get("kind") == "recheck"
                        and s.get("status") == "done" and s["phase"] > phases.NAMES.index("アタリ") and s["item"] in gave_up)
        self.assertFalse({k: v for k, v in later.items() if v > phases.SPENT_TRIES}, later)
        self.assertEqual(later.get((phases.NAMES.index("仕上げ"), "手")), phases.SPENT_TRIES, later)
        self.assertTrue([m for m in self.said if "「仕上げ」の「手」は直りませんでした" in m], self.said)

    def test_finishes_with_the_image_and_the_remaining_flaws(self):
        """最後まで流れ、絵と残った崩れが返る。崩れが残るので完成にはせず、未完成として出す"""
        self.assertIsNotNone(self.got["image"])
        self.assertEqual(self.got["image"].size, (64, 96))
        self.assertFalse(self.got["complete"])
        self.assertTrue(self.got["left"])
        self.assertTrue(any("直りませんでした" in m or "直しません" in m for m in self.said))
        self.assertTrue(self.kept["left"])


class WorstCaseIdleTimeTest(WorstCaseTimeTest):
    """直しが全部空振り（絵が変わらない）でも、空振りを別枠で数えず、NO_PROGRESS 回で項目の直しをやめる"""
    painter_class = StillPainter

    def test_idle_mends_are_tried(self):
        self.assertTrue(any(m.get("changed") is False for r in self.got["history"] for m in (r.get("mends") or [])),
                        "空振りの直しが無い（この試験の前提が崩れている）")

    def test_idle_note_says_it_is_counted(self):
        """空振りの知らせは、進まなかった直しに数えたと言う（数えないと言うと、NO_PROGRESS 回でやめたときに
        知らせと動きが食い違う）。手が尽きた回は「直し直します」と言わない"""
        notes = [m for m in self.said if m.startswith("直しで絵がほとんど変わらなかった")]
        self.assertTrue(notes, self.said)
        self.assertFalse([m for m in notes if "試した数に入れず" in m], notes)
        self.assertTrue(all("進まなかった直しに数えて" in m for m in notes), notes)
        self.assertTrue([m for m in notes if "替える手が尽きた" in m], notes)


class RejectedMendNoteTest(unittest.TestCase):
    """門や見張りが直しを採らなかった回の知らせは、動きと合う。採らなかった直しは進まなかった直しに数え、手が尽きるまでは
    確かめ直しが次の手を差し込むので「直し直します」と言い、尽きた回だけ「替える手が尽きた」と言う（逆に言うと、
    「尽きた」と知らせた直後に次の直しが来て、利用者には知らせと動きが食い違って見える）"""

    @classmethod
    def setUpClass(cls):
        calls = {"n": 0}

        def flat_after_mend(img, m=None):
            calls["n"] += 1
            return 100.0 if calls["n"] % 2 == 1 else 0.0   # 直す前は質感あり、直した後は平ら（塗りつぶしの見張りが採らない）
        cls.said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pt, "local_texture", flat_after_mend):
            cls.got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=cls.said.append,
                                  checks=hand_only_checks(bad_times=10 ** 6))

    def test_note_matches_what_happens_next(self):
        notes = [k for k, m in enumerate(self.said) if m.startswith("門や見張りが直しを採らなかった")]
        self.assertTrue(notes, "採らなかった直しが無い（この試験の前提が崩れている）")
        for k in notes:
            # この知らせから、同じ項目の次の直しか「直りませんでした」の早い方まで
            rest = self.said[k + 1:]
            nxt_mend = next((j for j, m in enumerate(rest) if "／直す 手」" in m), None)
            gave_up = next((j for j, m in enumerate(rest) if "の「手」は直りませんでした" in m), None)
            if "替える手が尽きた" in self.said[k]:
                self.assertIsNotNone(gave_up, self.said[k:k + 6])
                self.assertTrue(nxt_mend is None or gave_up < nxt_mend, self.said[k:k + 12])
            else:
                self.assertIn("次の手で直し直します", self.said[k])
                self.assertIsNotNone(nxt_mend, self.said[k:k + 12])
                self.assertTrue(gave_up is None or nxt_mend < gave_up, self.said[k:k + 12])

    def test_rejected_mends_stop_after_no_progress(self):
        """採らなかった直しも進まなかった直しに数えるので、手の直しはアタリで NO_PROGRESS 回で止まり、
        アタリで尽きた手は仕上げで 1 回（SPENT_TRIES）だけ試す"""
        hand = [m for r in self.got["history"] for m in (r.get("mends") or []) if m["item"] == "手"]
        self.assertTrue(hand)
        self.assertLessEqual(len(hand_mends(self.got, "アタリ")), phases.NO_PROGRESS, hand)
        self.assertLessEqual(len(hand_mends(self.got, "仕上げ")), phases.SPENT_TRIES, hand)
        self.assertEqual(len(hand), len(hand_mends(self.got, "アタリ")) + len(hand_mends(self.got, "仕上げ")), hand)
        self.assertEqual(len([m for m in self.said if m.startswith("門や見張りが直しを採らなかった")]), len(hand))

    def test_once_later_note_says_the_mend_was_not_taken(self):
        """仕上げで 1 回だけ試した直しを門や見張りが採らなかったら、残った崩れにする知らせもそう言う。重さを比べていないのに
        「重さが下がりませんでした」と言うと、直前の「採らなかった」の知らせと食い違う"""
        gave_up = [m for m in self.said if "「仕上げ」の「手」は直りませんでした" in m and "1 回だけ" in m]
        self.assertTrue(gave_up, self.said)
        for m in gave_up:
            self.assertIn("採りませんでした", m)
            self.assertNotIn("重さが下がりませんでした", m)


def rechecks(got, phase=None, item=None):
    """確かめ直しの回数（工程と項目の組ごと）"""
    c = Counter((s_["phase"], s_["item"]) for s_ in got["plan"] if s_.get("kind") == "recheck" and s_.get("status") == "done")
    if phase is None:
        return c
    return c.get((phases.NAMES.index(phase), item), 0)


def hand_mends(got, phase):
    return [m for r in got["history"] if r["phase"] == phase for m in (r.get("mends") or []) if m["item"] == "手"]


def phase_aware_run(painter, hands, size=(64, 96), confirm=None, **kw):
    """今の工程（「工程 i/N「名前／…」」の知らせ）を見て答えを変える検品で最後まで流す。hands(工程の名前, 絵) が手の答え"""
    now = [""]
    painter.now = now   # 描き手も今の工程を読めるようにする
    said = []

    def say(m):
        said.append(m)
        if m.startswith("工程 ") and "「" in m:
            now[0] = m.split("「", 1)[1].split("」", 1)[0]
    C = base_checks(lambda im: hands(now[0], im))
    with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
        got = phases.draw(painter, "1girl, red scarf", 5, size, Path(d) / "k", say=say, checks=C, confirm=confirm, **kw)
    return got, said, now


BOXES = [(96, 140, 116, 160), (144, 140, 164, 160)]   # 256x384 の絵の離れた左右の手


class TwoHandsPainter(BasePainter):
    """囲みの描き直しが、どちらの手を囲んだかを数える描き手"""

    def __init__(self):
        super().__init__()
        self.per_hand = [0, 0]

    def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
        m = mask.convert("L").resize(image.size)
        for j, b in enumerate(BOXES):
            if m.getpixel(((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)) > 127:
                self.per_hand[j] += 1
        return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)


class TwoHandsNeedThreeTest(unittest.TestCase):
    """同じ項目に離れた崩れが 2 つあり、どちらも自分を囲んだ描き直しが 3 回要る回（左右の手）。0.1.67 と c6715cb は
    直し 6 回（手ごとに 3 回）で直った。絵を変えた直しを 1 つずつ数え、並べる直しを残りの数で切ると、直し 3 回
    （[2, 1]）で尽きて両手が残った。数えは確かめ直し 1 回につき 1 つ"""
    NEED = 3

    @classmethod
    def setUpClass(cls):
        cls.painter = TwoHandsPainter()
        need = cls.NEED

        def hands(_phase, _im):
            bad = [j for j in range(2) if cls.painter.per_hand[j] < need]
            return {"readable": True, "feet": [], "faces": [], "bad": [f"手 {j + 1}: 指が 6 本" for j in bad],
                    "hands": [{"box": list(BOXES[j]), "bad": ["指が 6 本"], "seen": True} for j in bad]}
        cls.got, cls.said, _ = phase_aware_run(cls.painter, hands, size=(256, 384))

    def test_both_hands_are_mended_three_times_and_fixed(self):
        self.assertEqual(self.painter.per_hand, [self.NEED, self.NEED], self.painter.per_hand)
        self.assertEqual(len(hand_mends(self.got, "アタリ")), 2 * self.NEED)
        self.assertFalse([x for x in self.got["left"] if "手" in x], self.got["left"])


class TwoHandsNeverFixedTest(unittest.TestCase):
    """離れた左右の手の直しが、どちらも絵を変えずに（空振りで）直らない回。並べた直しは崩れ 1 つに 1 つずつで、
    次の手は並んだ直しのあとに差し込む。前に差し込むと、左の手の空振りだけで手が尽き、右の手を囲む直しが外された
    （0.1.67 はアタリで左・左・両方・右と、右の手も自分の囲みで 1 回直した）"""

    @classmethod
    def setUpClass(cls):
        class Still(TwoHandsPainter):
            def __init__(self):
                super().__init__()
                self.covers = []

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                m = mask.convert("L").resize(image.size)
                self.covers.append((self.now[0], tuple(j for j, b in enumerate(BOXES)
                                                       if m.getpixel(((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)) > 127)))
                return image.convert("RGB").copy()
        cls.painter = Still()

        def hands(_phase, _im):
            return {"readable": True, "feet": [], "faces": [], "bad": [f"手 {j + 1}: 指が 6 本" for j in range(2)],
                    "hands": [{"box": list(BOXES[j]), "bad": ["指が 6 本"], "seen": True} for j in range(2)]}
        cls.got, cls.said, _ = phase_aware_run(cls.painter, hands, size=(256, 384))

    def test_each_hand_gets_its_own_mend_in_atari(self):
        atari = [c for p, c in self.painter.covers if p.startswith("アタリ")]
        self.assertIn((0,), atari, self.painter.covers)
        self.assertIn((1,), atari, self.painter.covers)

    def test_mends_do_not_grow(self):
        self.assertLessEqual(len(self.painter.covers), phases.NO_PROGRESS + phases.SPENT_TRIES, self.painter.covers)


class BrokeMendCountedOnceTest(unittest.TestCase):
    """直しがほかの項目を壊して戻した回は、確かめ直し 1 回につき 1 つだけ数える。壊したので 1 つ、重さが下がらないので
    もう 1 つと 2 つ数えると、手の直しを 2 回しただけで止まるのに「この工程で 3 回続けて手を替えても」と知らせていた"""
    MARK = (1, 254, 3)

    @classmethod
    def setUpClass(cls):
        mark = cls.MARK

        class Breaking(BasePainter):
            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                from PIL import ImageDraw
                out = super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
                sx, sy = out.size[0] / 64, out.size[1] / 96
                ImageDraw.Draw(out).rectangle([18 * sx, 18 * sy, 22 * sx, 22 * sy], fill=mark)   # 手の囲みの中に骨組みを壊す印
                return out

        def marked(image):
            px = image.convert("RGB").getpixel((int(20 * image.size[0] / 64), int(20 * image.size[1] / 96)))
            return all(abs(a - b) <= 3 for a, b in zip(px, mark))

        class C(base_checks(lambda _im: dict(HAND))):
            @staticmethod
            def pose(image):
                return {"readable": True, "bad": ["骨の長さの比が外れている"] if marked(image) else [], "map": image}
        cls.said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            cls.got = phases.draw(Breaking(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=cls.said.append, checks=C)

    def test_broke_notes_appear(self):
        self.assertTrue([m for m in self.said if m.startswith("「手」の直しで「") and "壊れたので" in m], self.said)

    def test_atari_hand_mends_match_the_note(self):
        atari = hand_mends(self.got, "アタリ")
        self.assertEqual(len(atari), phases.NO_PROGRESS, atari)
        self.assertEqual(rechecks(self.got, "アタリ", "手"), phases.NO_PROGRESS)
        self.assertTrue([m for m in self.said if "「アタリ」の「手」は直りませんでした" in m
                         and f"{phases.NO_PROGRESS} 回続けて" in m], self.said)


class SpentInAtariTriedOnceLaterTest(unittest.TestCase):
    """前の工程（アタリ）で手を替え尽くした手は、仕上げで 1 回だけ試す（利用者の規則: パーツの直しはアタリと仕上げでやる）。
    その 1 回で重さが PROGRESS_MIN 以上下がれば数えを戻して続け、下がらなければ残った崩れにする。
    仕上げでもう NO_PROGRESS 回直すと、本物の模型では 1 回 11〜13 分の直しが手ごとに 3 回増えた"""

    def test_no_progress_later_gives_up_after_one_try(self):
        got, said, _ = phase_aware_run(BasePainter(), lambda _p, _im: dict(HAND))
        self.assertEqual(rechecks(got, "アタリ", "手"), phases.NO_PROGRESS)
        self.assertEqual(rechecks(got, "仕上げ", "手"), 1)
        self.assertEqual(len(hand_mends(got, "仕上げ")), 1)
        self.assertTrue([m for m in said if "「仕上げ」の「手」は直りませんでした" in m and "1 回だけ" in m], said)
        self.assertTrue([x for x in got["left"] if x.startswith("仕上げ") and "手" in x], got["left"])
        self.assertFalse(got["complete"])

    def test_progress_later_keeps_mending(self):
        class FinPainter(BasePainter):
            fin = 0

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if self.now[0].startswith("仕上げ"):
                    self.fin += 1
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
        painter = FinPainter()

        def hands(phase, _im):
            # アタリでは何度直しても同じ重さ（3 箇所）。仕上げでは直すたびに 1 箇所ずつ減り、3 回で直る
            left = 3 - painter.fin if phase.startswith("仕上げ") else 3
            if left <= 0:
                return {"readable": True, "bad": [], "hands": [], "feet": [], "faces": []}
            return {"readable": True, "bad": [f"手 1: 指が 6 本（{left} 箇所）"], "feet": [], "faces": [],
                    "hands": [{"box": [10, 10, 30, 30], "bad": [f"指が 6 本（{left} 箇所）"], "seen": True}]}
        got, said, _ = phase_aware_run(painter, hands)
        self.assertEqual(rechecks(got, "アタリ", "手"), phases.NO_PROGRESS)
        self.assertEqual(len(hand_mends(got, "仕上げ")), 3, [m["phase"] for r in got["history"] for m in r.get("mends") or []])
        self.assertFalse([x for x in got["left"] if x.startswith("仕上げ") and "手" in x], got["left"])

    def test_progress_later_gives_back_full_no_progress(self):
        """仕上げの 1 回で重さが下がったら、その手は前の工程で尽きた扱いをやめ、今までどおり NO_PROGRESS 回まで続ける
        （1 回下がったあとに止まった手は、確かめ直しが 1 + NO_PROGRESS 回）"""
        class FinPainter(BasePainter):
            fin = 0

            def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
                if self.now[0].startswith("仕上げ"):
                    self.fin += 1
                return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)
        painter = FinPainter()

        def hands(phase, _im):
            left = 2 if phase.startswith("仕上げ") and painter.fin >= 1 else 3   # 仕上げの 1 回目で 3 → 2 に下がり、あとは止まる
            return {"readable": True, "bad": [f"手 1: 指が 6 本（{left} 箇所）"], "feet": [], "faces": [],
                    "hands": [{"box": [10, 10, 30, 30], "bad": [f"指が 6 本（{left} 箇所）"], "seen": True}]}
        got, said, _ = phase_aware_run(painter, hands)
        self.assertEqual(rechecks(got, "アタリ", "手"), phases.NO_PROGRESS)
        self.assertEqual(rechecks(got, "仕上げ", "手"), 1 + phases.NO_PROGRESS)
        self.assertTrue([m for m in said if "「仕上げ」の「手」は直りませんでした" in m and f"{phases.NO_PROGRESS} 回続けて" in m], said)

    def test_flaw_first_found_late_gets_full_no_progress(self):
        """アタリで出ていない手の崩れが後の工程（線画から）で初めて出たら、仕上げで NO_PROGRESS 回まで直す（1 回に縮めない）。
        仕上げは、前の工程から持ち越した手を確かめて直す"""
        late = tuple(phases.NAMES[3:])
        got, said, _ = phase_aware_run(BasePainter(), lambda p, _im: dict(HAND) if p.startswith(late) else dict(CLEAN_HAND))
        self.assertEqual(rechecks(got, "アタリ", "手"), 0)
        self.assertEqual(rechecks(got, "仕上げ", "手"), phases.NO_PROGRESS)
        self.assertEqual(len(hand_mends(got, "仕上げ")), phases.NO_PROGRESS)


class CountsCarryAndClearTest(unittest.TestCase):
    """一時停止から続けたら、数えと「前の工程で尽きた項目」を持ち越す。利用者が描き直しを頼んだら（REDO・WORDS・RESTART）両方を消す"""

    class Failing(Painter):
        """fail_at 回目の模型の呼び出しで、メモリが足りないとして止まる描き手（一時停止の保存に入る）"""

        def __init__(self, fail_at=None):
            super().__init__()
            self.fail_at, self.n_calls, self.at = fail_at, 0, []

        def _tick(self):
            self.n_calls += 1
            self.at.append(self.now[0] if hasattr(self, "now") else "")
            if self.n_calls == self.fail_at:
                from atelier.ai import memory_budget as mb
                raise mb.MemoryDanger("試験")

        def paint(self, prompt, seed, on_step=None, **kw):
            self._tick()
            return super().paint(prompt, seed, on_step=on_step, **kw)

        def redraw(self, prompt, seed, image, mask, on_step=None, **kw):
            self._tick()
            return super().redraw(prompt, seed, image, mask, on_step=on_step, **kw)

    def run_paused(self, phase_name, nth=1, rewrite=None):
        """phase_name の工程の nth 回目の模型の呼び出しで一時停止し、保存された状態と、続けた結果を返す。
        rewrite(状態) があれば、続ける前に保存を書き換える（前の版の形の保存から続ける回）"""
        from atelier.files import pause_keep as pk
        probe = self.Failing()
        probe.now = [""]

        def say_probe(m):
            if m.startswith("工程 ") and "「" in m:
                probe.now[0] = m.split("「", 1)[1].split("」", 1)[0]
        C = base_checks(lambda _im: dict(HAND))
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(probe, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=say_probe, checks=C)
        hits = [k + 1 for k, p in enumerate(probe.at) if p.startswith(phase_name)]
        self.assertGreaterEqual(len(hits), nth, probe.at)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pk, "ROOT", Path(d) / "paused"):
            key = pk.key("phases", "t", 5)
            with self.assertRaises(pk.Paused):
                phases.draw(self.Failing(hits[nth - 1]), "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=lambda _m: None,
                            checks=C, pause_key=key, pause_job={"text": "t"})
            saved = pk.state(key)
            if rewrite is not None:
                old = pk.state(key)
                rewrite(old)
                pk.save(key, "phases", "試験", {"text": "t"}, old)
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k2", say=lambda _m: None, checks=C,
                              pause_key=key, resume=True)
        return saved, got

    def test_pause_in_atari_keeps_the_count(self):
        saved, got = self.run_paused("アタリ／直す 手", nth=2)
        self.assertGreaterEqual(saved["no_progress"].get("2:手", 0), 1, saved["no_progress"])
        self.assertEqual(rechecks(got, "アタリ", "手"), phases.NO_PROGRESS)
        self.assertEqual(len(hand_mends(got, "アタリ")), phases.NO_PROGRESS)

    def test_pause_after_atari_keeps_spent_items(self):
        saved, got = self.run_paused("線画")
        self.assertIn("手", saved.get("spent") or {}, saved.get("spent"))
        self.assertEqual(rechecks(got, "仕上げ", "手"), 1)

    def test_old_save_without_counts_keeps_items_spent_earlier(self):
        """前の版（0.1.133 まで）の保存には数えも spent も無い。アタリのあとで止めた保存から続けても、アタリで直しを試して
        残った手は前の工程で尽きた項目として扱い、仕上げでは 1 回だけ試す（空から始めると、仕上げでもう NO_PROGRESS 回直した）"""
        def main_form(st):
            st.pop("spent", None)
            st.pop("no_progress", None)
        _saved, got = self.run_paused("線画", rewrite=main_form)
        self.assertEqual(rechecks(got, "仕上げ", "手"), 1)
        self.assertEqual(len(hand_mends(got, "仕上げ")), 1)

    def test_item_key_save_in_atari_keeps_the_count(self):
        """項目だけの鍵（"手"）の数えを持つ保存をアタリの途中で止めて続けても、今の工程の数えとして読み、直しを増やさない"""
        def item_keys(st):
            st.pop("spent", None)
            st["no_progress"] = {str(k).split(":", 1)[-1]: v for k, v in (st.get("no_progress") or {}).items()}
        saved, got = self.run_paused("アタリ／直す 手", nth=2, rewrite=item_keys)
        self.assertGreaterEqual(saved["no_progress"].get("2:手", 0), 1, saved["no_progress"])
        self.assertEqual(rechecks(got, "アタリ", "手"), phases.NO_PROGRESS)
        self.assertEqual(len(hand_mends(got, "アタリ")), phases.NO_PROGRESS)

    def _redo_at(self, answer, at_phase):
        """at_phase の工程の確かめで 1 度だけ answer（描き直し）を返す。手は描き直しのあとのアタリでだけ通り、ほかの工程では
        いつも崩れる（線画から後の崩れは仕上げへ持ち越す）。描き直しで尽きた覚えが消えていれば、仕上げは NO_PROGRESS 回、消えていなければ 1 回だけ直す"""
        asked = {"done": False}

        def confirm(i, name, image, row):
            if name == at_phase and not asked["done"]:
                asked["done"] = True
                return answer
            return phases.GO

        def hands(p, _im):
            return dict(CLEAN_HAND) if p.startswith("アタリ") and asked["done"] else dict(HAND)
        got, said, _ = phase_aware_run(BasePainter(), hands, confirm=confirm)
        self.assertTrue(asked["done"])
        return got, said

    def test_redo_clears_counts_and_spent(self):
        got, _ = self._redo_at(phases.REDO, "下塗り")
        self.assertEqual(rechecks(got, "仕上げ", "手"), phases.NO_PROGRESS)

    def test_words_clears_counts_and_spent(self):
        got, _ = self._redo_at((phases.WORDS, "smile"), "下塗り")
        self.assertEqual(rechecks(got, "仕上げ", "手"), phases.NO_PROGRESS)

    def test_restart_clears_counts_and_spent(self):
        """利用者が構図からの描き直し（RESTART）を選んだら、尽きた覚えも消す。聞く工程は一時停止の状態に差し込んで作る"""
        from atelier.files import pause_keep as pk
        probe_said = []
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}), \
                mock.patch.object(pk, "ROOT", Path(d) / "paused"):
            key = pk.key("phases", "t", 5)
            fail = {"n": 0}
            first = self.Failing()
            first.now = [""]

            def say1(m):
                probe_said.append(m)
                if m.startswith("工程 ") and "「" in m:
                    first.now[0] = m.split("「", 1)[1].split("」", 1)[0]
                    if first.now[0].startswith("線画") and not fail["n"]:
                        fail["n"] = first.n_calls + 1
                        first.fail_at = fail["n"]
            C1 = base_checks(lambda _im: dict(HAND))
            with self.assertRaises(pk.Paused):
                phases.draw(first, "1girl, red scarf", 5, (64, 96), Path(d) / "k", say=say1, checks=C1,
                            pause_key=key, pause_job={"text": "t"})
            saved = pk.state(key)
            self.assertIn("手", saved.get("spent") or {})
            pos = saved["plan"]["pos"]
            cur = saved["plan"]["steps"][pos]
            saved["plan"]["steps"].insert(pos, {"kind": "ask", "phase": cur["phase"], "item": "手", "status": "todo",
                                                "why": "試験", "flaws": ["手 1: 指が 6 本"]})
            pk.save(key, "phases", "試験", {"text": "t"}, saved)
            restarted = {"done": False}

            def ask(*_a):
                restarted["done"] = True
                return phases.RESTART
            now = [""]

            def say2(m):
                if m.startswith("工程 ") and "「" in m:
                    now[0] = m.split("「", 1)[1].split("」", 1)[0]
            # 描き直したあとのアタリでだけ手が通り、ほかの工程ではいつも崩れる（線画から後の崩れは仕上げへ持ち越す）
            C2 = base_checks(lambda _im: dict(CLEAN_HAND) if now[0].startswith("アタリ") else dict(HAND))
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k2", say=say2, checks=C2,
                              pause_key=key, resume=True, ask=ask)
        self.assertTrue(restarted["done"])
        self.assertEqual(rechecks(got, "仕上げ", "手"), phases.NO_PROGRESS)


if __name__ == "__main__":
    unittest.main()
