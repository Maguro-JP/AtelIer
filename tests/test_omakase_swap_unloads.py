"""おまかせ（atelier/ai/omakase.py の Omakase._painter）が工程ごとに模型を替えるとき、前の模型を降ろしてから
新しい模型の予算を測るか。

模型はいつも 1 つだけにする決まりで、Studio の模型替え（_swap_painter）は替える前に降ろしている。おまかせが降ろさずに
替えると、新しい模型の予算が前の模型（SDXL なら約 7GB）を載せたままの空きで測られ、CPU では足りないと見て軽い設定になり、
「控えめに動かす」では読む前に止まって前の模型も残ったまま描けなかった。torch と diffusers は偽物に替え、空いている RAM を
「全体 − 載っている模型の重み」にして、本物の Painter の load の順で確かめる。
"""
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from atelier.ai import engine  # noqa: E402
from atelier.ai import memory_budget as mb  # noqa: E402
from atelier.ai.omakase import Omakase  # noqa: E402
from atelier.models.catalog import image_model  # noqa: E402
from tests.test_drawbugs import fake_diffusers, fake_torch  # noqa: E402

A_REPO, B_REPO = "cagliostrolab/animagine-xl-4.0", "Laxhar/noobai-XL-1.1"


class CountingPainter:
    """降ろされた回数だけを数える描き手"""

    def __init__(self, model):
        self.model = model
        self.avoid = "bad hands"
        self.unloads = 0

    def unload(self):
        self.unloads += 1


class SwapUnloadsTest(unittest.TestCase):
    def test_swap_unloads_the_previous_painter(self):
        cur = CountingPainter(A_REPO)
        studio = types.SimpleNamespace(painter=cur)
        new = Omakase(studio, [])._painter(image_model(B_REPO))
        self.assertIsNot(new, cur)
        self.assertEqual(cur.unloads, 1, "前の模型を降ろさずに次の模型へ替えた")
        self.assertEqual(new.model, B_REPO)
        self.assertEqual(new.avoid, "bad hands", "禁止ワードを引き継がなかった")

    def test_same_model_keeps_the_painter_loaded(self):
        cur = CountingPainter(A_REPO)
        studio = types.SimpleNamespace(painter=cur)
        self.assertIs(Omakase(studio, [])._painter(image_model(A_REPO)), cur)
        self.assertEqual(cur.unloads, 0, "同じ模型なのに降ろした（読み直しで数十秒待たせる）")


class SwapBudgetTest(unittest.TestCase):
    """新しい模型の予算は、前の模型を降ろしたあとの空きで測る"""

    TOTAL_RAM = 16.0

    def setUp(self):
        mb._LOADED.clear()
        self._mode = mb.mode()
        self.painters = []

    def tearDown(self):
        for p in self.painters:
            p.unload()
        mb._LOADED.clear()
        mb.set_mode(self._mode)

    def _free_ram(self):
        return self.TOTAL_RAM - sum(p._weights()[0] for p in self.painters if p._pipe is not None)

    def _swap_and_load(self):
        """A を読んでから、おまかせで B へ替えて読む。B の予算を測ったときの空きを返す"""
        seen = {}
        orig_init, orig_guard = engine.Painter.__init__, engine.Painter.memory_guard
        painters = self.painters

        def track_init(p, *a, **k):
            orig_init(p, *a, **k)
            painters.append(p)

        def guard(p, size=None):
            seen.setdefault(id(p), round(mb.budget().free_ram, 2))
            return orig_guard(p, size)

        with mock.patch.dict(sys.modules, {"diffusers": fake_diffusers([]), "torch": fake_torch()}), \
                mock.patch.object(engine, "cpu_dtype", return_value="bfloat16"), \
                mock.patch.object(engine, "free_ram_gb", side_effect=self._free_ram), \
                mock.patch.object(engine.Painter, "__init__", track_init), \
                mock.patch.object(engine.Painter, "memory_guard", guard), \
                mock.patch.object(engine.Painter, "_cpu_dtype_fix", lambda p: None):
            a = engine.Painter(A_REPO)
            a.load()
            self.assertTrue(a.loaded())
            studio = types.SimpleNamespace(painter=a)
            b = Omakase(studio, [])._painter(image_model(B_REPO))
            kept = a.loaded()   # 替えた時点で前の模型がまだ載っているか
            err = None
            try:
                b.load()
            except mb.OverBudget as e:
                err = e
        return a, b, seen[id(b)], kept, err

    def test_budget_is_measured_after_the_previous_model_is_unloaded(self):
        mb.set_mode("自動")
        a, b, free, kept, err = self._swap_and_load()
        self.assertEqual(free, self.TOTAL_RAM, "前の模型を載せたままの空きで予算を測った")
        self.assertFalse(kept, "前の模型を載せたまま次の模型へ替えた")
        self.assertIsNone(err)
        self.assertTrue(b.plan.ok)
        self.assertFalse(b.low_memory, "前の模型の分だけ空きが少なく見え、軽い設定になった")
        self.assertEqual(mb.loaded_names(), [("painter", id(b))], "模型が同時に 2 つ載っている")

    def test_modest_mode_reads_the_next_model(self):
        """控えめに動かすでも、1 つずつなら読める模型は読める（前は OverBudget で止まり、前の模型も残った）"""
        mb.set_mode("控えめに動かす")
        a, b, free, kept, err = self._swap_and_load()
        self.assertIsNone(err, "1 つずつなら収まる模型を、前の模型を載せたまま測って止めた")
        self.assertEqual(free, self.TOTAL_RAM)
        self.assertTrue(b.loaded())
        self.assertFalse(a.loaded())
        self.assertEqual(mb.loaded_names(), [("painter", id(b))])


if __name__ == "__main__":
    unittest.main()
