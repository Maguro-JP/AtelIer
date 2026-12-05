"""言葉の模型（思考の模型）の答え待ちに「止める」を押したとき、止める知らせ（Stopped）を握りつぶさないか。

緊急停止は、旗を見ない重い処理の糸へ Stopped を 1 回だけ投げ込む（engine.kill_thread）。
言葉の模型を呼ぶ所が「模型が落ちても描く流れを止めない」ために例外を全部捨てていたので、投げ込んだ Stopped まで捨て、
そのまま次の重い処理（絵の模型の読み込みなど）へ進んで、止まるまで長く待たされた。
模型が落ちたときに描く流れを止めないことは変えず、止める知らせだけは外へ通す"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.ai.engine import Stopped  # noqa: E402


class StoppingModel:
    """答える途中で「止める」を押された言葉の模型"""
    path = None

    def ask(self, *a, **k):
        raise Stopped()


class BrokenModel:
    """落ちる言葉の模型（今までどおり、描く流れは止めない）"""
    path = None

    def ask(self, *a, **k):
        raise RuntimeError("壊れた")


class ChooseImageTest(unittest.TestCase):
    def _have(self):
        from atelier.models.catalog import all_images, style
        anime = [m for m in all_images() if style(m) == "anime"]
        return anime[:2]

    def test_stop_while_words_model_picks(self):
        from atelier.ai.choose import choose_image
        words = StoppingModel()
        words.ready = lambda: True
        with self.assertRaises(Stopped):
            choose_image("女の子", "1girl", words, have=self._have())

    def test_broken_words_model_still_picks(self):
        from atelier.ai.choose import choose_image
        words = BrokenModel()
        words.ready = lambda: True
        m, _why = choose_image("女の子", "1girl", words, have=self._have())
        self.assertIsNotNone(m)


class ThinkerTest(unittest.TestCase):
    def test_stop_while_complement(self):
        from atelier.ai import thinker
        with self.assertRaises(Stopped):
            thinker.complement("1girl", "線画", "手", flaws=["指の数"], model=StoppingModel())

    def test_stop_while_judge_belong(self):
        from atelier.ai import thinker
        with self.assertRaises(Stopped):
            thinker.judge_belong("1girl, uniform", ["skirt"], model=StoppingModel())

    def test_stop_while_research(self):
        from atelier.ai import thinker
        with self.assertRaises(Stopped):
            thinker.research("自転車", model=StoppingModel())

    def test_stop_while_judging_inventory_multiplicity_things(self):
        """棚卸し・物の重複・架空の物の判断（main で足された 3 つ）も、judge_belong と同じく止める知らせを通す"""
        from atelier.ai import thinker
        for judge in (thinker.judge_inventory, thinker.judge_multiplicity, thinker.judge_things):
            with self.subTest(judge=judge.__name__), self.assertRaises(Stopped):
                judge("1girl, uniform", ["chair"], model=StoppingModel())
            with self.subTest(judge=judge.__name__, broken=True):
                self.assertIsNone(judge("1girl, uniform", ["chair"], model=BrokenModel()))

    def test_broken_model_does_not_stop_flow(self):
        from atelier.ai import thinker
        self.assertEqual(thinker.complement("1girl", "線画", "手", flaws=["指の数"], model=BrokenModel())["source"], "none")
        self.assertIsNone(thinker.judge_belong("1girl", ["skirt"], model=BrokenModel()))
        self.assertEqual(thinker.research("自転車", model=BrokenModel())["checklist"], [])


if __name__ == "__main__":
    unittest.main()
