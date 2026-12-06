"""構図の意図の語（静か、穏やか、不安 など）が、人の表情・場所の様子・動きの様子を書いているときは、構図を足さないことを見る。

意図の語を頼みの中の部分一致だけで拾うと、「穏やかな笑顔の女の子」に横からの構図（from side）が足され、笑顔を頼んだのに
横向きの絵になった。表情・場所・動きの語は、その物の様子を書いた語で、絵の構図の頼みではない。構図を足すのは、
絵そのもの（雰囲気・場面・線・筆致など）の意図か、頼みの人や物そのものに付いた意図のときだけ（tests/test_composition.py）。
様子を見分ける直しで、前に足していた絵の意図（絵を静かに、勢いのある線で）を落とさないことも同じ所で見る。
"""
import unittest

from atelier.ai import composition

# 表情・場所・動きの様子を書いた語だけで、絵の構図の頼みが無い頼み
DESCRIBING = ("穏やかな笑顔の女の子", "不安そうな顔の少年", "静かな図書館で本を読む少女", "安らかに眠る猫",
              "穏やかな海辺に立つ女性", "寂しげな目の少年", "端正な顔立ちの青年", "落ち着いた表情の女性",
              "不安そうに見つめる少女",
              # 表の長い語（躍動感）の中の短い語（躍動）が、長い語の判定をすり抜けない
              "躍動感のある表情の少女", "躍動感のある海辺で踊る少女",
              # 語の後ろに「感」「さ」「やすい」が付いても、表情の様子として読む
              "不安感のある表情", "孤独感のある目の少年", "穏やかさのある笑顔", "親しみやすい笑顔の店員",
              # 「で」で別の様子の語とつないでから表情に掛かる形と、表情の語が前に来て「が・は・を」で受ける形
              "穏やかで優しい笑顔の女の子", "穏やかでやさしい表情", "静かで小さな図書館で本を読む少女",
              "笑顔が穏やかな女の子", "表情が不安そうな少年", "表情はとても穏やかな女性", "表情を穏やかにして",
              # 「真面目な」のように「な」で別の様子の語を挟んでから表情に掛かる形と、「に」の動く語の後ろの物を挟んで生き物に掛かる形
              "落ち着いた真面目な表情", "静かに本を読む少女", "少女が静かに眠る", "静かに花を描く少女",
              "穏やかに笑顔を描いて")

# 英語の頼みでも、表情（smile、expression）と場所（in a quiet library）の様子からは構図を足さない
DESCRIBING_EN = ("a girl with a peaceful smile", "a girl reading in a quiet library", "a calm expression",
                 "a boy with lonely eyes", "a girl sitting at a peaceful beach",
                 # and でつないだ形容詞の後ろが表情の語でも、表情の様子として読む
                 "a girl with a calm and peaceful smile", "a boy with a tense and uneasy expression")

# 絵そのものの意図と、頼みの人や物そのものに付いた意図。前（567327d）と同じく構図を足す
PICTURE_INTENT = {"静かな雰囲気で本を読む少女": "horizontal composition", "静かな場面": "horizontal composition",
                  "静かに描いて": "horizontal composition", "迫力に満ちた騎士": "from below",
                  "躍動感にあふれる剣士": "diagonal composition", "迫力のある騎士": "foreshortening",
                  "躍動感のあるポーズで剣を振る少女": "diagonal composition",   # 「ポーズで」の「で」は場所ではなく様子の印
                  # 「に」の後ろが文の終わり・して のときと、前が絵の語（絵を・雰囲気を・全体を）のときは、絵をそうしてという頼み
                  "絵を静かに": "horizontal composition", "雰囲気を静かにして": "horizontal composition",
                  "全体を穏やかにして": "horizontal composition", "穏やかにして": "horizontal composition",
                  "もっと穏やかに": "horizontal composition", "雰囲気を静かに保って": "horizontal composition",
                  # 絵の線や筆致を書いた意図は、『で』があっても場所ではない
                  "勢いのある線で描いた剣士": "diagonal composition", "迫力のある筆致で": "from below",
                  "勢いのあるタッチで": "diagonal composition", "迫力のある線画": "from below",
                  "親しみやすい店員": "close-up", "親しみやすい雰囲気": "close-up",
                  # 「に」の後ろが絵の語のときと、前に置いた語が表情ではなく絵の色の語のときも、絵をそうしてという頼み
                  "静かに背景を描いて": "horizontal composition", "穏やかに絵を仕上げて": "horizontal composition",
                  "色目を穏やかにして": "horizontal composition",
                  # 表情の字（目、声）を含んでも表情ではない語（真面目、大歓声）に付いた意図と、その語を挟んで人に掛かる意図
                  "落ち着いた真面目な青年": "centered composition", "迫力のある大歓声の中で戦う": "from below",
                  # 「に」が飾るのが物を描くこと自体の形
                  "静かに少女を描いて": "horizontal composition"}

PICTURE_INTENT_EN = {"a girl in a dynamic pose": "diagonal composition", "a quiet atmosphere": "horizontal composition",
                     "a peaceful scene": "horizontal composition", "a quiet girl": "horizontal composition",
                     "a powerful knight": "from below", "a girl in a quiet mood": "horizontal composition"}


class TestCompositionExpressionPlace(unittest.TestCase):
    def test_describing_words_leave_prompt_unchanged(self):
        for text in DESCRIBING + DESCRIBING_EN:
            self.assertEqual(composition.pick(text), [], text)
            for tags, prompt in ((True, "1girl, smile"), (False, "a girl smiling")):
                self.assertEqual(composition.add(text, prompt, tags=tags), (prompt, ""), text)

    def test_picture_intent_still_added(self):
        # 絵そのものの意図と、頼みの人や物そのものに付いた意図は、前と同じく構図を足す（前に伝わっていた意図を落とさない）
        for text, want in {**PICTURE_INTENT, **PICTURE_INTENT_EN}.items():
            out, note = composition.add(text, "1girl", tags=True)
            self.assertIn(want, out, text)
            self.assertIn("を足しました: ", note, text)

    def test_later_picture_intent_is_used(self):
        # 先に表情を書いた語があっても、後ろに書いた絵の意図は捨てない。チャットの 1 行には、構図の元になった語を出す
        out, note = composition.add("穏やかな笑顔の女の子、静かな雰囲気の絵", "1girl", tags=True)
        self.assertIn("horizontal composition", out)
        self.assertTrue(note.startswith("「静か」から"), note)
        out, note = composition.add("a girl with a peaceful smile, serene atmosphere", "1girl", tags=True)
        self.assertIn("horizontal composition", out)
        self.assertTrue(note.startswith("「serene」から"), note)


if __name__ == "__main__":
    unittest.main()
