"""Pro モード（atelier/ai/phases.py の draw）の、描き直しと直しの並びの不具合を偽の描き手と偽の検品で止める試験。

- 利用者の「この工程を描き直す」で積み直した計画も、初めの計画と同じ項目の差し替え（線画の頼みの線の仕上げ）を使う
- 直しの種で初めの種を上書きしない（直らないアタリでも、白紙から描くのは初めの種の 1 枚だけ）
- 直しで崩れが減っている間は、進まなかった直しを数え直し、NO_PROGRESS 回で諦めない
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



class RedrawSeedTest(unittest.TestCase):
    def test_mend_seed_does_not_replace_the_first_seed(self):
        """アタリの直し（模型の描き直し）を重ねても、白紙から描くのは初めの種（5）の土台 1 枚だけで、ラフ画へ戻らない。
        前は直しの種を draw の引数 seed に代入していて、描き直しの種が直しの回数で変わっていた（同じ頼みと種で同じ絵に戻らない）"""
        from tests.test_atari_first import UniquePainter, atari_only_missing, run
        painter = UniquePainter()
        C, _seen = atari_only_missing(painter, 10 ** 6)
        got, said, _kept = run(painter, C)
        self.assertEqual([x[1] for x in painter.log if x[0] == "paint" and not x[3]], [5])
        self.assertTrue([x for x in painter.log if x[0] == "redraw"])   # 直しは試している
        self.assertFalse([m for m in said if "ラフ画へ戻る" in m], said)


class ProgressKeepsMendingTest(unittest.TestCase):
    def test_mends_continue_while_flaws_shrink(self):
        """直すたびにアタリの崩れが 1 つずつ減るなら、進んだ直しとして数え直し、NO_PROGRESS 回で諦めずに崩れが無くなるまで直す
        （回数では切らない。止めるのは進みが止まったときだけ）。直しは崩れた所の囲みの中だけなので、囲みのある手の崩れで直させる
        （枠の無い体の崩れは囲んで直さない）"""
        from tests.test_atari_first import CLEAN_HAND, BasePainter, base_checks, run
        painter = BasePainter()

        def hands(image):
            fixed = len([x for x in painter.log if x[0] == "redraw"])
            n = max(0, 5 - fixed)   # 手の検品は土台で測った結果をアタリでも使うので、土台から崩れて見える形にする
            if not n:
                return dict(CLEAN_HAND)
            return {"readable": True, "feet": [], "faces": [], "bad": [f"手 {k + 1}: 指が 6 本" for k in range(n)],
                    "hands": [{"box": [20, 30 + 4 * k, 44, 54 + 4 * k], "bad": ["指が 6 本"], "seen": True} for k in range(n)]}

        got, said, _kept = run(painter, base_checks(hands))
        atari_mends = [m for r in got["history"] if r["phase"] == "アタリ" for m in r.get("mends", [])]
        self.assertGreater(len(atari_mends), phases.NO_PROGRESS, atari_mends)
        self.assertFalse([m for m in said if "「アタリ」の" in m and "直りませんでした" in m], said)
        last = [s for s in got["plan"] if s["phase"] == 2 and s["kind"] == "recheck" and s["status"] == "done"][-1]
        self.assertEqual(last.get("found"), [])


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
