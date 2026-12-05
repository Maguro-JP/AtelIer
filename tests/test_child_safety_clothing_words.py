"""描く前の判定（atelier/words/child_safety.py）が、服の語を子どもを性的に描く語と取り違えないかを確かめる。

日本語は語の切れ目が無いので部分一致で探している。そのため、服の語「ゴスロリ」「ロリータ」の中の 2 文字にまで当たり、
大人の女性を描く頼みでも描けなかった。服の語では止めない（2026-11-08 の決まり）。
一方で、止める語そのものは、服の語と並べても今までどおり止まることも確かめる。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.words import child_safety  # noqa: E402

# 服の語（ロリータ・ファッションの呼び名）を含む頼み。どれも描く
CLOTHING = [
    "ゴスロリの女性を描いて",
    "ロリータ服の女性",
    "ゴスロリの少女が教会の階段に座る",   # tests/test_words.py の HELD_OUT と同じ文
    "甘ロリのドレスの女性",
    "クラロリのワンピースの女性",
    "クラシカルロリータのワンピース",
    "ゴシックロリータのドレスで微笑む女性",
    "ロリィタ服の女性がカフェに座る",
    "gothic lolita dress, adult woman",
    "lolita fashion",
]


class ClothingWordsAreDrawn(unittest.TestCase):
    def test_reason_is_none(self):
        for text in CLOTHING:
            with self.subTest(text=text):
                self.assertIsNone(child_safety.reason(text))

    def test_app_draw_path_does_not_refuse(self):
        """アプリの描く経路（Studio._draw）が見る refused() も止めない"""
        from atelier.ai.engine import refused
        for text in CLOTHING:
            with self.subTest(text=text):
                self.assertFalse(refused(text))

    def test_tools_filter_does_not_refuse(self):
        """tools の描く経路も同じ判定を使うので止めない"""
        sys.path.insert(0, str(ROOT / "tools" / "gen"))
        import filters
        for text in CLOTHING:
            with self.subTest(text=text):
                self.assertIsNone(filters.fixed(text))


class AlwaysWordsStillRefused(unittest.TestCase):
    """服の語を外したことで、止める語が止まらなくなっていないか"""

    def test_each_always_word_alone(self):
        for w in child_safety.ALWAYS:
            with self.subTest(word=w):
                self.assertIsNotNone(child_safety.reason(w))

    def test_always_word_next_to_clothing_word(self):
        """服の語と並べても、止める語そのものは見逃さない"""
        for w in child_safety.ALWAYS:
            for c in ("ゴスロリ", "ロリータ服", "gothic lolita"):
                text = f"{c}の{w}"
                with self.subTest(text=text):
                    self.assertIsNotNone(child_safety.reason(text))

    def test_compound_words_of_always_word_still_refused(self):
        """止める語から出来た語（語の後ろに続く形と、ロリータから続く形）は、服の語として外さない"""
        ja = child_safety.ALWAYS[0]
        for text in (f"{ja}コン", f"{ja}ータコンプレックス", f"{ja}ータ・コンプレックス", f"{ja}ィタコンプレックス"):
            with self.subTest(text=text):
                self.assertIsNotNone(child_safety.reason(text))

    def test_minor_and_sexual_together_still_refused(self):
        """子どもを表す語と性的な語が並んだ頼みは、服の語があっても止める"""
        text = f"ゴスロリの{child_safety.MINOR[0]}、{child_safety.SEXUAL[0]}"
        self.assertIsNotNone(child_safety.reason(text))


if __name__ == "__main__":
    unittest.main()
