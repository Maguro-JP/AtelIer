"""おまかせ・お気に入りの流れで 2 段（構図の模型 → 仕上げ）になった回にも、AI の欄の作風と意図の言葉の構図が模型に届くか。

1 つの模型で描く回（Omakase.run の _prompt と composition.add）と、描き方を 2 段に決めた回（Studio._draw_two）は
作風と構図を足している。おまかせの 2 段（omakase._compose_two）だけが訳しか渡さず、選んだ作風と「迫力」などから足すはずの
構図が仕上げに届かず、検品と保存の頼みの言葉にも入っていなかった。模型を読まずに確かめるため、段の処理（run_stages）だけを
渡された言葉を覚える偽物に替え、_compose_two から先は本物を通す。
"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image

from atelier.ai import composition, omakase
from atelier.ai import two_stage as twostage
from tests.test_omakase import COMPOSE, DIT, FakePainter, FakeStudio

STYLE = "watercolor"
POWER = next(c for ja, _en, c in composition.TABLE if "迫力" in ja)   # 「迫力」から選ぶ構図（あおり）


class OmakaseTwoStageStyleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"ATELIER_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def draw(self, text, style):
        """2 段の部品がそろったおまかせで描き、段の処理・検品・保存に渡った言葉を返す"""
        st = FakeStudio(Path(self.tmp.name))
        st._two_stage_models = lambda base, ref, say: (DIT, COMPOSE)
        passed, checked, said = [], [], []

        def run_stages(sentence, tags, seed, comp, render, size, keep, variant, say=print, stopped=lambda: False, negative=""):
            passed.append((sentence, tags))
            keep.mkdir(parents=True, exist_ok=True)
            path = keep / "3-finish.png"
            Image.new("RGB", tuple(size), "white").save(path)
            return path

        def check(image, prompt):
            checked.append(prompt)
            return {"readable": True, "bad": [], "regions": []}

        # 取得済みの模型が 1 つだけなので、乱数に頼らず最初の構図は 2 段で描く（Omakase.run の use_two）
        with mock.patch.object(twostage, "run_stages", run_stages):
            omakase.draw(st, text, 1, said.append, have=[COMPOSE], painter_for=lambda m: FakePainter(m.repo, []),
                         check=check, style=style, size=(64, 64))
        self.assertEqual(len(passed), 1, "2 段で描いていない")
        self.assertEqual(st.saved[1]["omakase"]["steps"][0]["stage"], "構図（2 段）")
        return passed[0], checked, st.saved[1], said

    def test_style_and_intent_composition_reach_the_finish(self):
        (sentence, tags), checked, saved, said = self.draw("迫力のある騎士", STYLE)
        # 仕上げ（タグで頼む模型）には作風と構図のタグ、構図の模型（文で頼む模型）には構図の文が届く（Studio._draw_two と同じ）
        self.assertIn(STYLE, tags)
        for t in POWER.tags:
            self.assertIn(t, tags)
        self.assertIn(POWER.sentence, sentence)
        # 検品と保存の頼みの言葉も、模型に渡した言葉と同じにする（記録の作風と模型に渡った言葉を食い違わせない）
        self.assertEqual(checked[0], tags)
        self.assertEqual(saved["prompt"], tags)
        self.assertEqual(saved["style"], STYLE)
        # 構図を足した知らせは Omakase.run の 1 行だけで、2 段の側で繰り返さない
        self.assertEqual(sum("を足しました" in m for m in said), 1, said)

    def test_nothing_is_added_without_style_or_intent(self):
        # 作風を選ばず、意図の言葉も書いていなければ、訳のほかに言葉を足さない（頼んでいない言葉を足さない）
        # 偽の言葉の模型は頼みをそのまま返すので、日本語を除かれない英語の頼みで、渡った言葉が訳と同じかを見る
        (sentence, tags), _checked, saved, _said = self.draw("knight", "")
        self.assertEqual(tags, "tags: knight")
        self.assertEqual(sentence, "sentence: knight")
        self.assertEqual(saved["prompt"], tags)


if __name__ == "__main__":
    unittest.main()
