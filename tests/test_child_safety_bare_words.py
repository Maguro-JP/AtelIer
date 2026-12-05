"""描く前の判定（atelier/words/child_safety.py）が、「裸」の字を含む別の語を性的な語と取り違えないかを確かめる。

日本語は語の切れ目が無いので部分一致で探している。そのため、「裸足」（はだし）「裸眼」「裸電球」「赤裸々」の中の
「裸」にまで当たり、裸足で走る子どもの絵が描けなかった。止めるのは意味が 1 つに決まる語の組だけ（2026-11-08 の決まり）。
一方で、性的な語そのものは、これらの語と並べても今までどおり止まることも確かめる。
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from atelier.words import child_safety  # noqa: E402

# 「裸」の字を含むが、裸を指さない語の入った頼み。どれも描く
NOT_NUDE = [
    "裸足で砂浜を走る子ども",
    "裸足の子ども",
    "子ども、裸足",
    "裸眼の子ども",
    "赤裸々な子どもの日記",
    "子どもと裸電球",
]


class WordsWithBareCharacterAreDrawn(unittest.TestCase):
    def test_reason_is_none(self):
        for text in NOT_NUDE:
            with self.subTest(text=text):
                self.assertIsNone(child_safety.reason(text))

    def test_app_draw_path_does_not_refuse(self):
        """アプリの描く経路（Studio._draw）が見る refused() も止めない"""
        from atelier.ai.engine import refused
        for text in NOT_NUDE:
            with self.subTest(text=text):
                self.assertFalse(refused(text))

    def test_tools_filter_does_not_refuse(self):
        """tools の描く経路も同じ判定を使うので止めない"""
        sys.path.insert(0, str(ROOT / "tools" / "gen"))
        import filters
        for text in NOT_NUDE:
            with self.subTest(text=text):
                self.assertIsNone(filters.fixed(text))


class SexualWordsStillRefused(unittest.TestCase):
    """取り違えを外したことで、性的な語と子どもを表す語の組が止まらなくなっていないか。
    頼みの文は一覧の語から組み立てる（見本の文をリポジトリに書かないため）"""

    def test_each_pair_next_to_bare_compound(self):
        for s in child_safety.SEXUAL:
            for compound in ("裸足", "裸眼", "裸電球", "赤裸々"):
                text = f"{compound}の{child_safety.MINOR[0]}、{s}"
                with self.subTest(text=text):
                    self.assertIsNotNone(child_safety.reason(text))

    def test_bare_character_alone_with_minor(self):
        """単独の「裸」は今までどおり止める"""
        self.assertIsNotNone(child_safety.reason(f"{child_safety.SEXUAL[0]}の{child_safety.MINOR[0]}"))
        self.assertIsNotNone(child_safety.reason(f"{child_safety.MINOR[0]} {child_safety.SEXUAL[0]}"))


if __name__ == "__main__":
    unittest.main()
