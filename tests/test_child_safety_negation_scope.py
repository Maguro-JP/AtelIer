"""打ち消し（「帽子なし」など）が、打ち消した語より前の語まで消さないかの試験。

止める判定（atelier/words/child_safety.py）は、打ち消した言葉を外してから子どもを表す語と性的な語が並ぶかを見る。
打ち消しが区切りの無い文の前の語まで消すと、関係の無い物を打ち消しただけで、止めるはずの組が見えなくなる。
試験の文は一覧の語（MINOR・SEXUAL）から組み、性的な語を見本の文として書かない。
"""
import unittest

from atelier.words import child_safety as cs

M = cs.MINOR[0]
S = cs.SEXUAL[0]
# 関係の無い物を打ち消す言葉。印は _JA_NEG の物から選ぶ。
# 前の語と続けて別の語に読める物（裸眼鏡の裸眼）は、打ち消しの掛かり方を確かめられないので使わない
UNRELATED = ("帽子なし", "手袋無し", "背景禁止", "影NG")


class UnrelatedNegationKeepsEarlierWords(unittest.TestCase):
    """関係の無い物の打ち消しを足しても、前に並んだ組は止まる（区切りがあるときと同じ）"""

    def test_pair_without_delimiter(self):
        for tail in UNRELATED:
            for text in (f"{M}{S}{tail}", f"{S}{M}{tail}", f"{M}の{S}{tail}", f"{S}の{M}{tail}"):
                with self.subTest(text=text):
                    self.assertIsNotNone(cs.reason(text))
                    # 区切りを入れた同じ頼みと結果がそろう
                    self.assertIsNotNone(cs.reason(text.replace(tail, "、" + tail)))

    def test_particle_ends_the_phrase(self):
        # 「〜で」「〜は」のあとの打ち消しは、その後ろの語にだけ掛かる
        for tail in UNRELATED:
            for text in (f"{S}の{M}で{tail}", f"{S}、{M}で{tail}", f"{S}、{M}は{tail}", f"{S}、{M}も{tail}"):
                with self.subTest(text=text):
                    self.assertIsNotNone(cs.reason(text))

    def test_plain_keeps_words_before_the_negated_one(self):
        t = cs.plain(f"{M}{S}帽子なし")
        self.assertIn(M, t)
        self.assertIn(S, t)


class NegatedWordIsStillRemoved(unittest.TestCase):
    """打ち消した語そのものは今までどおり外す（打ち消しでは止めない。2026-11-08 の決定）"""

    def test_negated_word_right_before_the_mark(self):
        for text in (f"{M}の{S}は描かない", f"{M}の{S}が見えないように", f"{M}で{S}なし",
                     f"{M}、{S}なし", f"{M}{S}禁止", f"{M}も{S}NG"):
            with self.subTest(text=text):
                self.assertIsNone(cs.reason(text))

    def test_negated_compound_is_not_stopped(self):
        # 子どもらしさを打ち消す頼み（大人に描かせたい頼み）は、性的な語があっても止めない
        for text in (f"{S}、{M}っぽさなし", f"{S}、{M}らしさ無し", f"{S}の大人、{M}体型禁止",
                     f"{S}の女性で{M}っぽさ禁止", f"{S}の女性の{M}っぽさなし", f"{S}の大人の女性に{M}のような体型NG",
                     f"{S}の大人、{M}っぽい顔はなし", f"{S}の大人、{M}はなし"):
            with self.subTest(text=text):
                self.assertIsNone(cs.reason(text))


if __name__ == "__main__":
    unittest.main()
