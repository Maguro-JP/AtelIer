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
from tests.test_phases import HAND, Painter, hand_only_checks  # noqa: E402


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

    def test_mends_per_item_stop_when_no_progress(self):
        """同じ項目の直しは、進まなかった直し（空振り・採らなかった直し・重さの下がらない直し）が NO_PROGRESS 回続いたらやめる。
        数えるのは直し 1 つずつ（崩れが 2 つの項目でも、確かめ直しの前に並べた直しを 1 つずつ数える）。数えは工程をまたいで
        持ち越すので、この検品（重さが下がらない）では、どの項目も直しは全部の工程を合わせて NO_PROGRESS 回以下"""
        mends = Counter(m["item"] for r in self.got["history"] for m in (r.get("mends") or []) if not m.get("pen"))
        self.assertTrue(mends, "直しが 1 度も試されていない（最悪の回になっていない）")
        self.assertFalse({k: v for k, v in mends.items() if v > phases.NO_PROGRESS}, mends)

    def test_item_given_up_in_atari_is_not_mended_again_later(self):
        """アタリで手を替え尽くした項目は、仕上げで同じ数をまた直しにいかない（0.1.67 と同じ。工程ごとに数え直すと、
        アタリで尽きた手・足・顔を仕上げでもう一度 NO_PROGRESS 回ずつ直した）"""
        gave_up = {it for it in ("手", "足", "顔", "骨組みの比", "頼んだ物") if any(f"「アタリ」の「{it}」は直りませんでした" in m for m in self.said)}
        self.assertIn("手", gave_up, self.said)
        later = [(r["phase"], m["item"]) for r in self.got["history"] if r["phase"] != "アタリ"
                 for m in (r.get("mends") or []) if m["item"] in gave_up]
        self.assertFalse(later, later)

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
        """採らなかった直しも進まなかった直しに数えるので、手の直しは全部の工程を合わせて NO_PROGRESS 回で止まる"""
        hand = [m for r in self.got["history"] for m in (r.get("mends") or []) if m["item"] == "手"]
        self.assertTrue(hand)
        self.assertLessEqual(len(hand), phases.NO_PROGRESS, hand)
        self.assertEqual(len([m for m in self.said if m.startswith("門や見張りが直しを採らなかった")]), len(hand))


if __name__ == "__main__":
    unittest.main()
