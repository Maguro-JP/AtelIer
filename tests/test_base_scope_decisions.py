"""決めたこと（docs/knowledge/decisions.md）に、0.1.94 で戻した土台の検品の広げ方が、生きている決まりとして残っていないかを見る。

0.1.78 と 0.1.79 は、精度優先の土台を選ぶ検品（atelier/ai/phases.py の base_parts）に頼んだ物・位置ずれ・画角・体の形を足し、
サムネイルの段から先へ進まなくなった。0.1.94 で土台は手・足・顔だけを見る形に戻したが、決めたことの行はそのままだった。
作業の前に決めたことを読む AI がその行を決まりとして扱うと、戻した形をもう一度入れてしまう（同じ形で 2 回入った前例がある）。
だから、base_parts と一緒に土台の広げた項目を書いた行は、「置き換え済み」の印か、今の形（手・足・顔だけ）を書いていなければ落とす。
精度優先の組み替え（2026-12-05）で base_parts は無くなり、土台は白紙から 1 回だけ描いて選び直さない。
土台を描き直さないことと、崩れた所を囲みの中だけで直すことは tests/test_finish_base.py が見る。
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECISIONS = ROOT / "docs" / "knowledge" / "decisions.md"
# 0.1.78〜0.1.93 に土台の検品へ足し、0.1.94 で外した項目
WIDENED = ("頼んだ物", "位置ずれ", "画角", "体から離れている物", "body_shape")


def base_scope_lines():
    """base_parts と、土台の広げた項目のどれかを一緒に書いた行（行番号、行）"""
    lines = DECISIONS.read_text(encoding="utf-8").splitlines()
    return [(n, line) for n, line in enumerate(lines, 1)
            if "base_parts" in line and any(k in line for k in WIDENED)]


class BaseScopeDecisionsTest(unittest.TestCase):
    def test_widened_base_check_is_not_left_as_a_live_decision(self):
        found = base_scope_lines()
        self.assertTrue(found, "base_parts の行が見つからない。決めたことの置き場か書き方が変わったら、この試験も合わせる")
        live = [f"{n}: {line[:80]}" for n, line in found if "置き換え済み" not in line and "手・足・顔だけ" not in line]
        self.assertEqual(live, [], "0.1.94 で戻した土台の検品の広げ方に、置き換え済みの印が無い")


if __name__ == "__main__":
    unittest.main()
