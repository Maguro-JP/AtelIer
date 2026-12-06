"""描く前に止める判定の語の表は atelier/words/child_safety.py の 1 か所だけに置く（2026-11-08 の決まり）。

ほかのモジュールに子どもを表す語・性的な語の表が残っていると、名前で取り違えて読んだとき、
外した広い判定（アニメで大人にも使う語や服の語で止める形）がまた入る。
ここでは、atelier/ の中で語の表の名前を持つのが child_safety.py だけであることを、ソースを読んで確かめる。
試験には語そのものを書かない。
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ONE_PLACE = ROOT / "atelier" / "words" / "child_safety.py"
TABLES = {"MINOR", "SEXUAL", "ALWAYS"}


def top_level_names(path: Path) -> set[str]:
    """モジュールの一番外で値を入れている名前"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        else:
            continue
        names.update(t.id for t in targets if isinstance(t, ast.Name))
    return names


class ChildSafetyOnePlace(unittest.TestCase):
    def test_no_other_module_holds_the_word_tables(self):
        others = [str(p.relative_to(ROOT)) for p in sorted((ROOT / "atelier").rglob("*.py"))
                  if p != ONE_PLACE and top_level_names(p) & TABLES]
        self.assertEqual(others, [])

    def test_the_one_place_holds_them(self):
        # 上の試験が何も読まずに通っていないことを、表のある 1 か所で確かめる
        self.assertLessEqual(TABLES, top_level_names(ONE_PLACE))


if __name__ == "__main__":
    unittest.main()
