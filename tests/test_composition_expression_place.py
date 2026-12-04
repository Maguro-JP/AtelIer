"""構図の意図の語（静か、穏やか、不安 など）が、人の表情・場所の様子・動きの様子を書いているときは、構図を足さないことを見る。

意図の語を頼みの中の部分一致だけで拾うと、「穏やかな笑顔の女の子」に横からの構図（from side）が足され、笑顔を頼んだのに
横向きの絵になった。表情・場所・動きの語は、その物の様子を書いた語で、絵の構図の頼みではない。構図を足すのは、
絵そのもの（雰囲気・場面・画面など）の意図か、頼みの中の人や物そのものに付いた意図のときだけ（tests/test_composition.py）。
"""
import unittest

from atelier.ai import composition

# 表情・場所・動きの様子を書いた語だけで、絵の構図の頼みが無い頼み
DESCRIBING = ("穏やかな笑顔の女の子", "不安そうな顔の少年", "静かな図書館で本を読む少女", "安らかに眠る猫",
              "穏やかな海辺に立つ女性", "寂しげな目の少年", "端正な顔立ちの青年", "落ち着いた表情の女性",
              "不安そうに見つめる少女")


class TestCompositionExpressionPlace(unittest.TestCase):
    def test_describing_words_leave_prompt_unchanged(self):
        for text in DESCRIBING:
            self.assertEqual(composition.pick(text), [], text)
            for tags, prompt in ((True, "1girl, smile"), (False, "a girl smiling")):
                self.assertEqual(composition.add(text, prompt, tags=tags), (prompt, ""), text)

    def test_picture_intent_still_added(self):
        # 絵そのものの意図と、頼みの人や物そのものに付いた意図は、前と同じく構図を足す（前に伝わっていた意図を落とさない）
        cases = {"静かな雰囲気で本を読む少女": "horizontal composition", "静かな場面": "horizontal composition",
                 "静かに描いて": "horizontal composition", "迫力に満ちた騎士": "from below",
                 "躍動感にあふれる剣士": "diagonal composition", "迫力のある騎士": "foreshortening",
                 "躍動感のあるポーズで剣を振る少女": "diagonal composition"}   # 「ポーズで」の「で」は場所ではなく様子の印
        for text, want in cases.items():
            out, note = composition.add(text, "1girl", tags=True)
            self.assertIn(want, out, text)
            self.assertIn("を足しました: ", note, text)

    def test_later_picture_intent_is_used(self):
        # 先に表情を書いた語があっても、後ろに書いた絵の意図は捨てない。チャットの 1 行には、構図の元になった語を出す
        out, note = composition.add("穏やかな笑顔の女の子、静かな雰囲気の絵", "1girl", tags=True)
        self.assertIn("horizontal composition", out)
        self.assertTrue(note.startswith("「静か」から"), note)


if __name__ == "__main__":
    unittest.main()
