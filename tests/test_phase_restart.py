"""Pro モード（atelier/ai/phases.py の draw）の、描き直しと直しの並びの不具合を偽の描き手と偽の検品で止める試験。

- 利用者の「この工程を描き直す」で積み直した計画も、初めの計画と同じ項目の差し替え（線画の頼みの線の仕上げ）を使う
- 白紙から描き直すのは、利用者が選んだときだけ。サムネイルで「この工程を描き直す」を選ぶと、種は 初めの種 + 1000 で 1 枚だけ描く
- 利用者が選んだ「構図から描き直す」の種は初めの種から決まり、その前に進んだ直しの数で変わらない
- アタリの崩れが直しのたびに減っている間は諦めずに、土台の囲みの中で直しきる（サムネイルへ戻って描き直さない）
- 前の工程から描き直したら、間の工程も新しい回として記録し、入り口の絵と直しの数えを持ち越さない
"""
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

from atelier.ai import phase_tools as pt  # noqa: E402
from atelier.ai import phases  # noqa: E402
from tests.test_phases import Painter, checks  # noqa: E402


class RedoKeepsPhaseItemsTest(unittest.TestCase):
    def test_line_finish_redo_keeps_line_items(self):
        """線画の頼みで「線の仕上げ」を描き直しても、確かめる項目は線の項目のまま。
        前は積み直しに項目の差し替えを渡さず、線の仕上げに色の項目（色の差など）が並んだ"""
        answers = {4: ["redo"]}

        def confirm(i, name, image, row):
            q = answers.get(i)
            return q.pop(0) if q else "go"
        C, _seen = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl, red scarf, 線画", 5, (64, 96), Path(d) / "k", checks=C, confirm=confirm)
        late = [r for r in got["plan"] if r["phase"] == 4 and r["kind"] == "check" and r.get("status") != "dropped"]
        self.assertTrue(late)
        self.assertFalse({r["item"] for r in late} & {"色の差", "色のにじみ", "斑点", "塗り残し", "色の薄さ"}, late)



