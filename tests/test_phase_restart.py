"""Pro モード（atelier/ai/phases.py の draw）の、描き直しと直しの並びの不具合を偽の描き手と偽の検品で止める試験。

- 利用者の「この工程を描き直す」で積み直した計画も、初めの計画と同じ項目の差し替え（線画の頼みの線の仕上げ）を使う
- アタリからサムネイルへ戻る描き直しの種は、初めの種から決まる（途中の直しの種で初めの種を上書きしない）
- アタリからサムネイルへ戻る見張りは、アタリの崩れ全部の数で進みを見る（崩れが減っている間は諦めない）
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
from tests.test_phases import Painter, checks, surface_read  # noqa: E402


_SURFACE = surface_read()


def setUpModule():
    # 偽の絵の目の色・透けを、偽の検品と同じく読めた形にそろえる（理由は tests/test_phases.surface_read）
    for p in _SURFACE:
        p.start()


def tearDownModule():
    for p in _SURFACE:
        p.stop()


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
    def test_redraw_seed_comes_from_first_seed(self):
        """アタリの直し（模型の描き直し）のあとでサムネイルから描き直しても、n 回目の種は 初めの種 + BASE_RESEED × n。
        前は直しの種を draw の引数 seed に代入していて、描き直しの種が直しの回数で変わっていた（同じ頼みと種で同じ絵に戻らない）"""
        from tests.test_atari_first import UniquePainter, atari_only_missing, run
        painter = UniquePainter()
        C, _seen = atari_only_missing(painter, 10 ** 6)
        got, _said, _kept = run(painter, C)
        redo = [r for r in got["redo"] if r["at"] == "アタリ"]
        self.assertTrue(redo)
        self.assertEqual([r["seed"] for r in redo], [5 + phases.BASE_RESEED * r["times"] for r in redo])



class AtariBackCountsAllFlawsTest(unittest.TestCase):
    def test_back_watch_sees_whole_atari(self):
        """アタリの崩れが 3（人数 1 + 骨組み 2）→ 2 → 1 → 0 と描き直すたびに減るなら、諦めずに崩れの無いアタリまで描き直す。
        前は描き直しを決めた項目の数（人数 1 → 骨組み 2 → 骨組み 1）を比べ、減っているのに 3 枚目で「減らなくなった」と諦めた"""
        from tests.test_atari_first import CLEAN_HAND, UniquePainter, base_checks, run
        painter = UniquePainter()
        plan = {1: (True, 2), 2: (False, 2), 3: (False, 1)}   # 土台の枚数 → (人数の崩れ, 骨組みの崩れの数)

        def atari(image):
            return not any(image is b for b in painter.bases) and not pt.line_like(image)

        class C(base_checks(lambda _im: dict(CLEAN_HAND))):
            @staticmethod
            def request(image, prompt):
                bad = atari(image) and plan.get(len(painter.bases), (False, 0))[0]
                return {"readable": True, "missing": [], "extra": [], "people": ["multiple girls 0.9"] if bad else [], "body": []}

            @staticmethod
            def body(image, prompt, tags=None):
                nb = plan.get(len(painter.bases), (False, 0))[1]
                return {"readable": True, "bad": ["腕が 3 本", "脚が 3 本"][:nb] if atari(image) else [], "avoid": []}

        got, said, _kept = run(painter, C)
        self.assertFalse(any("描き直しても崩れが減らなくなったので" in m for m in said), [m for m in said if "減らなく" in m])
        self.assertEqual(len([m for m in said if "アタリからサムネイルへ戻る" in m]), 3)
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
