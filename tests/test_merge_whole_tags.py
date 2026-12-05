"""表で拾った語の足し直し（japanese_terms.merge）が、タグを , で区切った単位で比べることの試験。

merge は、言葉の模型が落とした語を表で拾った語から足し直す網。文字列の部分一致で比べていたので、
「cat ears」があると「cat」を、「rainbow」があると「rain」を足し直さず、頼んだ物が黙って落ちていた。
同じ網を通る 2 つの道（言葉の模型のあるときの to_prompt と、加工に元の絵の言葉を足す with_source）も、本物と同じ経路で見る。
"""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("ATELIER_CHECK", "off")
sys.path.insert(0, str(ROOT))

from atelier.words.japanese_terms import merge  # noqa: E402


def tags(prompt: str) -> list[str]:
    return [t.strip() for t in prompt.split(",") if t.strip()]


class MergeWholeTagsTest(unittest.TestCase):
    def test_tag_inside_another_tag_is_added_back(self):
        self.assertEqual(merge("1girl, cat ears", ["cat ears", "1girl", "cat"]), "1girl, cat ears, cat")
        self.assertEqual(merge("rainbow, sky", ["rainbow", "rain"]), "rainbow, sky, rain")

    def test_tag_already_there_is_not_added_twice(self):
        # 同じタグは大文字と小文字、前後の空白が違っても 1 度だけにする（前の動きを保つ）
        self.assertEqual(merge("1girl, beach", ["1girl", "white bikini"]), "1girl, beach, white bikini")
        self.assertEqual(merge("1Girl,  Cat Ears ", ["cat ears", "1girl"]), "1Girl,  Cat Ears ")

    def test_tag_the_model_already_said_in_longer_form_is_not_added(self):
        # 模型が修飾や物を付けて訳した語（white cat の cat、holding sword の holding と sword、female knight の knight）は
        # 重ねて足さない。タグの完全一致だけで比べると、これらを足して模型に渡る言葉が前の版から変わった
        self.assertEqual(merge("white cat, black dog", ["cat", "dog"]), "white cat, black dog")
        self.assertEqual(merge("1girl, female knight, holding sword", ["1girl", "knight", "holding", "sword"]),
                         "1girl, female knight, holding sword")
        self.assertEqual(merge("1girl, sitting on swing", ["1girl", "sitting", "swing"]), "1girl, sitting on swing")
        self.assertEqual(merge("1girl, standing, in front of school", ["1girl", "standing", "school"]),
                         "1girl, standing, in front of school")

    def test_weight_and_plural_count_as_the_same_tag(self):
        # 重みの付いた形と複数形は、前の部分一致と同じく同じ語として見る
        self.assertEqual(merge("1girl, (cat:1.2)", ["1girl", "cat"]), "1girl, (cat:1.2)")
        self.assertEqual(merge("2girls, cats", ["cat"]), "2girls, cats")

    def test_empty_prompt_uses_table_tags(self):
        self.assertEqual(merge("", ["cat ears", "cat"]), "cat ears, cat")
        self.assertEqual(merge("1girl", []), "1girl")


class ToPromptKeepsDroppedTagTest(unittest.TestCase):
    """言葉の模型が「猫耳の少女と猫」の猫を落としても、表で拾った cat が描く言葉に残る"""

    def test_cat_dropped_by_model_is_restored(self):
        from atelier.ai.engine import ASK, ASK_EN_TAGS, ASK_SENTENCE, Words

        class Fake(Words):
            def __init__(self):
                pass

            def ready(self):
                return True

            def ask(self, system, text, max_tokens=64, one_line=True):
                if system == ASK_SENTENCE:
                    return "A girl with cat ears and a cat."
                if system in (ASK_EN_TAGS, ASK):
                    return "1girl, cat ears"   # 模型が cat を落とした形
                return "none"

        with TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ATELIER_HOME": d}):
            out = tags(Fake().to_prompt("猫耳の少女と猫"))
        self.assertIn("cat", out)
        self.assertIn("cat ears", out)
        self.assertEqual(out.count("cat ears"), 1)


class WithSourceKeepsSourceTagTest(unittest.TestCase):
    """加工の語に元の絵のタグの文字列が含まれていても、元の絵のタグを落とさない"""

    def test_source_tag_inside_finisher_tag_is_kept(self):
        from atelier.ai import finishers
        finishers.use_source("1girl, line, cat")
        try:
            out = tags(finishers.with_source("masterpiece, clean lineart, cat ears"))
        finally:
            finishers.use_source("")
        self.assertEqual(out, ["masterpiece", "clean lineart", "cat ears", "1girl", "line", "cat"])


if __name__ == "__main__":
    unittest.main()