class UserRedoOnlyTest(unittest.TestCase):
    def test_redo_at_thumbnail_paints_once_more(self):
        """白紙から描き直すのは、利用者が選んだ「この工程を描き直す」だけ。サムネイルで描き直すと、種は 初めの種 + 1000 で、
        ほかに白紙から描く所は無い（前はアタリの崩れで AI が種を替えてサムネイルと土台を描き直していた）"""
        answers = {1: ["redo"]}

        def confirm(i, name, image, row):
            q = answers.get(i)
            return q.pop(0) if q else "go"
        painter = Painter()
        C, _seen = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            phases.draw(painter, "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, confirm=confirm)
        scratch = [x[1] for x in painter.log if x[0] == "paint" and not x[3]]
        self.assertEqual(scratch, [5, 5 + 1000], painter.log)

    def test_restart_seed_does_not_depend_on_the_mends_before_it(self):
        """アタリの直し（模型の囲みの描き直し）が何回か進んだあとで利用者が「構図から描き直す」を選んでも、描き直しの種は
        初めの種から決まり（1 回目は 初めの種 + RESTART_RESEED + 1000）、その前に進んだ直しの数で変わらない。
        直しの種は直した数で変わるが、初めの種を書き換えない。
        前は直しの種を draw の引数 seed に代入していて、描き直しの種が直しの回数で変わっていた（同じ頼みと種で同じ絵に戻らない）"""
        from tests.test_atari_first import CLEAN_HAND, UniquePainter, base_checks, run

        def restart_after(progress):
            """描かれていない物が progress 回の直しで 1 つずつ減り、最後の 1 つは直らない相手。アタリで聞かれたら構図から描き直す"""
            painter = UniquePainter()
            things = ["hat", "bag", "ribbon", "glove"][:progress + 1]

            def redraws():
                return len([x for x in painter.log if x[0] == "redraw"])

            class C(base_checks(lambda _im: dict(CLEAN_HAND))):
                @staticmethod
                def request(image, prompt):
                    left = things[:max(1, len(things) - redraws())] if not pt.line_like(image) else []
                    return {"readable": True, "missing": left, "extra": [], "people": [], "body": []}

            answers = [phases.RESTART]
            got, _said, _kept = run(painter, C, ask=lambda *a: answers.pop(0) if answers else phases.GO_ON)
            self.assertEqual(answers, [])   # 聞かれて「構図から描き直す」を選んだ
            scratch = [k for k, x in enumerate(painter.log) if x[0] == "paint" and not x[3]]
            self.assertEqual(len(scratch), 2, painter.log)   # 白紙から描くのは、初めと利用者が選んだ 1 回だけ
            before = [x[1] for x in painter.log[:scratch[1]] if x[0] == "redraw"]
            moved = [m for r in got["history"] for m in r.get("mends", []) if m.get("result") == "進んだ"]
            return [painter.log[k][1] for k in scratch], before, moved

        seeds1, mends1, moved1 = restart_after(1)
        seeds3, mends3, moved3 = restart_after(3)
        self.assertEqual(seeds1, [5, 5 + phases.RESTART_RESEED + 1000])
        self.assertEqual(seeds3, seeds1)   # 進んだ直しが 1 回でも 3 回でも、描き直しの種は同じ
        self.assertEqual((len(moved1), len(moved3)), (1, 3), (moved1, moved3))   # 試験の前提: 描き直す前に直しが進んでいる
        self.assertGreater(len(set(mends3)), len(set(mends1)))   # 直しの種は、直した数で変わる（同じ入力を繰り返さない）
        self.assertNotIn(5, mends1 + mends3)


class AtariFlawsShrinkInPlaceTest(unittest.TestCase):
    def test_shrinking_atari_flaws_are_fixed_without_going_back(self):
        """アタリの描かれていない物が、土台の囲みの直しのたびに 2 → 1 → 0 と減るなら、諦めずに直しきって完成する。
        直すのは土台の囲みの中だけで、サムネイルと土台を種を替えて描き直さない（白紙から描くのは 1 回だけ）。
        前はアタリからサムネイルへ戻って種を替えて描き直し、その見張りが減っている崩れの数を見ていた"""
        from tests.test_atari_first import CLEAN_HAND, UniquePainter, base_checks, run
        painter = UniquePainter()

        def redraws():
            return len([x for x in painter.log if x[0] == "redraw"])

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                left = ["hat", "bag"][:max(0, 2 - redraws())] if not pt.line_like(image) else []
                return {"readable": True, "missing": left, "extra": [], "people": [], "body": []}

        got, said, _kept = run(painter, C)
        self.assertEqual(len([x for x in painter.log if x[0] == "paint" and not x[3]]), 1, painter.log)
        self.assertFalse([m for m in said if "サムネイルへ戻る" in m or "減らなくなった" in m], said)
        self.assertGreaterEqual(redraws(), 2, painter.log)
        self.assertTrue(got["complete"], got["left"])


class RedoRenewsLaterPhasesTest(unittest.TestCase):
    def test_words_at_detail_renew_phases_between(self):
        """「ディテール」で言葉を足してアタリから描き直したら、線画から影・ハイライトまでの工程も新しい回の記録になる。
        前は描き直した工程の記録だけを閉じ、間の工程（線画〜ハイライト）は前の回の記録に積み足していた。
        そのため工程の入り口の絵（形と線の見張りが戻す先）が描き直す前の絵のまま残り、直しの数えも前の回から持ち越していた"""
        answers = {8: [("words", "blue ribbon"), "go"]}

        def confirm(i, name, image, row):
            q = answers.get(i)
            return q.pop(0) if q else "go"
        C, _seen = checks(False)
        with TemporaryDirectory() as d, mock.patch.object(pt, "lines", lambda _im: {"readable": True, "gap": 0.0}):
            got = phases.draw(Painter(), "1girl, red scarf", 5, (64, 96), Path(d) / "k", checks=C, confirm=confirm)
        rows = [r["phase"] for r in got["history"]]
        again = rows[len(rows) - 1 - rows[::-1].index("アタリ"):]   # 描き直したアタリから後の記録
        for name in ("線画", "下塗り", "光源", "影", "ハイライト", "ディテール", "仕上げ"):
            self.assertIn(name, again, rows)


if __name__ == "__main__":
    unittest.main()
