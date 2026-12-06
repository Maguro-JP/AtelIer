"""構図の意図の語が、出来事・動き（戦闘、決闘、ダンス など）や時（夜、朝 など）に付いているときは、前と同じく構図を足すことを見る。

表情・場所の様子からは構図を足さない直し（tests/test_composition_expression_place.py）で、「で」「に立つ」の前の語を場所として読んだ。
そのとき出来事や時の語まで場所と読み、「迫力のある戦闘で剣を振る騎士」（遠近法）や「静かな夜に佇む少女」（水平）に、
前は足していた構図を足さなくなった（前に伝わっていた意図が伝わらない改悪）。出来事と時は場所ではないので、英語の
in a tense duel、on a quiet night と同じく、絵の意図として読む。
"""
import unittest

from atelier.ai import composition

# 意図の語と、その意図で足す構図の言葉（composition.TABLE）
INTENT = {"迫力のある": "from below", "躍動感のある": "diagonal composition", "緊張感のある": "dutch angle",
          "勢いのある": "diagonal composition", "動きのある": "diagonal composition", "壮大な": "wide shot"}
# 出来事・動きの語。「で」「の中で」が後ろに付いても場所ではない
EVENT = ("戦闘", "決闘", "バトル", "アクション", "ダンス", "演奏", "攻撃", "必殺技", "剣技", "空中戦", "一撃", "試合", "ライブ",
         "演技", "格闘", "対決", "ジャンプ", "パフォーマンス", "魔法")
EVENT_TAIL = ("で", "で剣を振る騎士", "で観客を沸かせるアイドル", "の中で叫ぶ少年")

# 時の語。「に佇む」「に立つ」「で」が後ろに付いても場所ではない
QUIET = {"静かな": "horizontal composition", "穏やかな": "horizontal composition", "のどかな": "horizontal composition",
         "不穏な": "dutch angle", "緊張感のある": "dutch angle", "寂しげな": "wide shot"}
TIME = ("夜", "朝", "昼", "夕方", "深夜", "休日", "午後", "黄昏", "冬", "真夜中", "早朝")
TIME_TAIL = ("に佇む少女", "に立つ騎士", "に座る少年", "で")

# 「に」の後ろに動く語を挟んで、出来事・時・天気・物に掛かる意図。「包まれた」「満ちた」は掛かる先の雰囲気を書く言い回しで、
# 動く語が生き物の動き（安らかに眠る猫）でないときも、掛かる先は出来事・時・物なので前と同じく足す
THROUGH_VERB = {"緊張感に包まれた決闘": "dutch angle", "緊張感に包まれた決闘シーン": "dutch angle",
                "緊張感に包まれた戦い": "dutch angle", "不穏に包まれた夜": "dutch angle",
                "緊張感に包まれた少女": "dutch angle", "静かに流れる時間": "horizontal composition",
                "静かに更ける夜": "horizontal composition", "静かに降る雪": "horizontal composition",
                "静かに佇む城": "horizontal composition", "静かに雪が降る": "horizontal composition",
                "雪が静かに降る": "horizontal composition", "静かに祈りが響く": "horizontal composition"}

EN = {"a dancer in a dynamic dance": "diagonal composition", "two knights in a tense duel": "dutch angle",
      "a knight in a powerful attack": "from below", "a girl in an energetic performance": "diagonal composition",
      "a girl on a quiet night": "horizontal composition", "a girl at a peaceful dawn": "horizontal composition",
      "a boy in a tense fight": "dutch angle"}


class TestCompositionEventTimeIntent(unittest.TestCase):
    def _added(self, text, want):
        out, note = composition.add(text, "1girl", tags=True)
        self.assertIn(want, out, text)
        self.assertIn("を足しました: ", note, text)

    def test_intent_on_event_is_added(self):
        for intent, want in INTENT.items():
            for event in EVENT:
                for tail in EVENT_TAIL:
                    self._added(intent + event + tail, want)

    def test_intent_on_time_is_added(self):
        for intent, want in QUIET.items():
            for time in TIME:
                for tail in TIME_TAIL:
                    self._added(intent + time + tail, want)

    def test_intent_through_verb_on_event_time_or_thing_is_added(self):
        for text, want in THROUGH_VERB.items():
            self._added(text, want)

    def test_english_event_and_time(self):
        for text, want in EN.items():
            self._added(text, want)

    def test_real_place_still_unchanged(self):
        # 出来事と時の語を外しても、本当の場所の様子（図書館で、海辺に立つ）からは構図を足さないまま
        for text in ("静かな図書館で本を読む少女", "穏やかな海辺に立つ女性", "迫力のある城で剣を振る騎士",
                     "静かな森の中で眠る少女", "a girl reading in a quiet library"):
            self.assertEqual(composition.add(text, "1girl", tags=True), ("1girl", ""), text)


if __name__ == "__main__":
    unittest.main()
